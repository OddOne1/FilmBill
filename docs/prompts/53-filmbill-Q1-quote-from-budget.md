# 53 — Q1: the quote — create it from a budget, edit it, number and finalize it, download a PDF (German and English)

Read CLAUDE.md first (all rules apply: Decimal money, **one calc engine**, company scoping + isolation tests, migrations only, generated API types, behavioural tests with real-FAIL mutation lines ("pick the row only the guard protects"), three-tier report, audit in the caller's transaction, no hard delete, 17c disabled controls say why, 17e raise CI floors, rule 16 presigned links, missing permission → 404, B1.2 message rule).

**Why (Mathias, 2026-12-02).** Quotes and invoices come before further planning polish. This is SCOPE phase P2 (§5 Documents), and it is **not built**: no quote or invoice tables, no finalize flow, no document PDF. This prompt builds the **quote** only: from a budget's price side, editable while a draft, numbered at finalize, a PDF in **one fixed default layout**, in **German and English**. Emailing is the next prompt (54), the invoice after that. The layout designer is **not** a prerequisite (SCOPE P4 comes later): the quote uses a fixed template in code, built on D1's theme, fonts, images, sanitiser and PDF service, so the designer can replace the template later without touching the data.

**Run order.** Independent of 42–45: new code, new tables, new screens. It reads budgets through their service layer, never through the budget screens. It may run **in parallel** with 42. If another build merged first: rebase, renumber your migration (next free number, `alembic heads`), regenerate the API types, rerun CI before pushing.

## Step 0 — read first (report what you found before building)
1. **SCOPE §5 (5.1–5.6), §6 (tax), §7.1b (reference layout), §8.1 first paragraph, §16 D-rows about documents, numbering, tax and parties, §17 Q8–Q11.** Follow them; where the code and SCOPE disagree, say so.
2. **The reference layout:** `docs/reference/invoice-layout-mathias-v1.png`. The quote follows it: logo top right; recipient address block left; sender address and document data (number, date, valid until, customer no., project, contact) right; centred title; the items table; totals; payment/validity block; three-column footer (company information · legal information · bank information). Look at the image; describe in the report what you took from it.
3. **The budget price side:** `BudgetLine` (cost side and price side, `quantity`, `period_ref`, factor, unit price, discount), sections, adjustments (B1.2: equipment/crew/section discounts), the production fee (B1.2), extras (B1.1), the budget's **quote total** as the engine computes it, locked/closed/archived states. **A quote's totals must equal the budget's quote total to the cent**, and nothing of the cost side may ever reach a quote (see tests).
4. **Existing pieces to reuse, not rebuild:** `billing/calc` (the one engine, §5.3 line formula, §5.6 rounding), `billing/tax` (codes, treatments, the proposal rules, `invoice_name` and `business_status` from parties, VAT-ID verification state), number series (`models/number_series.py`, `routers/number_series.py`: types, formats, gap-free assignment, Q8 back-dating behaviour), `billing/documents` (theme, fonts, images, sanitiser, `services/document_pdf.py`: margins, header/footer pages, Gotenberg), Branding (logo and colours), company data (legal name, address, VAT ID, register number and court, bank accounts/IBAN from P0b-3, managing partners), parties and contact points (billing address), and the existing audit and notification helpers. List which company fields the footer needs that do **not** exist yet.

## Data model (generic on purpose: the invoice reuses it in the next prompt)
One `documents` table for all types per SCOPE §5.1 with `type` (only `quote` is enabled now), plus lines, groups and versions. Include at least:
- `documents`: `company_id`, `project_id`, `source_budget_id` (nullable), `type`, `number` (null until finalize), `series_id`, `status` (`draft | finalized | sent | accepted | declined | expired`; `expired` is derived from `valid_until` and shown, not a stored transition), `version` (1, 2 …), `language` (`de | en`), `currency`, party reference **and a resolved snapshot** (name as printed, address, VAT ID, business status, tax treatment as resolved at the time), `document_date`, `valid_until`, `service_period_start/end` (nullable on quotes), `payment_terms` text, `intro_text`, `closing_text`, `reference` (customer's PO/reference), `contact_user_id` or printed contact, `view_mode` (`lines | groups`), totals stored at finalize (net per tax category, VAT per category, gross, discount) and recomputed by the engine while a draft, `finalized_at/by`, `is_active`. No hard delete.
- `document_lines` and `document_groups`: SCOPE §5.3/§5.4 fields (quantity, period value and unit, factor, unit price, line discount, tax code, item reference + snapshot of name and description, optional serial text, group with title, description, subtotal, max nesting depth 2), sort order. **Price side only.**
- `document_adjustments`: document-level discounts and surcharges as in B1.2, stated as the budget states them.
- `document_versions`: for a finalized version, the **stored PDF** (`pdf_key`, `pdf_sha256`, `pdf_bytes`), the full resolved snapshot JSON, `created_at/by`. **Immutable**: no update and no delete route.
- `document_dispatches`: internal log (user, method `downloaded | marked_sent`, timestamp, version, SHA-256 of the PDF, note); room for `emailed` in 54. Never printed on the PDF.
- Migration(s) at the next free number; upgrade and downgrade tested; indexes on company, project, status, number.

## Behaviour

### Create
- **Create quote** on a budget (project's Budgets tab) and **New quote** in the new company-level list. Choose: **budget** (primary, any locked budget; drafts that are not primary, archived: not offered), **customer** (a party with the customer role; default from the project), **language** (default: the customer's language if the party has one, else the company default; both choices are always available), **view mode**.
- Creation **copies** the budget's price-side lines, sections (as groups), adjustments and fee into the quote. After creation the quote is its own object. If the budget has accepted or proposed **extras**, the dialog says "This budget has n extras that are not on the quote." and they are **not** copied (state it as a D-row; extras are invoiced as changes later).
- **View mode:** *Lines* (group, then item rows with amount/period/price/discount/VAT/sum, serials as text if the budget has them) or *Groups only* (one row per group; §5.4's uniform-days rule decides whether days and price per day are shown, otherwise amount 1 and the group total, with the editor's warning sentence from SCOPE).
- **Tax:** each line's tax code is **proposed by the tax engine** from seller, buyer and treatment (domestic, EU reverse charge with a verified VAT ID, export …), overridable per line or per document with the yellow warning showing the rule that would have applied, a mandatory reason, and an audit entry (§6.3). The reverse-charge legal note prints in the document language from the tax pack. **A VAT ID that is not verified is warned about on the quote** (not blocked).
- Totals follow §5.6 exactly: line nets rounded to 2 dp, then adjustments, then **VAT per tax category on the sum of nets**, then gross.

### Edit (draft only)
- Header fields, intro and closing text, payment terms, validity (default: a company setting, 30 days), reference, contact; lines (edit text, quantity, period, unit price, discount, tax code; add a free-text line; remove a line = soft; reorder; move between groups); group titles and descriptions; adjustments. **Every number is recomputed by the engine on the server** and returned; the browser never computes money.
- **Refresh from budget** (draft only): replaces lines with a fresh copy after a confirm that names what manual edits will be lost; nothing is silently overwritten.
- Intro/closing text default from **company text templates per type × language** (Settings → Company → Document texts, a small editor with the variables `{customer_name}`, `{project_name}`, `{valid_until}`, `{contact_name}`, previewed), seeded with sensible German and English defaults written by you and marked [Guessing] in SCOPE until Mathias has read them.

### Preview and draft PDF
- The preview is **the same HTML the PDF is made from** (one renderer: build the HTML once, show it in a sandboxed iframe, send the same string to Gotenberg). A draft PDF is always downloadable, with the diagonal watermark **ENTWURF / DRAFT**, **no number**, and **no dispatch entry**.

### Finalize
- **Finalize** (permission: those who may finalize documents; see below) opens a dialog: document date (default today), number preview, valid-until, and a **checklist of warnings** that must be looked at: customer address missing, unverified VAT ID, incomplete company footer data, tax overrides used, budget changed since the quote was created ("The budget total is now €x, the quote €y"). The number comes from the quote number series at this moment, **gap-free**; two simultaneous finalizes get two consecutive numbers (test with real concurrency on Postgres). **Q8:** if the document date is earlier than the latest quote already numbered in the series, the dialog says so and the person must confirm it per document, as P2 requires; the confirmation is audited.
- Finalize locks the quote, renders the PDF once, stores it (`document_versions`), records the snapshot. **Downloads of a finalized quote return the stored PDF**, never a new render (second download = identical hash).
- **Output actions:** *Download PDF* (finalized: stored; logs `downloaded`), *Mark as sent* (note, logs `marked_sent`, status `sent`). *Send via email* is in 54; show the button disabled with the reason ("Emailing comes with the next update", 17c) or leave it out, your call, say which.

### After sending
- **Mark accepted / declined** with date and note. Accepting offers (never forces): **"Lock budget <name> now"** (the B1.1 lock, so the plan and the accepted quote agree), with its normal rules and audit. A quote past `valid_until` shows **Expired**; it can still be marked accepted with a warning.
- **New version** (v2, v3 …): copies the finalized quote into a draft with the same number and the next version; finalizing stores a new PDF; the **previous versions stay viewable and downloadable**; the printed number reads "AN-2026-014" with "Version 2" on the document (use the series number as is; do not invent a new format). The previous version's status becomes superseded in the list.
- **Cancelling** a quote that was sent is not a delete: status stays, "withdrawn" is noted in the audit log as an action with a reason (a flag, not a new state, unless SCOPE says otherwise; follow SCOPE).

### Where it lives
- Sidebar **Documents → Quotes** (company-level list: number, customer, project, status, total, valid until, version; filters; search first). The project gets a **Quotes** tab. The budget sheet gets **Create quote** and, when quotes exist from it, a line "Quotes from this budget: AN-2026-014 (sent)". Detail page: header form, lines table (editable in draft), totals, preview, history (versions, dispatches, audit).
- Empty states that explain the next step in one sentence; every disabled control says why (17c).

### The PDF (fixed default layout, DE and EN)
- A4 portrait, the reference layout, fonts from D1's bundled fonts and colours/logo from Branding. Recipient block in the **window position** of a standard European window envelope: use DIN 5008 Form B positions, **verify the numbers from the standard text or a reliable source, cite it in the report and mark it [Likely] in SCOPE until Mathias has checked a real print**. Sender return line above the address.
- Table columns as in the reference (name · description · amount · days · price · discount · VAT · sum), the header row **repeats on every page**, fixed blocks never split, page numbers "Seite x von y" / "Page x of y".
- Totals: sum of positions · discount · net · VAT per rate or category · gross ("Gesamtbetrag brutto" / "Total gross"). The validity sentence and payment terms; closing text; contact/signature line.
- Footer in three columns from company data. Missing data leaves the field out (and the finalize warning names it); it never prints "None".
- **Labels, titles, dates, numbers and legal notes by language** from one label table (the C1 call-sheet pattern, `labels.py`): German "Angebot", date `14.07.2026`, money `€ 1.234,56`; English "Quote", `14 July 2026`, `€1,234.56`. What a person types prints as typed. Tax legal notes come from the tax pack's per-language text.
- PDF/A and e-invoice XML are **not** in this slice (P5). No EPC QR on quotes.

### Permissions
Same people who see budget **prices** may see quotes; writing and finalizing per the existing role matrix (owner, admin, producer; accountant read or write per SCOPE §11.1: say what you chose and why). **Staff and crew-only members: 404 on every document route and no navigation entry.** A missing permission is always 404.

## Tests
- **Totals equal the budget:** seeded budgets (plain; with section discount, equipment discount, crew discount and 8 % fee; with a locked state) → the quote's net, VAT per category and gross equal the budget's quote total to the cent. State three of the numbers in the report.
- **Rounding golden fixtures** from §5.6 (lines rounded first, VAT on the sum of nets per category, never per line) with a case where the two methods differ by a cent.
- **Tax:** domestic 20 %; EU reverse charge with a verified VAT ID prints the note in German and English; unverified VAT ID → warning, not block; override needs a reason and is audited.
- **No cost leaks (mutation, real FAIL):** search the preview HTML, the PDF text, the stored snapshot JSON and every API response for the budget's **cost-side amounts** and the margin; none present. Mutation: copy the cost column into a line → the test fails.
- **Numbering:** finalize assigns the next gap-free number; concurrent finalize → consecutive distinct numbers; draft has no number; Q8 back-dated confirm required and audited; finalize failure after the number was taken rolls the number back (no gap).
- **Immutability:** PATCH/DELETE on a finalized quote → 409/404 per the codebase's rule; no route changes `document_versions`; the stored PDF hash is identical on every download; mutation: re-render on download → hash test fails.
- **Version 2:** v1 stays downloadable with its original hash after v2 is finalized.
- **Languages:** the same quote in `de` and `en`: golden text for labels, dates, money; mutation: a German label in the English PDF fails.
- **PDF mechanics:** multi-page quote (40+ lines) repeats the table header and never splits a fixed block (real Gotenberg where CI provides it; say if skipped); no remote URL anywhere in the HTML (D1's test over the quote template); hostile input in text fields sanitised.
- **Isolation rows** (another company's budget, party or quote; a budget of another project) and **permission rows** (staff 404 on list, detail, PDF; no money in any staff-visible payload).
- Web tests: create dialog (extras notice), edit and recompute from the server, finalize dialog with warnings, Mark sent, accept with the "Lock budget" offer, version history, disabled-with-reason controls.

## Not in this prompt
Email sending (54), the invoice, credit notes, payments, billing plans and advance/final invoices (P3), e-invoice XML and PDF/A (P5), the layout designer and letter mode (P4), multi-currency, dunning, quote acceptance by the customer online, tax-advisor access. Do not start them.

## Report
`docs/reports/Q1-report.md`: Step 0 findings (what you reused; which footer fields were missing); the numbers from the totals tests; the envelope-window source and positions; decisions as D-rows (extras not copied; quote versions share a number; Mark accepted offers the budget lock; Q8 handling at finalize; view modes); migration numbers; CI floors raised. Merge to main, push, report CI.
