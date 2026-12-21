# Phone usability — audit, rules and slices (PH)

Status: audit done 2026-12-18; slice PH1 (the phone shell) ships with this
document; PH2–PH10 are open. Requested by Mathias: "great usability on a phone
for all functions, new and old", starting with Safari on iPhone.

**In one paragraph.** Until PH1 the app had no phone layout at all. The
sidebar was fixed at 192 px, so on a 390 px iPhone the page content got
**198 px** — on every screen, with no way around it. PH1 turns the sidebar
into a drawer and gives every screen the full 390 px. That uncovers the next
layer of problems, which are about patterns, not single screens: a second side
menu in Settings, tab strips that clip, tables that are wider than the phone,
form fields that make iOS zoom in, and tap targets under 36 px. This document
lists them, sets the rules every new screen must follow, and cuts the work
into slices.

## How it was audited

- Local stack (API + Postgres + Redis + `next dev`), a demo company with one
  customer, two people, one project (five shoot days), the example budget and
  a draft quote.
- Chromium at **390 × 844**, device scale 2, touch on, iPhone Safari user
  agent. For every route in the app (50 screens and tabs) a script measured:
  the width the content gets, how far the content scrolls sideways, how many
  tap targets are under 36 px, and how many form fields are under 16 px. A
  screenshot of each was read by eye. Raw numbers are in the appendix.
- **Not covered, and why.** This is Chromium, not WebKit. Safari-only
  behaviour is therefore `[Likely]` from known iOS behaviour (input zoom,
  `100vh`, hover on touch, the home-bar inset), not observed. The PDF preview,
  file upload, camera/photo and the mail window need a real iPhone — they are
  on Mathias's manual checklist for the slice that touches them.
- Screens that need data the demo company does not have (a finalized quote, an
  invoice with payments, a call sheet, a multi-stop project) were read from
  code, not seen. They are marked *read only* below.

## Rules for every screen (a new screen breaks one of these = not done)

