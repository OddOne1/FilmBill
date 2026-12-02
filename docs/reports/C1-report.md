# C1 — the call sheet: report

**In short.** A project now has **Call sheets**: one per strip and a chosen set
of its days, made from the standard call sheet or a company layout, filled
from what FilmBill knows (crew and call times, places, hotels, hospitals) and
editable like a document — every value can be typed over (marked *Edited*,
with *Reset*), people and contact details hidden (removed, not styled away),
times set to TBD. Every sheet that goes out is a numbered revision with its
PDF kept exactly as it was, the changes since the last one in sentences, and
a log of downloads and "sent to …" by hand.

Commits: `4cc4cc0` (prompt + INDEX line) · `d769643` part 1 (pure pieces) ·
`be4b278` part 2 (storage, resolver, blocks, API) · `a123455` part 3 (screens)
· `20ae0e3` part 4 (SCOPE) · closing commit (this report, INDEX, CI floors).

## Step 0 — what was there

1. **State.** Branch `Claude_MS/filmbill-c1-call-sheet-a5699c` at `a37914c`
   (= `origin/main`), clean. L1, L1b, D1 and CAT-1 reports on `origin/main`;
   CI for `a37914c` green on all five jobs (run 46267992901). Baselines at
   `a37914c`: API **3882 passed, 31 skipped**; `-m realdb` **2263, none
   skipped**; web **1125 / 93 files**. CI floors 3766 and 2196.
   `v2/handoff/60` lives in the Cowork Project and is not in the repository;
   SCOPE §7, D130–D135, D142–D147 and D155–D171 were read instead.
