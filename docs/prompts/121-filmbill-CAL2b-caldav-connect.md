# CAL2b — connect an iCloud, Nextcloud or other CalDAV calendar

Mathias (2026-12-29): he tests with his iCloud account within two days; the company moves to its own Nextcloud later. The push engine (CAL2, D295) already speaks CalDAV; what was missing was the screen and the discovery.

**Built:** Settings → Calendars → *Add an iCloud or Nextcloud calendar*: kind (iCloud / Nextcloud / other), address (not asked for iCloud), user name, app password → *Find my calendars* → pick → *Connect*. A calendar that stopped accepting its password gets a password field instead of *Connect again*.
- `services/caldav_discovery.py`: RFC 6764 discovery (principal, calendar home, list), skips subscribed and reminder-only lists.
- `services/url_guard.py`: public https addresses only; `CALDAV_ALLOW_PRIVATE_HOSTS=true` for a LAN Nextcloud. Redirects are followed by hand, the guard applies to every hop.
- `defusedxml` for what a server sends back.
- Routes: `POST /me/calendar/connections/caldav/discover` (rate limited), `POST …/caldav`, `POST …/{id}/credentials`. Migration 0102 adds `calendar_connections.label`.

**Not built:** reading busy times (CAL3), choosing a non-primary Google calendar, DNS-rebinding protection (documented limit).
