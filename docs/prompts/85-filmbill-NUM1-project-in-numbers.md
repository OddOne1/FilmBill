# 85 — NUM1: Project in numbers (Overview card)

Written by Claude from Mathias's messages of 2026-12-21 ("Both yes. Add on personal information, amount of shoot days, amount of travel days and maybe some other things ..."). Builds on BVA1 (prompt 81): the card sits next to the money card in `TOP_CARDS`. All of CLAUDE.md applies. No migration.

1. **API.** `GET /projects/{project_id}/numbers` (`projects.view`, company-scoped, other company's project is 404) → `ProjectNumbers` with parts `days`, `stops`, `team`, `gear`, `places`, `call_sheets`, `you`. Service `project_numbers_service.py`; every count is made there, in the database or in Python over scoped rows.
2. **Permissions per part.** Team and hotel numbers `parties.view`; gear `devices.view`; places `locations.view`; call sheets `callsheets.view`. A part the viewer may not see is `null`. `you` only when the login is linked to a crew contact with occupying days.
3. **What counts.** Active days, strips, stops, bookings and stays only. Declined and cancelled assignments, unticked or cancelled gear bookings and retired days do not count. People are counted once, however many days.
4. **Web.** `components/stops/numbers-card.tsx`: tiles with the numbers as sent (the screen sums nothing but prep+wrap+post+office for display), zero tiles omitted except shoot days, one sentence for a project with no days, "You" line, a message if loading fails (rule 17c). German strings under `num.*`, with `num.you@du`.
5. **Tests.** `test_project_numbers.py` (15, real Postgres: counts, exclusions, role visibility, stranger 404), the isolation CASES entry, `numbers-card.test.tsx` (7). Mutations checked: hotel numbers shown to staff, declined bookings counted, zero tile shown — each gave a real FAIL.

Open: whether "personal information" meant the viewer's own days (guessed) or something else; further numbers Mathias may want (tasks, notes, documents).
