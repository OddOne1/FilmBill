# 102 — PL2: the task list and tasks without a project

Written by Claude from `docs/design/planner.md` §2.2 and §5; Mathias agreed on 2026-12-29. Migration 0096. All of CLAUDE.md applies.

1. **Model**: `project_tasks.project_id` may be empty.
2. **API**: `GET /tasks`, `GET /tasks/people`, `POST /tasks`, `PATCH /tasks/{id}`, `POST /tasks/{id}/done|reopen|remove`; My tasks, the planner calendar and the daily reminder include general tasks (the reminder in the company's own slot). Rule 6: the routes are in the isolation suite.
3. **Web**: Planner → Tasks tab; My tasks widget shows general tasks.

Not built: moving a task to another project, the tray of undated tasks (PL5).
