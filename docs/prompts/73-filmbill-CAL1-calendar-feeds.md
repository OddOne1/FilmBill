# 73 — CAL1: What goes into my calendar, and the ICS feed

Written by Claude from Mathias's messages of 2026-12-12. Design: `docs/design/calendar-sync.md`; decision D294. All of CLAUDE.md applies.

1. **Migration 0060.** `calendar_sync_prefs`, `calendar_project_overrides` (removed with the project), `calendar_feed_tokens` (only the SHA-256 of the token).
2. **API.** `routers/calendar_sync.py`: `GET /me/calendar`, `PUT /me/calendar/categories`, `POST /me/calendar/feed`, `POST /me/calendar/feed/revoke`, `GET|PUT /projects/{id}/calendar-sync`, and the unauthenticated `GET /calendar/feed/{token}.ics`. `services/calendar_scope.py` (the one resolver), `services/calendar_feed_service.py` (the entries), `services/ics.py` (the writer).
3. **Web.** Settings → Calendars; Project → Settings → Calendar. English and German (Sie).
4. **Tests.** Real PostgreSQL; the feed is read back with `icalendar`; cross-company cases in `test_company_isolation.py`.

Not built: pushing into a connected calendar (CalDAV), busy times in, the Import button, Google and Microsoft logins, hotels and gear as categories.
