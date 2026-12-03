# UI3 — budget entries, calendar polish, calm planners: report

**In short.** Budgets are archived from the overview instead of deleted,
and a cost is typed straight into its line's Ordered or Spent cell. The
budget's ⓘ icons became hover explanations, and changing the company's
country is a real dialog in the middle of the screen. The project's Days
tab is now **Calendar**: it fits a MacBook screen and, like every page with
tabs or filters, keeps its place on reload. Both planners now read like the
calendar: the crew planner has no numbers, and gear uses a
green/amber/red light. My schedule shows each day's own type, so a travel
day is no longer hidden among shoot days.

Commits: `a460e58` (prompt + INDEX line) · `4da1cf1` part 1 · `92228b8`
part 2 · `a3993be` part 3 · `0eddbd0` part 4 · `5b20290` part 5 ·
`f77c8b6` part 6 · `8e5f9e7` part 7 · `634ca3f` part 8 · `f659e69` part 9
(SCOPE) · closing commit (this report, INDEX, CI floors).

**No migration.** The newest migration is still **0040**.

## Step 0 — what was there

1. **State.** Branched from `origin/main` at `a93e622` (UI-2 closed, CI
   green, run 47085933060). Baselines: API **4199 passed, 31 skipped**;
   `-m realdb` **2420**; web **1193 / 98 files**. CI floors 4074 and 2348.
2. **Budget screens.** One cost entry existed: the **Add cost** dialog in
   `budget-costs.tsx`. It had these fields:
   * where it belongs (section or line, a dropdown);
   * supplier or free-text payee, description, reference;
   * net amount and order/invoice date;
   * paid-on and "settles commitment" (for actuals).

   It posts to `POST /budgets/{id}/commitments` or `…/actuals`; void,
   close and cancel are separate routes. The ⓘ icons sat in the summary
   strip, the column headers and the extras totals. The texts live in
   `lib/budget-glossary.ts`, and "How to read this" sits beside the phase
   buttons. `budgets.is_active` existed, but no route or screen used it, so
   a budget could be neither deleted nor deactivated.
3. **The country change.** Reproduced. `ChangeCountryDialog` was a plain
   element with `role="dialog"` and `mt-6`, rendered **after the form**: a
   panel below it, out of sight, with no focus handling, no Escape and the
   page still scrolling. UI-1 claimed a modal dialog, but no modal was
   used. Places where the country is set:
   * Settings → Company: the only place an existing company's country
     changes;
   * the New company form: the first choice;
   * Settings → Tax: a link to Settings → Company;
   * a contact's address: an ordinary field with no tax effect on the
     company.
4. **Tabs and state.** The project page held its tab in `useState`. **No
   page kept its tab, view, chips or search in the address.** The Catalog
   read `?view=` once and never wrote it; Contacts read its tab once
   (`tabFromLocation`). **Lost on reload:**
   * the project tab and the open strip;
   * the budget page's tab and phase;
   * the Catalog lists (view, owned, sort, person, search, kind, category,
     inactive, missing German) and the Catalog item page's tab;
   * Contacts (tab, search, inactive) and its Crew tab (view, role, kind,
     sort);
   * the contact page's tab;
   * Settings → Tax and Settings → Design tabs;
   * both planners' filters.
5. **Days tab height.** At 1512 × 900 these sat above the calendar: the
   back link row, the title, the facts, the tabs, the toolbar, then the
   counts and the legend on separate rows. Each of the six week rows was
   121 px, and the Booked days strip had its own heading row (numbers
   below).
6. **Day-type controls.** The strip panel had a toolbar:
   * Mark as travel / Mark as off;
   * Back to <type>;
   * Set selected (a dropdown with a button);
   * First day = travel, Last day = travel.
7. **Planners.**
   * **Crew:** a day-rate column; cells coloured by status, not by the
     day's type; a detail bar under the grid; every row drawn.
   * **Gear:** "booked (+ scheduled) / owned" numbers in each cell, red
     when overbooked, and a detail bar.
   * The calendar's colours for strip types and booking status are in
     `calendar/shared.ts`.
