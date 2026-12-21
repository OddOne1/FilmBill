# 84 — PO1b: Purchase orders show net and gross

Written by Claude from Mathias's answer of 2026-12-21 ("I personally want to see both"). Design: `docs/design/purchasing-and-actuals.md`, section 12 point 2. All of CLAUDE.md applies.

1. **Migration 0071.** `purchase_order_lines.tax_code_id` (nullable, RESTRICT, one of the company's tax codes).
2. **One engine.** VAT and gross come from `billing/calc` (`calculate` + `apply_vat`, tax per code on the sum of nets). Both are null while any line names no tax code: unknown is not 0.
3. **The budget stays net** (D84): commitments carry the net line amounts; a test shows a commitment charged more than net fails.
4. **Frozen on issue** (rule 4): the VAT, gross and rates are in the order's snapshot; a rate edited later does not rewrite an issued order.
5. **Web.** A tax code dropdown on each line (the list comes with the orders, since the tax settings route needs another permission) and a "Net · VAT · Gross" line on each order, or a sentence saying why not.

Not built: the PDF (will print net, VAT and gross), reverse-charge and no-tax cases on orders (a code that is a no-tax case works like any other code), approvals.
