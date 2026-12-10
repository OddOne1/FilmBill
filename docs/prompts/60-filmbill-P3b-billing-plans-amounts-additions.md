# 60 — P3b: billing plans, second slice

Written by Claude from the "Not in this prompt" list of prompt 59, SCOPE §8.1 and Mathias's answer of 2026-12-09 ("50/50 by default, plus an advanced custom option for other users"). All of CLAUDE.md applies.

**Why.** P3 bills a quote in percentages with every line fixed. Production work also bills a fixed sum ("5 000 on signing"), changes between quote and invoice (an extra day, a dropped line), and sometimes the client changes the order before the first invoice goes out.

## What
1. **Amounts.** `billing_plan_items.amount` (net). Percent XOR amount per advance/partial; mixing is allowed. Engine `billed_amount`: spread over the tax categories by their net, largest remainder, exact to the cent. A plan whose earlier invoices are not below the service is refused with a sentence. (D270)
2. **Section B.** One group "Changes and additions" on the draft final invoice (`document_groups.is_addition`); lines there are editable and may be negative; the rest stays locked. `POST /invoices/{id}/additions`. Billed in full on the final invoice; advance + final = baseline + additions. (D271)
3. **The first invoice.** Editable while a draft; finalizing it locks the baseline; later invoices are copied from it; forecast and shares use it; a finalize warning when the service differs from the quote. (D272)
4. **Migration 0049** for both columns and the new check constraint.
5. **Web:** share/amount choice per row in the plan editor; an "Changes and additions" panel on the final invoice; the first invoice's lines editable with the banner saying what finalizing does; locked invoices say why beside the controls.

## Not in this prompt
Document adjustments declared "A, B or both"; gross amounts; a line-by-line diff of the changed baseline; unlocking the baseline by Storno; due moments that act by themselves.

## Tests
Engine: any nets and rates, any amount below the net, the categories add up to the amount. API on real Postgres: amount plans for all four quote builders add up to the quote per rate; mixing; refusals; the PDF wording; the credit-note mirror; additions (positive, negative, discount) equal what the ordinary path adds; the fixed block and the group stay locked; Section B only on the final invoice; empty B not printed; credit note of a final with additions; first invoice editable, baseline locked at finalize, later invoices made from it, the quote unchanged. Isolation row for the new route. Web tests for the panel, the locked invoice and its reason. Mutation checks with a real FAIL line.