2. **How a D1 block gets data and its title.** `blocks.BLOCK_TYPES` is a dict
   of `BlockType` (defaults, check, sample, auto_title, render, flowing). The
   renderer takes `data: {block_id: dict}`; `titles.effective(title,
   auto_title(data))` keeps a manual title. A new type is one more entry.
   `contacts_table` received `{"groups": [{"name", "rows": [...]}]}` from
   `sample.contacts`. The editor's palette comes from `GET
   /documents/catalog` (one `default_block` per type); the settings panel
   switches on `block.type`; the preview posts the unsaved layout to
   `/documents/preview` (debounced) and shows the HTML in a `sandbox=""`
   iframe. `document_pdf.pdf_from_rendered` already did per-side margins and
   a footer page. **Reused unchanged:** plan/R1/depth checks, normalise,
   sanitiser, themes, fonts, assets, `pdf_service`. **Extended:** the
   registry (+7 types), header (`crew_contacts`, data contacts), free text
   (`title_key`), container (`day`), `footer_html` (a note before "page x of
   y", the words in the sheet's language), `render_document`
   (`footer_note`, `screen_note`), the layout check now capitalises a
   sentence that starts with a block's label, and the editor got a sheet mode
   (props, not a copy).
3. **The data.** `project_blocks` (`default_call_time/_wrap_time`,
   `location_id`), `project_days` (call, wrap, type, `location_id`),
   `crew_assignments` (status, `role_item_id`) + `crew_assignment_days`
   (own call/wrap, `is_active`), the role's `items.category_id` →
   `item_categories` (name, position) for grouping; `parties.name` (derived
   from the name parts for people); phone/email from
   `party_contact_points`, **the primary chosen as the Contacts screens
   choose it** (`party_service._primary_contact`: `is_primary` first, then
   `general` before `invoice`, then the oldest); `project_locations` +
   `locations` (uses, address, coordinates, `source_link`, access notes,
   `contact_party_id`/`contact_text`, `verified_on/by`); `hotel_stays`;
   `map_links.map_link/directions_link/address_text`. **No field had to be
   added** to any of these tables.
4. **Libraries.** `qrcode[pil]` (2FA) and `pypdf` (D1's PDF tests) were
   already declared — **no new dependency**. Document images are
   `document_assets` rows with the bytes in the bucket; a stored file is
   fetched through `s3_service.generate_presigned_get_url(key,
   expires_in=600)` (L1b's confirmation pattern, the public presign client).
5. **Permissions and tabs.** Project tabs: Overview, Days, Crew
   (`parties.view`), Gear (`devices.view`), Locations (`locations.view`),
   Budgets. "Call sheets" goes after Locations. The UI word for a strip is
   **strip**.

## What was built

* **Pure** `billing/documents/callsheet/`: `labels` (en/de: weekdays, months,
  TBD, tentative, not verified, column and block titles, `fmt_date`,
  `fmt_time`), `times` (`resolve_call/resolve_wrap`: own → day → strip →
  `None`), `emergency` (AT, DE, CH, EU 112 only), `standard`
  (`standard_layout`), `diff` (`diff_snapshots`, `diff_blocks`). Covered by
  the import-boundary probe, plus a check that the probe really loads its
  five modules.
* **Migration 0038** `call_sheets`, `call_sheet_revisions`,
  `call_sheet_events`; revisions and events **append-only by trigger**, the
  pattern of `audit_events`/`party_vat_checks` (one function, two triggers
  per table; tested on the `create_all` schema AND on a database migrated to
  head).
* **Blocks** (`billing/documents/sheet_blocks.py`): crew table, key times,
  schedule, locations (QR as `data:` PNG), hotels, emergency, custom table.
* **Service** `services/callsheet_service.py` and **21 routes**
  (`routers/call_sheets.py`), no DELETE, no route that changes a revision.
* **Screens:** Project → Call sheets (list, New call sheet), the editor page
  `/projects/{id}/call-sheets/{sheet}`.

Audit actions: `call_sheet.created`, `.updated`, `.rows_changed`,
`.archived`, `.restored`, `.duplicated`, `.override_set`, `.override_reset`,
`.contact_hidden`, `.released` (revision, sha256, bytes, change count),
`.marked_sent` (revision, via).

## Golden fixtures (`apps/api/tests/fixtures/callsheet/cases.json`)

* Call times: own 07:30 beats day 08:00 and strip 09:00 (wrap from the day,
  19:00); day 2 without own → 08:00 (wrap from the strip, 18:00); strip
  only → 09:00 / wrap None; nothing anywhere → None/None (TBD); no
  assignment row → the day's 06:15 / 16:45.
* Dates: 2026-07-14 "Tuesday 14 July 2026" / "Dienstag, 14. Juli 2026",
  "Tue 14 Jul" / "Di, 14. Juli"; 2026-03-01 and 2026-12-31 likewise.
* Times: 14:45, 07:05; None → TBD in both languages.
* Emergency: AT 133/122/144/112, DE 110/112/112/112, CH 117/118/144/112,
  IT 112 ×4, "at" = AT, US/GB/None → nothing.
* Diff: "Crew (Tue 14 Jul): Anna Berger added; Ben Huber's call changed
  08:00 → 07:30." · "Crew (Tue 14 Jul): Clara Wagner removed; Ben Huber's
  wrap changed TBD → 18:30; Ben Huber's position changed 1st AD → 2nd AD." ·
  "Schedule (Tue 14 Jul): TBD Drone shots added; 12:30 Lunch removed;
  “Setup” time changed 09:00 → 09:30." · unchanged → none.
* Standard layout, three days: **9 rows, 18 blocks** (header 1, free text 2,
  containers 3, key times 3, crew tables 3, schedules 3, locations 1,
  hotels 1, emergency 1).

## The API world and what it printed

Strip "Shoot" 14–16 July 2026: Anna Berger booked (Producer, Produktion),
Ben Huber booked (DoP, Kamera, own call 07:30 on day 1), Clara Wagner
scheduled (Gaffer), Dora Gruber declined, Emil Pichler cancelled, Felix
Steiner booked on another strip of the same project and in the same hotel.
Day 1 printed: **Kamera — Ben Huber, DoP, 07:30, 19:00; Produktion — Anna
Berger, Producer, 08:00, 19:00**. Day 2: both TBD/TBD. With "include
scheduled": Clara added under "Crew", tentative. Felix: nowhere.

Release 2 after Ben's call moved to 07:00 and Clara was booked: **"Crew (Tue
14 Jul): Clara Wagner added; Ben Huber's call changed 07:30 → 07:00."**
Revision 1's snapshot and stored PDF hash were unchanged afterwards (fetched
again and compared), and a download served the stored key.

**Hidden phone search:** Ben's phone (+43 660 2222222) hidden and the email
column hidden — absent from the preview HTML, the `/resolved` JSON, the
stored snapshot bytes, the page sent to Gotenberg and the text pypdf
extracted from the real PDF; Anna's phone present in each (the search can
see a phone that is there).

## Mutations (each a real FAIL line, each reverted)

| Mutation | Caught by |
|---|---|
| `resolve_call` prefers the strip's default | `test_call_and_wrap_resolve_own_then_day_then_strip[own call on day 1 wins…]` (+3) |
| a missing call returns 08:00 | `…[no call anywhere: None, printed TBD]`, `test_a_missing_call_is_none_and_prints_tbd_in_both_languages` |
| the diff drops the call comparison | `test_the_diff_in_sentences[a person added and a call changed]` |
| hiding a phone only adds a CSS class (value kept in data, printed in a hidden span) | `test_a_hidden_phone_is_absent_from_the_html_and_the_snapshot - assert '+43 660 2222222' not in …` |
| a scheduled person printed as booked | `test_the_crew_table_prints_booked_people_grouped_by_category` |
| a revision's snapshot re-resolved when read | `test_a_later_change_does_not_alter_revision_1` |
| an unverified hospital without its marker | `test_an_unverified_hospital_is_marked_and_a_verified_one_says_by_whom` |
| the strip guard removed (Felix: booked, same project, same day — only `block_id` excludes him) | `test_another_strips_crew_is_never_printed - assert 'Felix Steiner' not in …` |
| web: the preview pane draws its own page from the layout | `call-sheets.test.tsx > the editor > shows the server page with the real data, never one of its own` (10 failed) |

## Defaults I chose

German sheet title "Dispo"; header title "<project> · Call sheet"; group =
the role's category, else "Crew"; a crew table bound to all days prints each
person's first selected day's times; header main contacts only from the
strip's printed crew; hotel guests limited to the printed crew, a stay
counts when a selected day lies between check-in and check-out inclusive,
the crew table's hotel is the stay covering that night; emergency country =
first shooting location's, else the company's; a picked contact
(`contact_picks`) may be any active contact of the company; QR = the map
link, 2-module border; "draft changed since" counts edits, not system
changes; the first edit after a release logs `reopened_draft`; the footer's
release time is in the company's time zone; the PDF lives at
`callsheets/<company>/<sheet>/r<n>-<sha16>.pdf`; a sheet's new day gets no
section by itself; restore of an archived sheet exists
(`call_sheet.restored`).

## Numbers

Declared environment: the `filmbill-api-d1:local` image (Python 3.11, the
repo's requirements), the dev stack's PostgreSQL 15 and Redis 7, a real
Gotenberg 8.21.1 with the compose flags, `CI=1`; web on macOS node 24 and,
for `pnpm ci:web`, Linux node 20 with pnpm 9.12.3 from a clean export of
`20ae0e3` (green).

| | Before (`a37914c`) | After (`be4b278`, the API part; web at `20ae0e3`) |
|---|---|---|
| API | 3882 passed, 31 skipped | **4131 passed, 31 skipped** |
| `-m realdb` | 2263, none skipped | **2366, none skipped** |
| web | 1125 / 93 files | **1141 / 95 files** |

New tests: `test_callsheet_pure.py` 35 (pure), `test_callsheet_blocks.py`
109 (pure: registry, self-contained output and hostile text for every new
block, TBD/tentative/hidden, settings sentences), `test_call_sheets_api.py`
39, `test_callsheet_web_fixtures.py` 1, `test_call_sheet_migration.py` 1,
the import probe +1, and 21 call-sheet operations × 3 in
`test_company_isolation.py`. The real-database ones RUN in CI's `-m realdb`
step (none can skip there); `test_the_released_pdf_text_has_no_hidden_phone…`
uses the real Gotenberg CI starts and FAILS, not skips, without it. Web:
`call-sheets.test.tsx` 14, `call-sheets-tab.test.tsx` 2.

CI floors: **3766 → 4008** (4131 × 0.97, rounded up) and **2196 → 2296**
(2366 × 0.97, rounded up).

## Verification

**Run and observed:** every test above; the full API and real-DB suites on
`be4b278` exactly (`git archive`); web tsc, lint, vitest and `pnpm ci:web`;
`alembic upgrade head`, `alembic check` ("No new upgrade operations
detected"), downgrade to 0037 and back, `downgrade base`; the nine mutations
above; the migrated schema's triggers.

**Statically checked only:** the generated API types (regenerated with
`pnpm gen:api`'s two steps; CI's drift check decides); the editor's drag of a
person between groups (the handler is typed and the override it sends is the
tested one, but no test drags).

**Not checked:** the server; a real browser (the screens were only rendered
in jsdom); the PDF in a real reader and a QR scan with a phone; a sheet's
look across page breaks beyond D1's own Gotenberg tests.

## On the server (beyond `git pull`, `build --no-cache`, `up -d`)

* Migration **0038_call_sheets** runs on start like the others; no data is
  changed.
* **No new library** (`qrcode[pil]` and `pypdf` were already declared), but
  the API image must still be rebuilt with the code — all buildable services
  together (`api worker email_worker beat web`), rule 14.
* **Gotenberg and the object storage must be up**: releasing a revision
  renders through Gotenberg and stores the PDF in the bucket; without
  Gotenberg the release says so in a sentence and stores nothing.
