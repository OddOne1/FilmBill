# Multi-stop projects — design and open questions

**Status: proposal, nothing built.** Written 2026-12-09 from Mathias's brief (a live sports series with ten city stops per season: one general quote for the whole project, then a budget, crew, call sheets, extras, an updated quote and an invoice per production week). Mathias reviews this and adds rules; the build prompt is written after that. Items marked **[Guessing]** are Claude's proposals, not decisions. When this is decided, the decisions go into `docs/SCOPE.md` §8 and §16.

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

## 4. Open questions for Mathias

**Q1. The overall quote: a cap, an estimate or just a frame?** Choices: **(a) estimate**: the per-stop quotes may add up to more or less and nothing blocks; the project page shows "overall quote 480 000, stop quotes so far 455 000". **(b) cap**: FilmBill warns (never blocks) when stop quotes and extras exceed it. **(c) the contract**: stop quotes are slices of it and must add up. **Recommendation: (a) with the warning of (b) as a switch on the project** [Guessing]. Which is it for you?

**Q2. Extras per stop.** Today extras live in a reserved budget section (D92). Per stop, the natural rule is: extras belong to the stop's budget and are quoted on the stop's updated quote. Should an extra be able to apply to the **whole project** (for example a season-wide licence)? **[Guessing]** yes, as a project-level budget that has no stop.

**Q3. Customer per stop.** Same customer for every stop (default), or can a stop have its own (a host city or venue billed directly while the broadcaster is billed for the rest)? If a stop can differ, invoices of that stop use its customer. **[Guessing]** the stop has an optional customer, empty means the project's.

**Q4. Numbers.** Quotes and invoices keep one gap-free series per company (D226). Should a stop's documents also show the stop's name in the subject? **[Guessing]** the stop name goes into the subject suggestion, not into the number.

**Q5. Reporting.** Which figures do you want per stop and per project? Proposal: for each stop — budgeted, committed, actual, quoted, invoiced, paid, margin; for the project — the sum plus the overall quote. Anything else (per city, per week, per season across projects)? **[Guessing]** "season across projects" is a later reporting feature, not part of this.

**Q6. What is a "stop"?** In your example a stop is a city and a production week. Some jobs are by week without a city, others by country or by episode. Proposal: the word in the app stays **Stop** and the name is free text; a company setting can rename it (Stop, Week, Leg, Episode) so people read their own word. **[Guessing]** Worth it, or is "Stop" fine everywhere?

**Q7. Crew across stops.** The same person works on several stops. Availability and clashes already work per day and ignore the stop, so nothing changes. Should the stop page offer "copy the crew of the previous stop" as its own button, separate from Duplicate stop?

**Q8. Call sheets.** Each call sheet already belongs to one strip and so to one stop. Numbering is per call sheet and revision (C1); should the sheet's title carry the stop name by default? **[Guessing]** yes.

**Q9. Permissions.** Does anyone need access to only some stops (a production manager for the Hamburg stop only)? Today access is per company role, not per project. **[Guessing]** not now; say if you need it.

**Q10. Dates of the project.** The project's start and end become "derived from the stops when there are any". **[Guessing]** yes, and a project with no days keeps typing its own dates.

## 5. What the build would be (a rough size)

1. Migration: `project_stops`, `stop_id` on strips, budgets and documents; audit events; scoped query helpers; isolation test rows for every new route.
2. API: stop CRUD, Add stop with the move choices, move a document, duplicate stop, stop figures.
3. Web: Add stop, the stop list, the stop picker on project tabs, the first-stop dialog, document lists filtered by stop.
4. Documents: the stop on the quote, invoice and call sheet header; subject suggestions.
Estimated as two to three prompts. The billing plan (P3) is built, so a stop quote can carry one (below).

## 6. How this meets billing plans

The overall quote can carry a billing plan (default 50/50, P3). A **stop quote** can carry its own plan and its own invoices. Whether a stop's invoices **deduct from** the overall quote's advance invoices, or are independent, is a tax question as much as a product question (Austrian law requires advance payments to be deducted on the final invoice of the same supply, UStG §11). **[Likely]** The simplest correct rule, and what P3 already does: an invoice plan belongs to **one quote**; the overall quote and each stop quote are separate supplies with separate plans, and no invoice deducts across quotes. Needs confirming with the tax advisor, and added to §17 of SCOPE.

## 7. What is deliberately not here
Per-stop permissions, season-level reporting across projects, a second numbering series per stop, mobile apps, anything about customer portals.
