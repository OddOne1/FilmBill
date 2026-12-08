# Prompt 56 — Q2: the quote editor you can actually work in (totals check, delete, order, catalog picking, quotes without a budget)

You are working in the FilmBill repo. Read `CLAUDE.md` first and follow every rule in it. Work in a new git worktree under `.claude/worktrees/`. This prompt builds on prompt 53 (Q1, migration 0043, already deployed and tested on the server). It does not need prompt 54 (sending by email); the two can be built at the same time in separate worktrees. If both touch the quote detail page, whichever lands second rebases onto the other.

Report format: three tiers, as in CLAUDE.md. Write `docs/reports/Q2-report.md`. Add SCOPE D-rows for every decision. Plain language in anything the user sees, and a disabled control always says why (rule 17c).

## Why this exists (Mathias tested Q1 on the server on 2026-12-08, on an iPad and a Mac)

1. **The totals look wrong.** On the test quote "1000m" (customer Red Bull GmbH) the lines that say "factor 10" in the description column show amount 10 and a sum that is ten times too large. Alexa 35: amount 10, 3 days, price 1,200 shows 360,000.00 (10 × 3 × 1,200 is 36,000). Studio A: 10 × 7 × 1,400 shows 980,000 (should be 98,000). Taxi: 10 × 1 × 120 shows 12,000. Crew lines without a factor are right (DoP 1 × 3 × 850 = 2,550). Total net on the quote: 1,843,658.55. [Likely] a factor is applied twice, or the factor was copied into the amount and also applied. [Guessing] whether the budget itself has the same wrong number, because nobody has compared the two yet.
2. Groups and header lines cannot be deleted.
3. The editor shows the group hierarchy in a different order than the PDF preview. The preview is right; the editor is wrong.
4. A new line appears at the very top of the quote and cannot be moved. No line or group can be reordered.
5. Crew, places and gear cannot be picked, only typed by hand.
6. A quote cannot be created without a budget. A rough quote often comes first, before anyone plans a detailed budget.
7. On the iPad the preview is cut off on the right (discount, VAT and sum columns and half the logo are not visible) and the editor table truncates words ("Ale", "da", "AT-").

8. In the Details form, at tablet width, several boxes do not line up and overlap each other: "Valid until" runs into "Your reference", "Service from", "Service until" and "Contact" overlap, and the Intro and Closing text boxes cut their text off.
9. Payment terms is a plain text box. Mathias wants a choice: 14 days, 30 days, or "blank" plus a free text field.

## Part 0 — the totals, first, and before anything else

This part comes first and gets its own commit.

