# Q2 — the quote editor you can actually work in: report

**In short.** The "ten times too large" sums are not a quote bug. The
budget itself has a factor of 10 on those lines, and the quote copied them
faithfully. The editor just never showed the factor; it does now. Nothing in
the budget was changed: **you decide** (Part 0 below, with one query to run
on the server).

On top of that, quotes can now be:
* deleted from and reordered: up/down/"Move to…" buttons and a drag handle
  that works on the iPad;
* filled from the catalog;
* made without a budget, and turned into a budget once.

The preview fits the iPad. The Details form no longer overlaps, and payment
terms are a choice plus a free text.

**The app was not opened in a real browser.** The layout CSS was measured
in a static test page in Chromium. That check found one real problem, which
is fixed: the one-row line needs 1,140 px, not 900. Safari and the iPad are
untested (tier 3).

Commits:
* `93e14dc` — Part 0 (the diagnosis, the Factor column).
* `8314ae7` — Parts 1–7.
* `b662e4b` — the one-row line needs 1,140 px; names wrap. Found by
  rendering.
* The closing commit — this report, SCOPE D231–D240, INDEX and the CI
  floors.

**Migration 0044** (`0044_quote_editing`, after `0043_documents_quotes`; the
next free number on main when I finished, with one Alembic head).

---

## Part 0 — the totals (read this first)

**The cause is in the budget's data, not in the quote. Nothing in the budget
was fixed (prompt Part 0, point 5). Mathias decides.**

**The formula, in one line** (SCOPE §5.3, `billing/calc/model.py`, one
engine for budget and quote):
`line sum = round2(amount × days × factor × price × (1 − discount %))`.

**Which of the three causes it is: the first one.** The budget itself
computes the large number, and Q1's copy is faithful.
* **Reproduced on real PostgreSQL** with a budget shaped like "1000m":
  `test_a_factor_line_is_amount_times_days_times_factor_times_price_on_budget_and_quote`.
  The budget line "Alexa 35: amount 10, 3 days, factor 10, price 1,200" is
  priced at **360,000.00 by the budget sheet itself**. Studio A
  (10 × 7 × 10 × 1,400) is 980,000.00, Taxi (10 × 1 × 10 × 120) is
  12,000.00, and DoP (1 × 3 × 1 × 850) is 2,550.00.
* **The quote shows the same four numbers.** Its amount is 10.0000 and its
  factor is 10.0000. Nothing was copied into the wrong column, and nothing
  was applied twice.
* **The editor computes nothing**, so it cannot compute differently (rule 2).
* **What was wrong on the quote side:** the editor had no Factor column. The
  row read "10 × 3 × 1,200 = 360,000", which looks ten times too large. It
  now shows and edits the factor. This was the failing test written first:
  `FAIL components/quotes/__tests__/quote-editor-q2.test.tsx > Part 0: every
  figure a sum is made of is on the row > shows the factor… Unable to find
  role="textbox" and name "Factor of Alexa 35"`.

**[Likely] what happened in the test data.** "factor 10" in the description
column, together with a factor of 10 stored on the line, reads like the 10
was meant once and is now counted as both amount and factor. Only the
stored rows can say. **Run this on the server** (read-only, changes
nothing):

Where: the TrueNAS shell, as `truenas_admin`. Command (one block, paste it
whole):

```bash
cd /mnt/HDDs/Applications/Dockers/stacks/filmbill-v2-src && sudo /usr/libexec/docker/cli-plugins/docker-compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT DISTINCT b.name AS budget, l.description, l.quantity, l.period_value, l.period_unit, l.factor, l.factor_source, l.unit_price
FROM documents d
JOIN budgets b ON b.id = d.source_budget_id
JOIN budget_sections s ON s.budget_id = b.id
JOIN budget_lines l ON l.section_id = s.id
LEFT JOIN projects p ON p.id = d.project_id
WHERE (d.title ILIKE '%1000m%' OR p.name ILIKE '%1000m%') AND l.is_active AND l.factor <> 1
ORDER BY 1, 2;
SQL
```

