# 101 — PL1: the Planner page

Written by Claude from `docs/design/planner.md`; Mathias agreed all five questions on 2026-12-29 (build order: calendar, tasks, timeline, entries, drag and drop; whole days first). No migration. All of CLAUDE.md applies.

1. **API**: `GET /planner` (projects not archived, layers this person may open) and `GET /planner/events?start&end&layer&hide` over the same layer functions as the dashboard calendar, plus open tasks by due date. Projects are **hidden**, not chosen, so new ones and things without a project show by themselves. Permission `projects.view`; rule 6 test.
2. **Web**: `/planner` in the sidebar: Month and List (a phone opens the list), project and layer switches saved per company in `user.preferences.planner`, one bar per project and day, the chosen day written out. Added to the phone guard's routes.

Not built here: the Tasks tab and general tasks (PL2), Timeline (PL3), company entries (PL4), drag and drop (PL5).
