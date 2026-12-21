# Purchasing and supplier costs — design

**Status: proposal, nothing built.** Scope decided by Mathias on 2026-12-20 after a review of Saturation.io's features (his answers are in section 9). Items marked **[Guessing]** are proposals with no evidence behind them, **[Likely]** has a reason next to it, **[Certain]** was read in the code or docs on 2026-12-20. Decision numbers are assigned at merge, not here.

## The uncomfortable part first

1. **[Certain] The money side already exists.** B1 (2026-11-24, D81 to D88) built commitments and actuals against budget lines, the open/closed/cancelled lifecycle, `exposure = actual + committed_open` and the forecast. What is missing is the paper around it: a purchase order *document*, receipts and invoices attached to cost entries (D88 deferred them to P5), approvals, and bank-file matching. So this is new documents and screens on an existing engine, and **the numbers must not change**. The biggest risk is a second ledger built beside commitments. This design avoids it: a purchase order is a header and lines that *produce* commitments, and `billing/budget/tracking.py` does not change.
2. **[Guessing] Receipt reading will be wrong more often than it looks in a demo.** Nothing in the repo measures OCR on real Austrian receipts (thermal paper, photos at an angle, German and English mixed). So the value of the receipt feature must not depend on reading: slice RC1 (photograph, file, attach, type the amount) is useful alone, and reading (RC2) only pre-fills a form that a person confirms. Before RC2 is promised, 30 real receipts from YON are run through the engine and the hit rate is reported.
3. **[Certain] "Everything automatic stays editable" and "automatic things are opt-in" (Mathias, 2026-12-20) are rules for this whole design**, not for one screen. Section 7 turns them into testable behaviour.

## 1. What exists (so this reuses it)

* `BudgetCommitment` and `BudgetActual` (`models/project.py`): net amount `> 0`, section required, line optional ("unallocated", D87), `party_id` or `payee_text`, `reference` (PO number or supplier invoice number, free text), `voided_at`/`void_reason` (never deleted, D84). A commitment has `status` (`open`, `closed`, `cancelled`) and `commitment_date`. An actual has `incurred_on`, `paid_on` (nullable, the whole of payment status today) and `commitment_id` (the order it settles).
* Duplicate warning (same payee, reference and amount, D86), a CSV actuals import that only creates, a ledger and tracking endpoints (`routers/budget_tracking.py`), permission `budgets.edit` for all of it (no new keys).
* The plain words (`lib/budget-glossary.ts`, D90): the budget screens say **"Ordered, not yet invoiced"** for `committed_open`, **"Spent"** for actual, **"Still to spend"** and **"Forecast final cost"**.
* Sales side: payments on invoices are recorded by hand, no future dates (Mathias, 2026-12-09). The send window (download, print, send with address chips) is shared by every document.
* The document design engine (D1, sheet and letter modes), the number-series service (gap-free numbers inside the finalize transaction), snapshots on finalize, revisions r2/r3, audit events.
* Uploads and the file proxy (`routers/files.py`); S3-compatible storage; Celery workers. **Not built:** the archive intake, the extraction pipeline and the review queue of SCOPE section 9 (P5), and any bank statement import (P6).
* Overtime approval (TT2): a sheet is approved by anyone who may edit quotes. Notes, comments and tasks (design merged, not built) will own the reminders and the daily digest.

## 2. The word for "planned, not paid yet"

Mathias (2026-12-20): not just "spent"; call it something like **pre-allocated**, so people know it is not paid but the money is set aside. There are three different states of one euro, and today the screens only separate two of them:

| State | Meaning | Today's word | Engine field |
|---|---|---|---|
| Set aside | Ordered with a supplier, no invoice yet | Ordered, not yet invoiced | `committed_open` |
| Spent | Invoice or receipt received and booked | Spent | `actual` |
| Paid | The money has left | (not shown) | actual with `paid_on` |

