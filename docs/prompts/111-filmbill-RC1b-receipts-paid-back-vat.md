# 111 — RC1b: who paid, paid back, net from the VAT rate, tax advisor

Written by Claude from Mathias's answers of 2026-12-29 to the four questions RC1 left open. Migration 0100. All of CLAUDE.md applies.

1. **"Who paid" is required** on upload and cannot be cleared. The column stays nullable: receipts from before keep their empty value and must have it chosen before they can be booked or marked done. Nothing is guessed for them.
2. **Paid back.** A tick for own money, `budgets.edit` only, open or closed receipts. While ticked: no delete, and only the note can change.
3. **Net from the VAT rate.** `GET /receipts/{id}/vat` splits the total at each rate among the company's active tax codes, plus 0 %. The arithmetic is `billing/calc.net_from_gross`; the web computes nothing. Nothing is preselected, and typing a net overrides the pick.
4. **Tax advisor, view only.** `receipts.view` (every role), `receipts.view_all` (budget people and the advisor). The advisor does not see which budget entry a receipt became.

5. **"Still to pay back"** (`?unpaid=true`): a list filter for own money not yet ticked, open or closed.

Not built: a VAT rate on the upload form, storing the picked rate on the cost entry.
