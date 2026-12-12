# Calendar sync — exploration and design

**Status: exploration, answers from Mathias folded in (2026-12-12), nothing built.** Written from Mathias's queued ask (2026-12-11): FilmBill pushes its bookings and calendar strips to his calendar(s) as a real sync; the other way, his calendar only shows **busy times** so booking collisions get flagged; later an **Import** button lists upcoming calendar entries so he can bring one into FilmBill by hand. Standing rule (2026-12-10): everything open source or self-built, no proprietary APIs or SDKs. This extends **D210** (recorded, not built: an ICS subscription feed).

Confidence tags: **[Certain]** read in this repo or a standard; **[Likely]** strong reference, not tested here; **[Guessing]** filling a gap.

## 0. The uncomfortable part first

* **"Real sync" into Google Calendar or Outlook/Microsoft 365 is not possible with open standards alone.** Google's CalDAV endpoint accepts only OAuth 2.0 (a Google Cloud app registration, Google's consent screen) and refuses basic auth **[Likely]**; Microsoft 365 has no native CalDAV **[Likely]**. Both are proprietary onboarding paths, which the standing rule excludes. What works for them is the **ICS subscription feed**, which is one-way and **slow**: Google re-reads a subscribed feed roughly every 12–24 hours, with no refresh button **[Likely]**.
* **Real, near-instant sync over open standards (CalDAV) works only with calendars that speak it:** iCloud, Nextcloud, Radicale, Baïkal, Synology, Fastmail, mailbox.org, Posteo and similar **[Likely]**. Which calendar Mathias actually uses decided the design: he uses all four kinds (§0a), so §3D matters.
* **An outside provider fetches the feed from its own servers**, so FilmBill must be reachable from the internet. The test server already is (Cloudflare tunnel `filmbill.yon.studio` → Caddy, verified live 2026-12-10, see project memory), so D210's "undecided" blocker has effectively been decided in practice **[Likely]** — but a feed URL is then a **bearer secret on a public host**, and that is a decision, not a side effect (§6).

## 0a. What Mathias answered (2026-12-12) and what it changes

1. **He uses all four kinds of calendar** (Apple/iCloud, Google, Outlook/365, Nextcloud or another CalDAV server). So Google and Microsoft are in scope, not a footnote.
2. **The tunnel stays public.** He asked whether a real **Microsoft login** (OAuth) is possible instead of a secret link — answered in §3D, and it **needs his decision** because it touches the open-source rule.
3. **FilmBill → calendar must not be delayed** (my reading, relayed by the coordinator). That **rules out the ICS feed as the main path**: Google re-reads a feed about every 12–24 h. The feed stays as a fallback for people who connect nothing. **Calendar → FilmBill (busy times) may be delayed**: "not ideal" but fine, so polling every ~15 minutes is enough.
4. **Everyone can connect their own calendar if they want** — every member, crew included, on their own consent. Nothing about anybody's calendar is read or written until they connect it.
5. **Sync scope is a setting: one global choice per person, and a per-project override** ("I follow everything, but on this project I only want due dates, so that is all that gets connected"). Design in §2a.
6. **Question 6 was about busy times:** whether entries in *his calendar* (all-day ones such as holidays or birthdays, and "tentative" ones) should count as busy when FilmBill checks a booking for a collision. Not a decision he has to make now: they become **two switches per connection with defaults** (§4), changeable any time.

## 1. What exists today (read from the repo)

* **Strips** (`project_blocks`: type, label, start/end date, default call/wrap, location, stop) and **days** (`project_days`: date, type, own call/wrap, location) — the production calendar **[Certain]**. Dates are plain dates; call/wrap are `Time` without zone; the zone is `companies.timezone` **[Certain]**.
* **Crew bookings** (`crew_assignments` + `crew_assignment_days`, status `scheduled/booked/declined/cancelled`, per-day call/wrap overrides), **gear bookings** (`gear_bookings` + days), **hotel stays**, **crew unavailability** (`crew_unavailability`, a date range per contact) **[Certain]**.
* **My schedule** (`GET /me/schedule`, D206/D221) already answers "what is *this person* booked on", through the member's linked contact (`team_crew_service.linked_contact`) **[Certain]**. The **dashboard calendar** (D289) reads project days plus invoice due dates and quote expiries, permission by permission **[Certain]**. Both are read live, nothing is stored — the same pattern fits an ICS feed.
* **No** ICS/CalDAV code, library or table exists today (grep over the repo) **[Certain]**. Celery + beat, `secrets_service` (Fernet over `jwt_secret`, for SMTP passwords) and the Caddy `/api/*` route exist **[Certain]**.
* Crew names, rates and hotels are permission-gated (D134, D150, D111). **A calendar entry is a copy of data that leaves the permission system**, so what goes into one must be decided as carefully as an email attachment.