8. **Gear, Project → Gear and My schedule.**
   * The strip panel drew the full Gear section (`StripGear`).
   * The overbooking popup was narrow, with its parts run together.
   * `/me/schedule` grouped by project and strip only and **sent no day
     type at all**. A strip named after its type fell back to "Shoot", so a
     travel day inside it read as shoot.

## What was built

1. **Archive** (D198). The overview has Archive, Show archived and
   Restore. `POST /budgets/{id}/archive` and `…/restore` are audited.
   There are four refusals, each a sentence:
   * live cost entries;
   * closed;
   * locked without confirmation;
   * the primary budget without a successor, or the project's only budget.

   An archived budget:
   * is left out of the list, the count and the totals;
   * is not synced from day counts;
   * stays readable by id;
   * answers writes with a 409.
2. **Cost in one step** (D199). The Ordered and Spent cells are inline
   fields: Enter adds an entry for this line, dated today. "+ details"
   adds payee, description and PO. "n entries" opens a list with Void. The
   old dialog stays behind "Add another cost…". No API change.
3. **Hover information** (D200). Explanations open after `HOVER_DELAY_MS`
   = 1 s on hover, at once on focus, and close on Escape. An info line
   sits beside "How to read this".
4. **Country dialog** (D201). A Radix modal in a portal, centred, with
   focus moving in and back and the page locked. The first choice is a
   dropdown that opens the same dialog.
5. **Calendar tab** (D202, D203).
   * It is renamed, and `?tab=days` still works.
   * Heights are below.
   * `lib/use-url-state.ts` keeps the address in sync on every page from
     item 4: a click pushes a history entry, typing replaces it.
   * One "Day type" dropdown with **Apply**.
6. **Crew planner** (D204).
   * `/crew/availability` entries carry `day_type` and `role_name`.
   * Cells show the type's colour, solid when booked and hatched when
     scheduled, split with a count when there are several bookings.
   * Hover shows one line per booking; a click opens a popup with links
     to the strips.
   * No rate column; at most two roles, then "+N".
   * `PlannerGrid` scrolls with a sticky header and name column and draws
     only the rows in view.
7. **Gear** (D205).
   * The planner shows a traffic light, a hover sentence, a click popup
     and a legend.
   * The overbooking popup is wider, with dividers and a shortage
     sentence; the warning carries `needed`. Alternatives show the same
     light.
   * The strip panel shows "Gear: 6 booked · 2 scheduled", a dot when
     overbooked, and **Book gear →** to `?tab=gear&strip=<id>`, with the
     strip selected and its picker focused.
8. **My schedule** (D206). Each day carries its own `day_type`, and each
   entry has `groups` of consecutive same-type days. An off day, or an
   unbooked day, is a gap and never a group.

### Heights at 1512 × 900 (Playwright 1.64 Chromium, Next dev, API answers from fixtures; a December 2026 project with six strips)

| | above the grid | grid (week row) | Booked days | Booked days ends at |
|---|---|---|---|---|
| before | 276 px | 757 px (121) | 103 px | **1191 px**, does not fit |
| after | 135 px | 637 px (101) | 50 px | **874 px**, 26 px to spare |

The six-week grid of UI-1 stays. I also checked reload in a real browser:

* a pasted strip link opens its panel;
* a Crew click becomes `tab=crew`, and a reload keeps Crew;
* Back returns to the Calendar with the strip open;
* `?tab=days` opens Calendar.

## Mutations (each reverted; a real FAIL line each)

