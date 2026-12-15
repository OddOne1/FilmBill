# 76 — COMP1: Company-wide calendars on the dashboard

Written by Claude from Mathias's message of 2026-12-15 and his answers the same day. Design: `docs/design/company-calendars.md`; decision D296. All of CLAUDE.md applies.

1. **API.** `services/dashboard_calendar.py`: `PRESETS` (company, projects, people, equipment, mine), `layers_for` (refuses a calendar the person may not open), the crew and gear layers, the new event fields `status`, `person`, `quantity`. `GET /dashboard/calendar` takes `calendar` and `names`; an unavailable calendar is a 404.
2. **Widget settings.** `Setting.needs` offers a choice only to people with its permission; a stored choice they cannot use reads back as the default.
3. **Web.** Calendar widget: the calendar and crew-names options, a legend for the dots, crew and equipment sentences, the heading follows the calendar. English and German.
4. **Tests.** Real PostgreSQL: every layer, permissions, cross-company, declined/cancelled/retired bookings; the dashboard catalogue per role. Web: the sentences, the legend, the heading, German.

Not built: hotel stays, "and N more", sync categories and feeds per calendar (COMP2), typed company entries (COMP3), spaces (COMP4).