1. On the test project, open the budget and the quote side by side. Write down for the Alexa line: amount, days, price, rental/"factor" value, and the budget's own sum for that line. Write down the budget's quote total and the quote's total.
2. Find out what "factor" means in the calc engine (SCOPE D71, the rental factor). Write the formula in the report in one line.
3. Say which of these is the cause, with evidence from the code and the data:
   * the budget itself computes ten times too much (then Q1's copy is faithful and the bug is in the budget or in how the test data was entered);
   * the quote copy puts the factor into the amount column and the engine then applies it again;
   * the quote editor recalculates a line differently from the engine.
4. Write a failing test first (real FAIL line in the report), then fix. The test must use a line with a factor and assert: `line sum == amount × days × price × (factor rule of the calc engine)`, and `quote total == budget quote total` to the cent, with and without a factor, with an adjustment, and with a discount on a group.
5. If the cause is that the budget is wrong, stop after the diagnosis, fix nothing in the budget, and say so at the top of the report. Mathias decides.
6. Whatever the cause, the quote editor's sum column, the preview and the PDF must show the same number for the same line. Add one test that renders all three from the same stored quote and compares.

The "Sum" and "Total" numbers on screen are never calculated in the browser. They come from the API's engine call, every time.

## Part 1 — delete

* Groups, sub-groups, header lines and ordinary lines can be deleted while the quote is a draft. Soft delete only (CLAUDE.md: no hard delete), audited in the caller's transaction.
* Deleting a group that has lines asks one question with two buttons: "Delete group and its N lines" and "Delete group only, keep the lines" (the lines move up one level, in their order). Deleting an empty group needs no question.
* A finalized quote shows the delete control disabled with the reason ("This quote is finalized. Make a new version to change it.").
* Undo is not needed. The version history already records the change.

## Part 2 — hierarchy and order

* The editor and the PDF preview must build the group tree with **one shared function** (server side), so the two can never disagree again. Find the cause of today's difference and write it in the report. Test: a quote with groups, sub-groups and lines created in a scrambled insertion order shows the same order in the editor's data and in the preview's data.
* A new line is added **directly under the last line of the group where "Add line" was pressed**, or at the end of the quote when pressed at the bottom. Never at the top.
* Reordering: lines and groups can be moved up, down, and into another group. Two ways to do it, both required:
  1. **Up / down / "move to…" buttons** on every line and group. They work with a touch, a mouse and the keyboard, and they are the way that must always work.
  2. **Drag with a handle**, built on pointer events (not HTML5 drag-and-drop; Safari and the iPad make that unreliable, see prompt 45 for the history). Show a clear indicator line where it will land. Never refuse after the drop: if a drop target is not valid, snap back and say why in one short line.
* One API call moves one item and gives back the whole new order. It is one transaction and bumps one version-history entry. Positions are plain integers renumbered by the server. Moving a group moves its lines with it. A group cannot be moved into itself or into its own sub-group.
* Tests: the order after every kind of move; the move into another group; the refusal cases; company isolation; a draft only.

## Part 3 — add from the catalog, the team and the locations

"Add line" gets a second button, **"Add from catalog"**. It opens a search box (name, in the quote's language, falling back to the other language) over what FilmBill already has:

* gear and rental items and services from the catalog (CAT1 made catalog and gear one thing);
* crew roles with their rates;
* locations and hotels, as ready-made lines where they have a price.

Rules:

* Picking copies, it does not link: name (in the quote's language), unit, price, VAT class, at the moment of picking. Everything stays editable on the quote. Changing the catalog later never changes an existing quote.
* The rental factor (if the item has one) goes through the same calc engine as the budget. Do **not** write a second formula. If the engine cannot be asked for a single priced line, add that call to the engine and use it.
* Several items can be picked in one go, and they land at the end of the group they were added in.
* A typed free line stays possible.
* Reuse the budget's own picker component if there is one. If not, say so in the report and build one that the budget can use later.

## Part 4 — a quote from nothing

* "New quote" works without a budget: choose the customer (a party), an optional project, the language (German or English), and a subject. Then fill the quote with free lines, catalog lines, groups and adjustments (fee, discount) like any other quote.
* Numbering, finalizing (with the Q8 confirmation), versions, PDF, accept/decline/withdraw all work exactly as on a quote made from a budget. The quote list shows "no budget" where it would show the budget name, and can be filtered by it.
* The "totals equal the budget's quote total to the cent" rule applies only to quotes made from a budget. A quote without a budget has no such rule, and the screen does not pretend it has.
* Everything about prices and totals goes through the calc engine, as in Part 0.

## Part 5 — create a budget from a quote

On a quote without a budget, with a project, that is finalized or draft and not withdrawn: a button **"Create budget from this quote"**.

* Read how A2 creates budgets and follow it. If the project already has a budget, the button is disabled and says so ("This project already has a budget.").
* It creates a budget in the project. Quote groups become budget groups; quote lines become budget entries with the price side filled from the quote line (name, amount, days, price, factor, VAT class). **The cost side stays empty.** Use whatever state the budget already has for "cost not planned yet" (look at B3a open positions); if there is none, say so in the report and leave the cost at zero marked as not planned. Never invent a cost.
* The quote keeps its number and its stored PDF and is **not changed** by anything that happens in the budget afterwards. From then on the quote is "linked to a budget": show the budget's quote total next to the quote's total, and show a plain-language note if they differ ("The budget now totals X; this quote says Y."). It is information, not a block.
* One tested round trip: quote → budget → the budget's price side total equals the quote's net total to the cent, with a discount and an adjustment in the quote.
* This is a one-way copy. There is no "update the budget from the quote" button.

## Part 6 — iPad and narrow screens

* The preview scales to the width of its container, so the whole page including the right columns and the whole logo is visible. Pinch-zoom and scrolling stay usable. Do not add a horizontal scrollbar to the page.
* Below about 900 px the editor's line table becomes a two-row layout per line (name and description on the first row; amount, days, unit, price, discount, VAT and sum on the second), with fields wide enough to show their value. No truncated "Ale", "da" or "AT-".
* The editor uses the interface language's number format (German: 2.422,50 €); the preview and PDF use the quote's language (English: €850.00). That is intended. Put one sentence about it in the report and keep it.
* Empty groups are shown in the editor with a hint ("No lines yet") and **left out of the PDF**.
* If two adjustments have the same name, the preview and PDF print the percentage as well ("Production fee 8 %", "Production fee 10 %"). The test data had two called "Production fee".

## Part 7 — the Details form: layout and payment terms

**Layout.**

* The Details form is one responsive grid with no fixed widths: three columns from about 1100 px, two columns from about 700 px, one column below that. Every field fills its cell (`min-width: 0`), labels never sit on top of the neighbouring field, and nothing overlaps at any width from a phone (about 390 px) up to a wide desktop.
* Date fields look like the other fields (same height, left-aligned text) and do not centre their text.
* Intro text and Closing text grow with their content, with no inner scrolling and no cut-off last line.
* Check the same grid on the other document screens that share it (quote list filters, the new-quote dialog from Part 4). One shared grid component, not a copy per screen.
* The repo has no real-browser test. Say plainly in tier 3 of the report which widths you checked by reading the CSS and which you saw rendered (none, unless you really did). Do not claim "no overlap" as tested.

**Payment terms.**

* Payment terms becomes a dropdown with three choices, and a free text field **always visible underneath**:
  1. "14 days net"
  2. "30 days net"
  3. "– blank –"
* The text field is for extra detail with 1 and 2 (for example "2 % discount within 7 days"), and for the whole wording when "blank" is chosen. When "blank" is chosen and the field is empty, the PDF prints no payment terms line, and the finalize checklist says "No payment terms on this quote." as a warning, not a block.
* The PDF prints the chosen wording first, then the free text on the next line. German and English wording for 14 and 30 days: write them in plain business language, put them in the same place the other default texts live, and list them in the report as [Guessing] for Mathias to check. Do not hard-code them in the PDF template.
* Stored as two columns on the document (the choice, and the free text), not one string. A migration moves existing quotes over: an existing non-empty payment-terms text becomes choice "blank" with that text in the free field, so nothing already written is lost or reworded. Never edit 0043; add a new migration.
* New quotes start with the choice found in Settings → Company if there is already a default payment-terms setting there, otherwise "blank". Do not add a new company setting in this prompt.
* Tests: choice and text saved and returned; PDF contains the right wording for each choice in both languages; blank with empty text prints no line; migration keeps an existing text; a finalized quote's stored terms do not change when defaults change.

## Tests (CLAUDE.md rules apply)

* Behavioural tests, each with a real-FAIL mutation line in the report. At least: the factor test from Part 0 (plus the rule that it compares to the budget total), delete with and without lines, shared tree order, add-at-end, every kind of move, picker copies and does not link, quote without a budget end to end, create-budget-from-quote round trip, preview vs editor vs PDF sums.
* Company scoping and isolation tests for every new endpoint. Missing permission gives 404.
* Reorder and drag logic tested at the level the repo can test (vitest/jsdom). If the repo already has a browser test setup, add one iPad-width test; if it does not, do not add one here, and say in the report that the layout was **not** seen in a real browser (honest tier-3 line).
* A migration only if needed (for example the budget link on a quote). Never edit 0043.
* Update the generated API types. Raise the CI floors to just under the new counts (17e).

## Order of work and commits

1. Part 0, own commit, report line at the top if the cause is in the budget.
2. Parts 1 and 2.
3. Part 3.
4. Part 4, then Part 5.
5. Parts 6 and 7.
6. Report, SCOPE D-rows, INDEX.

## What you must not do

* Do not change how a quote made from a budget is created, numbered or finalized, other than fixing the totals bug.
* Do not touch the cost side of any budget except to create new empty entries in Part 5.
* Do not add live links from a quote line to the catalog.
* Do not hide a wrong total by loosening a test.
