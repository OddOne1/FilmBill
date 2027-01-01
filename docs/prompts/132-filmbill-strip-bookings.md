# Bookings follow their strip (D374)

## Report (Mathias, 2027-01-01)

"I have deleted a shoot in a project where I booked myself onto, then created a new booking on the same date and got a conflict notification and in my calendar I can see two bookings, but not in the project's calendar."

## Found (reproduced in tests before the fix)

- Moving or shortening a strip left crew and gear days on the old dates. This gives exactly the report: clash warning, two entries in "my calendar", one on the project calendar.
- Removing a strip left its bookings open. Crew calendars and the clash check skipped them; the equipment calendar, planner, equipment feed (and so a connected calendar) and the dashboard to-dos did not.

## Built

`services/strip_bookings.py`, called from `calendar_service` move, resize and remove; the cleanup script `scripts/clear_leftover_bookings.py` (dry run unless `--write`); the Remove strip dialog says that bookings are cancelled. No migration.

## Open

Days set to `off` keep their booked days (unchanged; not part of the report).
