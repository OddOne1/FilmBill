# 79 — TT2: Overtime sheet, per project time tracking switch

Written by Claude from Mathias's messages of 2026-12-17. Design: `docs/design/overtime-sheet.md`; decision D299. All of CLAUDE.md applies.

1. **Rules as data.** `region_packs/overtime/{at,de}.yaml` + `services/overtime_rules.py` (country → file, holidays with Easter, surcharge = larger of law and agreed factor). All numbers `confirmed: false`.
2. **Migration 0065.** `projects.time_tracking`, `overtime_sheets`, `overtime_sheet_lines` (unique time entry).
3. **Service and routes.** `services/overtime_sheet_service.py`; sheets under `/projects/{id}/time/overtime/sheets` (create, read, rate, line, approve, reopen, discard, invoices, invoice). The TT1 quote route and `quote_overtime` are removed; a day on a sheet cannot be rewritten or cleared; tracking off refuses new hours.
4. **Web.** Project settings: tracking switch; Time tab: the overtime sheet (rules line, unconfirmed notice, days, prices, charges, approve/reopen/discard, add to a draft invoice). English and German.
5. **Tests.** Real PostgreSQL: rules and holidays, AT and DE, no country, all-in, tracking off, approval gate, lock, discard, audit, plain and plan-final invoice, permissions, cross-company. Web: every dead button says why.

Not built: weekly limits and averaging, night work, rest between shifts, over-payment covering overtime, a separate approver, editing the rules in the UI, a sheet that follows later changes to an approved day (reopen it).
