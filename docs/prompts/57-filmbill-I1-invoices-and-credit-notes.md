# 57 — I1: the invoice and the credit note — from a quote or from nothing, numbered at finalize, a stored PDF (German and English), payments by hand, a Storno that points back at the invoice

Read CLAUDE.md first (all rules apply: Decimal money, **one calc engine**, company scoping + isolation tests, migrations only, generated API types, behavioural tests with real-FAIL mutation lines, three-tier report, audit in the caller's transaction, no hard delete, 17c disabled controls say why, 17e raise CI floors, rule 16 presigned links, missing permission → 404, B1.2 message rule, rule 3 "finalized documents are never overwritten", rule 5 gap-free numbering).

**Why (Mathias, 2026-12-08).** Release gate R1 (SCOPE §13) needs invoices and credit notes; quotes (Q1/Q2) are built and in use. This is the first slice of SCOPE phase P2's financial documents: the **standard invoice** and the **credit note (Rechnungskorrektur / Storno)**. Partial, advance and final invoices with a billing plan are phase P3 and are **not** in this prompt; neither is sending by email (prompt 54 builds that for quotes and the invoice reuses it later).

**Run order.** After Q2 (migration 0044, merged). It runs **in parallel** with prompt 54 (quote email). If 54 merged first: rebase, renumber the migration (next free number, `alembic heads`), regenerate the API types, rerun CI before pushing.

## Step 0 — read first (report what you found before building)
1. SCOPE §5.1 (types), §5.2 (header), §5.3 (line), §5.5 (lifecycle, output actions, revise), §5.6 (rounding), §6 (tax), §8.1 first paragraph ("Quote → Invoice produces a normal, fully editable draft"), §13 phases P2/P3, §16 D-rows on documents.
2. The quote code you will reuse and **must not rebuild**: `models/document.py` (one table for all types, lines, groups, adjustments, append-only versions and dispatches), `services/quote_service.py` (tree, one engine run, tax proposals, every draft edit, moves, catalog picking, snapshot, finalize, stored PDF, mark sent), `billing/documents/quote/` (labels, layout), number series (`invoice` and `credit_note` series are already seeded for every company), the web quote editor (`components/quotes/`).
3. **Columns are the quote's:** Name, Amount, Days, Unit, Price, Discount, VAT, Sum. **No Factor column** (D241). An invoice from a quote carries every line as the quote has it.

## What is built

### Data (migration 0045)
`documents.type` gains `invoice` and `credit_note`. New columns on `documents`: `due_date` (date), `source_document_id` (the quote an invoice was made from; the invoice a credit note corrects), `credit_reason` (text, a credit note's mandatory reason). New table `document_payments` (company-scoped; amount `NUMERIC(18,2)`; paid on; method; note; voided at/by/reason — soft, never deleted). Upgrade and downgrade tested.

### Behaviour
* **Create:** from a finalized, sent or accepted quote (its latest version; not withdrawn, not declined) — everything copied at 100 %, customer, project, language, payment terms, lines, groups, adjustments; the quote itself is untouched; a second invoice from the same quote warns, never blocks (partial billing is P3). Or free: a customer and nothing else.
* **Edit (draft only):** exactly the quote editor — header, lines, groups, order, catalog picking, adjustments, tax overrides. Invoice header adds the **service date or period** and the **due date**. Every number comes from the server's engine.
* **Finalize:** gap-free number from the invoice series inside the transaction, PDF rendered once and stored, snapshot of customer and company, totals stored. **Blocking:** no lines, a line without a tax code, no active series, **no service date or period** (§11 UStG). **Warnings:** customer address missing, VAT ID unverified where it matters, company footer incomplete (**an invoice also needs the company's VAT ID and bank account**), tax overrides used, Q8 out-of-order date with per-document confirmation (audited). The due date defaults from the payment terms (14/30 days after the document date).
* **After finalize:** the stored PDF is the download, byte for byte (hash checked); *Mark as sent* (dispatch log); *Send via email* shown disabled with its reason. A finalized invoice is **never changed**; to correct it, issue a credit note, then a new invoice (*Copy to new draft*).
* **Payments by hand:** record a payment (date, amount, method, note) up to the open amount; void one with a reason. Derived state, never stored: open · partially paid · paid · overdue (due date passed, not paid) · cancelled (fully credited).
* **Credit note (Storno):** from a finalized invoice, with a mandatory reason. A **draft** with every line, group and adjustment copied and negated (amount adjustments flip discount↔surcharge), editable so it can be made **partial**. Finalize from the **credit-note series**, PDF titled "Rechnungskorrektur / Credit note", printing "Korrektur zu Rechnung AR-… vom …" and the reason. It refuses to exceed what is still creditable (the invoice's gross minus finalized credit notes). The invoice then shows what was credited; fully credited = cancelled. A paid or part-paid invoice warns before the credit note is finalized (never blocks).
* **Lists:** Documents → Invoices (invoices and credit notes, filter by type and status, search first, open amount, due date). The quote detail gets **Create invoice** and "Invoices from this quote".

### The PDF
The Q1 layout, driven by the document type: "Rechnung / Invoice", "Rechnungsnummer", date, service period, **due date**, payment terms, the bank block with the invoice number as the payment reference, the customer's VAT ID, the tax pack's legal note (reverse charge), DE and EN from the one label table. Credit notes print negative amounts with the minus sign and the reference block. No EPC QR, no PDF/A, no e-invoice XML in this slice (P5).

### Permissions
`invoices.view` (owner, admin, accountant, producer), `invoices.edit` (owner, admin, producer: create, edit, mark sent, credit notes), `payments.record` (owner, admin, accountant, producer); finalizing also needs `documents.finalize`. Staff and the tax advisor: 404 on every route and no navigation entry.

## Tests (behaviour, not source text)
* **Totals:** an invoice from a quote equals the quote's totals to the cent (plain; with section discount and 8 % fee; with a reverse-charge customer). A credit note of a whole invoice is the **exact negation** of its net, VAT per category and gross, including an invoice with an amount adjustment and a line discount; rounding fixture where a per-line VAT method would differ by a cent.
* **Numbering:** invoice and credit-note numbers come from their own series, gap-free; concurrent finalizes on real Postgres give consecutive distinct numbers; a failed PDF render after the number was taken rolls it back; Q8 back-dating needs confirmation and is audited.
* **Immutability (mutation, real FAIL):** PATCH/line routes on a finalized invoice refuse; the stored PDF's hash is identical on every download; a mutation that re-renders on download fails the hash test.
* **Credit notes:** over-crediting refused; two partial credit notes that together exceed the invoice are refused at the second; cancelled when fully credited; payments warning; reason mandatory.
* **Payments:** over-payment refused; void restores the open amount; paid/overdue derived; a payment on a credit note or a draft refused.
* **No cost leaks, languages, PDF mechanics** as in Q1 (DE and EN golden text for the invoice and the credit note).
* **Isolation and permission rows** for every new route (another company's invoice, quote, payment, credit note → 404; staff and tax advisor → 404; no money in any staff-visible payload).
* Web: the invoice list, create from a quote, the editor on `/invoices/[id]`, the finalize dialog with its blocking and warning rows, payments, the credit-note dialog, disabled-with-reason controls.

## Not in this prompt (listed in the report as the rest of P2/P3)
Partial, advance and final invoices, billing plans and the baseline lock (P3); **Revise → r2 under the same number** (SCOPE §5.5; here a correction is credit note + new invoice); sending by email and the "Finalize & …" button group (needs 54); EPC QR; e-invoice XML and PDF/A (P5); dunning; journal posting; self-billing Gutschrift; order confirmation and delivery note; the project's Invoices tab; company text templates for invoices in Settings (built-in German and English defaults only); the FilmBill v1 import (R1).

## Report
`docs/reports/I1-report.md`: three tiers, numbers, assumptions marked [Guessing]/[Likely], SCOPE D-rows (D242 onward), what is left. Rebase on main, renumber the migration if needed, merge when CI is green.
