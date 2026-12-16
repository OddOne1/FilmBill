# 76 — FIN1: Finance overview

**Round 2 (2026-12-16, Mathias's answers):** producer access per project and per producer (migration 0064 `project_finance_access`, Project → Settings section), invoices paid in part flagged as partly paid, planned crew cost (days × day rate) as a separate total and column.

Written by Claude from Mathias's message of 2026-12-15 ("a finance overview built as a whole new page, same level as Projects, quotes etc. … tracks every category, every item, crew member etc. and shows how much money each of them make and/or cost … tracks all paid invoices plus every quote as well; quotes only used on request"). Design: `docs/design/finance-overview.md`; decision D296. All of CLAUDE.md applies.

1. **Service.** `services/finance_service.py`: one list of facts (revenue, quoted, cost) added up five ways. Revenue is paid invoices (derived status *paid*, at least one payment) on the date of the last payment, net, less their finalized credit notes; line nets come from `quote_service.compute`, a part invoice scales every line by the share it bills, and discounts and fees are their own row so rows add up to the invoice net. Cost is not-voided cost entries by date incurred. Quotes only on request, in a column of their own, only the part not yet invoiced.
2. **API.** `routers/finance.py`: `GET /finance` (tab, from, to, currency, project_id, quotes) and `GET /finance/detail` (the entries behind a row). Permission `reports.view` (owner, admin, accountant; tax advisor only when the company allows advisor reports) sees every project; `finance.view` (adds producers) sees only the projects shared with that producer (`/projects/{id}/finance-access`, `reports.view` only). Staff and other companies get 404.
3. **Web.** `/finance` with a sidebar entry (`reports.view`), period / project / currency / include-quotes controls, five tabs, expandable rows linking to the documents, English and German.
4. **Tests.** Real PostgreSQL, invoices made through the API (budget → quote → invoice → payment), including a 50/50 billing plan; one mutation check (paid → not cancelled) shows a real FAIL.

Not built: crew hours from the time tracker replacing the planned figure, CSV export, charts, comparison with the previous period, planned crew cost (booked days × day rate), foreign-currency cost entries, a Finance dashboard widget, per-stop sub-rows.
