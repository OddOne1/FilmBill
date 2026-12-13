# 74 — CAL2: Real-time push into a connected calendar (Google first)

Written by Claude from Mathias's messages of 2026-12-12/13. Design: `docs/design/calendar-sync.md` section 11; decision D295. All of CLAUDE.md applies.

1. **Migration 0061.** `calendar_connections` (secret encrypted), `calendar_event_links`.
2. **Engine.** `services/calendar_push_service.py`: one run per connection, hash-based, deletes only what FilmBill wrote and what went; the commit listener (`tracked()`), `request_push` (debounced), `run_all`. `services/caldav_client.py` (httpx; failures sorted into auth / transient / permanent). `services/google_oauth.py` (authorization code, refresh, token cache in Redis, revoke). `tasks/calendar_tasks.py` (queue `maintenance`, beat every 5 minutes).
3. **API.** `routers/calendar_connections.py`: list, Google start, the callback, sync now, disconnect. Config: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, optional `PUBLIC_URL` (else `FRONTEND_URL`).
4. **Web.** Settings → Calendars → Connected calendars. English and German (Sie).
5. **Tests.** Real PostgreSQL; the push runs against a real Radicale (`tests/radicale_server.py`); Google's endpoints are played with `httpx.MockTransport`, the OAuth and refresh logic is real.

Not built: the CalDAV connect screen with discovery (iCloud, Nextcloud), choosing a Google calendar other than the primary one, busy times in (CAL3), the Import button (CAL4), Microsoft.
