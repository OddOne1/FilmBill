# 59 — P3: bill a quote in parts (billing plans)

Written by Claude from SCOPE §8.1 and Mathias's answer of 2026-12-09 ("usually 50/50, plus a more advanced option for others"). All of CLAUDE.md applies.

**Why.** I1 made one invoice from a quote. Production work is billed in parts: an advance on acceptance, the rest on delivery, sometimes three or more instalments. The invoices must always add up to the quote, and the final one must deduct what was billed before, including the VAT of the advances (UStG §11; otherwise VAT is owed twice, SCOPE §8.1).

## What
1. **Calc engine:** `billed_share(vat, percent, rates)` and `balance_after(vat, previous)`. Per tax category; one rounding; the earlier VAT is subtracted, never recomputed. Property tests: any rates, any shares, advance + partials + final = quote, to the cent.
2. **Data (migration 0048):** `billing_plans`, `billing_plan_items`, `documents.billing_item_id`, `documents.billing_share`.
3. **Service and routes:** plan per quote (`GET/PUT /quotes/{id}/billing-plan`, `PATCH …/items/{item_id}`, `POST …/remove`, `POST …/items/{item_id}/invoice`), `POST /invoices/{id}/discard`.
4. **Rules (D262–D264):** order; fixed lines; discard a draft; chain lock on credit notes; credit note = exact mirror; credited advance not deducted; single invoice and plan exclude each other.
5. **PDF:** advance / partial / final titles, the whole service, the share, the deduction block with number, date, net and VAT per rate.
6. **Web:** "Bill in parts" panel on the quote; plan banner and discard on the invoice; totals show whole service, deductions and what is billed now. No money is added up in the browser.

## Not in this prompt
Section B (changes and additions) on the final invoice and the editable first invoice of SCOPE §8.1; amounts instead of percentages; due moments that act by themselves (they are labels); emailing a plan reminder.

## Tests
Property tests for the engine; API tests against real Postgres for a 50/50 plan, a three-step plan, rounding with two rates, the chain, the credit-note mirror, discard, locked lines, refusals with their messages; isolation matrix rows for every new route; web tests for the panel, the totals and the invoice banner. Mutation checks with a real FAIL line.
