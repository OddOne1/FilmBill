# 71 — DEL2: delete numbered documents and reset the numbering

Written by Claude from Mathias's test round of 2026-12-11. Decision D292. All of CLAUDE.md applies.

1. **Delete.** `POST /quotes/{id}/discard` and `/invoices/{id}/discard` now also work for an owner or admin (`documents.delete_finalized`) on a withdrawn quote or a never-sent finalized invoice (`quote_service.finalized_refusal` is the one rule, shared by the route and the screen's `can_discard`, `discard_finalized`, `discard_refusal`). Soft delete, audited, the number stays used.
2. **Numbering reset.** `POST /company/number-series/{id}/reset` (`services/number_reset.py`): dry run, then confirmed. Releases the numbers whose every document is deleted; never a number a kept document carries. Settings → Company → Number series, quote and invoice series.
3. **Bug.** Deleting a draft invoice went to the quote it was made from; it now goes to the project's invoices or the invoice list (a credit note still goes back to its invoice).
4. **Repeat.** A repeating invoice makes its draft on the chosen date only (an hourly job, `recurring_invoices.run_due`); the dialog now says so.

Not built: reopening a finalized invoice as a draft; deleting a credit note; releasing a number without deleting its document.
