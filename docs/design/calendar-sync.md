# Calendar sync — exploration and design

**Status: exploration, nothing built (2026-12-12).** Written from Mathias's queued ask (2026-12-11): FilmBill pushes its bookings and calendar strips to his calendar(s) as a real sync; the other way, his calendar only shows **busy times** so booking collisions get flagged; later an **Import** button lists upcoming calendar entries so he can bring one into FilmBill by hand. Standing rule (2026-12-10): everything open source or self-built, no proprietary APIs or SDKs. This extends **D210** (recorded, not built: an ICS subscription feed).

Confidence tags: **[Certain]** read in this repo or a standard; **[Likely]** strong reference, not tested here; **[Guessing]** filling a gap.

## 0. The uncomfortable part first

* **"Real sync" into Google Calendar or Outlook/Microsoft 365 is not possible with open standards alone.** Google's CalDAV endpoint accepts only OAuth 2.0 (a Google Cloud app registration, Google's consent screen) and refuses basic auth **[Likely]**; Microsoft 365 has no native CalDAV **[Likely]**. Both are proprietary onboarding paths, which the standing rule excludes. What works for them is the **ICS subscription feed**, which is one-way and **slow**: Google re-reads a subscribed feed roughly every 12–24 hours, with no refresh button **[Likely]**.
* **Real, near-instant sync over open standards (CalDAV) works only with calendars that speak it:** iCloud, Nextcloud, Radicale, Baïkal, Synology, Fastmail, mailbox.org, Posteo and similar **[Likely]**. Which calendar Mathias actually uses decides the whole design (question 1 in §9).
* **An outside provider fetches the feed from its own servers**, so FilmBill must be reachable from the internet. The test server already is (Cloudflare tunnel `filmbill.yon.studio` → Caddy, verified live 2026-12-10, see project memory), so D210's "undecided" blocker has effectively been decided in practice **[Likely]** — but a feed URL is then a **bearer secret on a public host**, and that is a decision, not a side effect (§6).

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
| **Day with call/wrap** | one timed event per day, in the company's timezone | planners; **each booked person gets their own days** | strip event and day events would double up — see Q5, [Guessing]: strips for planners, days for crew |
| **Crew booking** | the person's own days, call/wrap, location, role | **that person only** (D134: crew never see others) | `scheduled` shown as `TENTATIVE`, `booked` as `CONFIRMED`, `declined/cancelled` removed |
| **Gear booking** | per equipment manager, not per item | planners | optional; noisy, probably skipped at first [Guessing] |
| **Hotel stay** | check-in to check-out, address | the guest + planners | needs `parties.view` + `locations.view` (D150) |
| **Due dates** | invoice due, quote expiry | `invoices.view` / `quotes.view` | already on the dashboard calendar |

**Never in an entry:** rates, prices, budgets, other people's names for crew feeds. The description carries a deep link back into FilmBill (`/projects/<id>?tab=calendar&strip=<id>`, D221) and nothing a calendar sync could leak by being forwarded. A call-sheet PDF link is **not** put in (it would bypass the call sheet's own access).

## 3. Outbound — three ways, one recommendation

### A. ICS subscription feed (read-only, pull)
FilmBill serves `https://<host>/api/calendar/feeds/<token>.ics`; the calendar app subscribes and re-reads. One URL per **scope**: *my bookings* (every member), *company calendar* (planners), *project X* (planners). **Open standard (RFC 5545), works in every calendar app including Google and Microsoft.** No credentials of the user's are stored. Stateless like My schedule: built from the database on each request, ETag/`If-None-Match` so polling is cheap.
Costs: **lag** (Google 12–24 h; Apple and Thunderbird minutes to hours, configurable [Likely]); no write-back (an edit in the calendar changes nothing, and is overwritten at the next fetch); a bearer secret in a URL.

### B. CalDAV push (FilmBill writes into the user's own calendar)
The user connects a CalDAV calendar (server URL, user, app password); FilmBill `PUT`s one event per strip/day/booking, `DELETE`s or cancels it when the booking goes away, and stays the **owner** of those events. Near-instant, works offline-first on the phone, shows in the user's real calendar and not as a subscribed read-only one.
Costs: **stores a credential that can read and write the whole calendar** (encrypted with `secrets_service`, rotating `jwt_secret` invalidates it, as for SMTP); needs a **sync-state table** (entity → event href, etag, content hash) and a Celery job that is idempotent and retries; handles `412` (the user edited the event), server quirks per vendor; **does not work for Google or Microsoft 365** (§0). Users in the calendar can edit or delete the event; policy: **FilmBill wins on the next sync, and says so in the event description** [Guessing].

