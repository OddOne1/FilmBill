# Multi-stop projects — design and open questions

**Status: decided 2026-12-10 (section 4), being built in slices (section 5).** Written 2026-12-09 from Mathias's brief (a live sports series with ten city stops per season: one general quote for the whole project, then a budget, crew, call sheets, extras, an updated quote and an invoice per production week). Mathias answered the open questions on 2026-12-10; his answers are in section 4 and override any proposal elsewhere in this file. Items marked **[Guessing]** are still Claude's proposals. The decisions are in `docs/SCOPE.md` §16 (the multi-stop row).

## 1. What Mathias asked for

1. **One project model.** No "series" versus "normal" project selector.
2. A project can **get stops later** with an **Add stop** button in the project overview, so a small single booking can grow into a multi-stop job without a new project.
3. Each stop has **its own budget, crew, call sheets, quotes and invoices**, and they sit under the project's **overall quote**.
4. When the first stop is added, **the user chooses** whether the project's existing quotes and invoices move into stop 1 or stay at project level (a user may have made the quote before thinking of stops).
5. Billing: usually 50/50, with advanced billing plans for others (built as P3, SCOPE D262–D264; section 6 says how the two meet).

## 2. What exists today (so the design reuses it)

A **project** has days, **strips** (`project_blocks`: a phase over a date range, e.g. "Shoot 22–28 Feb"), several **budgets**, **crew assignments** and **gear bookings** (both on strips and days), **call sheets** (one strip, chosen days), and **documents** (quotes, invoices, credit notes) that carry a nullable `project_id`. Nothing in this is organised by "week" or "city"; a stop is the missing grouping above a strip.

## 3. The proposal

### 3.1 A stop is a thin grouping, not a second project
New table `project_stops` (company-scoped, never deleted, retired with `is_active = false` like strips): name ("Stop 3 – Hamburg"), position, optional location text/record, optional own customer (see Q3), status (planning, confirmed, done, cancelled), notes. Dates are **derived** from its strips (earliest start, latest end), never stored, so there is one source of truth (the days, as in B2a).

Nullable `stop_id` on: strips (`project_blocks`), budgets, documents (quote/invoice/credit note). Everything else follows the strip it already hangs on: crew assignments, gear bookings, hotel stays and call sheets belong to a stop **through their strip**. No new column on them. **[Likely]** because it adds no second place for the same fact.

A project with **no stops behaves exactly as today**. That is the whole "no selector" idea: stops are optional structure on a project.

### 3.2 The screens
- Project overview: an **Add stop** button and, once there are stops, a **stop list** (name, dates, status, budget total, quoted, invoiced, open). One click opens a stop.
- A stop page is the project page filtered to the stop: Calendar (its strips), Budget, Crew, Gear, Call sheets, Quotes, Invoices. Same components, one more filter. **[Guessing]** the project tabs get a stop picker at the top ("All stops" / Stop 3) rather than a second set of pages.
- **Duplicate stop** (strips shifted to new dates, budget copied, crew roles copied as unbooked) so that stop 4 starts from stop 3. For ten similar stops this is likely the most useful button in the feature. **[Guessing]**

### 3.3 Adding the first stop (Mathias's rule)
A dialog appears when a project that has strips, budgets or documents gets its first stop. For **each kind** (strips and days, budgets, quotes, invoices) the user picks **Move into Stop 1** or **Leave at project level**. Defaults: strips and budgets move; quotes stay (the overall quote is usually the project-level one). **[Guessing]**

Limits **[Guessing], to confirm:**
- **Draft documents** move freely.
- **Finalized quotes, invoices and credit notes** keep their content, number and stored PDF — those are never changed (CLAUDE.md rule 3). Moving one only changes which stop it is **listed under**. That is a link, not an edit of the legal document, and it is audited. Consequence: an invoice finalized at project level can be re-listed under a stop later, and the PDF still shows what was issued. If Mathias prefers, finalized documents could be locked to where they were finalized; then they simply stay at project level.
- A **credit note** always stays with its invoice; moving one moves the other.
- Moving a document **back** out of a stop is allowed on the same terms.
- A stop cannot be retired while it has an open (unpaid or unfinalized) document without a message that says so.

## 4. Decisions (Mathias, 2026-12-10)

The old questions Q1–Q10 are answered or dropped as follows. Quotes are Mathias's words, shortened.

