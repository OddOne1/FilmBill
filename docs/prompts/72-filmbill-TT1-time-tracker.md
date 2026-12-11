# 72 — TT1: Time tracker

Written by Claude from Mathias's message of 2026-12-11. Design and defaults: `docs/design/time-tracker.md`; decision D293. All of CLAUDE.md applies.

1. **Migration 0059.** `time_entries` (one per assignment and day; stop derived through the strip) and four columns on `projects`: `base_hours`, `overtime_all_in`, `default_break_minutes`, `overtime_factor`. `time_entries` is in `KNOWN_PROJECT_TABLES`.
2. **API** (`routers/time_tracking.py`, `services/time_tracking_service.py`): `GET .../time/day`, `GET .../time/summary`, `PUT .../time/entries`, `POST .../time/entries/{id}/remove`, `GET .../time/overtime`, `POST .../time/overtime/quote`. The project's four settings go through `PATCH /projects/{id}`. Overtime only ever becomes a **draft quote** on the stop.
3. **Web.** Project tabs **Time** and **Settings**; `components/time/`. The screen does no hours arithmetic; it sends the typed times and shows the API's minutes. English and German (Sie).

Not built: export or PDF of the hours, crew self-entry, approval, weekly overtime rules.