### C. FilmBill as a CalDAV *server* — not recommended
Calendar apps would add FilmBill as an account. It is real two-way sync and open, but means implementing RFC 4791/6638 (principals, discovery, REPORT, sync-collection, scheduling) or running a sidecar such as Radicale with its own store, users and permissions, a second source of truth beside Postgres. Rule 6 (everything company-scoped) would need re-proving inside a foreign server. **Far more than the ask, and the ask only needs "FilmBill → calendar".**

### Recommendation
**Phase 1 = A (feed)**, because it is the only path that reaches every calendar, stores nothing sensitive, and is small. **Add B only if** Mathias's calendar is CalDAV-capable *and* the feed's lag is not acceptable. **Skip C.**

## 4. Inbound — busy times only, for collisions

The ask is a flag, not a mirror: "this person/this date is busy elsewhere". So **store only intervals**, never titles, attendees or locations.

* **How we read the calendar:** (1) the calendar's **secret ICS address** (Google, Outlook.com, iCloud public share, Nextcloud all offer one) fetched by a Celery beat job; or (2) CalDAV `REPORT` with a time-range query (no password to the feed, but a credential like B). Option 1 needs nothing but a URL and **works with every provider**; Google/Outlook re-publish it with the same lag in the other direction **[Likely]**.
* **Cache table** `external_busy` (user, source id, start, end, all-day flag, `fetched_at`): intervals for the next ~120 days, replaced wholesale per source each fetch. Titles are dropped in memory before storing.
* **What counts as busy:** `TRANSP:OPAQUE` and not `STATUS:CANCELLED`; `TRANSPARENT` ("free") ignored; **all-day events** configurable per source (a birthday should not block a shoot; a holiday might), default *ignored* [Guessing].
* **Loop prevention (must-have):** the user subscribes to FilmBill's feed in the same calendar they import busy times from. Events FilmBill exported carry a UID `…@filmbill` (feed) or an `X-FILMBILL` property (CalDAV push); the importer **drops them**, or every booking would collide with itself. Needs a test that makes the loop real, not a mock of it (rule 17b).
* **Where a collision shows:** exactly like crew clashes and unavailability today — **warn, never block** (D133): on the person's crew row, in the crew availability grid as a hatched "busy elsewhere" with no detail, and on the dashboard calendar for the signed-in member. Text names the subject: "Felix has another entry in their calendar on 12 Mar" (rule 17f), never the entry's title.
* **Whose calendar:** Mathias's own (member ↔ linked contact) first. Crew connecting their own is a separate consent question (Q4): until they do, there is no data about them.

## 5. Import button (later)

A dialog on Projects → New / a strip: "Import from calendar" lists upcoming entries from connected calendars (read **live**, titles shown, **not stored**), the user picks one, and FilmBill opens its normal create form **prefilled** (name, dates, all-day → shoot days, location text → old-text location D153). Never creates anything by itself. Sources: the same ICS URL or CalDAV connection as §4; CalDAV is nicer (query by time range) but the ICS path is enough. Because the list needs titles, this is a **separate permission and a separate fetch**, not a by-product of the busy cache.

## 6. Security and privacy

