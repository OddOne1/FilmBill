# CAL4 — Import from calendar

Mathias (2026-12-11 and 2026-12-30: "yes"): an Import button that lists upcoming calendar entries so the user picks one to bring into FilmBill by hand.

**Built:** `GET /me/calendar/import` (live read of the signed-in person's own connected calendars through the same CalDAV client and entry reader as CAL3: `services/calendar_import_service.py`, `busy_service.occurrences`), `ImportFromCalendar` panel on the New project form: pick an entry, name and dates are filled in, the person presses Create. No migration; nothing is stored.

**Tested against a real Radicale:** titles, days, times in the company's zone, repeats, past and far entries left out, FilmBill's own entries not offered back, only the person's own calendars, the permission, an unreadable calendar named, a refused calendar not called, the rate limit, nothing written afterwards.

**Not built:** import into a strip of an existing project, mapping the place to a FilmBill location, secret-ICS-address calendars.
