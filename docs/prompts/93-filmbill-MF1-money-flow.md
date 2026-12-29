# 93 — Money flow chart on the finance page

Written by Claude from the Ocular review; Mathias agreed idea 3 on 2026-12-29 ("1-3 Build"). No migration. All of CLAUDE.md applies.

1. **API**: `GET /finance` also returns `flow` (null when there is nothing to draw): `sources` = revenue per top-level category, `uses` = cost per top-level category, deductions (negative revenue, e.g. discounts) and the profit. A loss stands on the source side. Both sides add up to `total`; each part has its `share` in percent. More than 8 parts on a side become "other". Same filters and access as the page.
2. **Web**: `components/finance/money-flow.tsx`, our own SVG (no chart library): three columns from 1024 px, two lists with bars below. Not drawn while amounts are hidden.
3. **Project Overview**: the money card links to `/finance?project=<id>&period=all` for people who may open finance.

Known: a quote line added with the catalog picker keeps no link to its item (by design, a later catalog change moves no quote), so its revenue is "No category".