| # | Rule |
|---|------|
| P1 | The content area is the full window width. Page padding is `p-4` on a phone and `md:p-8` from 768 px up. Layout is Tailwind `md:` classes, not JavaScript, so the first paint is already right. `useIsPhone()` is only for what CSS cannot do. |
| P2 | Every text field, select and textarea is **16 px** on a phone, or iOS Safari zooms the page in on focus and leaves it zoomed. Done globally in `globals.css` (PH1). |
| P3 | A tap target is **44 px** high on a phone (36 px at the very least inside a dense table row, and then the whole row is a tap target too). Icon-only buttons get padding, not a bigger icon. |
| P4 | A tab strip is **one row that scrolls sideways** with the active tab scrolled into view. It never wraps onto a second line and never clips without a way to reach the rest. |
| P5 | A side menu (Settings, Catalog → Settings) becomes a selector or a horizontal strip above the content on a phone. Two vertical columns never share a phone. |
| P6 | A table is either a **card list** on a phone (up to five meaningful columns: name, status, the amount, the date) or it scrolls sideways inside its own box with the **first column pinned**. Never clipped by its parent, never a page that scrolls sideways. |
| P7 | A dialog or side panel is a **full-width sheet** from the bottom on a phone: `max-h` in `dvh`, its own scroll, the primary button last and full width, buttons stack. |
| P8 | Nothing is only reachable by hover. A control revealed on hover (`group-hover:opacity-…`, `title=` as the only label) is visible on touch, or has a visible equivalent. |
| P9 | `h-screen` is paired with `h-dvh` (Safari's address bar changes `100vh`). Anything fixed to the bottom edge adds `env(safe-area-inset-bottom)`; that needs `viewportFit: "cover"`, which is set when the first such bar is built. |
| P10 | A heading row with an action (title left, button right) wraps: the action goes under the title, or becomes icon-only. It never squeezes the title to a word per line. |
| P11 | Drag-and-drop has a touch route: the drag handle has `touch-action: none` and a `TouchSensor` with a short press delay, **and** the same reorder is possible with buttons. |
| P12 | A disabled control still says why (CLAUDE.md 17c) — on a phone there is no hover to read a tooltip, so the reason is visible text. |

## Findings

Severity: **A** = cannot do the job on a phone, **B** = can, but badly,
**C** = polish.

### Across the app (patterns)

| ID | Sev | Finding | Rule | Slice |
|----|-----|---------|------|-------|
| F1 | A | Sidebar fixed at 192 px; the content got 198 px of 390 on every screen. **Fixed in PH1**: a drawer from the menu button; closes on tap outside, Escape, or moving to a page; the desktop "collapsed" choice is ignored on a phone; breadcrumbs reduce to the page name; menu, search, bell and avatar are 36–44 px; `h-dvh`. | P1 P9 | PH1 ✓ |
| F2 | A | **Settings has its own second side menu** (about 140 px wide). With the app sidebar gone the content still gets ~100 px: Company, Accounting & tax, Admin, Profile … every Settings page is a column of one word per line. Catalog → Settings (Categories, Units …) does the same. **Fixed**: on a phone Settings has a bar naming the section that opens the list; Catalog → Settings is a row of pills that scrolls. | P5 | PH3 ✓ |
| F3 | A | **Project page: all twelve tabs are one row about 970 px wide**; the whole project page scrolls sideways by 581 px on every tab. **Fixed (PR after PH1)**: nine tabs (People & gear and Documents hold the rest as sub tabs, Mathias 2026-12-18) in a scrolling `TabStrip`; old `?tab=quotes` style addresses still work. | P4 | PH5 ✓ |
| F4 | B | Tab strips elsewhere clip with no hint (Contacts: "Crew" cut; contact detail: "Hier…"; Company: "Bank accou…"; Accounting & tax; Admin: "Security"). They wrap or cut instead of scrolling. 13 tab lists in the app. **Fixed for all of them at once** by one rule in `globals.css` (every `role=tablist` scrolls on a phone, 44 px tall); `TabStrip` (fade, scroll into view) is used on the project page and replaces the others as their screens are touched. | P4 | PH2 ✓ (rule) |
| F5 | A | Wide tables are cut off at the right edge with no scroll cue: projects (client, status, dates, more), contacts, catalog units / rental factors / import, budget sheet (Amount, Days … are pushed out), invoices. 44 files render a `<table>`; 15 have `overflow-x-auto`. **Fallback fixed**: on a phone every `<table>` scrolls inside its own box (one rule in `globals.css`); the five main lists still get card rows (PH4) and the budget sheet, which is a grid not a table, is PH7. | P6 | PH4, PH7 |
| F6 | B | Form fields under 16 px: 4 on Projects, 10 on a project's Overview and Settings, 23 on Company, 68–72 on the budget sheet and the quote lines, 13 on the calculator. iOS Safari `[Likely]` zooms in on every one. **Fixed in PH1** with one global rule on phones (P2). Dense table inputs get their own sizing in PH7. | P2 | PH1 ✓ |
| F7 | B | Tap targets: 3–17 per screen under 36 px (icon buttons 28 px, link-style buttons, checkbox rows, the chevron/arrow buttons in tables), and **145 on the budget sheet / 139 on the quote editor**. | P3 | PH2, PH7 |
| F8 | B | Page padding was `p-8` in 45 places → 64 px of 390 gone before any content. **Fixed**: `p-4 md:p-8` / `px-4 md:px-8` everywhere. | P1 | PH2 ✓ |
| F9 | B | Heading rows with a button squeeze the title: Projects ("New project" button wraps to two lines), Catalog ("New role"), Units, Admin (the intro text one word per line next to its icon). | P10 | PH2 |
| F10 | B | Side panels / dialogs: 64 `Dialog.Content`, mostly `max-w-md` and fine in width, but with no `max-h` / own scroll on short phones, buttons in a row that does not wrap (New project: "Create project / Cancel / hint" in one line). | P7 | PH6 |
| F11 | C | Notification popover was 182 px wide because it reserved the sidebar's width on the left. **Fixed in PH1.** The command palette (⌘K) fits. | — | PH1 ✓ |
| F12 | B | Drag-and-drop: the dashboard has a `TouchSensor` (good); the contacts column order only has `PointerSensor` and no `touch-action: none`, so on a phone dragging a column heading scrolls the table instead. Planner grids and budget line ordering: *read only*, to check. | P11 | PH4, PH7 |
| F13 | C | 2 files reveal controls on hover only (`group-hover:opacity-100`) and `title=` is the only label on some icon buttons. | P8 | PH2 |
| F14 | B | **Native date inputs** work on iOS but show `mm/dd/yyyy` in an English phone regardless of the app language, and the two-date row on Project overview is two full-width rows (fine). Time pickers in the call-sheet editor *read only*. | — | PH5 |

### Screen by screen (after PH1)

| Screen | Sev | What it is like at 390 px | Slice |
|--------|-----|---------------------------|-------|
| Dashboard | C | Good. Widgets stack to one column; calendar widget readable. Customize button is a full row of its own. | PH9 |
| Projects list | B | **Fixed**: card rows (name, number, client, status, dates). The `phone-cards` class on a table + `data-label` / `data-primary` on cells does it in CSS, so rows, links and tests are the desktop table's own. | PH4 ✓ |
| Project → Overview | B | Form is fine; tabs are not (F3). | PH5 |
| Project → Calendar (strips) | B | The month grid works but each cell is 48 px; strips are 20 px high bars with "S." labels and a stray "Start" label overlaps the date; "Add strip" button wraps to two lines. A **week list** (a day per row, strips as chips) is the phone view; the grid stays for desktop. | PH5 |
| Project → Crew, Time, Gear, Locations, Call sheets, Deliverables, Settings | B | All sit inside the sideways-scrolling page (F3). Individual tab bodies *read only*: crew status table, time grid (days × people) and locations map need their own pass. | PH5 |
| Budgets (list in tab) | B | Fine once F3 is fixed. | PH5 |
| **Budget sheet / Costs / Tracking / Extras** | A | The money screen. Name, Amount, Days, Unit, price columns are one wide row; the sheet clips after the second column; 148 tap targets under 36 px, 68 inputs under 16 px. Needs: pinned first column, a compact line "card" for editing one line, 44 px steppers. Biggest slice. | PH7 ✓ | Budget sheet, costs, tracking, extras: pinned first column, tap-to-edit line sheet, steppers. **Built**: Name column pinned, table 84 rem wide, text buttons 44 px, the view switch scrolls; **Details** on a line opens a sheet (phone only) with every figure as a labelled field, same PATCH as the table cell, Sum / Cost / Margin read-only from the engine. No steppers (the number keyboard does that). | large |
| Quotes list / Invoices list / Finance | B | Quotes and Invoices **fixed** as cards (same `phone-cards` pattern); Contacts, Catalog items, Crew people, Call sheets and Overdue too. Finance tiles stack well; its table (rows expand) still uses the scroll fallback. | PH4 ✓ |
| Quote editor | B | Header and actions fine (buttons wrap into rows). The **lines** already have a phone grid in `globals.css` (`.ql-*`) — good — but the 139 small targets and the finalize/send dialogs need the P3 / P7 pass. Finalized quote and the send window: *read only*. | PH6 |
| Invoice detail, credit notes, payments, plans | B | *Read only*; shares the quote components. | PH6 |
| Contacts list | B | Rows readable (Name / Type); the Columns picker, search box (cut to "Name, nur") and the tab strip (F4) need work. The column re-order needs buttons (F12). | PH4 |
| Contact detail | B | Single column of labelled fields — good; tab strip clips ("Phone & email" wraps to three lines, "Hier…" cut). Crew booking tables and availability *read only*. | PH4 |
| Catalog list, item page, gear tabs | B | List fine; item page tabs and units / dependencies / bookings tables clip. Planners (`planner-grid`, `booking-timeline`): *read only*, sideways scroll with pinned names is the expected phone answer. | PH8 |
| Catalog → Settings (categories, units, rental factors, import, calculator) | A | Side menu (F2) + wide tables + 13 small inputs on the calculator. | PH3 |
| **Settings → every page** | A | F2. After the fix most are plain forms (Company: 23 fields under 16 px, now handled by P2). Tax page is 1,760 lines with three tabs and wide rule tables: *read only*, own pass. | PH3 |
| Admin, Branding, Design (layout editor) | A/B | Admin tables clip (in scope). The **designer**, Branding and theme editor are the higher-level settings Mathias exempted: they open and read on a phone with a hint, no more. | PH9 |
| My schedule, My crew profile, Notifications | C | Short, fine. These are the screens crew actually use on a phone, so they get a real-device check first. | PH9 |
| Call sheets list + editor | B | *Read only*: editor is 700 lines of grids and time pickers. Crew will read call sheets on the phone; editing is for the producer. | PH5 |
| Login, setup, invite, 2FA | C | Good; the form is a single column. | — |

## Slices

Each slice is one PR, web only unless stated, merged on green CI before the
next starts (they touch the same shared files). Each ends with the manual
checklist lines for what changed on an iPhone, and German + English labels.

| Slice | Content | Size |
|-------|---------|------|
| **PH1** ✓ | Phone shell: drawer, menu button, one-line breadcrumb, 36–44 px header controls, `h-dvh`, notification popover, 16 px form fields, `useIsPhone`. | small |
| PH2 ✓ | Shared pieces: `Tabs` strip (scroll, active into view, fade) used by all 13 tab lists; page padding `p-4 md:p-8` sweep (68 places); heading-row helper (P10); `Button`/`Input` tap sizes on phones; hover-only controls (F13). | medium |
| PH3 ✓ | Settings + Catalog → Settings: the second menu becomes a selector / strip on top; Settings forms single column; tax rule tables. | medium |
| PH4 ✓ | Lists as card rows on a phone: Projects, Quotes, Invoices, Contacts (+ columns picker, reorder with buttons), Finance. One `ResponsiveTable` component so each list is a small change. | medium |
| PH5 ✓ | Project page: tab strip, Overview, **week list for the calendar strips**, Crew, Time, Locations, Call sheets (read on phone, edit possible). | large |
| PH6 ✓ | Quote and invoice editors, finalize / send window / payment dialogs as bottom sheets (P7), 44 px targets. **Built**: one CSS rule turns every centred dialog into a bottom sheet; `Button` / `Input` and small fields / icon buttons get 40–44 px; the 16 px rule now also wins over `text-sm` on selects and textareas (it did not before). | medium ✓ |
| PH7 ✓ | Budget sheet, costs, tracking, extras: pinned first column, tap-to-edit line sheet, steppers. **Built**: Name column pinned, table 84 rem wide, text buttons 44 px, the view switch scrolls; **Details** on a line opens a sheet (phone only) with every figure as a labelled field, same PATCH as the table cell, Sum / Cost / Margin read-only from the engine. No steppers (the number keyboard does that). | large | Budget sheet, costs, tracking, extras: pinned first column, tap-to-edit line sheet, steppers. **Step 1 built**: Name column pinned on the sheet, table 84 rem wide so names are readable, text buttons 44 px. Tap-to-edit line sheet and Tracking tab still open. | large |
| PH8 ✓ | Catalog item page, gear tabs, planners and booking timelines (sideways scroll, pinned names), contact detail tables. | medium |
| PH9 ◐ | Dashboard, Admin, Branding, Design, My schedule / crew profile / notifications, remaining dialogs; real-iPhone pass. | medium |
| PH10 ✓ | A guard so it stays fixed: `scripts/phone-guard/phone-guard.mjs` (Playwright) walks 35 routes at 390 px against the dev stack and fails on sideways scroll of the page or the content area, a field under 16 px, or a screen that opens empty or on the login. Tap targets under 36 px are counted in the report, not failed (a ceiling needs a baseline, rule 17b). Runs nightly and by hand as the workflow **Phone guard** (`.github/workflows/phone-nightly.yml`); a screen added later is covered by adding its route to the script. Mutation checks: turning off the table-scroll rule failed `/catalog/settings/units` with "the content is 62px wider than the screen", and a 14 px field rule failed 6 settings screens. | small |

**Status 2026-12-21** (PRs 105, 106, 107, 109, 114, 117 merged): every one of
the 50 audited routes now has a content area as wide as the screen and none
scrolls the page sideways (it was 3 after PH1). Checked at 390 px on the demo
data; **not yet on a real iPhone**. Still open: PH7 step 2 (a tap-to-edit line
sheet on the budget sheet, so a line's figures need not be reached by swiping),
the Branding / Design screens' read-only hint (PH9, last), and PH10 (the CI
guard needs a decision: a Playwright job against the dev stack, about five
extra minutes per run, or nightly only). Rows marked ✓ above are built and
seen at 390 px, not signed off by a person holding a phone.

Order: PH1 → PH2 → PH3 → (PH4, PH5, PH6, PH7 by how much Mathias uses them
on a phone) → PH8 → PH9 → PH10. The new designs (vault, notes and tasks,
confirm links, budget vs actual) build on PH1 and PH2.

## Open questions for Mathias

1. ~~The document designer and the budget sheet on a phone: edit, or look
   only?~~ **Answered by Mathias, 2026-12-18:** every screen except the
   higher-level settings (the document designer and its siblings: Design,
   Branding, theme editor) must work on a phone "in some shape or form". So
   the budget sheet, quotes, call sheets, planners and the Tax rules are all in
   scope and must be usable; the designer and its siblings only need to open,
   read, and say that placing blocks is easier on a larger screen. They are
   not held to P3/P6 and are PH9, last.
2. **Which jobs matter most on the phone?** Default order above puts lists and
   the project page first, then quotes and invoices, then the budget. If you
   mostly check call sheets, crew status and the schedule on the road, PH5
   moves up.
3. **A bottom tab bar** (Dashboard, Projects, Quotes, Invoices, Menu) instead
   of only the drawer? It makes the four main places one tap away, at the
   price of 56 px of height and a safe-area pass (P9). Default: not now; the
   drawer first, revisit after PH5.

## Appendix: measurements at 390 × 844

"Content" is the width the page gets, before → after PH1. "Sideways" is how
many px the content area scrolls sideways after PH1 (0 = fits, or is clipped
by its own parent: see the screenshots). "Small taps" is controls under 36 px;
"fields < 16" is inputs, selects and textareas under 16 px (before the global
rule).

| Route | Content px | Sideways | Small taps | Fields < 16 |
|-------|------------|----------|------------|-------------|
| `/` | 198 → 390 | 0 | 8 of 52 | 0 |
| `/projects` | 198 → 390 | 96 | 6 of 11 | 4 |
| `/projects/{id}` | 198 → 390 | 581 | 10 of 31 | 10 |
| `/projects/{id}?tab=calendar` | 198 → 390 | 581 | 17 of 32 | 0 |
| `/projects/{id}?tab=crew` | 198 → 390 | 581 | 4 of 18 | 0 |
| `/projects/{id}?tab=time` | 198 → 390 | 581 | 11 of 25 | 3 |
| `/projects/{id}?tab=gear` | 198 → 390 | 580 | 4 of 18 | 0 |
| `/projects/{id}?tab=locations` | 198 → 390 | 581 | 7 of 21 | 1 |
| `/projects/{id}?tab=callsheets` | 198 → 390 | 581 | 5 of 19 | 0 |
| `/projects/{id}?tab=budgets` | 198 → 390 | 581 | 9 of 25 | 2 |
| `/projects/{id}?tab=quotes` | 198 → 390 | 581 | 9 of 23 | 3 |
| `/projects/{id}?tab=invoices` | 198 → 390 | 581 | 9 of 23 | 4 |
| `/projects/{id}?tab=deliverables` | 198 → 390 | 582 | 6 of 20 | 1 |
| `/projects/{id}?tab=settings` | 198 → 390 | 581 | 14 of 30 | 10 |
| `/projects/{id}/budgets/{id}` | 198 → 390 | 31 | 145 of 153 | 68 |
| `/quotes` | 198 → 390 | 0 | 9 of 11 | 3 |
| `/quotes/{id}` | 198 → 390 | 0 | 139 of 144 | 72 |
| `/invoices` | 198 → 390 | 0 | 6 of 12 | 2 |
| `/finance` | 198 → 390 | 0 | 18 of 23 | 3 |
| `/catalog` | 198 → 390 | 0 | 10 of 19 | 4 |
| `/catalog?tab=crew` | 198 → 390 | 0 | 10 of 19 | 4 |
| `/catalog/settings/categories` | 198 → 390 | 123 | 29 of 37 | 1 |
| `/catalog/settings/units` | 198 → 390 | 286 | 26 of 34 | 0 |
| `/catalog/settings/calculator` | 198 → 390 | 173 | 28 of 37 | 13 |
| `/catalog/settings/rental-factors` | 198 → 390 | 137 | 9 of 17 | 1 |
| `/catalog/settings/import` | 198 → 390 | 193 | 10 of 20 | 2 |
| `/contacts` | 198 → 390 | 172 | 14 of 24 | 2 |
| `/contacts?tab=crew` | 198 → 390 | 172 | 20 of 36 | 7 |
| `/contacts/{id}` | 198 → 390 | 91 | 10 of 22 | 8 |
| `/contacts/{id}` | 198 → 390 | 178 | 19 of 31 | 14 |
| `/my/schedule` | 198 → 390 | 0 | 4 of 6 | 0 |
| `/my/crew-profile` | 198 → 390 | 0 | 4 of 6 | 0 |
| `/notifications` | 198 → 390 | 0 | 3 of 5 | 0 |
| `/archive` | 198 → 390 | 0 | 3 of 5 | 0 |
| `/settings/profile` | 198 → 390 | 0 | 8 of 34 | 5 |
| `/settings/appearance` | 198 → 390 | 0 | 8 of 34 | 5 |
| `/settings/notifications` | 198 → 390 | 0 | 4 of 17 | 1 |
| `/settings/calendars` | 198 → 390 | 0 | 3 of 16 | 0 |
| `/settings/company` | 198 → 390 | 0 | 4 of 43 | 23 |
| `/settings/company/tax` | 198 → 390 | 0 | 3 of 22 | 0 |
| `/settings/company/accounting` | 198 → 390 | 0 | 5 of 26 | 5 |
| `/settings/company/bank-accounts` | 198 → 390 | 0 | 3 of 23 | 4 |
| `/settings/company/document-texts` | 198 → 390 | 0 | 31 of 51 | 4 |
| `/settings/company/members` | 198 → 390 | 0 | 5 of 24 | 5 |
| `/settings/company/number-series` | 198 → 390 | 0 | 3 of 27 | 0 |
| `/settings/company/audit-log` | 198 → 390 | 0 | 3 of 22 | 5 |
| `/settings/admin` | 198 → 390 | 0 | 11 of 29 | 1 |
| `/settings/branding` | 198 → 390 | 0 | 25 of 44 | 1 |
| `/settings/design` | 198 → 390 | 0 | 5 of 20 | 1 |
| `/login` | 198 → 390 | 0 | 8 of 52 | 0 |
