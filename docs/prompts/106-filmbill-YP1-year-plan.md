# YP1: company year plan

Idea 1 of the Ocular budget review. Mathias agreed six points (2026-12-29): a "Year plan" tab under Finance for
owner, admin and accountant; net figures with a switch for taxes; income that fills itself; typed fixed costs plus
project budget costs; past months as paid, later months as planned; a typed balance on 1 January, one plan a year.
He also chose a typed tax rate for project costs. Decision D355, migration 0099.

## Built
- `GET /year-plan?year&currency`, `PUT /year-plan/settings`, `POST/PUT/DELETE /year-plan/entries`,
  `PUT /year-plan/cells`. Permission `yearplan.manage` (owner, admin, accountant).
- Three tables: `year_plans`, `year_plan_entries`, `year_plan_cells`. Nothing automatic is stored; the figures are
  read when the page is opened (`services/year_plan_service.py`, where the counting rules are written out).
- Screen `components/finance/year-plan-view.tsx` and `year-plan-dialogs.tsx`: month table, any figure can be typed
  over and set back to automatic, typed rows (once, monthly, quarterly, yearly, 14 salaries), "With taxes" switch,
  "Count sent quotes" switch.

## Limits
- With taxes: VAT paid to the Finanzamt is only there if typed as a cost. Project costs have tax only with a typed rate.
- Typed rows count in past months too (no payment record to read), and changing one changes its past months.
- A salaried person who also appears in a project budget with a day rate is counted twice.
- Draft invoices do not count, except the last draft a repeat invoice made.

## Not built
- What-if copies of a plan. Export. A chart of the balance.

## Testing note
The screen tests replace only the API. The page was run in Chromium against a local stack with typed rows, on a
desktop width and at 390 px. Automatic income rows were empty in that run; they are covered by the API tests.