## 2. What would appear in a calendar (outbound content)

| Entry | Granularity | Who gets it | Notes |
|---|---|---|---|
| **Strip** | one all-day, multi-date event ("PRJ-2026-004 · Graz · Shoot") | planners (`projects.edit`) | the project calendar as Mathias reads it |
| **Day with call/wrap** | one timed event per day, in the company's timezone | planners; **each booked person gets their own days** | strip event and day events would double up — see §2a, [Guessing]: strips for planners, days for crew |
| **Crew booking** | the person's own days, call/wrap, location, role | **that person only** (D134: crew never see others) | `scheduled` shown as `TENTATIVE`, `booked` as `CONFIRMED`, `declined/cancelled` removed |
| **Gear booking** | per equipment manager, not per item | planners | optional; noisy, probably skipped at first [Guessing] |
| **Hotel stay** | check-in to check-out, address | the guest + planners | needs `parties.view` + `locations.view` (D150) |
| **Due dates** | invoice due, quote expiry | `invoices.view` / `quotes.view` | already on the dashboard calendar |

**Never in an entry:** rates, prices, budgets, other people's names for crew feeds. The description carries a deep link back into FilmBill (`/projects/<id>?tab=calendar&strip=<id>`, D221) and nothing a calendar sync could leak by being forwarded. A call-sheet PDF link is **not** put in (it would bypass the call sheet's own access).

### 2a. Scope: global setting plus project override (Mathias's wish)

**Categories** a person can switch on: *project phases (strips)*, *days with call and wrap*, *my bookings* (own crew bookings), *hotel stays*, *gear bookings*, *due dates* (invoice due, quote expiry). Each member only sees the categories their permissions allow (§2); a crew member without `projects.edit` has *my bookings* and nothing else.