| Mutation | Caught by |
|---|---|
| P1 archive ignores live entries | `test_a_budget_with_a_live_commitment_is_refused` |
| P1 the budget count ignores `is_active` | `test_a_plain_budget_is_archived_and_leaves_the_list_and_the_totals` |
| P2 the inline entry is saved without `line_id` | `budget-quick-cost.test.tsx > Enter adds an order for this line…` (+1) |
| P3 the tooltip opens at once on hover | `budget-hover-info.test.tsx > opens only after the delay…` |
| P4 the panel renders inline under the form | `change-country.test.tsx > opens in place, centred…` (+1) |
| P5 Apply sends every day of the strip | `project-days.test.tsx > one Day type dropdown: sets exactly the selected day…` |
| P6 the popup lists another day's bookings | `crew-planner.test.tsx > a click lists every booking of THAT day…` (expected length 1, got 2) |
| P7 an overbooked cell renders green | `strip-gear.test.tsx > a traffic light per cell…` (`['green','amber','green']` ≠ `['red','amber','green']`) |
| P8 every day takes the strip's type | `test_my_schedule_says_each_days_own_type_and_groups_consecutive_days` (+2) |
| P8 isolation: no company filter on the day lookup | `test_my_schedule_day_types_come_from_my_company_only` (`['travel','prep']` ≠ `['shoot','prep']`) |

## Defaults I chose

* **Archive and restore.** Restore makes a budget primary only when the
  project has no other active budget. Writes to an archived budget get a
  409 that says to restore it.
* **Inline costs.** Only on the Ordered and Spent views (Planned is the
  estimate). The void reason is asked inline.
* **Hover delay.** 1 s, in one named constant.
* **Day type.** **Apply**, not applying on change, so a slip of the wheel
  changes nothing. Choosing the strip's own type sends `null`.
* **The address.**
  * A fallback value is never written into it.
  * A tab click clears `strip`.
  * The month and all typing use replace.
  * The crew planner's keys are `who` and `planner_role` (`role` on the
    Catalog page, as its People links already use). The gear planner's is
    `gear_category`.
* **Crew planner grid.** Rows are 28 px, 6 extra rows are drawn either
  side, and the box is at most 560 px tall. The popup closes on Escape or
  a click outside.
* **Gear lights.**
  * Amber means 0 available and not overbooked.
  * An alternative is red when its worst day is negative, amber when it
    has too few, otherwise green.
  * **Book gear →** also scrolls to the strip.
* **My schedule.**
  * Groups are built **in the API**, so the real-database tests can see
    them.
  * An off day the person *is* booked on stays in `days` but is never a
    group.
  * A group's title carries the month ("Thu 3 – Fri 4 Dec").
  * A gap is a dashed line.
* **SCOPE.** One D-number for each recorded-not-built item (D207–D211).

## Verification

**Run and observed:**

* **API full suite: 4227 passed, 31 skipped** (baseline 4199 / 31). It ran
  on this laptop: filmbill test image, dev-stack Postgres and Redis, a real
  MinIO. The 31 skips need the docker CLI, `ss` or Mailpit, the same as
  the baseline.
* **`-m realdb`: 2448 passed, none skipped** (baseline 2420). The new
  real-database tests are in this run:
  * archive: the four refusals, the totals and restore;
  * crew availability: each booking's day type and role;
  * gear warning: `needed`;
  * My schedule: two groups, the off-day gap, and the company isolation of
    day types.
* **Web: 1259 passed / 104 files** (baseline 1193 / 98). `tsc` and lint
  are clean, apart from two `exhaustive-deps` warnings that are already on
  `main`.
* **`pnpm ci:web`** (Linux, `node:20`, from HEAD): lint, typecheck, tests
  and `next build` all green.
* The ten mutations above.
* The heights and the reload walk, in Chromium against mocked API
  answers.

**Statically checked only:** the generated API types (regenerated from the
dumped OpenAPI; CI's drift check decides).

**Not checked:** the server; a real browser on the server; Safari. The
screens were rendered in jsdom, and the calendar was also checked in
Chromium against mocked API answers on this laptop.

## On the server (beyond `git pull`, `build --no-cache`, `up -d`)

Nothing more: no migration, no new environment variable, no settings
change. Rebuild all buildable services together (`api worker email_worker
beat web`), per rule 14.

## CI floors

API **4074 → 4101** (4227 × 0.97, rounded up); real-database **2348 →
2375** (2448 × 0.97, rounded up).
