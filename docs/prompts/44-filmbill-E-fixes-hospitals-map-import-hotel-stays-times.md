# 44 — E-fixes: hospital search, map-link import, hotel stays on the crew row, call/wrap times, My schedule links

Read CLAUDE.md first (all rules apply: Decimal money, company scoping + isolation tests, migrations only, generated API types, behavioural tests with real-FAIL mutation lines, three-tier report, audit in the caller's transaction, no hard delete, 17c disabled controls say why, B1.2 message rule, missing permission → 404).

**Run order.** Run this after 42 (UI-2) and 43 (UI-3) are merged. Both rewrite parts of the crew booking row and My schedule, which this prompt also touches. Start by reading the code as it is on main now; the file and line names below come from the tree before 42/43 and may have moved. If C1 (call sheet) is merged first, nothing here conflicts with it, but the call sheet reads hotel stays and times, so run the tests for it.

Mathias tested L1b on the server and found six problems. Parts 1–5 fix them. Reproduce each one first (write the failing test, then fix), and say in the report which of your reproductions matched his description and which did not.

---

## Part 1 — Hospital search does not work on the server

What he sees: "The hospital search on OpenStreetMap did not answer just now. Try again in a minute…" on every try, four tries over a long time. `services/osm_hospitals.py::near` catches every `httpx.HTTPError` and `ValueError` and shows one sentence, so nobody can tell **"the server cannot reach the internet"** from **"Overpass is busy (429/504)"** from **"Overpass answered something we cannot read"**. We do not know which it is.

1. **Say what failed.** Keep the sentence for the person, but make it name the cause in plain words: *cannot connect* (DNS, no route, refused, timeout), *busy* (429, 502, 503, 504: "the free map service is busy, try again in a minute"), *unreadable answer* (bad JSON). Log the real cause server-side (exception class, status code, host, elapsed time) at WARNING, never the coordinates.
2. **Try more than one server.** Setting `overpass_urls` (a list, default: the current `overpass-api.de` plus one other public Overpass instance; check the Overpass wiki for the current public instances and note the date you checked). Try them in order, one retry on 429/504 with a short wait, 20 s total budget. The cache stays per rounded point.
3. **A health line.** Extend the existing health/status page (P0b-3) with "Map services: hospitals (Overpass) reachable / not reachable / not tried yet", based on the last real attempt, no extra background traffic.
4. **Document the check** in the server runbook: the exact one-liner that tests outbound HTTPS from the API container (`docker compose … exec api python -c …`), what each output means, and that an admin can set `overpass_urls` in `.env.server-test`.
5. When nothing can be reached, the Hospitals section keeps working by hand and says so, not only in red text: "This server cannot reach the map service. Add the hospital by hand." The **Search again** link stays.

Tests: a fake transport per failure kind → the matching sentence; first URL fails, second answers → result; all fail → the cannot-connect sentence; the log line has no coordinates (mutation line: log the coordinates and the test must fail).

## Part 2 — Pasting a map link must fill the address, and ask before it overwrites

What he sees: only name and coordinates arrive, and they are **added to** text that was already in the field.

1. **Parse more from the link, with no network.** Google place links carry the place text in the path (`/maps/place/Name,+Street+12,+1010+Wien/@lat,lng`), Apple Maps links carry `address=`, `q=`, `name=`. Split into name and address parts, then into street, postcode, city and country where the pattern is clear (AT/DE/CH first; EU patterns "1010 Wien", "10115 Berlin"). If the pattern is not clear, put the whole address text into street and leave the rest empty. Never guess a field.
2. **Reverse lookup for what is still missing.** If a position is known and street, postcode or city are still empty, ask OpenStreetMap Nominatim once (`reverse`, only the coordinates are sent, User-Agent as in the hospital search, one request per paste, result cached an hour, `nominatim_url` in settings, no more than one request per second). This changes L1b's earlier "no geocoding" decision (C2): Mathias now expects the address to arrive with the link, as the hospital search already sends coordinates out. Record it as a new D-row that supersedes C2 and names exactly what leaves the server. It must fail quietly: when the lookup cannot connect, the fields from step 1 are used and a small note says "Address lookup not available on this server".
3. **Never overwrite silently.** After a paste, compare every field the link can provide (name, street, postcode, city, country, latitude, longitude) with what the form holds. If any field has text that differs, open a small dialog: a table with *Field · What you have · From the link*, one choice per row (Keep mine / Use the link's, "Use the link's" preselected only where your field is empty), buttons **Use all from the link**, **Keep all of mine**, **Apply my choices**. Fields that are empty on one side and filled on the other are applied without asking. Nothing changes before the choice is made; Escape = Keep all of mine. The dialog also appears when a link is pasted into a record that already has data (editing an existing place).
4. The same rule for positions: a position that exists is shown next to the new one with the distance between them ("340 m apart") so a wrong link is obvious.

Tests: a table of real-looking Google and Apple URLs (several languages, with and without a street number, with `+`/`%20`, with a place that has no address) → expected parts; Nominatim answer fills only empty fields; dialog never applies a field the user kept (mutation line: apply the link's value when "Keep mine" is chosen); Escape changes nothing; web test for the three buttons.

## Part 3 — Restaurants: booking details

Team dinners need to know under which name the table was booked. A restaurant is a use of a place inside a project, as hotels are. Add **bookings** to the restaurant section, many per restaurant: date, time (optional), **booked under** (text), number of people (optional), reference (optional), note (optional). One small table in the same style as hotel guests (inline edit, add row, remove = soft delete, audit). A booking confirmation attachment works as for hotels (reuse it). Hidden from the roles that cannot see hotels (use the same visibility rule; do not invent a new one). The call sheet (C1) does not use these yet, so say nothing about it in the sheet.

Migration: next free number (check `alembic heads`; 42, 43 and C1 may have taken some). Company scoping and isolation tests as for stays.

## Part 4 — Hotel stays: check-in/out and the route

What he sees: he added himself as crew, added himself as a guest to a hotel, and cannot find where to set check-in and check-out, and sees no route. In the code, dates are edited only on the Locations tab inside the hotel's guest table, the crew row shows them read-only, and the route link exists only if the strip or day **has a location with a position**; without one the crew row shows nothing at all about the route, so it looks missing.

1. **Edit the stay where the person is.** In the crew row, each stay shows check-in and check-out as date fields that can be edited right there (same save as the Locations tab, same audit). Adding a guest suggests check-in = first day of the strip that person is on, check-out = last day + 1, and shows them filled in, so a new guest never has empty dates.
2. **Check-in/out times are not needed.** Dates only. Say so in the report; do not add time fields.
3. **Route in both directions, and say why when there is none.** Show **Hotel → location** and **Location → hotel** as two links when both places have positions. When one is missing, show a one-line reason with where to fix it: "No route: the strip has no location with a position. Set it under Locations." / "…the hotel has no position." Never silent (rule 17c).
4. The Locations tab's guest row shows the same Route links next to each guest, using that person's first strip day inside the stay.
5. Link the hotel name to the Locations tab entry.

Tests: stay without strip location → reason sentence, not nothing (mutation line: return no sentence); stay with both positions → two links with correct origin/destination (check coordinates are in the URL); date edit from the crew row writes the same stay row and one audit entry; new guest gets the suggested dates; staff roles that cannot see hotels get no stays, no routes, no reasons that reveal the hotel's existence.

## Part 5 — Call and wrap times, and My schedule links

**5a. Times that vanish.** What he sees: he sets call and wrap per day; My schedule shows them (call 18:00, wrap 23:00); back in the project calendar and on the Crew tab the time fields are empty. Cause from the code: My schedule and the call-sheet code show the **effective** time (person's own → the day's → the strip's default), while the crew row's fields show only the person's **own** override (`assignment.days[].call_time`). He set the time at the day or strip level, so the person's own field is rightly empty and shows nothing. Reproduce both paths (time set on the day, time set on the person) and confirm.

Fix: each field shows the effective value, and tells where it comes from.
- Empty own override: the field shows the effective time greyed, with a small label "from the day" or "from the strip". Typing in the field sets an override (label "own"); a small **Reset** link next to an own override removes it.
- No time anywhere: the field is empty and reads "not set".
- The same display in the project calendar's day panel, the Crew tab and the per-person row, from one shared component. The API already returns `effective_call_time` and `effective_wrap_time`; use them, do not recompute in the browser.
- Saving a time equal to the inherited one must not create an override (otherwise a later change to the day silently stops reaching the person). Mutation line: save the inherited value as an override and the test must fail.

**5b. My schedule links.** The project name and the strip name become links to the project (the strip's tab: the calendar with that strip open). The API's schedule entry gets `project_id`, `block_id` and `can_open_project` computed on the server by the same rule that decides whether the caller may open that project. If the caller may not, show plain text with no link (not a link that 404s). Nothing else on My schedule changes (no rates, no hotel details beyond what is shown today).

Tests: member with project access → link target correct; member without → no link and the API gives `can_open_project: false`; a link never contains another company's id (isolation test).

---

## Not in this prompt
Role visibility review, UI-4 (time-of-day clashes, several types per day), the budget link (B3), global search, calendar sync, a spaces planner. Do not start them.

## Report
Three-tier report as usual (shipped / shipped with caveats / not done), in `docs/reports/E-fixes-report.md`. State: which reproduction matched Mathias's description; the exact outbound-network finding for the hospital search if you can determine it from code and config (you cannot test his server, so say what the new health line and runbook command will show); the D-rows added; migration number; CI floors raised (rule 17e). Merge to main, push, report CI.
