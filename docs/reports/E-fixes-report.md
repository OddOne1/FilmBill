# E-fixes — hospitals, map import, restaurant bookings, hotel stays, times: report

**In short.**
* **Hospital search.** It now says *why* it failed: the server cannot reach
  the map service, the service is busy, or its answer was unreadable. It
  also tries a second public server. Settings → Admin shows whether the last
  search reached the service, and when nothing answers, the Hospitals
  section says so and stays usable by hand.
* **Map links.** A pasted link now fills street, postcode, city and country.
  Whatever the link does not carry is looked up from its coordinates. It
  never overwrites what you typed without asking.
* **Restaurants** have table bookings: date, time and the name the table is
  booked under.
* **Hotel stays.** Check-in and check-out are edited on the crew row. A new
  guest starts with suggested dates. The Route goes both ways, or says why
  there is none.
* **Call and wrap** fields show the time that applies and where it comes
  from (the day, the strip, or the person's own).
* **My schedule** links to the project.

Commits:
* `26d414c` part 1 · `7ce45a9` part 2 · `7eeddb1` part 3 · `84629eb` part 4 · `473e8d3` part 5;
* closing commits: SCOPE D216–D221, this report, INDEX, trap 21; the merge with `main` (M1); CI floors and the flaky-test fix.

**Migration 0042** (`0042_restaurant_bookings`, after M1's `0041_mail_log`). It was written as 0041 and renumbered when M1 landed on `main` first with its own 0041.

## Status per part

| Part | Status | Caveat |
|---|---|---|
| 1 Hospital search | shipped with caveats | His server was not reachable from here. The cause on it is not known yet: the health line and the runbook command will tell (below). |
| 2 Map links | shipped with caveats | Google/Apple links tested from a table of realistic URLs, not live; Nominatim tested against a local stand-in server. |
| 3 Restaurant bookings | shipped | Restaurant **confirmation files** now follow the hotel rule too, so staff no longer see them (D218). |
| 4 Hotel stays | shipped | Dates only, no check-in/out times, as the prompt says. |
| 5a Call and wrap | shipped | — |
| 5b My schedule links | shipped with caveats | Every role that can open My schedule may open projects today, so everyone gets links. The "plain text" path is proven by narrowing the permission in a test. |

## Reproductions — did they match Mathias's description?

1. **Hospital search: matched.**
   * `near()` caught every `httpx.HTTPError` and `ValueError` and returned
     one sentence ("did not answer just now"). "Cannot connect", "busy" and
     "unreadable" were indistinguishable, on screen and in the log (it
     logged nothing).
   * A test with a fake transport per failure showed all three ending in
     the same sentence.
2. **Map link: matched in part.**
   * Name: a Google place link put the whole place text ("Hotel Sacher,
     Philharmoniker Str. 4, 1010 Wien") into **name**.
   * Address: street, postcode and city were never filled.
   * "Added to text that was already in the field": I could not reproduce
     this in the form's own logic. **[Likely]**: the paste went into a Map
     link field that already held a link, and the browser inserted it at
     the cursor. A paste now **replaces** the field's content. Repro steps
     from Mathias would confirm it.
3. **Hotel stays: matched.**
   * Dates could only be edited on the Locations tab; the crew row showed
     them read-only.
   * A strip with no location that has a position gave no Route link and
     **no sentence** saying why.
4. **Times that vanish: matched, on both paths.**
   * *Time set on the day:* 18:00–23:00 on the day. My schedule (effective
     time) shows it; the person's own field is empty, because it showed
     only the person's override.
   * *Time set on the person:* their own time shows as before; the empty
     state now shows what a Reset brings back.
   * `test_inherited_times_api.py` pins both.
5. **My schedule:** the project and strip names were plain text, and the
   entry had no strip id.

## The outbound-network finding (hospital search)

**From the code and configuration, nothing in FilmBill blocks the request:**
* The server-test compose puts `api` on an ordinary bridge network
  (`filmbill-v2-net`, not `internal: true`) with no proxy settings.
* Before this change `OVERPASS_URL` was never passed into the container,
  so the default `https://overpass-api.de/api/interpreter` was used.
* The timeout (20 s) matched the query's own `[timeout:20]`.

So the cause is outside the code. It is one of three things:
* the host or its network does not let the container out (firewall, DNS);
* overpass-api.de refuses or throttles this server's address (429/504);
* it answers something unexpected.

**The tools now tell which.**

*Settings → Admin → "Map services: hospitals (Overpass)"* reads:
* **reachable**: the last search got an answer.
* **not reachable**: with the cause in plain words. For example:
  * "cannot connect to overpass-api.de" → firewall/DNS;
  * "busy (HTTP 429)" → throttled;
  * "unreadable answer".
* **not tried yet**: until somebody searches. There is no background
  traffic.

The API log has one WARNING line per failed try:
```
Overpass hospital search failed: host=… kind=… error=… status=… elapsed=…s attempt=…
```
The line never contains coordinates.

The runbook (`docs/deploy/server-test.md`, "When the hospital search cannot
reach the map service") has two commands:
* a raw HTTPS request from inside the `api` container to
  `https://overpass-api.de/api/status`;
* a real `osm_hospitals.near(…)` call.

It also has a table of what each output means. `OVERPASS_URLS` can be set
in `.env.server-test` to use other servers.

## What was built

**Part 1 (D217)**
* **Servers.** `OVERPASS_URLS`: comma-separated, tried in order. The
  default is overpass-api.de, then overpass.private.coffee; the public
  instances were taken from the Overpass wiki on 2026-12-03.
* **Retries.** One retry after 1.5 s on 429/504, within a 20 s budget in
  all.
* **Messages.** One sentence per kind:
  * "This server cannot reach the map service. Add the hospital by hand."
  * "The free map service is busy. Try again in a minute, or add the
    hospital by hand."
  * "The map service answered with something FilmBill cannot read. Try
    again later, or add the hospital by hand."
* **Log.** A WARNING line with host, kind, error class, status, elapsed
  time and attempt. Never coordinates.
* **Health line.** `GET /health/services` (admin) reports the last attempt,
  kept in **Redis**: the API runs four gunicorn workers, and an in-memory
  value would differ per worker. It falls back to memory without Redis.
* **When nothing can be reached:** the Hospitals section shows a notice and
  keeps **Search again**; adding a hospital by hand is unchanged.
* `OVERPASS_URLS` and `NOMINATIM_URL` are in the server-test compose's
  `x-api-env`, `.env.server-test.example` and
  `scripts/gen-server-test-env.sh`.

**Part 2 (D216, supersedes C2's "no geocoding" in part)**
* **Reading the link, with no network.** The place text is split into
  name, street, postcode, city and country. This happens only where the
  pattern is clear:
  * one part before "<postcode> <city>";
  * at most one known country after it.

  Otherwise the whole address goes into street. No field is guessed.
* **Nominatim reverse lookup.** Only when a position is known and street,
  postcode or city is still empty. It sends **the two coordinates and three
  fixed switches, nothing else**:
  * one request per paste;
  * cached for an hour;
  * at most one per second;
  * quiet on failure ("Address lookup not available on this server."), and
    fills only empty fields.
* **The dialog** opens when any field differs:
  * a table: Field · What you have · From the link;
  * per row: Keep mine / Use the link's;
  * buttons: **Use all from the link**, **Keep all of mine** (and Escape),
    **Apply my choices**.

  Empty-on-one-side fields are applied without asking. A known position is
  shown with the distance ("340 m apart").
* The test suite never reaches the outside: an autouse fixture points
  `nominatim_url` at a closed local port.

**Part 3 (D218)**
* **The table:** `restaurant_bookings` (migration 0042), with these fields:
  * date and optional time;
  * **booked under**;
  * optional people, reference and note.
* **Editing:** inline, as for hotel guests. Removing is a soft delete.
  Changes are audited as `restaurant_booking.added/updated/removed`.
* **Routes:**
  * `POST /projects/{id}/locations/{location_id}/bookings`;
  * `PATCH /projects/{id}/bookings/{table_booking_id}`;
  * `POST …/bookings/{table_booking_id}/remove`.

  The route parameter is not `{booking_id}` because the isolation registry
  already uses that name for gear bookings.
* **Visibility** is the hotel rule (`can_see_hotels`), and restaurant
  confirmations now follow it too.
* **Isolation:** the routes are in the company-isolation registry, with a
  booking in company B.

**Part 4 (D219)**
* **The crew row:**
  * check-in/out date fields: the same `PATCH /projects/{id}/stays/{id}`
    and the same audit as the Locations tab;
  * the nights;
  * the hotel's name links to `?tab=locations#location-<id>-hotel` (cards
    carry the anchor, and the page scrolls to it).
* **Suggested dates** come with the project's locations answer
  (`guest_suggestions`). They are shown filled in before **Add guest** and
  sent as shown. They are the **person's first assigned day and the morning
  after their last**, not the strip's range: a person on three days of a
  ten-day strip would otherwise be booked for ten nights. Somebody with no
  days yet starts empty, and the form says so.
* **Routes.** **Hotel → location** and **Location → hotel**, or one sentence
  saying why not. They appear on the crew row and on the guest row (from
  the person's first strip day inside the stay).
* **Dates only**: no check-in or check-out times, as the prompt says.

**Part 5a (D220)**
* **The field.** One shared component,
  `components/shared/inherited-time.tsx`, in the calendar's day panel and
  the crew rows (the Crew tab uses the same rows). It shows:
  * **own**, with **Reset**;
  * the inherited time greyed, marked **from the day** / **from the
    strip**;
  * **not set**.
* **The API** sends the inherited time and its source, from
  `callsheet/times.py`, the resolver the call sheet and My schedule already
  use. The browser computes nothing.
* **A time saved equal to the inherited one is stored as no override.**
  This holds on the person and on the day.

**Part 5b (D221)**
* `MyScheduleEntry` gains `block_id` and `can_open_project`.
  `project_service.OPEN_PERMISSION` is now both what `GET /projects/{id}`
  requires and what decides the link.
* The project and strip names open `?tab=calendar&strip=<id>`. Without
  permission they are plain text.

## Mutations (each reverted; a real FAIL line each)

| Part | Mutation | Caught by |
|---|---|---|
| 1 | log the URL with the coordinates | `test_the_log_line_names_the_cause_and_never_the_coordinates` FAILED |
| 2 (web) | apply the link's value when "Keep mine" is chosen | `Apply my choices takes exactly the rows switched to the link` FAIL |
| 2 (api) | the lookup overwrites fields the link filled | `test_the_lookup_never_replaces_what_the_link_said` FAILED |
| 4 (api) | no sentence when the strip has no location | `test_no_strip_location_says_so_instead_of_nothing` FAILED |
| 4 (web) | `StayRoutes` renders no sentence | 2 FAIL: the guest-row reason and the crew-row reason |
| 5a (api) | store the inherited time as an override | 2 FAILED: `test_saving_the_inherited_time_on_the_person_is_no_override`, `test_saving_the_strips_default_on_the_day_is_no_override` |
| 5a (web) | the field shows only its own time (the old behaviour) | 5 FAIL: the component, the day panel and the crew row |
| 5b | `can_open_project` always true | `test_my_schedule_is_plain_text_when_i_may_not_open_the_project` FAILED |

## Defaults I chose

* **Suggested stay dates.** They come from the person's own days, not the
  strip's range (see Part 4). This was the server's existing default for a
  stay added without dates, so the suggestion and the stored stay agree.
* **Second Overpass server.** overpass.private.coffee, the public instance
  the wiki lists besides the main one (kumi.systems moved there). An admin
  can replace either.
* **The project-name link on My schedule** opens the project's first listed
  strip. The strip name opens its own strip.
* **A restaurant's confirmations** follow the hotel rule. That is the rule
  the prompt names for bookings, and the alternative was a confirmation
  visible to staff while the booking it confirms is hidden from them.

## Harness note — trap 21

A route that raised an exception made its test **hang for about six hours**
instead of failing; Postgres showed "idle in transaction". The cause was a
missing import in Part 3. `faulthandler_timeout` found it in two minutes.
This is now trap 21 in `docs/engineering/test-harness-traps.md`: use
`-o faulthandler_timeout=120 -o faulthandler_exit_on_timeout=true` on local
API runs.

I also fixed one test of my own that read `[-1]` of an audit query without
ORDER BY (trap 20) before it could flake.

## Verification

**Run and observed** (all on the merge with `main`, which brought M1 in;
baselines are M1's close):
* **API full suite: 4342 passed, 31 skipped** (M1: 4255 / 31).
  * Where: on this laptop, on a `git archive` export of HEAD, with the
    filmbill test image and the dev-stack Postgres and Redis.
  * Local-only errors: 2 tests need MinIO, which is not reachable here.
    They error locally; CI starts MinIO. M1's report notes the same.
  * The 31 skips need the docker CLI or Mailpit.
* **`-m realdb`: 2509 passed** (M1: 2472), plus the same MinIO error.
* **Web: 1300 passed / 106 files** (M1: 1274 / 105). `tsc` is clean, and
  lint shows only the `exhaustive-deps` warning already on `main`.
* **`pnpm ci:web`** (Linux, `node:20`, from HEAD): lint, typecheck, tests
  and `next build` all green.
* **Migrations** (`alembic upgrade head && alembic check && alembic
  downgrade base`) on a fresh database: one head
  (`0041_mail_log` → `0042_restaurant_bookings`), no drift, down to base.
* The eight mutations above.
* The call sheet's web fixtures, regenerated from the real routes. Only the
  new calendar-day fields were added, and the C1 call-sheet tests pass with
  them.

**A flaky existing test, fixed.** In the first merged run,
`test_without_budgets_view_no_assignment_response_carries_a_rate` failed.
* **The cause.** It asserted `"650" not in` the whole response text, and a
  random strip id that run was `65084f02-…`. That is an absence check over
  random ids (rule 17b), so it would fail at random in CI too.
* **The fix.** It now reads the response with ids and timestamps removed.
  It also checks the positive control: the owner's answer does contain
  `"650.00"`.

**Statically checked only:**
* the generated API types: regenerated from the dumped OpenAPI, and CI's
  drift check decides;
* the compose file's new variables: checked by the compose test, not by
  starting the server stack.

**Not checked:**
* his server, and so the real outbound-network cause;
* the real Overpass and Nominatim services, and real Google/Apple short
  links (only local stand-ins);
* a real browser: all screens were rendered in jsdom;
* Safari;
* migration 0042 on the server's data.

## On the server (beyond `git pull`, `build --no-cache`, `up -d`)

* **Migration 0042** runs on start, as usual.
* **Rebuild every buildable service together** (`api worker email_worker
  beat web`), per rule 14.
* **New optional variables** in `.env.server-test`; the defaults work
  without them:
  * `OVERPASS_URLS`
  * `NOMINATIM_URL`
* **After the update, search for hospitals once, then open Settings →
  Admin.** The "Map services" line tells which of the three causes it is.
  The runbook command gives the same answer from inside the container.

## CI floors

* API **4128 → 4212** (4342 × 0.97, rounded up).
* Real-database **2398 → 2434** (2509 × 0.97, rounded up).

M1 had raised them from 4101 and 2375 while this work was open.