* **Global:** Settings → Calendars → "What FilmBill puts in my calendar": the categories above, and per connected calendar *which* calendar receives them.
* **Per project:** Project → Settings gets "Calendar sync for this project" with three modes: **Follow my global setting** (default), **Nothing from this project**, **Only…** (a category list). "Everything globally, only due dates on project X" is `Only: due dates`.
* **Documents without a project** (a free invoice) follow the global setting. A due date belongs to its document's project.
* **One resolver** (`calendar_scope.resolve(member, project)`) decides every outgoing entry; the ICS feed, the push job and a "What is synced" preview on the settings screen all call it, so they cannot disagree (rule 2's spirit: one engine, no second copy of the rule in the web app).
* **Changing a setting changes the calendar:** switching a project to *Only due dates* makes the next sync **remove** its strip and day events from the calendar (they are FilmBill-owned, §3B). The setting says so before saving: "14 entries will be removed from your Google calendar."
* **Not asked, not built:** a per-stop override (multi-stop projects) — a stop follows its project. Easy to add later in the same table.

## 3. Outbound — four routes, one recommendation

### A. ICS subscription feed (read-only, pull)
FilmBill serves `https://<host>/api/calendar/feeds/<token>.ics`; the calendar app subscribes and re-reads. One URL per **scope**: *my bookings* (every member), *company calendar* (planners), *project X* (planners). **Open standard (RFC 5545), works in every calendar app including Google and Microsoft.** No credentials of the user's are stored. Stateless like My schedule: built from the database on each request, ETag/`If-None-Match` so polling is cheap.
Costs: **lag** (Google 12–24 h; Apple and Thunderbird minutes to hours, configurable [Likely]); no write-back (an edit in the calendar changes nothing, and is overwritten at the next fetch); a bearer secret in a URL.

### B. CalDAV push (FilmBill writes into the user's own calendar)
The user connects a CalDAV calendar (server URL, user, app password); FilmBill `PUT`s one event per strip/day/booking, `DELETE`s or cancels it when the booking goes away, and stays the **owner** of those events. Near-instant, works offline-first on the phone, shows in the user's real calendar and not as a subscribed read-only one.
Costs: **stores a credential that can read and write the whole calendar** (encrypted with `secrets_service`, rotating `jwt_secret` invalidates it, as for SMTP); needs a **sync-state table** (entity → event href, etag, content hash) and a Celery job that is idempotent and retries; handles `412` (the user edited the event), server quirks per vendor; **does not work for Google or Microsoft 365** (§0). Users in the calendar can edit or delete the event; policy: **FilmBill wins on the next sync, and says so in the event description** [Guessing].

### C. FilmBill as a CalDAV *server* — not recommended
Calendar apps would add FilmBill as an account. It is real two-way sync and open, but means implementing RFC 4791/6638 (principals, discovery, REPORT, sync-collection, scheduling) or running a sidecar such as Radicale with its own store, users and permissions, a second source of truth beside Postgres. Rule 6 (everything company-scoped) would need re-proving inside a foreign server. **Far more than the ask, and the ask only needs "FilmBill → calendar".**

### D. Microsoft login / Google login — what is possible, and what it costs (needs Mathias's decision)

Mathias asked for "an actual login connection with Microsoft". Yes, it is possible: each member clicks **Connect Microsoft calendar**, signs in at Microsoft, and FilmBill gets a token for that person's calendar; no password is typed into FilmBill. Facts per provider **[Likely]** (searched, not tested):

| Calendar | Open-standard route | Needs |
|---|---|---|
| **iCloud** | CalDAV at `caldav.icloud.com` | an Apple **app-specific password** (Apple offers no OAuth for it); CalDAV has no push, so polling |
| **Nextcloud / Radicale / Baïkal / Fastmail / others** | CalDAV | server URL + app password; many support a sync-token for cheap polling |
| **Google** | **CalDAV over OAuth 2.0** — an open protocol with an open authorisation standard; no Google SDK | a Google Cloud project with an OAuth client. The Calendar scope is "sensitive": an app left in *Testing* issues refresh tokens that **expire after 7 days**, and an unverified app shows a warning screen. A single-company self-hosted app can sit under the 100-user limit and be published unverified, but forum reports of the 7-day expiry persisting even then mean this **must be tried before it is promised** |
| **Microsoft 365 / Outlook.com** | **none** — no CalDAV | the **Microsoft Graph** calendar API (REST/JSON, over plain HTTPS, no SDK needed) with delegated `Calendars.ReadWrite` after an Entra app registration (free; a redirect address on the public host, which the tunnel gives); delta queries and webhooks exist for fast change detection |

**What the standing rule says.** Rule: every tool, library or service FilmBill uses or implements must be open source or self-built, no proprietary APIs or SDKs. Sorting the table by it:
* OAuth 2.0 itself, CalDAV, ICS: open standards. **Fine.** Google via CalDAV+OAuth is on this side, with the one proprietary touch of registering the OAuth client in Google's console.
* **Microsoft Graph is a proprietary API.** It is the only way to write to a Microsoft 365 calendar in real time. It cannot be reached under the rule as written.

**Each self-hosted FilmBill needs its own app registration** (AGPL, no shared client secret in the repository): the admin enters a client ID and secret in Settings → Admin once. For Mathias this is one registration per provider.

**The choice (see §9, Q1):**
* **Strict:** no Graph. Microsoft users get the ICS feed (delay: Outlook/Google hours to a day) and read their busy times through an ICS address. It breaks Mathias's "no delay" for his Outlook calendar.
* **One named exception:** an optional Microsoft Graph connector, off until an admin registers an app, isolated behind the same adapter interface as CalDAV, built last, removable without touching the rest. Everything else stays open. This meets his requirement and costs one recorded deviation from the rule.

### Recommendation

**Connectors behind one adapter interface** (`push(entries)`, `delete(entries)`, `read_busy(range)`, `list_upcoming(range)` for Import) with these implementations, in this order:
1. **ICS feed out** — universal fallback, read-only, tiny, no credentials (§3A). Also the answer for anyone who connects nothing, and for LAN-only calendars.
2. **CalDAV** — iCloud, Nextcloud and every CalDAV server, with an app password; push and busy-in. **Google joins here** with an OAuth bearer token instead of a password (to be proven on a real Google account before it is promised).
3. **Microsoft Graph** — only if Mathias grants the exception; the same four operations.

Skip C (FilmBill as a CalDAV server). Push is **event-driven**: a booking changes → a Celery task writes to the calendar within seconds (retrying, idempotent), plus a nightly full reconcile that repairs drift. That, not the feed, is what meets "no delay".

## 4. Inbound — busy times only, for collisions

The ask is a flag, not a mirror: "this person/this date is busy elsewhere". So **store only intervals**, never titles, attendees or locations.

* **How we read the calendar:** through the **same connection as the push** (CalDAV `REPORT` with a time-range query and sync-token/ctag, or Graph delta) — the delay is only our polling interval, **every ~15 minutes** (Mathias: a delay is "not ideal" but acceptable in this direction), plus **Refresh now** on the settings screen and a fresh read when someone books a person (planner action, a few seconds, falls back to the cache on failure) [Guessing]. Without a connection, the calendar's **secret ICS address** can be fetched the same way; the provider's own re-publishing lag then applies (Google/Outlook hours) **[Likely]**.
* **Cache table** `external_busy` (user, source id, start, end, all-day flag, `fetched_at`): intervals for the next ~120 days, replaced wholesale per source each fetch. Titles are dropped in memory before storing.
* **What counts as busy:** `TRANSP:OPAQUE` and not `STATUS:CANCELLED`; `TRANSPARENT` ("free") ignored; two **switches per connection**, changeable at any time: *all-day entries count as busy* (default **off**: a birthday should not block a shoot) and *tentative entries count as busy* (default **on**) [Guessing]. Mathias's question 6 was exactly this; the defaults mean he does not have to decide before the build.
* **Loop prevention (must-have):** the user subscribes to FilmBill's feed in the same calendar they import busy times from. Events FilmBill exported carry a UID `…@filmbill` (feed) or an `X-FILMBILL` property (CalDAV push); the importer **drops them**, or every booking would collide with itself. Needs a test that makes the loop real, not a mock of it (rule 17b).
* **Where a collision shows:** exactly like crew clashes and unavailability today — **warn, never block** (D133): on the person's crew row, in the crew availability grid as a hatched "busy elsewhere" with no detail, and on the dashboard calendar for the signed-in member. Text names the subject: "Felix has another entry in their calendar on 12 Mar" (rule 17f), never the entry's title.
* **Whose calendar:** **any member who connects theirs** (Mathias: "everyone can connect their calendars if they want"), matched to the person's crew contact (`linked_contact`) so the warning lands on that contact's booking. A person who has not connected has no data and no warning, and the screen says "calendar not connected" rather than implying they are free. Disconnecting deletes the cached intervals and, for push, offers to remove the FilmBill-owned events.

## 5. Import button (later)

A dialog on Projects → New / a strip: "Import from calendar" lists upcoming entries from connected calendars (read **live**, titles shown, **not stored**), the user picks one, and FilmBill opens its normal create form **prefilled** (name, dates, all-day → shoot days, location text → old-text location D153). Never creates anything by itself. Sources: the same ICS URL or CalDAV connection as §4; CalDAV is nicer (query by time range) but the ICS path is enough. Because the list needs titles, this is a **separate permission and a separate fetch**, not a by-product of the busy cache.

## 6. Security and privacy

* **Feed token:** 32 random bytes, URL-safe, **stored as a SHA-256 hash**, shown once on creation (copy button), **regenerate** invalidates the old one, **revoke** deletes it. One token per (member, scope). Scope and the member's *current* permissions are re-checked on **every** request — losing `projects.edit` stops the planner feed at once.
* **The URL is the only secret**; anyone holding it reads the feed. Mitigations: unguessable token, no personal data beyond what §2 allows, `Cache-Control: private, no-store`-style headers that Cloudflare honours, `X-Robots-Tag: noindex`, rate limit per IP (the route is the only unauthenticated one that returns business data). Audit event on create/regenerate/revoke, **not** on every fetch; last-fetched time shown on the settings screen.
* **Company scope (rule 6):** the token row carries `company_id`; a token of company A never returns company B data, and an unknown or revoked token answers **404** (same as cross-company). Needs the cross-company test of rule 6.
* **Caddy / tunnel:** the feed lives under `/api/*`, so it is already reachable via the tunnel; no routing change. Plain `http://192.168.1.100:3100/…` works for LAN-only calendars (Apple on the home network) — **a calendar that only reaches the LAN cannot be reached by Google/Microsoft**.
* **Connection credentials (B, D):** app passwords and OAuth refresh tokens, Fernet-encrypted with `secrets_service`, write-only in the UI, never logged, usable only for the member who connected. Request the narrowest scope (calendar only; read-only where a connection is busy-in only). Never ask for an account password. A member can disconnect at any time; an admin removing a member revokes their connections.
* **Licences:** `icalendar` (BSD-2 **[Likely]**) for building and parsing ICS; `caldav` (dual GPL-3.0-or-later / **Apache-2.0** **[Likely]**, we would take it under Apache) only for B. No Google, Microsoft or Apple SDK. Both to be checked against `docs/licences.md` and the CI licence list before adding. ICS is small enough to hand-write if a licence check fails.

## 7. Data model sketch (nothing migrated yet)

* `calendar_connections` — company, member, kind (`caldav`/`google_caldav`/`msgraph`/`ics_url`), encrypted credentials or tokens (`secrets_service`; OAuth refresh tokens likewise), target calendar id, `use_for_busy`, `all_day_busy`, `tentative_busy`, `last_ok_at`, `last_error` (shown on the screen; a dead connection never silently stops warning).
* `calendar_sync_prefs` — company, member, categories (set; JSON of the six names in §2a).
* `calendar_project_overrides` — company, member, project, mode (`none`/`only`), categories (for `only`); no row = follow global. Unique (member, project).
* `calendar_feed_tokens` — company, member, scope (`mine`/`company`/`project`), project (nullable), `token_hash`, `created_at`, `last_fetched_at`, `revoked_at`.
* `calendar_sync_items` — connection, entity type + id, event href/id, etag, content hash, `deleted_at`: what FilmBill owns in each calendar, so a change updates and a removal deletes.
* `external_busy` — connection, start, end, all_day, tentative, `fetched_at`; replaced per connection.
* Screens: Settings → **Calendars** (connections with status, the global categories, feeds with copy/regenerate/revoke, "What is synced" preview) and Project → **Settings** (the override). Each disabled control says why (rule 17c). Admin → one-off OAuth client IDs for Google/Microsoft.
* Audit: connection added/removed, override changed, feed token created/regenerated/revoked. **Not** every sync.

## 8. Phases

1. **CAL1 — Scope and feeds out.** The scope tables and screens (§2a), the one resolver, ICS feed with hashed tokens (three scopes), RFC 5545 output with `VTIMEZONE` from `companies.timezone` (all-day as `VALUE=DATE` with exclusive end), stable UIDs, `STATUS:CANCELLED` for removed bookings, ETag. Tests parse the output with a **second, independent parser** (rule 17b) and assert zone and all-day end dates. Ships alone: it is useful immediately for every calendar.
2. **CAL2 — CalDAV push.** Connections, adapter interface, sync-items, event-driven push and nightly reconcile, removal when scope shrinks. Tested against a **real CalDAV server in the dev stack** (Radicale in Docker, test-only), not a mock (rule 17b). iCloud and Nextcloud checked by Mathias on his accounts.
3. **CAL3 — Busy times in.** Polling, `external_busy`, switches, collision warnings (crew row, availability grid, dashboard), the **self-collision loop test** against the real server of CAL2.
4. **CAL4 — Google over CalDAV + OAuth.** Needs his Google Cloud client and a real token-lifetime test. Not promised before that test.
5. **CAL5 — Microsoft Graph connector,** only if he grants the exception (§3D).
6. **CAL6 — Import button** (§5), on top of whichever connections exist.

Each phase is a normal prompt (`docs/prompts/Pn-*.md`) with one migration at the next free number (parallel threads: rebase, next free number, single head) and manual-checklist entries for what Mathias must see on his phone and desktop — a calendar's first sync is exactly what a laptop test cannot show.

## 9. What is still open for Mathias

1. **Microsoft Graph: allow one named exception to the open-source rule, or stay strict?** (§3D.) Recommendation: **allow it**, as an optional, isolated connector built last, because it is the only way to push to an Outlook/365 calendar without delay. If strict: Outlook gets the ICS feed and its delay.
2. **Google:** are you willing to create a Google Cloud OAuth client (about ten minutes in Google's console, free) so FilmBill can use Google's CalDAV with a login? If not, Google gets the ICS feed only.
3. **First proof calendar:** which one should CAL2 be checked against first — iCloud, or a Nextcloud/other CalDAV server? (Both are built; this is only the order you test them in.)
4. **Import button (CAL6):** may it read titles of upcoming entries from the connected calendars live (not stored)? Recommended yes, only for the signed-in person's own calendars.

Already settled by the answers above and not asked again: all four calendar kinds, public tunnel, push without delay, busy checks with a ~15 minute delay, everyone may connect, global scope plus project override, busy switches with defaults.

## 10. What this document is not

No decision is recorded in SCOPE.md yet; D210 stays "recorded, not built" until Mathias answers the open points in §9 and a `D`-number is taken at build time. No migration, route or dependency was added by this change.