Paste back: the table it prints. If `factor` is 10 and `factor_source` is
`manual`, the 10 was typed into the budget's factor field; set it back to 1
on the budget and refresh the quote. A different result changes my
diagnosis, so send it either way.

**A second finding, also in the budget, also not changed — for Mathias.**
SCOPE §4.3 and `billing/catalog/factors.py` describe the rental factor as
"5 rental days are **billed as** 2.8 days". The budget stores a catalog
factor next to `days = 5`, and the engine multiplies both. So 5 days at
factor 2.8 bill as 5 × 2.8 = 14 day-prices, not 2.8.
* An existing budget test shows it: `test_budgets_api.py`, around line 791.
  It has 1,200 per day for 6 days with a table entry of 2.8, which comes to
  1,200 × 6 × 2.8 = 20,160 where "billed as 2.8 days" would be 3,360. That
  test only asserts `net > 0`.
* I did not touch it (prompt: "fix nothing in the budget").
* Q2's catalog picker uses the budget's own factor lookup and the same
  engine, as Part 3 demands. So whatever is decided for the budget applies
  to picked lines too, with no second place to change.
* **[Likely] the intended reading is "billed as"**, which would mean days
  should not also multiply when a catalog factor is set. That is a budget
  decision and needs its own prompt.

**The other Part 0 tests** (all on real PostgreSQL):
* **Quote total = the budget's quote total, to the cent**, in four cases:
  `test_the_quote_total_equals_the_budget_quote_total_to_the_cent[...]`.

  | Case | Budget = quote |
  |---|---|
  | without a factor | 6,080.00 |
  | with a factor | 21,655.00 |
  | with an adjustment | 23,387.40 |
  | with a discount on a group | 22,566.60 |

* **The editor's data, the preview and the stored PDF print the same sum**
  for every line, group and the total:
  `test_editor_preview_and_pdf_show_the_same_sum_for_the_same_line`. It
  uses real Gotenberg and the stored PDF's own text.

---

## What was built

### Part 1 — delete
* **What can be deleted.** Lines and groups (with sub-groups) on a draft:
  soft delete, audited in the request's transaction (`quote.line_removed`,
  `quote.group_removed`).
* **A group with lines asks one question** (`RemoveGroupDialog`) with
  exactly two answers: "Delete group and its N lines" and "Delete group
  only, keep the lines".
  * Kept lines and sub-groups move up one level, in their order, into the
    group's place.
  * N counts the lines of the sub-groups too.
  * A group with no line anywhere inside goes without a question.
* **A finalized quote** shows every delete and move control switched off.
  The reason, "This quote is finalized. Make a new version to change it.",
  is written beside the Lines heading and as each control's title. The API
  refuses with the same sentence (409).
* **"Header lines":** the quote model has no separate header-line kind. A
  group's row is its heading, so it is deleted as a group (D232).

### Part 2 — order
* **The cause of the editor/preview difference.** Q1's editor listed
  `quote.groups` by each group's own position across the whole quote and
  put ungrouped lines first. The PDF walked the tree. So a sub-group
  numbered 10 sorted above a top-level group numbered 20, and a new
  ungrouped line appeared at the very top.
* **The fix: one walk.** `quote_service.walk` (with `children_of`) is now
  the only walk. The API sends it as `tree`; the editor renders it without
  sorting; the preview, the PDF and the engine input are built from it
  (D233).
* **Add line** puts the line after the last child (line or group) of the
  group where it was pressed, or at the end of the quote from the bottom
  button.
* **Moving is one request.** `POST /quotes/{id}/move` moves one item in one
  transaction, with one `quote.moved` history entry and integer positions
  renumbered by the server. It answers with the whole quote.
* **Refusals, with a sentence each** (D234): a group into itself or into its
  own sub-group; a group with sub-groups into any group; any group into a
  sub-group.
* **On screen** (`quote-lines.tsx`, logic in `quote-tree.ts`):
  * up / down / "Move to…" on every row. At the first place of a group, up
    steps out of the group. At the very top it says "“Crew” is already at
    the top of the quote." instead of being a dead button.
  * The arrow keys on the handle move one place.
  * Drag on the handle uses pointer events (`touch-action: none`, window
    listeners, Escape cancels). An indicator line shows where the row will
    land, and turns red with the server's sentence where it would be
    refused. Letting go there sends nothing and says "Not moved: …".

