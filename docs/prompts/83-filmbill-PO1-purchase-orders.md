# 83 — PO1: Purchase orders (first slice)

Written by Claude from Mathias's messages of 2026-12-20/21. Design: `docs/design/purchasing-and-actuals.md` (section 3). All of CLAUDE.md applies.

1. **Model and migration 0070.** `purchase_orders`, `purchase_order_lines`, `budget_commitments.purchase_order_line_id` (RESTRICT), and the `purchase_order` number series (`BE-{YYYY}-{SEQ}`, "Bestellungen") backfilled for every existing company and seeded for new ones.
2. **A draft moves no figure.** Issuing takes the number inside the same transaction, freezes supplier and own-company data, and creates one commitment per line (`reference` = the order number). `billing/budget/tracking.py` is unchanged: an issued order is, to the budget, what a typed commitment always was. "Closed" is derived, never stored.
3. **Cancel** cancels the order's open commitments with the reason; refused once anything is invoiced against one. A commitment that came from an order cannot be edited (amount, supplier, place) or voided by hand.
4. **Routes** under `budgets.view` / `budgets.edit`, no DELETE: list, read, create, replace a draft, issue, cancel. A project with an issued order cannot be deleted.
5. **Web.** Budget page, new Orders tab: list, draft editor (says what is missing, rule 17c), issue, cancel with reason. The glossary word for ordered-not-yet-invoiced is now "Pre-allocated" / "Reserviert" (Mathias chose it 2026-12-21), in one place (`gl.ordered_open.label`) so it is easy to rename.

Not built (next PO slices): revisions (r2), the PDF (design engine type `purchase_order`), sending by email, "Order this" from a budget line, a stop on the order, approvals (AP1).
Open points still with Mathias: the word for the set-aside figure, net-only orders, self-approval, a `costs.capture` permission (see the design, section 12).
