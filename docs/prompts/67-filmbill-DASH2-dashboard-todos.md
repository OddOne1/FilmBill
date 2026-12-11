# 63 — DASH2: To-dos on the dashboard

Written by Claude from Mathias's answers of 2026-12-10 (To-dos first; "for a Project or the whole company"; hide for a week). Design: `docs/design/dashboard.md`; decision D288. All of CLAUDE.md applies.

1. **Derived list.** `services/dashboard_todos.py`: invoice overdue / due soon, quote expiring / unanswered, stale draft, crew unconfirmed / declined, each behind the permission of its subject. No task table.
2. **API.** `GET /dashboard/todos?project_id=`, `POST /dashboard/todos/hide` (a week), `POST /dashboard/todos/show-hidden`. Migration 0057 `dashboard_snoozes`.
3. **Project option.** A widget setting of kind `project` (`all` or one project), validated on save and by the endpoint.
4. **Widget.** `To-dos`: sentence per kind in English and German, a hide button per item, "n hidden · Show again", project select while customizing. Default for owner, admin, producer and accountant.

Not built: manual tasks (SCOPE §11.2), gear and mail-failure items.