### Part 3 — add from the catalog
* **Endpoints:** `GET /quotes/{id}/pick-options?q=` and
  `POST /quotes/{id}/lines/pick`.
* **What it offers:** catalog items (gear, spaces, services, and the crew
  roles, which are the catalog's labour items with their rates) and the
  company's locations. Names come in the quote's language, else the other
  one.
* **A pick copies** name, unit, bill rate (`budget_service.rate_for`), VAT
  class and, for whole days, the factor from the budget's own factor lookup.
  The engine prices it: no second formula.
* **No link is stored.** `item_id` stays empty, and a later catalog change
  leaves the line alone (tested).
* **Locations have no price** in FilmBill: they arrive at 0 with a note.
* **Several picks** land at the end of the group, in order. Free lines are
  still typed with Add line.
* **Picker reuse:** the budget had no picker to reuse (its Add line is a
  typed row inside `budget-sheet.tsx`). I built
  `components/shared/catalog-picker.tsx`. It knows nothing about quotes: the
  caller passes the search and add functions, so the budget can use it
  later (D235).

### Part 4 — a quote from nothing
* **New quote** on Documents → Quotes: customer, optional project, language,
  subject (`NewQuoteDialog`, inside the shared grid).
* **The API:** `POST /quotes` takes an optional budget and project, and
  `GET /quote-options` gives the dialog's defaults.
* **The same code as a budget quote** for numbering, finalize with Q8,
  versions, PDF, accept / decline / withdraw, and the fee and discount form
  (end to end on real PostgreSQL).
* **The list** shows "No budget" in a new Budget column and filters on it.
  The project of such a draft can be set or cleared in Details.
* **No budget, no budget rule.** The screen shows no budget comparison for
  these quotes (D236).

### Part 5 — a budget from a quote
* **"Create budget from this quote"** appears on a quote without a budget.
  Otherwise it is switched off with the server's reason beside it: "This
  project already has a budget.", the quote is withdrawn, it has no project,
  or a budget was already made from it.
* **What the budget gets** (`POST /quotes/{id}/create-budget`, needs
  `budgets.edit` too, else 404):
  * a primary budget in the quote's project;
  * groups become sections, lines become entries with the price side;
  * ungrouped lines go into a section "Lines without a group";
  * the quote's adjustments are copied.
* **The cost side is 0** with the note "Cost not planned yet." on each entry.
  **There is no "not planned" state in the budget** (B3a open positions are
  not built), so I used 0 plus the note, as the prompt says.
* **The quote is never changed.** It keeps `linked_budget_id` and shows the
  budget's total, plus "The budget now totals X; this quote says Y." when
  they differ. There is no way back.
* **Round trip tested:** a discount on a group, a whole-quote adjustment
  and a sub-group give a budget whose price-side total equals the quote's
  net to the cent (D237).
* **Caveat:** budget prices are stored in cents, quote prices to four
  decimals. A quote price like 12.3456 becomes 12.35 on the budget, and the
  note above then says so.

### Part 6 — iPad and narrow screens
* **The preview** (`ScaledPreview`) scales the A4 page to its container's
  width, never above 1:1. It sits beside the editor only from 1700 px;
  below that it follows the totals.
* **Below 1,140 px of editor width** a line has two rows: name and
  description first, then amount, days, factor, unit, price, discount, VAT
  and sum, each with its own label. This is CSS in `globals.css`, a
  container query on the editor's own width.
* **Why 1,140 and not the prompt's "about 900":** I first built it at
  900 px. Rendered in a browser at 1,000 px, the one-row line ran off the
  side and cut the name. The one-row columns plus the move controls need
  1,118 px, so two rows now go on up to 1,139 px.
* **Names wrap.** A line's name is now a one-line text box that wraps
  instead of cutting a long name; Enter saves.
* **Number formats:** the editor writes numbers in the interface's format
  (German: 2.422,50 €); the preview and the PDF write them in the quote's
  language (English: €850.00). This is intended, and the preview's caption
  says so.
* **Empty groups** show "No lines yet" in the editor and are left out of the
  preview and the PDF, in both views.
* **Same-name adjustments.** Two percentage adjustments with the same name
  print their percentage: "Production fee 8 %", "Production fee 10 %"
  (D238).

### Part 7 — Details and payment terms
* **`<FormGrid>`** (`components/ui/form-grid.tsx`) is one grid for the
  quote's Details, the list's filters and the New quote dialog:
  * one column below 700 px of its own width, two from 700 px, three from
    1100 px;
  * cells at `min-width: 0`, long texts on a full row.
* **Date fields** are left-aligned and the same box as the other fields.
* **Intro and Closing** grow with their text (`AutoGrowTextarea`): no inner
  scrolling.
* **Payment terms** are a dropdown ("14 days net", "30 days net",
  "– blank –") with the free text always visible underneath, and a line
  showing what the PDF will print.
* **Storage:** two columns. Migration 0044 turns every Q1 text into "blank"
  plus that text, word for word. 0043 was not edited.
* **What prints:** blank with no text prints nothing, and the finalize
  checklist warns "No payment terms on this quote." without blocking.
* **New quotes start blank,** because Settings → Company has no
  payment-terms default and none was added (D240).

**The wordings, [Guessing], for Mathias to read.** They live next to the
default texts in `quote_service.PAYMENT_TERMS_WORDING`, not in the template.

| | German | English |
|---|---|---|
| 14 days net | Zahlbar innerhalb von 14 Tagen ab Rechnungsdatum ohne Abzug. | Payable within 14 days of the invoice date, net, without deduction. |
| 30 days net | Zahlbar innerhalb von 30 Tagen ab Rechnungsdatum ohne Abzug. | Payable within 30 days of the invoice date, net, without deduction. |

---

## Verification

### Tier 1 — run and observed
* **API, full suite** on a `git ls-files` export of the final tree, against
  the dev stack's PostgreSQL, Redis and Gotenberg: **4550 passed, 31 skipped** (Q1: 4490). There were 2 errors, both in the real-store tests that need MinIO (`test_the_health_check_passes_against_the_real_store`, `test_an_upload_through_the_real_store_is_served_back_by_the_proxy`): no MinIO runs locally, and they pass in CI. Run on a `git archive` of `8314ae7`; `b662e4b` changes only web files.
* **API `-m realdb`:** **2700 passed** (Q1: 2640), 0 skipped; 1 error, the MinIO upload test above.
* **Isolation.** Every new route is in the central guard
  (`test_company_isolation.py` CASES): another company's quote, group, item
  or location gives 404. The guard did not see `/quote-options` at all until
  it was added to the scoped paths. Q2's own tests add: another company's
  catalog item picked gives 404 and adds nothing; another company's project
  gives 404; `create-budget` without `budgets.edit` gives 404.
* **Migration 0044 up and down** on real PostgreSQL, with Q1 rows carrying
  payment-terms text: `test_0044_keeps_every_q1_payment_terms_text_word_for_word`.
* **Web:** `tsc` clean, `next lint` clean, vitest **1363 passed in 110 files**. 46 of them
  are Q2's: `quote-tree.test.ts` 15, `quote-editor-q2.test.tsx` 31.
* **`pnpm ci:web`** on HEAD, on Linux: green on `8314ae7` (lint, typecheck, 1362 tests, build) and again on the closing commit.
* **Alembic:** one head (`0044_quote_editing`) and `alembic check` clean.

**Mutation checks** — each one breaks one rule, runs the test that owns it,
and shows a real FAIL line. The API runs were on copies of the export, so
the worktree was never touched. Three earlier attempts did not count and are
not listed as caught:
* two web edits broke the JSX, so nothing compiled;
* one `-k` filter matched no test.

Each was redone until it failed on an assertion. Two API mutations first
**passed**, and both needed work:
* "the no-budget filter is ignored": the end-to-end test had only one quote
  in its world. It now has a budget quote too and asserts both lists
  exactly.
* "a pick links to the item": my mutation never reached the stored row. I
  redid it on the `DocumentLine` the picker writes.

API (pytest on real PostgreSQL):

1. **Part 0: the copy puts the factor into the amount as well** — `apps/api/tests/test_quotes_q2.py::test_a_factor_line_is_amount_times_days_times_factor_times_price_on_budget_and_quote - AssertionError: assert {'Alexa 35': ...: '120000.00'} == {'Alexa 35': ...': '12000.00'}`
2. **Part 0: totals equal to the cent (same mutation, other test)** — `apps/api/tests/test_quotes_q2.py::test_the_quote_total_equals_the_budget_quote_total_to_the_cent[with a factor] - AssertionError: with a factor: quote 60592.50 ≠ budget 21655.00`
3. **Part 1: keep the lines deletes them** — `apps/api/tests/test_quotes_q2.py::test_delete_group_only_moves_its_lines_up_one_level_in_their_order - AssertionError: assert ['Crew', 'DoP..., 'Insurance'] == ['Crew', 'DoP...'Primes', ...]`
4. **Part 1: keep the lines puts them at the end, not in the group's place** — `apps/api/tests/test_quotes_q2.py::test_delete_group_only_moves_its_lines_up_one_level_in_their_order - AssertionError: assert ['Crew', 'DoP...'Lenses', ...] == ['Crew', 'DoP...'Primes', ...]`
5. **Part 2: a group may go into its own sub-group** — `apps/api/tests/test_quotes_q2.py::test_a_group_move_that_would_break_the_tree_is_refused_with_a_sentence[into itself] - AssertionError: assert 'cannot go inside itself' in '“Camera” has groups inside it, so it stays at the top level. Groups go two levels deep at most.'`
6. **Part 2: one order — lines before groups regardless of position** — `apps/api/tests/test_quotes_q2.py::test_editor_and_preview_show_the_same_order_from_a_scrambled_insertion_order - AssertionError: assert ['Loose line'...in zulu', ...] == ['Alpha group...n inner', ...]`
7. **Part 2: a new line goes to the top (the Q1 bug)** — `apps/api/tests/test_quotes_q2.py::test_a_new_line_goes_under_the_last_child_of_its_group_or_at_the_end_of_the_quote - AssertionError: assert 'Primes' == 'Bottom line'`
8. **Part 3: another company's item can be picked** — `apps/api/tests/test_quotes_q2.py::test_picking_another_companys_item_is_404_and_adds_nothing - assert 201 == 404`
9. **Part 3: a pick links to the catalog item (on the stored row)** — `apps/api/tests/test_quotes_q2.py::test_picking_copies_and_does_not_link - AssertionError: assert UUID('565a8cc2-b9ab-48c1-8e30-a232873706c6') is None`
10. **Part 4: the no-budget filter is ignored** — `apps/api/tests/test_quotes_q2.py::test_a_quote_without_a_budget_end_to_end - AssertionError: assert ['e14afd6c-57...14a01a89f425'] == ['6a0e29b8-16...14a01a89f425']`
11. **Part 5: the round trip drops the whole-quote adjustments** — `apps/api/tests/test_quotes_q2.py::test_a_budget_from_a_quote_totals_the_quote_to_the_cent_and_plans_no_cost - AssertionError: assert ({'id': '01a4a245-1faa-4a0f-8ad9-11c9e3a613bc', 'name': 'From quote AN-2026-0001', 'net': '28468.57', 'note': 'The budget now totals €28,468.57; this quote says €30,74…`
12. **Part 5: no budgets.edit check** — `apps/api/tests/test_quotes_q2.py::test_a_budget_from_a_quote_needs_budget_editing_too - assert 409 == 404`
13. **Part 6: empty groups printed** — `apps/api/tests/test_quotes_q2.py::test_an_empty_group_is_in_the_editor_and_not_in_the_pdf - AssertionError: assert ('Something' in ' Angebot ENTWURF / DRAFT YON Studio OG · Neubaugasse 1 · 1070 Wien ORF Enterprise Würzburggasse 30 1136 Wien YON Stud...uns auf die Zusammenarbeit. Für Rückfragen stehe…`
14. **Part 6: same-name adjustments print without their percentage** — `apps/api/tests/test_quotes_q2.py::test_two_adjustments_with_one_name_print_their_percentages - AssertionError: assert ('Production fee 8 %' in ' Angebot ENTWURF / DRAFT YON Studio OG · Neubaugasse 1 · 1070 Wien ORF Enterprise Würzburggasse 30 1136 Wien YON Stud...uns auf die Zusammenarbeit. Für Rück…`
15. **Part 7: migration makes old text 14 days net** — `apps/api/tests/test_quote_migration.py::test_0044_keeps_every_q1_payment_terms_text_word_for_word - AssertionError: assert ('net14', 'Za...anach netto.') == ('blank', 'Za...anach netto.')`
16. **Part 7: wording and text on one line** — `apps/api/tests/test_quotes_q2.py::test_payment_terms_print_the_chosen_wording_then_the_free_text[net14-de] - assert ('Zahlbar innerhalb von 14 Tagen ab Rechnungsdatum ohne Abzug.<br>2 % Skonto' in '<!doctype html>\n<html lang="de"><head><meta charset="utf-8"><title>Angebot</title><style>@font-face{f…`
17. **Part 7: blank with no text gives no checklist warning** — `apps/api/tests/test_quotes_q2.py::test_blank_terms_with_no_text_print_nothing_and_the_checklist_warns - AssertionError: assert [] == [{'blocking':...this quote.'}]`

Web (vitest):

1. **Up/down: the swap index is off by one** — `FAIL  components/quotes/__tests__/quote-tree.test.ts > up and down > swaps with the neighbour inside the container`
2. **A group may go into its own sub-group** — `FAIL  components/quotes/__tests__/quote-tree.test.ts > the server’s refusals, word for word > a group cannot go into itself or into its own sub-group`
3. **Drop on the lower half of a group header lands after it** — `FAIL  components/quotes/__tests__/quote-tree.test.ts > the drop point of a drag > lower half of a group header: first inside that group`
4. **The line count ignores sub-groups** — `FAIL  components/quotes/__tests__/quote-tree.test.ts > counting a group’s lines for the delete question > counts the lines of its sub-groups too`
5. **The editor sorts lines first (Q1's order)** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 2: one order, from the server > shows the rows in the order of quote.tree, not by the groups’ own positions`
6. **Add line ignores the group** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 2: one order, from the server > Add line in a group sends that group; Add line at the bottom sends none`
7. **"Keep the lines" sends with_lines** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 1: delete > a group with lines asks one question with the two answers, and "keep" keeps them`
8. **An empty group asks anyway** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 1: delete > an empty group is deleted without a question`
9. **A finalized quote leaves delete on** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 1: delete > on a finalized quote delete is off, and the screen says why`
10. **A refused drag is sent anyway** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 2: drag with the handle (pointer events) > a refused drop snaps back: no request, and one line says why`
11. **The drag ignores the pointer** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 2: drag with the handle (pointer events) > shows where the line will land and moves it there on release`
12. **The picker drops the group** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 3: add from the catalog > searches the server, ticks several, and adds them in one request to the group`
13. **The picker sends only the first tick** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 3: add from the catalog > searches the server, ticks several, and adds them in one request to the group`
14. **New quote without the subject check** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 4: a quote from nothing > New quote needs a customer and a subject, then sends no budget`
15. **The list's no-budget filter is not sent** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 4: a quote from nothing > the list says "No budget" and can show only those`
16. **The list shows a dash, not "No budget"** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 4: a quote from nothing > the list says "No budget" and can show only those`
17. **The create-budget reason is hidden** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 5: a budget from a quote > is off when the project has a budget, and says so`
18. **The linked budget's note is not shown** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 5: a budget from a quote > a linked quote shows the budget’s total and the server’s note when they differ`
19. **The preview is fixed at 0.75 (Q1's iframe)** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 6: narrow screens > the preview scales to its container, never above the real page`
20. **An empty group shows no hint** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 6: narrow screens > an empty group says "No lines yet" in the editor`
21. **The payment-terms text only shows for blank** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 7: the Details form and payment terms > payment terms: three choices, the text always visible, and what the PDF prints`
22. **Auto-grow does nothing** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 7: the Details form and payment terms > Intro text grows with its content instead of scrolling`
23. **A full row is not full** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 7: the Details form and payment terms > every detail field sits in the one shared grid`
24. **Enter in a line name does not save** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 6: narrow screens > a long line name wraps instead of being cut off, and Enter saves it`
25. **A line name is a one-line input again (cut off)** — `FAIL  components/quotes/__tests__/quote-editor-q2.test.tsx > Part 6: narrow screens > a long line name wraps instead of being cut off, and Enter saves it`

**Seen rendered, in a limited way.** This was not the app: it was a
static test page served from `127.0.0.1` and opened in the desktop app's
built-in browser, which is Chromium, not Safari.
* **What the page held.** The Q2 rules were copied out of `globals.css` by
  a script, not retyped, together with the same markup as the Details
  fields and one quote line.
* **How I checked it.** I placed the fields in containers of fixed widths
  and measured them in the page.
* **Details form at 390, 760 and 1180 px:**
  * 1, 2 and 3 columns;
  * no overlapping cells;
  * no field wider than its cell;
  * the date fields left-aligned and the same 32 px high as the text
    fields.
* **A line at 390, 760, 1000, 1139, 1140 and 1300 px:**
  * two rows up to 1139 px, one row from 1140 px;
  * no clipped field;
  * the sum "1,843,658.55 €" fits its cell;
  * no row wider than the editor;
  * a long name wraps.
* **This check found the 900 px problem** described in Part 6. The first
  run at 1,000 px showed the row wider than the editor and the name cut
  off.

### Tier 2 — statically checked only
* **The preview scaling.** By the arithmetic, the preview at 600 px is
  scaled to 0.756 with no horizontal overflow, because its box is
  `width × scale` and capped at 100 %. The test asserts the scale factor;
  the page itself was not rendered.
* **The app's own page,** with Tailwind and the real components, at any
  width. Its structure is asserted in jsdom, which does no layout.
* The DE/EN payment-terms wordings are proof-read by me only.

### Tier 3 — not checked
* **The app itself was not seen in a real browser,** at any width, and
  the drag was not tried on an iPad. The repo has no browser test setup,
  and I did not add one (prompt). "No overlap" holds for the static page
  above, in Chromium. It is **not** claimed for the app or for Safari.
* **Safari's** date-field styling (`::-webkit-date-and-time-value`) and
  pointer capture on iOS are untested.
* The server: 0044 on the server's data, the "1000m" rows (the query
  above), and Watchtower is not involved (nothing was pushed to a registry).
* **Local test gaps.** Two real-store tests need MinIO, which answers 403
  locally; they pass in CI. They are not counted.

---

## Commits and what each holds

The prompt asked for five commits in order: Part 0; Parts 1–2; Part 3;
Parts 4–5; Parts 6–7. **Part 0 is its own commit. Parts 1–7 are one commit.**
The reason is that one migration (0044), one service (`quote_service.py`),
one schema file and one editor (`quote-lines.tsx` / `quote-detail.tsx`)
carry all seven parts at once:
* the payment-terms columns change `QuoteDetail`, which every web fixture
  builds;
* `tree` replaces the Q1 editor's own sort;
* the picker sits in the same row toolbar as move and delete.

The in-between commits would not have type-checked on their own, and a
commit that does not build is worse than one that holds more. The commit
message maps every part to its files.

## Flagged for Mathias
1. **Part 0:** run the query above and decide on the "1000m" data. Also
   decide whether a catalog rental factor means "billed as N days" (then the
   budget's days must not multiply too) or a multiplier on the days (then
   SCOPE §4.3 is reworded). Both are budget work.
2. **The payment-terms wordings** (table above) are [Guessing].
3. **Not seen in a real browser:** please open a quote on the iPad and
   check:
   * the Details form;
   * a line row in portrait;
   * the preview width;
   * a drag on the handle.
