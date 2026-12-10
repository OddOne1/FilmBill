# 64 — DASH3: Calendar on the dashboard

Written by Claude from Mathias's answers of 2026-12-10. Design: `docs/design/dashboard.md`; decision D278. All of CLAUDE.md applies.

1. **API.** `GET /dashboard/calendar` (`services/dashboard_calendar.py`): project days for planners, own booked days for everybody else, due dates of open invoices and expiry dates of open quotes; period at most 62 days; project option as for To-dos. No migration.
2. **Widget.** A month grid (six rows, Monday first) with up to three dots per day, month navigation, Today, and the list of the chosen day below; options project, project days, due dates. English and German, dates through `Intl` in the display language.

Not built: week view, drag to move a day, gear bookings, a calendar feed (ICS).
