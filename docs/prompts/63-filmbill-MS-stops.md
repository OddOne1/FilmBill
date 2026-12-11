# 62 — MS: multi-stop projects

Written by Claude from `docs/design/multi-stop-projects.md` and Mathias's answers of 2026-12-10. All of CLAUDE.md applies.

**Why.** A live sports series has ten city stops: one overall quote, then per stop a budget, crew, call sheets, an updated quote with extras and invoices. One project model, no type selector; any project can grow stops.

## Slices
1. **MS1 — stops exist (no screen).** Migration 0051: `project_stops`, nullable `stop_id` on strips, budgets and documents, `projects.stop_label` and `stop_label_plural`. API: stop list/add/change/retire/restore; adding with the first-stop choices (strips, budgets, quotes, invoices move into it); `POST .../stops/move` that previews by default and moves on `confirm: true`, in every direction, finalized documents included; a credit note travels with its invoice and every revision of a quote together; one audit event per moved row. New budgets, strips and quotes can be created in a stop; an invoice, a credit note, a revision and a new version stay where their source is. `stop_id` on budget, strip, quote and invoice responses.
2. **MS2 — screens.** Add stop, stop list, stop picker on the project tabs, the first-stop dialog, the move window with its second confirmation, the stop word setting.
3. **MS3 — figures and Duplicate stop.**
4. **MS4 — billing across stops** (plan items tied to stops).

## Tests
Real Postgres: a move changes only the link (number, totals, recipient, finalize time, stored PDF hash read back and compared), the preview changes nothing, one audit event per changed row and none for an unchanged one, grouping, retire refusal naming the document, role ladder, isolation rows for every new route, no DELETE route. Mutation checks with a real FAIL line.
