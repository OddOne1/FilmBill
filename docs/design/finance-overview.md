# Finance overview — design

**Status: built 2026-12-15 (FIN1, D296) on the recommendations below; Mathias's answers to the four questions in §6 may still change them.** From Mathias's brief: a whole new page at the level of Projects and Quotes, with its own sidebar entry, that shows how much money every category, item, crew member and so on makes and/or costs. It tracks paid invoices; quotes only when asked for (there are many test quotes right now). Items marked **[Guessing]** are proposals, **[Likely]** has a reason next to it.

## 1. What a person sees

A **Finance** entry in the sidebar (after Invoices) opens `/finance`. At the top: a period, a currency, an optional project, and the switch **Include quotes** (off). Below, five tabs. Each tab is a table with the same four numbers per row:

| Revenue | Cost | Margin | Margin % |
|---|---|---|---|

* **Categories** — the category tree, parent first and then all its children before the next parent (the same order rule as Settings → Categories). A parent row is the sum of its children and of items placed directly on it. Items with no category are one row, "No category".
* **Items** — one row per catalogue item (crew roles, gear, studios, fees). Lines typed by hand with no catalogue item are one row per kind ("Free-text lines · Crew").
* **People** — one row per contact that was paid (a crew member or a supplier): cost and days booked. They have no revenue, so the margin columns stay empty.
* **Customers** — revenue and cost of the projects billed to them.
* **Projects** — the same per project. (Per-stop sub-rows of a multi-stop project are not in the first build.)

Every row opens its own list of invoices, credit notes, quotes and cost entries behind the number, each linked to its document, so nobody has to trust a number they cannot trace.

With **Include quotes** on, each table gets one more column, **Quoted (not yet invoiced)**. It is a separate column, never added into Revenue.

## 2. What counts

**Revenue = paid invoices, net of tax.**

* An invoice counts when its derived status is *paid* (nothing open), on the date of its last payment. The period filter uses that date. Overdue, open, partly paid and cancelled invoices are left out. **[Guessing]** partly paid invoices could count pro rata to what was received; recommended default is no, because a half-counted invoice is hard to trace. Easy to change.
* Credit notes of a counted invoice reduce it (their lines are negative, so the same item gets less).
* Net, not gross: VAT is not the company's money.
* **Per item:** each line's net (after the line's own discount) from the finalized invoice. Adjustments (group or document discounts, the production fee, surcharges) are not spread over lines; they are one row, **"Adjustments and fees"**, so the rows always add up to the invoice's net to the cent. For a part invoice (billing plan) every line is scaled by the share that invoice bills.
* **Per category:** the item's category at the time of looking (not when the invoice was written; **[Guessing]** — a snapshot of the category would need a column on every line, and categories are about to be reassignable anyway).

**Cost = cost entries (actuals) of the budgets, net, not voided.**

* By the date the cost was incurred. Commitments (orders not yet invoiced) are not cost.
* Per item/category through the budget line the entry belongs to. An entry with no line is a cost on a section only: one row "Not on a line" under the section name's category-less bucket.
* Per person/supplier through the entry's payee. Entries with only a typed payee name appear under that name, marked "not a contact".
* A locked budget still takes costs, as the budget page does.

**Quotes (only when switched on):** finalized, sent or accepted quotes that are not withdrawn, declined or replaced by a newer version, minus whatever was already invoiced from them (invoices from the quote, finalized, minus their credit notes), never below zero. Spread over lines the same way as invoices.

**Currencies:** one currency at a time, never added together. The tab shows a currency picker when more than one exists. Cost entries are in the company currency (SCOPE D88).

## 3. Who may see it

Money per person is pay data. **Owner, admin and accountant** (`reports.view`) see every project, and the tax advisor only when the company switched on "tax advisor reports". **Producers see only the projects whose finances were shared with them, per project and per producer** (Mathias, 2026-12-16): Project → Settings → "Finances for producers" ticks which of the company's producers may see that project. A producer holds `finance.view`, which opens the page; the shared list decides what is in it. Only people with `reports.view` can read or change the shared list, so a producer cannot tick themselves. Staff get no entry, and every route answers them 404.

## 4. How it is built

* One calculation, no new arithmetic (CLAUDE.md rule 2): line nets come from the invoice's own `quote_service.compute` (finalized documents never change, so the answer equals what was printed), costs from the same rows `budget_tracking_service` reads (`BudgetActual`). The only math added is summing and the share of a part invoice, both with `Decimal` and `core/money.py`. The web page never computes money.
* New `services/finance_service.py` and `routers/finance.py`: `GET /finance?by=categories|items|people|customers|projects&from=&to=&currency=&project_id=&quotes=0|1`, plus `GET /finance/rows/{key}` for the detail panel. Company-scoped through `scoped()`; a test per router proves a stranger gets 404.
* No migration. **[Likely]** fast enough for a production company's volume; the period filter bounds the work and a response notes if it was cut. A stored rollup is a later step if it ever hurts.
* Web: `/finance` page, tabs in the URL (`use-url-state`), strings in en and de, sidebar entry, header crumb. Charts: **[Guessing]** none in the first build, only tables and one headline strip (Revenue, Cost, Margin); an open-source chart library can follow.
* The dashboard gets a Finance widget later (it was listed as "Money in" in the dashboard design). Not part of this build.

## 5. Not in this build

CSV export, charts, comparison with the previous period, planned crew cost (booked days × day rate) beside actual cost, foreign-currency cost entries, a stored category on lines.

## 6. Mathias's answers (2026-12-16) and what changed

1. **Producers** may see finances depending on the project: built as access per project and per producer (§3, table `project_finance_access`, migration 0064).
2. **Partly paid:** a part invoice of a billing plan is fully paid once paid, so it counts. An invoice the customer paid only in part is flagged **partly paid**: still not revenue, but the page shows how many, what was received and what is open.
3. **Crew cost:** also shown planned. Read as: crew cost comes either from crew feedback (adjusted and set) or is calculated in advance by the company. Built so far: **planned crew cost** = booked and scheduled days x the assignment's day rate, shown as its own total and column (never added to cost). **[Guessing]** Not built: replacing the planned figure with hours from the time tracker once the crew reported them.
4. **Quotes:** only direct quotes or project quotes that are fixed (finalized) and not yet invoiced, or reopened and changed (a changed quote is a new version, the old one drops out): already how it works.
