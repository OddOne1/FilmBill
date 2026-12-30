# Calendar sync — exploration and design

**Status: exploration, answers and decisions from Mathias folded in (2026-12-12), nothing built.** Written from Mathias's queued ask (2026-12-11): FilmBill pushes its bookings and calendar strips to his calendar(s) as a real sync; the other way, his calendar only shows **busy times** so booking collisions get flagged; later an **Import** button lists upcoming calendar entries so he can bring one into FilmBill by hand. Standing rule (2026-12-10): everything open source or self-built, no proprietary APIs or SDKs. This extends **D210** (recorded, not built: an ICS subscription feed).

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
6. **Question 6 was about busy times:** whether entries in *his calendar* (all-day ones such as holidays or birthdays, and "tentative" ones) count as busy when FilmBill checks a booking for a collision. **Decided: yes, both count** ("ok, in that case yes"). They stay **two switches per connection, both on by default**, so a person with many birthdays in their calendar can switch all-day off for themselves (§4).
7. **Decided later the same day: wait with Microsoft and other provider logins, stay open source for now.** No Microsoft Graph and no Google OAuth client for the time being. Outlook/365 and Google calendars are served by the **ICS feed out and the secret-ICS-address in** (with the providers' own delay, §3D); iCloud, Nextcloud and other CalDAV servers get the real, instant sync with an app password. The Graph and Google items stay in §3D and §8 as parked, not as plans.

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

### D. Microsoft login / Google login — what is possible, and what it costs (**parked by Mathias, 2026-12-12**)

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

**The choice — decided 2026-12-12: strict, wait.** The two options were:
* **Strict (chosen for now):** no Graph, no Google OAuth. Microsoft users get the ICS feed (delay: Outlook/Google hours to a day) and read their busy times through an ICS address. It breaks Mathias's "no delay" for his Outlook calendar.
* **One named exception (parked, may be reopened):** an optional Microsoft Graph connector, off until an admin registers an app, isolated behind the same adapter interface as CalDAV, built last, removable without touching the rest. Everything else stays open. This meets his requirement and costs one recorded deviation from the rule.

### Recommendation

**Connectors behind one adapter interface** (`push(entries)`, `delete(entries)`, `read_busy(range)`, `list_upcoming(range)` for Import), so a parked provider can be added later without touching the rest. Implemented now, in this order:
1. **ICS feed out** — universal fallback, read-only, tiny, no credentials (§3A). Also the answer for anyone who connects nothing, and for LAN-only calendars.
2. **CalDAV** — iCloud, Nextcloud and every CalDAV server, with an app password; push and busy-in.
3. *Parked:* Google over CalDAV + OAuth and Microsoft Graph, same four operations, when Mathias reopens it.

Skip C (FilmBill as a CalDAV server). Push is **event-driven**: a booking changes → a Celery task writes to the calendar within seconds (retrying, idempotent), plus a nightly full reconcile that repairs drift. That, not the feed, is what meets "no delay" — **for CalDAV calendars. For Outlook/365 and Google the feed's delay stays until the parked connectors are decided; that is the cost of staying strict, and the settings screen says so next to those calendars.**

## 4. Inbound — busy times only, for collisions

The ask is a flag, not a mirror: "this person/this date is busy elsewhere". So **store only intervals**, never titles, attendees or locations.

* **How we read the calendar:** through the **same connection as the push** (CalDAV `REPORT` with a time-range query and sync-token/ctag, or Graph delta) — the delay is only our polling interval, **every ~15 minutes** (Mathias: a delay is "not ideal" but acceptable in this direction), plus **Refresh now** on the settings screen and a fresh read when someone books a person (planner action, a few seconds, falls back to the cache on failure) [Guessing]. Without a connection, the calendar's **secret ICS address** can be fetched the same way; the provider's own re-publishing lag then applies (Google/Outlook hours) **[Likely]**.
* **Cache table** `external_busy` (user, source id, start, end, all-day flag, `fetched_at`): intervals for the next ~120 days, replaced wholesale per source each fetch. Titles are dropped in memory before storing.
* **What counts as busy:** `TRANSP:OPAQUE` and not `STATUS:CANCELLED`; `TRANSPARENT` ("free") ignored; two **switches per connection**, changeable at any time, **both on by default (Mathias, 2026-12-12)**: *all-day entries count as busy* and *tentative entries count as busy*. A person whose calendar is full of birthdays switches all-day off for themselves. `TRANSPARENT` ("free") entries never count.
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

* `calendar_connections` — company, member, kind (`caldav`/`ics_url`; `google_caldav`/`msgraph` parked), encrypted credentials or tokens (`secrets_service`; OAuth refresh tokens likewise), target calendar id, `use_for_busy`, `all_day_busy`, `tentative_busy` (both default true), `last_ok_at`, `last_error` (shown on the screen; a dead connection never silently stops warning).
* `calendar_sync_prefs` — company, member, categories (set; JSON of the six names in §2a).
* `calendar_project_overrides` — company, member, project, mode (`none`/`only`), categories (for `only`); no row = follow global. Unique (member, project).
* `calendar_feed_tokens` — company, member, scope (`mine`/`company`/`project`), project (nullable), `token_hash`, `created_at`, `last_fetched_at`, `revoked_at`.
* `calendar_sync_items` — connection, entity type + id, event href/id, etag, content hash, `deleted_at`: what FilmBill owns in each calendar, so a change updates and a removal deletes.
* `external_busy` — connection, start, end, all_day, tentative, `fetched_at`; replaced per connection.
* Screens: Settings → **Calendars** (connections with status, the global categories, feeds with copy/regenerate/revoke, "What is synced" preview) and Project → **Settings** (the override). Each disabled control says why (rule 17c). Admin → one-off OAuth client IDs for Google/Microsoft.
* Audit: connection added/removed, override changed, feed token created/regenerated/revoked. **Not** every sync.

## 8. Phases

1. **CAL1 — Scope and feeds out.** The scope tables and screens (§2a), the one resolver, ICS feed with hashed tokens, RFC 5545 output (all-day as `VALUE=DATE` with exclusive end), stable UIDs, ETag. Tests parse the output with a **second, independent parser** (`icalendar`, rule 17b) and assert zone and all-day end dates.
   **As built (D294, 2026-12-13):** one feed address per person and company (not three scopes; what goes in follows the category choice); times are written in UTC (`Z`) instead of `VTIMEZONE`; removed bookings simply disappear from the feed (subscribed calendars drop them on refresh), `STATUS:CANCELLED` is for the CalDAV push in CAL2; hotels and gear are not categories yet; declined bookings are left out. Ships alone: it is useful immediately for every calendar.
2. **CAL2 — CalDAV push.** Connections, adapter interface, sync-items, event-driven push and nightly reconcile, removal when scope shrinks. Tested against a **real CalDAV server in the dev stack** (Radicale in Docker, test-only), not a mock (rule 17b). iCloud and Nextcloud checked by Mathias on his accounts.
3. **CAL3 — Busy times in.** Polling (CalDAV or secret ICS address), `external_busy`, the two switches (both on), collision warnings (crew row, availability grid, dashboard), the **self-collision loop test** against the real server of CAL2.
4. **CAL4 — Import button** (§5), on top of the CalDAV and ICS connections that exist.
5. **Parked until Mathias reopens it:** Google over CalDAV + OAuth (needs a Google Cloud client and a real token-lifetime test) and the Microsoft Graph connector (needs the exception to the open-source rule, §3D).

Each phase is a normal prompt (`docs/prompts/Pn-*.md`) with one migration at the next free number (parallel threads: rebase, next free number, single head) and manual-checklist entries for what Mathias must see on his phone and desktop — a calendar's first sync is exactly what a laptop test cannot show.

## 9. What is still open for Mathias

Decided 2026-12-12: all four calendar kinds are in scope; tunnel stays public; push without delay; busy checks with a ~15 minute delay; everyone may connect their own; global scope plus project override; **all-day and tentative entries count as busy**; **Microsoft and other provider logins wait, stay open source**.

Left, none of it blocking CAL1:
1. **First proof calendar for CAL2:** Mathias named a Microsoft or Google calendar (2026-12-12). With Graph and Google OAuth parked, that means the ICS feed (provider lag, Google roughly 12–24 h [Likely]) until Google CalDAV with OAuth is built. iCloud and Nextcloud/CalDAV stay the first real-sync targets.
2. **Import button (CAL4):** may it read titles of upcoming entries live (not stored) from the person's own connected calendars? Recommended yes.
3. **Reopen later:** Google OAuth and Microsoft Graph (§3D) — revisit when Outlook/Google delay hurts in practice.

## 10. What this document is not

No decision is recorded in SCOPE.md yet; D210 stays "recorded, not built" until the first build takes a `D`-number (the open points in §9 do not block it). No migration, route or dependency was added by this change.

## 11. CAL2 as built (D295), and setting up Google

**What it does.** A person connects a calendar; from then on FilmBill writes their entries (the same ones the ICS feed would hold, chosen the same way) into it, within seconds of a change, and keeps it right: changed entries are rewritten, entries that went are deleted, nothing else in the calendar is touched. Google is first; the engine speaks plain CalDAV, so iCloud and Nextcloud only need their connect screen (next step).

**When it runs.** A change committed in FilmBill (a strip, a day, a booking, a due date, a person's choice, a membership) queues one run for that company 3 seconds later; changes in between join it. Every five minutes a run over all connections catches what the listener cannot see and retries what failed. A run never deletes an entry because it is old, only because it went or the choice no longer allows it.

**What a person sees.** Settings → Calendars → Connected calendars: each calendar with its state (**Connected**; **Needs to be connected again** when Google dropped the permission; **Last update failed, trying again** when the server was busy), a sentence saying what is wrong, **Update now**, **Disconnect** (with a tick box to take FilmBill's entries out of the calendar).

**Honest limits.**
- The calendar is the person's primary Google calendar. Choosing another one comes with the CalDAV screen.
- FilmBill overwrites its own entries on every change: an entry edited inside Google Calendar is set back at the next change of that entry. FilmBill is the source of truth for what it wrote.
- Not checked against real Google in the build (a test cannot reach it): the Google endpoints are played in the tests, the CalDAV side is checked against a real Radicale. The first real connection is Mathias's test (checklist 28).

### Setting up Google (once, about 15 minutes) [Likely: from Google's current documentation; menu names move]

1. Open https://console.cloud.google.com and make a **new project** (name: FilmBill).
2. **APIs & Services → Library**: enable **CalDAV API** and **Google Calendar API**.
3. **APIs & Services → OAuth consent screen**: user type **External**, app name FilmBill, your address as support and developer contact. Scopes: add `.../auth/calendar`, `openid`, `email`. Under **Test users** add every Google address that will connect.
4. **Publishing status: set it to "In production"** (button "Publish app"). While it says "Testing", Google ends every permission after 7 days and the calendar stops until it is connected again. "In production" without Google's verification shows an "unverified app" warning on connect; for your own team that is fine: Advanced → Go to FilmBill.
5. **APIs & Services → Credentials → Create credentials → OAuth client ID**: application type **Web application**. Under **Authorized redirect URIs** enter exactly `https://filmbill.yon.studio/api/calendar/oauth/google/callback` (your public address + `/api/calendar/oauth/google/callback`). Google refuses `http://192.168…` addresses, so this only works through the public address.
6. Google shows a **Client ID** and a **Client secret**. The secret is a password: never paste it in a chat, a ticket or the repository.
7. On the server put both into `.env.server-test`, next to the other settings (`GOOGLE_OAUTH_CLIENT_ID=…`, `GOOGLE_OAUTH_CLIENT_SECRET=…`) and make sure `PUBLIC_URL=https://filmbill.yon.studio` is set there too. Then update the server as usual (the two commands `build --no-cache` and `up -d` stay separate).
8. In FilmBill: Settings → Calendars → **Connect Google Calendar**.

## 12. CAL2b as built (D370): connecting iCloud, Nextcloud and other CalDAV calendars

**What a person does.** Settings → Calendars → *Add an iCloud or Nextcloud calendar*. iCloud: Apple ID and an **app-specific password** (appleid.apple.com → Sign-In and Security → App-Specific Passwords → plus; the normal password is refused by Apple). Nextcloud: the address you open it with, the user name and an app password (Settings → Security → Devices & sessions → Create new app password). FilmBill finds the calendars and the person picks one.

**Discovery.** `caldav_discovery.discover` asks the address for the user's principal, then the calendar home, then lists the calendars (RFC 6764). iCloud answers on `caldav.icloud.com` and sends the calendars to another host (`pNN-caldav.icloud.com`); that is followed. If the address already is a calendar it is offered as it is. A server without the front door tries `/.well-known/caldav`. Subscribed calendars (read-only) and lists that only hold reminders are not offered.

**Address guard.** The address is typed by a person, so a plain client would let them aim the server at its own network (cloud metadata, Redis, the API). `url_guard.check` requires `https` and refuses private, loopback, link-local, multicast and reserved addresses, for every address a name resolves to and for every redirect hop. For a Nextcloud inside the LAN the server owner sets `CALDAV_ALLOW_PRIVATE_HOSTS=true` (the person cannot). **Limit:** the check resolves the name itself, the HTTP client resolves it again; a hostile DNS that answers differently the second time (rebinding) gets through. Fixing that means connecting to the checked address; not done. The risk needs a logged-in member of the company and a hostile DNS name.

**Rest.** Server XML is read with `defusedxml` (entity bombs). The password is encrypted like the Google token and never in the audit log. `calendar_connections.label` holds the calendar's own name. A refused password sets the connection to *Needs to be connected again*; entering a new one on the connection keeps its entries and links.

**Not checked against real iCloud** in the build: its answers are played from the known shape, the engine and discovery run against a real Radicale server. The first real iCloud connection is checklist section 85.

## 13. CAL3 as built (D371): busy days from a connected calendar

**What happens.** Every connected calendar whose person switched *show when I am busy* on is read: after each push, on "Update now", and every 15 minutes (beat `calendar_busy.run_all`, queue `maintenance`). One CalDAV `calendar-query` with a time range of today minus 3 days to plus 180 days; the server's answer is parsed with `icalendar`; repeats (`RRULE`, with `EXDATE` and edited copies that name the repeat they replace) are worked out by FilmBill with `dateutil` in the entry's own zone; each entry becomes first and last day in the **company's time zone**. Only days are kept (`external_busy`), replaced as a whole per connection on every successful read.

**What does not count.** *Free* entries (`TRANSP:TRANSPARENT`), cancelled ones, and everything FilmBill wrote itself (UID ends `@filmbill`). The last one matters: a calendar that FilmBill pushes into is a calendar FilmBill reads, and without it every booking would clash with itself; a test pushes into a real server and reads the same server back.

**Switches.** Per connection: read at all (on for calendars connected after this, off for older ones), all-day counts, tentative counts. The last two are applied when the days are asked for, not when they are read, so a change acts at once.

**Where the warning shows.** `crew_assignment_service.occupations` adds the days as "not available, reason busy in their own calendar"; the booking route, the clash list on a strip and the availability view all read it, so they agree. The text names the person and the day, never the entry. Warn, never block.

**Honest limits.** Days, not hours: a person who has a 30-minute entry at noon is busy that day. A calendar that cannot be read keeps its last days (a calendar out of reach is not a free calendar) and says so. The 15-minute delay is the polling interval; there is no read at the moment of booking. Google is read through the same CalDAV address and has not been tried against real Google. The company's time zone decides which day an entry lands on, so a person working across zones sees the company's day. The project and dashboard calendars do not show the busy days.

## 14. CAL4 as built (D372): Import from calendar

**What a person does.** Projects → New project → *Import from calendar*: a list of the next 120 days of their own connected calendars (title, days, time, place, calendar). *Use this* fills in the name and the dates of the form; the person still presses *Create project*.

**What it is not.** Not a sync and not a stored copy: the calendars are read when the panel opens and the answer goes to that screen only. The busy-days table, the audit log and the server log carry no title. It never creates anything by itself.

**Same reader as CAL3.** `busy_service.occurrences` is the one place that turns a calendar's entries into days (repeats, time zones, cancelled and FilmBill's own entries left out); CAL3 keeps the days, CAL4 keeps the titles for the one response. An all-day entry's last day is inclusive here (the calendar's exclusive end is already undone).

**Honest limits.** Only the New project form (not the strips of an existing project yet). The place is shown, not turned into a FilmBill location. A calendar read takes as long as the calendar answers, so the panel shows that it is reading. Google and iCloud are read through the same CalDAV address as for busy days and are not tried against the real services.

