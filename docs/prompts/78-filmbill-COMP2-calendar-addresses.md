# 78 — COMP2: The dashboard calendars as sync categories and feeds

Written by Claude from Mathias's answers of 2026-12-15. Design: `docs/design/company-calendars.md` section 5; decision D298. All of CLAUDE.md applies.

1. **Migration 0063.** `calendar_feed_tokens.calendar` (`choice` by default), unique per person, company and calendar.
2. **Scope.** Categories `crew` (`parties.view`) and `equipment` (`devices.view`), opt-in; `FEED_CALENDARS`; `for_calendar`.
3. **Feed.** `calendar_feed_service`: `_crew` (names, role, call/wrap, tentative/confirmed) and `_gear` (runs of days); `collect(calendar=)`. The push listener also watches gear bookings.
4. **API.** `POST /me/calendar/feed?calendar=`, `POST /me/calendar/feed/revoke?calendar=`, `GET /me/calendar` lists `calendar_feeds` and `feed_calendars`.
5. **Web.** Settings → Calendars: the two new categories, and an address for each calendar the person may follow. English and German.
6. **Tests.** Real PostgreSQL and a real Radicale: defaults, what each address holds, permissions, cross-company, replacing and revoking one address, a gear booking reaching a connected calendar and leaving it again.

Not built: one Google calendar per dashboard calendar (needs the choice of target calendar), typed company entries (COMP3), spaces (COMP4).
