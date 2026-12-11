# 65 — DASH4: Budget overview on the dashboard

Written by Claude from Mathias's answers of 2026-12-10. Design: `docs/design/dashboard.md`; decision D290. All of CLAUDE.md applies.

1. **API.** `GET /dashboard/budget-overview` (`services/dashboard_budget.py`): every budget goes through `budget_tracking_service.tracking`, the call behind `GET /budgets/{id}/tracking`; the overview only chooses budgets and rolls them up per currency (`billing/budget/tracking.py` gains the two public helpers `percent_of` and `total_of` for that). Permission `budgets.view`. No migration, no new permission key.
2. **Widget.** `budget_overview` (owner, admin, producer and accountant get it by default): spent of estimate per currency with a bar, expected end cost and margin, the budgets over their estimate first, options rows and project. The browser formats the server's strings and does no arithmetic.

Not built: a chart over time, a drill-down by section, budgets of archived projects in the company view.
