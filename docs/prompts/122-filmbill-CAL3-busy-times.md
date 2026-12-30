# CAL3 — busy times from the person's own calendar

Mathias (2026-12-12, 2026-12-29): calendar to FilmBill only to flag booking collisions, about 15 minutes of delay is fine; all-day and tentative entries count, both switchable.

**Built:** a connected CalDAV or Google calendar is also read for busy days (`services/busy_service.py`, `external_busy`, migration 0103): `calendar-query` for 180 days, repeats expanded with `dateutil`, days in the company's time zone, titles never stored, FilmBill's own `@filmbill` entries and free or cancelled entries ignored. Three per-connection switches (Settings → Calendars). The warning reaches the crew booking and the availability view through `crew_assignment_service.occupations`. Beat every 15 minutes; read after each push and on "Update now".

**Tested against a real Radicale:** days from real entries, the loop (FilmBill's push is not read back), repeats with a day taken out and one moved, time zones, switches, the booking warning from the real route, the beat and the connection task.

**Not built:** a read at the moment of booking, busy days on the dashboard or project calendar, reading a calendar that is not connected through its secret ICS address.