* **Feed token:** 32 random bytes, URL-safe, **stored as a SHA-256 hash**, shown once on creation (copy button), **regenerate** invalidates the old one, **revoke** deletes it. One token per (member, scope). Scope and the member's *current* permissions are re-checked on **every** request — losing `projects.edit` stops the planner feed at once.
* **The URL is the only secret**; anyone holding it reads the feed. Mitigations: unguessable token, no personal data beyond what §2 allows, `Cache-Control: private, no-store`-style headers that Cloudflare honours, `X-Robots-Tag: noindex`, rate limit per IP (the route is the only unauthenticated one that returns business data). Audit event on create/regenerate/revoke, **not** on every fetch; last-fetched time shown on the settings screen.
* **Company scope (rule 6):** the token row carries `company_id`; a token of company A never returns company B data, and an unknown or revoked token answers **404** (same as cross-company). Needs the cross-company test of rule 6.
* **Caddy / tunnel:** the feed lives under `/api/*`, so it is already reachable via the tunnel; no routing change. Plain `http://192.168.1.100:3100/…` works for LAN-only calendars (Apple on the home network) — **a calendar that only reaches the LAN cannot be reached by Google/Microsoft**.
* **CalDAV credentials (B only):** app password, Fernet-encrypted, write-only in the UI, never logged, visible to the connecting user only. Prefer app passwords; never ask for the account password.
* **Licences:** `icalendar` (BSD-2 **[Likely]**) for building and parsing ICS; `caldav` (dual GPL-3.0-or-later / **Apache-2.0** **[Likely]**, we would take it under Apache) only for B. No Google, Microsoft or Apple SDK. Both to be checked against `docs/licences.md` and the CI licence list before adding. ICS is small enough to hand-write if a licence check fails.

## 7. Data model sketch (nothing migrated yet)

* `calendar_feed_tokens` — company, member, scope (`mine`/`company`/`project`), project (nullable), `token_hash`, `created_at`, `last_fetched_at`, `revoked_at`.
* `calendar_sources` — company, member, kind (`ics_url`/`caldav`), encrypted URL or credentials, `use_for_busy`, `include_all_day`, `last_ok_at`, `last_error` (the screen shows it; a dead source never silently stops warning).
* `external_busy` — source, start, end, all_day, `fetched_at`; replaced per source.
* **B only:** `calendar_sync_items` — source, entity type + id, event href, etag, content hash, `deleted_at`.
* Settings screen: Settings → **Calendars** (per member): feeds with copy/regenerate/revoke, connected calendars with status and "last checked". Each disabled control says why (rule 17c).

## 8. Phases

1. **CAL1 — ICS feeds out.** Tokens, three scopes, strips/days/crew/due dates, RFC 5545 output with `VTIMEZONE` from `companies.timezone` (all-day as `VALUE=DATE` with exclusive end), stable UIDs (`<entity>-<id>@filmbill`), `SEQUENCE`/`STATUS:CANCELLED` for removed bookings, ETag. Tests parse the output with a **second, independent parser** (rule 17b) and assert timezone and all-day end dates on the shapes calendars get wrong.
2. **CAL2 — Busy times in.** `calendar_sources` (ICS URL), Celery beat fetch, `external_busy`, collision warnings on crew rows, availability grid, dashboard. Includes the **loop test**.
3. **CAL3 — Import button** (§5).
4. **CAL4 — CalDAV push**, only if wanted and only for CalDAV-capable calendars (§3B).

Each phase is a normal prompt (`docs/prompts/Pn-*.md`), one migration at the next free number (parallel threads: rebase, take the next free number, keep a single head), manual-checklist entries for what Mathias must see on his phone and desktop (a feed's first sync is exactly what a laptop test cannot show).

## 9. Questions for Mathias (the build waits for these)

1. **Which calendars do you use, on which devices?** (Apple/iCloud, Google, Outlook/365, Nextcloud or another CalDAV server; phone and desktop.) This decides whether CAL4 is possible at all.
2. **Is FilmBill staying reachable from the internet** (the tunnel) so Google/Microsoft can fetch a feed, and are you fine with an unguessable-URL feed as the protection? If not, only LAN-side calendars (Apple, Thunderbird at home) can subscribe.
3. **Is a feed's delay acceptable** (Apple minutes–hours; Google up to about a day), or do you need changes to appear at once? "At once" means CalDAV push and a CalDAV-capable calendar.
4. **Only your own calendar, or can crew connect theirs** (their own bookings out, their busy times in)? Crew would be asked for consent in the app; until then FilmBill knows nothing about their calendars.
5. **What should land in your calendar:** strips (the big picture), single days with call and wrap, crew bookings, hotel stays, due dates? [Guessing] strips + days for you, own bookings for crew.
6. **Busy times:** should all-day entries (holidays, birthdays) count as busy, and should "tentative" entries count? [Guessing] no and yes.
7. **Import button:** must it be able to read your calendar's titles (needs a separate connection), or is picking from an exported list enough?

## 10. What this document is not

No decision is recorded in SCOPE.md yet; D210 stays "recorded, not built" until Mathias answers §9 and a `D`-number is taken at build time. No migration, route or dependency was added by this change.