1. **The overall quote is an estimate.** "Expenses and travel costs change over time." FilmBill shows the overall quote next to the stop quotes and extras so far, and the difference; it never blocks and never needs a switch.
2. **Extras are billed beyond any quote**, per stop (insurance, expenses, things nobody can predict). They stay in the stop's budget and appear in the *Changes and additions* block of the stop's final invoice (P3b). A project-level budget with no stop can carry a season-wide extra. Extras are always communicated to the client and approved first; FilmBill's *proposed → accepted* extra status (B1.1) is that approval and only accepted extras count.
3. **One customer per project.** A stop may in theory be taken over by another company, or its invoicing rule or contact person may change midway. So a stop has an **optional customer of its own**; empty means the project's. It is rare, so it is a field on the stop's page and not in the main flow.
4. **Moves work in every direction, finalized documents included.** Quote or invoice, project level into a stop, a stop into project level, stop to stop, so a stop that moves ahead of another can have its costs re-allocated, and a quote made before anybody knew the job would be multi-stop can be moved into stop 1. Every move shows a **confirmation window** that lists exactly what moves (and what moves with it: other versions of the same quote, and a credit note together with its invoice) and ends in a second, explicit confirm. A move changes only the stop a document is *listed under*. Its content, number and stored PDF never change, and every move is an audit event.
5. **Every figure per stop and per project** (section 7 lists them), so Mathias can report to the customer and see where the estimates were off.
6. **The word "Stop" is a setting of the project, not a fixed word.** A choice list (Stop, Episode, Event, Week, Leg, Drehblock, Halt, Folge, Veranstaltung …, in German and English) plus free text. Singular and plural are stored, so "10 Drehblöcke" reads right.
7. **Billing across stops is a business choice, not a tax rule.** The patterns Mathias uses: (a) one invoice per stop, (b) 50 % up front and 50 % at the end, (c) everything at the end, (d) 50 % up front for the whole project and the rest per stop, (e) every stop on its own with 50 % up front for that stop and 50 % after it, (f) a fixed percentage overall, split into blocks. All of these are a billing plan (P3, fixed amounts from P3b) on **either** the overall quote **or** a stop quote, with plan items that can be tied to a stop (slice 4). No invoice deducts across different quotes unless it belongs to the same plan, which is what P3 already does. The remaining invoice of a plan, and the final invoice, carry the extras (section B).
8. Everything the earlier proposal marked **[Guessing]** and Mathias did not comment on stands as written: stop dates derived from strips (Q10), duplicate stop (3.2), call sheet title carries the stop name (Q8), the stop name goes into the subject suggestion and not into the number (Q4), no per-stop permissions (Q9), "copy crew of the previous stop" folded into Duplicate stop (Q7).

## 5. The build, in slices

Each slice has its own migration, tests and merge.

1. **Stops exist.** Migration: `project_stops`, `stop_id` on strips, budgets and documents, `stop_label` and `stop_label_plural` on the project. API: stop CRUD, Add stop with the first-stop choices, the move endpoint with preview and confirm, audit events, isolation tests. No screen yet.
2. **Stops on screen.** Add stop button and dialog (with the move choices), the stop list on the project overview, the stop picker on the project tabs, a stop filter on budgets, documents and call sheets, the move window, the stop label setting.
3. **Figures and Duplicate stop.** Per stop and per project: budgeted, extras (proposed, accepted), committed, actual, still open, quoted, invoiced, paid, margin, and the overall quote against the sum of the stop quotes. Duplicate stop.
4. **Billing across stops.** `stop_id` on billing plan items, "split the rest by stop" on a plan of the overall quote (amounts from the stops' budgets, editable), invoices made from such an item belong to that stop.
5. **Documents.** The stop name in the subject suggestion and on the call sheet title.

## 6. How this meets billing plans

Billing plans (P3) belong to one finalized quote. Patterns (a), (b), (c), (e) are a plan on a stop quote or on the overall quote with the usual 50/50 or final-only template. Pattern (d) and (f) are a plan on the overall quote whose items are fixed amounts, each tied to a stop (slice 4). The tax-law question that remains is the usual one for any plan, how advance payments are deducted on the final invoice of the same supply (UStG §11), and it is already in SCOPE §17.

## 7. Figures

Per stop, and the same summed for the project:

- **Budget:** budgeted total (cost and price), extras proposed and accepted, committed, actual, still to spend, margin.
- **Quotes:** quoted (net), accepted, and for the project the overall quote beside the sum of the stop quotes, with the difference.
- **Invoices:** invoiced (net), credit notes, paid, open, overdue.
- **Staff cost and days:** shoot days, crew days (from the strips).

A figure that does not exist yet (no budget in the stop) is shown as "no budget", never as 0.

## 8. What is deliberately not here
Per-stop permissions, season-level reporting across projects, a second numbering series per stop, mobile apps, anything about customer portals.