**Decided (Mathias, 2026-12-21): "Pre-allocated" in English, "Reserviert" in German.** Built in PO1 follow-up as the glossary word (`gl.ordered_open.label`). The earlier proposal was the word **"Set aside"** for the first row, with the one-line explanation "Ordered but not invoiced or paid yet. The money is reserved." German **"Reserviert"** [Guessing]. It is a change in the glossary only (D90's rule: one place), so every budget screen and the stop sheet change together. Alternatives to pick from: *Reserved*, *Pre-allocated* (his word, but long in a narrow column), *On order*. "Spent" stays for booked invoices, and a small "of which paid" line appears under it where a person looks at cost, because "booked" and "paid" are the difference between a supplier who is waiting and one who is not.

A **draft** purchase order is *not* set aside. Money is only reserved once the order is issued (and approved, if approvals are on). Otherwise typing a draft would move the forecast.

## 3. Purchase orders

**A purchase order is a document with a header and lines; issuing it creates the commitments.**

```
purchase_orders      id, company_id, project_id, stop_id?, budget_id, supplier party_id,
                     number (null until issued), revision, status, order_date, delivery_note,
                     payment_terms (preset NET30 or free text), notes_to_supplier,
                     snapshot (supplier, own company, texts, layout version), issued_at/by
purchase_order_lines id, purchase_order_id, description, quantity, unit, unit_price, amount (net),
                     section_id, line_id?  (the budget place, as on a commitment)
budget_commitments   + purchase_order_line_id (nullable FK, RESTRICT)
```

* **Status:** `draft` → `waiting` (only when approvals are on) → `issued` → `closed` or `cancelled`. `issued` is the moment commitments exist: one commitment per PO line, `status open`, `reference` = the PO number. `closed` and `cancelled` follow the commitments (the existing auto-close when linked actuals reach the amount stays; cancelling the PO cancels its open commitments with a reason). Drafts and waiting orders have no commitments, so `tracking.py` is untouched. **No migration changes the existing statuses.**
* **Manual commitments stay.** A verbal booking with no document is still a commitment typed on the budget (that is what B1 built). The ledger shows "PO-2026-0007" as a link on the commitments that come from an order.
* **Numbering:** a PO number series per company (`PO-{yyyy}-{nnnn}`), gap-free, assigned only inside the issue transaction (CLAUDE.md rule 5). A draft has no number. [Likely] This is what the number-series service already does for quotes.
* **Issued orders are never overwritten (rule 3).** Changing one creates a revision (r2) that supersedes r1 in one transaction: commitments are replaced by the new lines' commitments (old ones voided with the reason "Revised"), an audit event records both. Cancelling an order is a state change with a reason.
* **Snapshots on issue (rule 4):** supplier name and address, VAT ID, own company data, texts, layout version.
* **PDF and email:** a new document type `purchase_order` in the design engine with a default layout (own company, supplier, number, date, lines, net total, payment terms, delivery note, the company's footer). Sent through the shared send window to the supplier's contact address chips. The order's history shows "Sent to … on …".
* **Created from the budget:** an "Order this" action on a budget line (or on several selected lines) opens a draft prefilled with the line's description and its planned cost as the amount. Everything is editable. [Guessing] The supplier is chosen from Contacts; a line's catalog item may later remember a preferred supplier, not in this version.
* **VAT:** commitments are net (D84), so the order is net. The PDF says "Amounts net of VAT" and a free text line ("plus 20 % VAT where applicable") from the document texts. [Guessing] A supplier with a different tax treatment is not computed here; this is a purchase *order*, not a tax invoice.
* **Foreign currency:** not built (D88 stays). An order is in the company currency.
* **Scope:** company-scoped, a router test proving a second company gets 404 (rule 6), money as `Decimal` and serialised as strings, messages naming the subject (17f).

**Phone:** lines are cards (P4 style), the header is one column. Reading and issuing work on a phone; typing a long order is possible but not the job it is optimised for.

## 4. Receipts and supplier invoices

The unit is a **cost document**: any file that explains a cost (receipt photo, supplier invoice PDF, e-invoice). It lives in the company's **receipts inbox** until a person attaches it to a cost entry. This inbox is the first slice of SCOPE section 9's intake, so the archive built later reads the same table. Nothing is booked until a person confirms (SCOPE 9.2 point 4).

```
cost_documents  id, company_id, file key, filename, content_type, size, sha256 (unique per company),
                source (web, phone, email later), uploaded_by, uploaded_at,
                status (inbox | attached | discarded), actual_id? (FK, nullable),
                extracted (JSON: supplier, number, dates, net, vat, gross, currency, iban, per-field confidence),
                extraction_status (none | queued | done | failed)
```

* **Capture (RC1, no reading):** upload from the web (drag and drop, several files), and a **phone capture page**: one big camera button that uses the file input's camera capture, so it works in the phone's browser today and **the same `POST /cost-documents` endpoint is what the future mobile app calls**; the app needs no second backend. Images are downscaled in the browser before upload. SHA-256 dedup answers "you already uploaded this" with a link to the earlier file. [Likely] iPhone Safari hands over JPEG when `accept` lists JPEG and PNG; HEIC is converted on the server if it does arrive, with a library whose licence is checked first (section 8).
* **The review screen (RC1):** the image or PDF on one side, a cost-entry form on the other (supplier, invoice number, date, net amount, section and line, linked order, notes). The form is the existing cost entry form; saving creates a `BudgetActual` and sets the document to `attached`. A document can also be attached to an *existing* cost entry. On a phone the two panes are stacked, the file above, with "Show original" opening it full screen.
* **Link to an order (suggestion only):** when the supplier and amount fit an open commitment, the form offers "This looks like order PO-2026-0007" with one tap to link it. It never links by itself unless the coding setting in section 6 is on, and even then the link is a visible, removable field.
* **Reading (RC2):** a worker queue (`ocr_worker`, as SCOPE names it) tries the cheapest exact method first: (1) an embedded Factur-X/ZUGFeRD or XRechnung XML is **parsed exactly**; (2) a PDF with a text layer is read by rules; (3) an image or scan goes through OCR. Result: suggested values with a confidence per field, shown in the form as prefilled, editable values with a small "Read from the file" tag. A low-confidence field is highlighted and left empty rather than guessed. An optional language-model step stays **off by default** and runs only locally or with the company's own key, never a hidden external call (SCOPE 9.2). The review screen works identically with reading off.
* **Supplier match:** by VAT ID, then IBAN, then name; a miss offers "Create contact from this" with the extracted fields as a draft.
* **Extra needs a decision:** a foreign-currency document shows "Enter the amount in {company currency}" because D88 stands.
* **Who may upload:** [Guessing] a new permission `costs.capture` (upload to the inbox, see only your own uploads) so a runner or a department head can photograph receipts on set without seeing budgets; `budgets.edit` is still required to turn a document into a cost entry. Needs a decision (section 10).
* **Retention:** an attached file is kept; "discard" only affects the inbox, and a document attached to a cost entry stays when that entry is voided (SCOPE retention rule).

## 5. Approvals (an opt-in setting)

**Off by default.** A company turns it on in **Settings → Company → Approvals** [Guessing for the exact place; Mathias said "a setting people can activate globally in their app", and a company is the scope that exists]. With it off, anyone with `budgets.edit` issues purchase orders directly and nothing below appears.

When on, a plain **rule table** (not a drawn flow, which Saturation itself ships only in part) decides who must approve:

| Applies to | Condition | Approver | Needs |
|---|---|---|---|
| Purchase order | amount over € … (or any amount) | role, or named people | any one / all |

* First matching row wins; one row can be "every purchase order". More kinds are added to the same table later (supplier invoice "approve for payment", overtime sheet) without a new mechanism.
* **A request** (`approval_requests`) points to its subject with real foreign keys, one of `purchase_order_id`, `actual_id`, `overtime_sheet_id` (a check that exactly one is set), as the notes-and-tasks design chose for tasks. Status `waiting`, `approved`, `rejected`, `withdrawn`; every decision stores who, when and an optional reason, and writes an audit event (rule 3).
* **Where an approver sees it:** an entry in the dashboard **To-dos** widget, a notification (a new `NotificationType` value, an enum migration on purpose), and a **To approve** list. The request card shows the amount large, who asked, which project and budget line, what that does to the line ("Camera: 1 800 of 2 500 planned"), and **Approve** (primary) and **Reject**. It works from the notification link on a phone. Bulk approve on the list.
* **The submitter:** [Guessing] may approve their own request when they are an approver (a three-person company has no one else). A setting "Someone else must approve" turns that off.
* **Changing an issued order** that was approved goes through the rule again; a lowered amount does not.
* Rejected means the order returns to draft with the reason; nothing was set aside.

## 6. Coding rules (an opt-in setting)

**Off by default.** Mathias (2026-12-20): suppliers deliver mixed lines, so a rule can only ever be a suggestion that a person edits, and it must never be the thing that decides.

* A rule says: *supplier X* (optionally *and text contains Y*) *goes to category Z*. The target is a catalog **category or kind**, not a section or line, because the sections and lines belong to one budget and a rule must work across projects. At suggestion time the system looks in the project's budget for a line whose catalog item is in that category; one match fills the section and line, several or none leaves them empty and shows the category as a hint ("Usually Camera rental"). Budget lines keep `item_id` and `kind` (copied from the item), which is what this relies on. [Guessing] that lines created by hand without an item need the person to choose, as they do today.
* **How rules are made:** after a person books a cost, "Suggest this next time for Panavision?" creates the rule in one tap. Rules are data, listed in **Settings → Company → Approvals & rules** with edit and delete (CLAUDE.md rule 7).
* **What "on" does:** the section, line and order link come **pre-filled** on the review form, each with a "Suggested by rule 'Panavision'" tag. Changing a field is the same as typing it: the tag goes away, nothing is locked, and the audit event records `source: rule` or `source: person` for the final values. There is no mode where it books by itself.

## 7. The rule "everything automatic stays editable", as behaviour

Applies to rule suggestions, read receipt fields, supplier matches, order links and bank matches. Testable statements:

1. An automatic value is a normal field value in the same form a person would have typed; it carries a visible origin tag and nothing else.
2. A person can change or clear any of it before saving **and after**, through the same edit that exists for manual entries.
3. A setting that turns an automatic feature off changes future suggestions only; past entries are untouched.
4. A feature is **off until switched on**, with one line in the settings saying what it does.
5. No automatic step moves money figures or marks anything paid without the person's click. The one place that could (bank matching) requires a confirm per row or one confirm for a visible list.

## 8. Bank statement upload (optional) and marking things paid

**Manual stays first-class.** "Record payment" on a sales invoice exists; "Mark as paid" on a supplier cost entry (`paid_on`) is by hand and always available, with no future dates.

**Optional: upload a statement file** (Mathias: incoming payments, as an option; the same file also contains outgoing payments, so both directions are handled):

* Formats: **CAMT.053** (ISO 20022 XML), **MT940**, and **CSV with a column mapper** (each bank's CSV is different). Parsing is self-built or an open-source library whose licence is checked (below).
* A statement belongs to one company bank account (exists in settings). Re-uploading the same file, or overlapping ones, never duplicates: a transaction is identified by the bank's reference plus date, amount and counterparty.
* The result is a list: each credit is matched to open sales invoices (by invoice number in the reference, then IBAN and amount), each debit to cost entries without `paid_on` (supplier IBAN, amount, reference). The list shows "Exact", "Probable" and "No match". The person ticks rows or presses **Confirm all exact matches**; only then do invoices get a payment and cost entries a `paid_on`. A row with no match can be linked by hand to an invoice or cost, or ignored. Part payments are allowed (the invoice side already takes them).
* The statement files are stored in the archive's **Bank** section (SCOPE 9.3) when that exists; until then in the same storage, with the transaction list.
* **No live bank connection (Mathias, 2026-12-20: not against it, but it would be a pain to keep updated and legally current).** [Likely] A connection in the EU means being a licensed account-information provider or using one, and the providers' interfaces are proprietary and change, which is both the upkeep he describes and a conflict with the open-source rule. It stays out. The statement upload is the route that never needs bank credentials.
* **Dropped:** a SEPA credit-transfer file for paying suppliers (Mathias, 2026-12-20: without a bank connection there is no need).

## 9. Mathias's answers (2026-12-20)

| # | Point | Answer |
|---|---|---|
| 1 | Purchase orders count as … | A separate **"pre-allocated"-style** figure so people see it is not paid but set aside (section 2) |
| 2 | Receipt capture | Yes; must also work for the **future mobile app** (section 4: API-first) |
| 3 | Approvals | Yes, as an **optional setting** switched on globally (section 5) |
| 4 | Bank file | Only as an **option**, for incoming payments; **manual "mark as paid" must always stay**. SEPA export **dropped** |
| 5 | Coding rules | Back in as an **opt-in setting**; suppliers mix lines, so suggestions only (section 6) |
| — | Principle | **Everything that happens automatically must be editable by the user** (section 7) |

## 10. Open-source check (standing rule)

| Piece | Choice | Licence | Note |
|---|---|---|---|
| OCR | Tesseract with German and English data | Apache-2.0 | Runs in our worker, no cloud call. [Certain] Alternative docTR, also Apache-2.0, heavier. |
| PDF text | pypdf or pdfminer.six | BSD / MIT | [Likely]; check the exact version at build |
| E-invoice reading | our own `lxml` parser over EN 16931 CII/UBL | BSD (lxml) | We already write CII (`billing/einvoice/cii.py`); reading is the mirror |
| Statement parsing | own CAMT.053 parser (`lxml`); MT940 via a library if one passes the audit, otherwise skip MT940 at first | check at build | CSV uses the standard library |
| Image handling | Pillow; HEIC via pillow-heif only if needed | HPND; BSD-3 wrapper over LGPL-3 libheif | [Likely] LGPL is acceptable for linking under AGPL but check it; the first choice is to avoid HEIC |
| Language-model step | off by default; local (Ollama) or the company's own key | MIT (Ollama) | SCOPE 9.2 |
| Not used | Google Vision, AWS Textract, Azure Form Recognizer, Plaid, any bank aggregator | proprietary | Out by the standing rule |

## 11. Slices

Order proposed, each its own prompt and PR, migrations numbered when built, one head (`test_migration_single_head.py`).

| Slice | Content | Needs |
|---|---|---|
| **PO1** | Glossary rename to the chosen word; purchase orders (header, lines, draft/issued/closed/cancelled, numbering, commitments on issue, revisions, PDF layout, send window, phone cards); "Order this" from a budget line | the word (section 2) |
| **RC1** | Cost documents and receipts inbox, web upload, phone capture page, SHA-256 dedup, review screen creating or attaching to a cost entry, "of which paid" line, `costs.capture` permission | decision on the permission |
| **AP1** | Approvals setting, rule table, requests, To approve list, dashboard to-do, notification; purchase orders first, then cost entries and overtime sheets | PO1 |
| **BK1** | Statement upload (CAMT.053, CSV mapper, MT940 if audited), matching list, confirm, links to payments | none |
| **RC2** | Reading: e-invoice XML, PDF text, OCR, supplier match, suggestions on the review form | RC1; the 30-receipt test |
| **CR1** | Coding rules (opt-in), "Suggest this next time", rules list | RC1 |

**Verification each slice must report (CLAUDE.md 13, 17b):** run-and-observed, statically checked, not checked. Specific traps to cover: a **draft order moves no figure** (with a mutation check that shows a real FAIL line, rule 12); `exposure` is unchanged by an order that is issued and then fully invoiced (no double count, D82); a second company's router calls return 404; issuing under concurrent requests leaves the number series gap-free; a rule suggestion is replaced when a person types over it; the OCR worker test runs the real Tesseract on a real image in CI, not a double.

## 12. Open points for Mathias (answered 2026-12-21)

Mathias answered the seven points on 2026-12-21. Where an answer needs a build, the slice is named.

1. **The word** for the set-aside figure. **Answered:** *Pre-allocated* / *Reserviert*. Done in the glossary.
2. Should a purchase order show **VAT**, or net only with a "plus VAT" line? **Answered:** Mathias wants to see **both net and gross** himself, and accepts that people mostly think in net. Build (PO1b): each line carries a tax code from the company's tax codes (rules are data, no country branches); the order shows net, VAT and gross; the budget and `tracking.py` keep working in net (D84), so the commitment stays the net amount. PO1 as merged is net only.
3. Who may **issue** orders and who may **approve**? **Answered:** this depends on the user rules the product will have and differs per position, so it is decided later, per role, when approvals (AP1) are built. Until then anyone with `budgets.edit` issues.
4. May the person who asks also **approve their own** request? **Answered:** a per-role setting, decided with AP1 (same reasoning as point 3).
5. Approvals on **supplier invoices** ("approve for payment") in the first release, or only purchase orders? **Answered:** correct, purchase orders first.
6. A **capture-only** permission so crew can photograph receipts without seeing budgets? **Answered:** yes. Crew and anyone without budget rights can also **upload** receipts, not only photograph them. A receipt from a person who cannot edit budgets goes into a **general folder of the project they choose**; a person with budget rights can attach it to a cost from there. Build in RC1 (`costs.capture`, the project's general receipts folder, which uses the document vault's folders).
7. Is **one order with lines for several budget lines** right, and can one budget have several orders from the same supplier? **Answered:** yes to both (built in PO1).
