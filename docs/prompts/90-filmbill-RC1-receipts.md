# 90 — RC1: the receipts inbox

Written by Claude from `docs/design/purchasing-and-actuals.md` §4 and Mathias's answers of 2026-12-23. Migration 0094. All of CLAUDE.md applies.

1. **Table `receipts`**, company-scoped, with its own stored objects. Project or none; amount is the total on the receipt (gross, company currency); status open, filed or done; who paid (company card, cash, own money). Never hard-deleted.
2. **Not the document vault.** Vault rights are per folder; a receipt is visible to its uploader and to the people with budget rights, which a folder cannot express. Revisit when receipts should also show under Documents.
3. **Rights.** `costs.capture` (every role but the tax advisor) uploads and sees own; own receipts can be changed and deleted while open. `budgets.view` sees all. `budgets.edit` books.
4. **Booking** goes through `budget_tracking_service.create_actual`. The person types the **net** amount (D84); the total is never taken over unless they press "No VAT: use total". Or attach to an existing cost entry, or mark done without one. Reopen leaves the cost entry in the budget.
5. **Screens.** Finance → Receipts, `/receipts/new` (camera capture), `/receipts/{id}`, Project → Documents → Receipts. English and German.
6. **A project with receipts is not deleted.** The same file twice by one person is refused; across people it is flagged for whoever sees both.

Deviates from the design: photos are not downscaled in the browser (the original is what is kept); HEIC is stored without preview.
Not built: auto-crop (a setting, off by default, with Scanic), reading amounts (RC2), suggestion of a matching order (the order is a dropdown), "of which paid" line, tax advisor access, "paid back" mark for own money.
