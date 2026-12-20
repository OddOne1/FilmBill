# Budget vs actual per project and stop — design

**Status: built 2026-12-20 as BVA1 (D300, slices B0 to B3; B4 and the spreading of costs that sit on no stop are not built); ten questions answered 2026-12-18 (section 8), two small points still open. Asked 2026-12-18 (Mathias): "budget vs actual per stop", quoted, invoiced and costs side by side, and "great usability on a phone for all functions, new and old".** Items marked **[Guessing]** are proposals with no evidence behind them, **[Likely]** has a reason next to it, **[Certain]** was read in the code or docs on 2026-12-18.

## 0. Two facts that shape everything

1. **[Certain]** The figures table that exists today puts two different bases in one row. In *Project → Overview* (`components/stops/stop-figures.tsx`) the column **Budget** is the budget's *selling price* net with accepted extras (`net_with_extras`), while **Spent** and **Still to spend** are *cost* (`actual`, `remaining`). A producer reading "Budget 40 000 · Spent 31 000" will think 9 000 is left. It may be 9 000 of price against cost that is already near the cost estimate. Fixing this is the main point of this design, more than adding columns.
2. **[Certain]** The app has no phone layout. `dashboard-shell.tsx` is a fixed `h-screen` row with a sidebar that is 192 px wide (52 px collapsed) and a matching `margin-left` on the content; there is no drawer, no bottom navigation and no breakpoint in the sidebar. On a 390 px phone the content gets about 200 px. A screen of this design cannot "work well on a phone" until the shell does, and the same is true for every other screen (Mathias's item 6). So **a phone shell is a separate, earlier slice** (section 8), not part of this build.

## 1. What exists (so this reuses it)

* `GET /projects/{id}/stops/figures` → `services/project_stop_figures.py`. Per stop, for the project level ("not on a stop") and in total: **budget** (counted budget = the stop's newest active one; baseline net, net with extras, estimate cost, extras proposed/accepted, committed open, actual, remaining, forecast cost = EFC, forecast margin), **quotes** (count, quoted net, accepted net), **invoices** (count, invoiced net, credited, gross, paid, open, overdue), and the overall quote against the sum of the stop quotes. A part the caller may not see is `null`; a stop with no budget is `null`, shown as "No budget", never 0 (SCOPE D286).
* The budget's own calculation (`billing/budget/tracking.py`): `exposure = actual + committed_open`, `efc = actual + remaining`, `variance = estimate − efc` (positive = under budget), `over_budget = efc > estimate`, `forecast_margin = price − efc` using the **estimate** price on purpose, so a margin can go negative.
* `GET /dashboard/budget-overview` rolls budgets up per currency (D290). The Finance page (D296) has no per-stop rows yet ("not built" in its design, section 5).
* Time tracker and overtime sheet (TT1, TT2 in review): hours per person and day; overtime goes to an approved sheet and then onto the final invoice of the stop.

So the numbers mostly exist. What is missing is one honest comparison, margin figures, a "still to bill" figure, and a screen that works at 390 px.

## 2. The three columns of money

Every stop (and the project, and the project-level remainder) gets the same three groups, always in this order, always net of VAT:

| Group | Question it answers | Figures (all from existing sources) |
|---|---|---|
| **Sold** | What did we promise the customer? | Quoted (current finalized, sent or accepted quotes), plus **Extras agreed** (accepted extras, billed beyond any quote, D286 point 2) |
| **Billed** | What have we invoiced and got paid? | Invoiced net less credit notes, Received, Open, Overdue, and **Still to bill** = Sold − Invoiced (never below 0; if invoiced exceeds sold the screen says "Billed above the quote" instead of a negative) |
| **Cost** | What does it cost? | Cost estimate, Spent (actuals), Owed (committed, open), Forecast (EFC), difference to the estimate with the existing over/under flag |

Then two margin lines, both computed on the server:

* **Forecast margin** = Sold − Forecast cost. This is the headline. **[Guessing]** that Sold (the quote) is the right price side and not the budget's price. They are the same number when the quote came from the budget (Q1) and differ when the quote was edited by hand, which is exactly the case where the customer's number matters.
* **Margin so far** = Invoiced − Spent. This is a cash-style view and is less useful early (a stop invoiced 50/50 shows a big "margin" after the advance). It is shown smaller, under the headline.

Both as an amount and as a percentage of Sold. A percentage with no Sold is blank, never 0 %.

**What the budget's own forecast margin becomes:** it stays on the budget page unchanged (it uses the budget's estimate price). The stop sheet shows its own, labelled "against the quote", and says so in one line when the two differ.

## 3. The screens

### 3.1 Desktop and tablet: the stop sheet (replaces the figures table on Project → Overview)

One row per stop, grouped columns, **8 columns instead of 11**, nothing that needs horizontal scrolling at 1024 px:

```
                      SOLD              BILLED                 COST                MARGIN
Stop              Quoted  Extras   Invoiced  Open  To bill   Estimate  Forecast   Amount   %
1 Wien    done    12 000     0      12 000      0       0      8 200    8 450     3 550   30
2 Graz    active  12 000   900      6 000   6 000   6 900      8 200    8 900     4 000   31
3 Linz    planned 12 000     0           0      0  12 000      8 200   No budget  —        —
Not on a stop        0       0           0      0       0      1 100    1 100    −1 100   —
Total                                                                           ...
```

* Status chip and a small bar per row: spent as a share of the cost estimate, with a mark at 100 %. The bar is decoration; the number beside it carries the meaning (CLAUDE.md 17c, nobody reads state from colour alone).
* A stop is **red** when forecast cost exceeds its estimate (the existing `over_budget`), **amber** when spent is at 90 % of the estimate or more (no margin target, section 8). The row says why in words ("Forecast 450 over the estimate"), in the row's detail line, not only in a tooltip.
* Click a row: the stop's page (exists). Its header shows the same three groups as a strip, so the figure is visible while working in the stop's budget, crew and call sheets.
* "Not on a stop" is shown as its own row, only when it has something in it. It carries season-wide extras, project-level budgets and documents.
* The overall quote against the sum of the stop quotes stays as today (one sentence under the table).

### 3.2 Phone: one card per stop, a sheet per tap

At up to 640 px the table is not shrunk, it is replaced:

```
┌─────────────────────────────┐
│ Season 2027        EUR      │  pinned: the project's three numbers
│ Sold 120 000  Billed 54 000 │  and margin; tap to expand
│ Cost 81 200   Margin 31 %   │
├─────────────────────────────┤
│ 2 Graz               ● active│  one card per stop, date order,
│ Margin  4 000  (31 %)        │  done stops collapsed at the bottom
│ ▓▓▓▓▓▓▓▓░░  spent 72 %       │
│ Forecast 450 over the estimate│  only when something is wrong
│ [ Open ]                      │
└─────────────────────────────┘
```

* Card: name, status, **one** headline (forecast margin), one bar, one sentence when red or amber. Everything else is one tap away in a **bottom sheet** with the three groups as plain label/value lists (no table), the same figures as the desktop row.
* **No horizontal scrolling anywhere**, tap targets at least 44 px, numbers right-aligned and never truncated (amounts wrap their label, not the figure), `tabular-nums`. Large amounts stay in full with thin separators (rule: money is exact; no "12k" on a screen that is used to check money).
* The sheet's links go to the stop's budget, quotes and invoices; those screens are phone work too (section 8).
* Loading, empty ("No stops yet. Add the first stop." with the button) and failed states each say what to do; a button that cannot work says why (17c).

### 3.3 Other places the same figures appear

* **Dashboard:** the Budget overview widget gains a per-stop mode for one project ("Season 2027 by stop"), same rows as the phone card. **[Guessing]** worth doing in a later slice, not the first.
* **Finance page:** per-stop sub-rows under a project (listed as not built in D296). The stop sheet and Finance must agree: Finance counts only *paid* invoices as revenue, the stop sheet counts *invoiced*. The two screens say which one they use in their heading, and the doc of each points to the other.

### 3.4 The project Overview: a budget card first (Mathias, 2026-12-18)

Mathias: the Overview "shows names of the project etc. but no actual overview of the project's information like budgets, overdue tasks"; the name changes and similar fields belong in **Settings**. **[Certain]** today `OverviewTab` is the editable project fields plus the stops panel, and the money figures appear **only when the project has stops**; a single-booking project shows no money at all.

* **A compact "Money" card is the first thing on the Overview, for every project, with or without stops.** One line per group, same three groups and the same server figures as the stop sheet: *Verkauft* (quoted, extras), *Verrechnet* (invoiced, open, still to invoice), *Kosten* (estimate, spent, forecast), then the margin and its status chip in words. A project with no stops is simply one row of the same data (the project level), so there is one code path and one set of numbers.
* **With stops, the card is the project total and the stop sheet (3.1) sits directly under it;** on the phone the pinned header of 3.2 *is* this card. **Tapping a group opens the matching tab** (Quotes, Invoices, Budgets), filtered to the stop where one was chosen.
* **Missing parts say so:** "No quote yet", "No budget yet", "No invoice yet", each with the button that fixes it when the person may use it (17c), never 0.
* **Slots for what comes next, built by their own threads and not part of this build:** a line "N tasks overdue" (tasks, PR 101) and "N documents expiring" (vault, PR 102) in the same card, shown only when the person may see those features and the count is above zero. The card reserves the row; it computes nothing about tasks or documents itself.
* **Moving the project's name, number, customer, dates and stop word into Settings is not part of this build.** The phone thread owns it, as part of its tab regrouping; this build only adds the card and puts it first on whatever the Overview then holds.
* **Permissions:** each group is shown to the role that may see it (section 4); a role that sees none of the three sees the Overview without the card, and the page does not render an empty box.
* The overall budget picture across projects stays the dashboard widget (D290).

## 4. How it is built (no migration)

* **API:** extend the existing `stops/figures` response, do not add a second endpoint. New fields on `StopFigures` / `ProjectFigures`: `sold` (quoted, extras agreed), `to_bill`, `billed_above_quote`, `margin` (forecast amount and percent, so-far amount and percent), `status` (`ok | watch | over`) and `status_reason` (a message key plus numbers; the web translates it, as with the other figure sentences). All sums and the percent go through `core/money.py` (rule 1) and live in `project_stop_figures.py`; the web never adds or divides (rule 2).
* **Permissions:** unchanged keys. Sold needs `quotes.view`, Billed `invoices.view`, Cost and Margin `budgets.view`. A part the role may not see is `null` and its group is absent, and margin is `null` unless all three are visible (a margin built from only some of its parts would mislead). **[Likely]** no new permission key is needed.
* **Isolation (rule 6):** the endpoint already exists and has its isolation test; the new fields add no route.
* **Currencies:** one currency per project is assumed, as in the current code (`_currency` takes the first it finds). **[Certain]** that this is a latent gap: a stop budget in another currency would be summed in. The slice adds a test that a mixed project says so instead of adding.
* **Cost of the stop:** through the counted budget only (newest active), as today, with the existing "several budgets, newest counted" note. Cost entries on a stop's budget are the stop's cost.
* **Tests that must be real (17b):** a Postgres test with a project of three stops (one without budget, one with a credit note, one with extras) and an assertion on every new figure; a test that a role without `budgets.view` gets no margin and no cost; a test that a stop with no quote shows "no quote" and not 0; a mutation check that fails visibly when "to bill" ignores credit notes. Web: a test at a 390 px viewport that renders the card list from a fetched response (not static chrome) and asserts the headline value appears; one at 1024 px that asserts the row.

## 5. Planned crew cost and overtime

* **Planned crew cost** stays on the Finance page only. Mathias saw no use for a "crew booked at day rates" line on the stop (2026-12-18), so it is not shown here, and the forecast never adds it (the budget already holds crew).
* **Overtime (TT2):** hours recorded but not yet on an approved sheet appear as information on the stop's detail ("Overtime not yet charged: 6.5 h"); once an approved sheet sits on an invoice it is in Invoiced like any other line. It is not added to Sold.

## 6. What is deliberately not here

Charts beyond the row bar, a time axis (spend per week against plan), alerts and emails when a stop goes over, CSV/PDF export of the sheet, a "customer report" print view per stop, budget against actual per category across stops (the Finance page's job), forecasting beyond the budget's own rules.

## 7. Slices

0. **B0 — the Money card** (3.4) on the Overview for every project, using the figures of B1, so B1 ships first. The move of project details into Settings is the phone thread's, not this slice's.
1. **B1 — figures.** API fields in section 4, tests, Finance cross-reference note in the design doc. Existing columns **stay** (Mathias: margin is an addon); the one column that mixes price and cost is relabelled so a reader knows which it is ("Budget price" next to "Spent (cost)"). Small and safe.
2. **B2 — the stop sheet** on desktop and tablet (section 3.1), stop-page header strip, en and de strings.
3. **B3 — phone cards and sheet** (section 3.2). Needs the phone shell (slice P0 below) to be useful; can be built and tested at 390 px before it.
4. **B4 — dashboard per-stop mode and Finance sub-rows.**

**P0 — phone shell (separate thread, app-wide, comes first for B3).** Sidebar becomes a slide-in drawer under 768 px with a menu button in the header, content gets the full width, `h-screen` becomes `h-dvh` (Safari's address bar), header search collapses to an icon, dialogs become full-width sheets, every list page gets a phone pass (tables become cards or get a priority-column rule, as the Contacts list already does for columns). **[Guessing]** the work is a few slices, one per area (shell, lists, editors, planners, settings); the planners and the quote editor are the hard ones. This is Mathias's item 6, and it is the largest piece of work in this whole list.

**Built 2026-12-20, differences from this text:** the stop sheet's columns are Sold, Invoiced, Open, Still to bill, Cost estimate, Forecast, Margin and Margin %; everything the old table showed (budget price, extras, paid, still to spend) is in each row's details, so nothing was removed. The phone card has the details as an inline, labelled button and not a bottom sheet. "Sold from a budget" uses a locked budget with no quote made from it (a guess). The margin so far and the status are computed on the server, and the card is the first entry of `TOP_CARDS` (the phone thread's slot).

## 8. Answers (Mathias, 2026-12-18) and what changed

1. **Verkauft (Sold) = the quote, and a budget can also be sold** (Mathias, second round): it is the stop's quotes, **not necessarily the whole budget**; a budget that was sold without a quote counts at its price. Rule built in B1: quotes count first; a budget counts as sold at its price only if it is **locked** and **no quote was made from it** (`documents.source_budget_id`), labelled "from budget", so nothing is counted twice. **[Guessing]** that "locked" is how a budget is marked as agreed; to be confirmed when B1 starts, and if wrong a one-line change.
2. **Headline margin: yes, as an addition to the information that is already there** (Mathias, second round). Nothing existing is removed or replaced: the present columns stay (relabelled so price and cost are not mixed, see B1), and margin, still to invoice and the Money card are added beside them.
3. **Costs on no stop: both, by type of cost.** Each project-level cost is either its own row "Not on a stop" (default) or marked **"Spread over the stops"** (in proportion to the stops' quotes, as for the overall quote). The choice sits on the cost entry (a budget section may set the default for its entries). Totals are the same either way; only the rows differ. Built in B1.
4. **Extras are billed on top of the quote:** yes, as written (Still to bill = Quoted + Extras agreed − Invoiced).
5. **No target margin for now.** A stop turns red when forecast cost exceeds the estimate and amber when spent is at 90 % or more of it; nothing turns amber on margin. No company setting is built.
6. **Finished stops** collapse at the bottom on the phone, season total pinned on top, **and the collapse must stay accessible**: a real button with an expanded/collapsed state, reachable by keyboard and screen reader, the count of hidden stops in its label.
7. **Cost and margin are seen by people who may open budgets, and by producers and production managers.** Producers: on projects shared with them (as Finance). **"Production manager" is not a role in the app today** (roles are owner, admin, accountant, producer, staff, tax advisor); until it exists the sentence is read as "producers", and a production manager who has the producer role is covered. Open: whether a separate role is wanted.
8. **Crew-booked-at-day-rates line dropped** (section 5 no longer has it).
9. **Phone shell first:** yes, it is its own thread and this build comes after it.
10. **One currency per project:** yes. The mixed-currency case is not designed; the code keeps today's behaviour and a test says so.

### Still open
* Whether "production manager" should become a role.
* Confirm that a locked budget is the way to say "sold without a quote" (guess, section 8 point 1).
