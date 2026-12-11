# Time tracker — design notes and defaults

**Status: built 2026-12-11 (TT1, migration 0059, SCOPE D292).** Mathias's brief (2026-12-11): *"a timetracker in the projects where I can type in the start and end times for each person for each day and that automatically calculates the working hours. It can also ask then to add the overtime hours to the specific stop as an additional charge (always a quote first). The main working hours need to be set in a project's settings tab, sometimes there are all-in contracts without overtime, sometimes 10h, sometimes 8h, sometimes 12h."*

## What exists
- **Project → Settings** (new tab): working hours (all-in / 8 / 10 / 12 / other), standard break, overtime price factor. Stored on `projects` (`base_hours`, `overtime_all_in`, `default_break_minutes`, `overtime_factor`).
- **Project → Time** (new tab, needs `parties.view` like Crew): one day at a time, everybody planned that day, a start and an end each, hours and overtime beside it; a period summary; and **Overtime to charge**.
- **Overtime to charge** groups the not-yet-quoted overtime by stop, shows a hourly price per person (suggested, always confirmed by the person) and creates **one draft quote per stop** with one line per person. Nothing here ever creates an invoice or sends anything.

## The data
`time_entries`: one row per assignment (a person on a strip) and day. `start_time`, `end_time`, `break_minutes`, `worked_minutes` (derived on write), `note`; `quote_id` and `quoted_overtime_minutes` remember what was offered. Unique per assignment and day. The **stop is derived** through the strip, like crew and gear. Working material of the project: it goes with the project on delete (`KNOWN_PROJECT_TABLES`). Every save and clear is an audit event.

## Rules Claude chose because the brief did not say (all **[Guessing]**, change here and in `time_tracking_service.py`)
1. **Overtime is per person per day**: minutes beyond the project's base hours. Not per week.
2. **All-in** counts hours and never produces overtime. The base hours stay stored underneath so switching back is lossless.
3. **Hours = end − start − break.** An end at or before the start is **after midnight** (22:00–02:00 = 4 h). Same start and end is refused; a break as long as the shift is refused; never more than 24 h.
4. **Break is unpaid and typed per day**; a new day takes the project's standard break (default **0**, so a project that does not use breaks sees exactly end − start).
5. **Base hours apply as they are now.** Changing 10 to 8 re-reads every recorded day against 8; nothing is frozen, because a time entry is working material and not a document. Quoted overtime is remembered in minutes, so only the *difference* is offered again.
6. **Default base is 10 h** for existing and new projects (Mathias named 8, 10 and 12; 10 is the middle one). Per project, set it on the first day.
7. **Overtime price suggestion**: the role's own **hourly bill rate** if the catalogue has one; else **day bill rate ÷ base hours × overtime factor** (default 1.5, a 50 % surcharge); else empty and the person types it. The suggestion is a starting point, the window always shows the number and its source, and the quote line is editable afterwards like any quote line.
8. **Who can see what**: reading and writing times follows the Crew tab (`projects.view`/`projects.edit` plus `parties.view`; staff see none, D111). The overtime panel and quote need `quotes.view` / `quotes.edit` on top, because it shows prices.
9. **A quote that is discarded or withdrawn releases its hours**; a quote that is only declined does not (the customer said no; offering it again is a decision, not an accident). A day whose overtime sits in a live quote cannot be cleared.
10. **Hours in quote lines** use the quantity rounding of the one rounding module (4 decimals); the line says the dates and hours in the document's language.
11. **Quote customer**: the stop's own customer if it has one, else the project's; with neither, the window says so and the button stays dead with the reason.
12. **Only people who are scheduled or booked** can get hours; days outside their strip are refused with the dates named.

## Known limits
- If a day is quoted, then raised again and quoted in a second quote, only the newest quote id is remembered on the entry; discarding the newer quote would show that day's earlier overtime as open again. The window only offers it again, and the person sees it. Rare; not worth a link table yet.
- No export of hours, no timesheet PDF, no approval step, no crew self-entry. Natural next steps if wanted: a CSV/PDF per week, and crew entering their own times from My schedule.
- Weekly or monthly overtime rules (collective agreements) are not modelled.
