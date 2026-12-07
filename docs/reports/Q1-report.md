# Q1 — the quote from a budget: report

**In short.** A quote can now be made from a budget's price side, changed
while it is a draft, finalized with the next gap-free number, and
downloaded as a PDF in German or English. The PDF puts the customer's
address in the window of a standard envelope (DIN 5008 Form B, still to
be checked on a real print). The download is always the stored file,
never a new render. A sent quote can be marked accepted (with an offer to
lock the budget), declined or withdrawn, and a new version keeps the same
number. Sending by email comes with prompt 54; the button is there,
switched off, and says so.

Commits: `955cf1e` (the build: prompt, API, PDF, web, tests) · closing
commit (SCOPE D222–D230, this report, INDEX, CI floors).

**Migration 0043** (`0043_documents_quotes`, after `0042_restaurant_bookings`).

## Step 0 — what was there

1. **SCOPE.** Read §5.1–5.6, §6, §7.1b, §8.1, the D-rows on documents,
   numbering, tax and parties, and §17 Q8–Q11. P2 was not built: there were
   no document tables, no finalize flow and no document PDF. **Where my
   build and SCOPE differ** (each recorded in a D-row):
   * §5.5's quote line is `draft → sent → accepted / declined / expired →
     converted`. A quote here is also `finalized` (numbered, not yet sent).
     `expired` and `superseded` are worked out when read, never stored.
     `converted` waits for the order confirmation (D222).
   * §5.5's "Download PDF finalizes if draft" is not built. Finalize is its
     own step, as the prompt describes, and a draft downloads as a
     watermarked draft PDF. The one-button group comes with sending (D226).
   * §5.5 calls the manual dispatch `sent_manually`. I used `marked_sent`,
     the word call sheets (C1) already use for the same thing (D226).
2. **The reference layout** (`docs/reference/invoice-layout-mathias-v1.png`).
   What I took from it:
   * the logo at the top right;
   * the sender's return line and the recipient's address on the left, in
     the envelope window;
   * a block on the right with number, date, valid until, customer number,
     project and contact;
   * a centred title (number + subject or job name), then the items table
     (name · description/serial · amount · days · price · discount · VAT ·
     sum) with a group row (bold, underlined, with its subtotal) above its
     lines;
   * serials as an italic row under the device. **Not taken:** the
     reference's *kit* level (a kit with its devices inside a group). The
     budget has no kits, so the quote has none; serials print as text
     when a line has them;
   * the totals at the right, with net, VAT per rate and gross;
   * a validity and payment block;
   * a three-column footer: company · legal · bank.
3. **What I reused:**
   * **Calculation:** the calc engine (`calculate`, `apply_vat`,
     `display_row_for_group`) and the budget's own engine input
     (`budget_service.engine_input`, baseline scope, extras excluded). So
     the quote and the budget are computed by the same code from the same
     input.
   * **Tax and numbering:** the tax engine (`tax_service.propose`) and the
     number-series service (`allocate_number` under the series row lock,
     `plan_number` for the preview, D45's out-of-order rule).
   * **PDF:** D1's design engine (fonts, theme, logo, sanitiser, the
     Gotenberg PDF service).
   * **Storage and history:** the call sheet's pattern for append-only
     history and stored PDFs.
4. **Footer fields that were missing.** The company had name, address,
   phone, email, website, legal form, VAT ID, tax number, register number,
   register court and bank accounts. Missing were the **managing
   directors** (the reference only says "Legal Information"; [Likely] a
   GmbH must show them on its business letters) and **how long a quote is valid**. Both
   are new company columns in 0043, on Settings → Company. The footer
   leaves out whatever is empty; the finalize checklist names the empty
   ones ("Your company's details are missing: … Add them in Settings →
   Company; the quote prints without them.").

## What was built

**API** (`routers/quotes.py`, `services/quote_service.py`,
`billing/documents/quote/`):
* Quotes: list (search, status, project, budget), the create options per
  project, create, detail, header edit.
* Lines, groups and adjustments: add, change and remove (soft).
* Refresh from budget: what will be lost, then the refresh itself after a
  confirmation.
* Output: preview HTML, the draft PDF, the finalize check, finalize, and
  the stored PDF.
* After finalizing: mark as sent, accept, decline, withdraw, new version.
* Document texts: list, set (empty = default), preview.
* No DELETE route exists.
* Permissions `quotes.view` and `quotes.edit` (D228).

**Web:**
* A Documents → Quotes entry in the sidebar, the quotes list, and a
  project **Quotes** tab.
* On the budget sheet: **Create quote** and "Quotes from this budget: …".
* The quote page has:
  * the header fields and the lines with a VAT choice per line (an
    override opens the yellow warning and asks for a reason);
  * totals and warnings, all from the server;
  * a sandboxed preview and the version and dispatch history;
  * the dialogs for finalize (with the Q8 confirmation), refresh,
    accept/decline (with the budget lock offer) and withdraw.
* Settings → Document texts.
* Every switched-off control says why.

## Numbers from the totals tests

The quote's net equals the budget's quote total to the cent. The budget
has no VAT, so the quote's VAT and gross come from the engine's VAT on
the sum of nets per code; the tests check gross = net + VAT.

| Budget | Budget net | Quote net | Quote gross |
|---|---|---|---|
| S1 example (crew discount, production fee, four groups) | 12517.20 | 12517.20 | 15020.64 |
| Nested groups, factor, line discounts, section surcharge, budget discount | 28729.78 | 28729.78 | 34475.74 |
| The same with an 8 % fee, locked | 31099.25 | 31099.25 | 37319.10 |
| Rounding golden case | 226.46 | 226.46 | 271.75 (VAT 45.29) |

Two more:
* **Per-line VAT versus VAT on the sum.** Three lines of €0.03 give net
  0.09, VAT **0.02** and gross 0.11. VAT per line would have been 0.03.
* **The rounding golden case**, worked by hand: Fuel 100.02, Catering
  126.43, Parking 0.01. Catering is the case that matters: its discount
  is taken from the unrounded amount, and rounding first would give 126.44.

## The envelope window

**Source:** Wikimedia Commons, *DIN_5008_Form_B.svg*, drawn after DIN
5008:2011. The German Wikipedia article gives "50 mm" for Form B, which is
the top of the information block, not of the address field; the drawing
separates the two.

**Positions used** (`billing/documents/quote/render.py`, `FORM_B`), all
from the page's top-left corner:

| Element | Position | Size |
|---|---|---|
| Address field (return line, then the address) | left 20 mm, top 45 mm | 85 × 45 mm |
| Information block | left 125 mm, top 50 mm | 75 mm wide; cut to 65 mm by the 20 mm right margin |
| Text | from 25 mm to 190 mm | — |

These are **[Likely]** in SCOPE (D229) until Mathias has put a real
print in a real window envelope.

## Decisions (SCOPE §16)

| Row | Decision |
|---|---|
| D222 | One `documents` table. A version is its own row with the same number. Superseded and expired are worked out, not stored. Withdrawn is a flag with a reason. |
| D223 | A quote is created from the primary or a locked budget and copies its price side. **Extras are not copied**, and the dialog says how many there are. Refresh from budget needs a confirmation. |
| D224 | Two view modes: Lines, or Groups only (§5.4's same-days rule). |
| D225 | Tax is proposed per line. An override needs a reason and is audited. A product is goods; every other kind is a service. |
| D226 | Finalize takes a gap-free number. **Q8:** an earlier date must be confirmed, and the confirmation is audited (`quote.backdated_confirmed`). Downloads return the stored bytes. Email is switched off until prompt 54. |
| D227 | **Mark accepted offers to lock the budget** and never forces it. Locking needs `budgets.edit`. |
| D228 | People who see budget prices can view quotes. Owner, admin and producer can change them. The accountant only reads them. Staff and crew-only members get 404. |
| D229 | A fixed DE/EN layout. Form B window [Likely]. Managing directors and quote validity were added to the company. |
| D230 | Intro and closing texts per type and language. The defaults are [Guessing] until Mathias has read them. |

## Found and fixed while testing

**Two clicks on Finalize.** A second Finalize click for the same draft
crashed on the database's version constraint. It should have been told
the quote was already finalized.

* **Cause:** the finalize code did lock the row. But the request had
  already loaded the draft, and the database session handed back that
  in-memory copy after the wait. The second click still saw "draft".
* **Fix:** the row is now read again when it is locked
  (`populate_existing`). **New version** had the same race and now uses
  the same lock.
* **Effect on data:** none. The constraint kept it safe, and the number
  was given back on rollback. What the person saw was a 500 instead of a
  sentence.
* **Found by:** this prompt's mutation of the lock. The existing
  concurrency test (eight different drafts) passed without the lock,
  because the series lock covers that case.

**The central isolation guard did not see `/quotes`.** The guard in
`test_company_isolation.py` only knows the path prefixes listed in it. It
caught the four quote routes under `/company` and `/projects` and missed
the 23 under `/quotes`. Those routes were still tested by Q1's own walk
in `test_quotes_api.py`, but the guard is the check that fails when a
route is added with no case.

* **Fix:** `/quotes` is now one of the guard's prefixes; B's draft quote is
  in the fixture; and all 27 routes have cases.
* **Two small extensions to the guard:**
  * path words that are not rows (`quote`, `de`, `intro` in the
    document-text route) are filled in as words;
  * a create whose **body** names B's row (`POST /quotes` with B's
    budget) must answer 404 like a path that names one.

## Verification

### Run and observed

* **API suite** (on an export of `955cf1e`, against the dev stack's
  Postgres and Redis and the real Gotenberg): **4490 passed, 31 skipped**
  (E-fixes: 4342 / 31). `-m realdb`: **2640 passed** (2509). Two tests that
  need the real object store errored locally, as in E-fixes: the local
  MinIO answers 403 to these credentials. CI starts its own MinIO.
* **Quote tests:** 49 in `test_quotes_api.py`, including 3 against the
  real Gotenberg (45 lines, with the header, "Seite x von y" and the
  footer on every page and the totals on one page; the English draft;
  the reverse-charge note in English). Plus `test_quote_labels.py` and
  `test_quote_migration.py`.
* **Web:** 1317 tests in 108 files (E-fixes: 1300 / 106); `tsc` clean; `next lint`
  shows only two warnings that were already there. `pnpm ci:web` (Linux,
  from HEAD): green (lint, typecheck, 1317 tests, build).
* **Migration 0043:** upgrade, `alembic check` (nothing to generate),
  downgrade to base, upgrade again.
* **Sample PDFs:** rendered through the real Gotenberg and looked at as
  images:
  * the window address with its return line;
  * the information block and the header repeated on every page;
  * the totals and the reverse-charge note;
  * the watermark and the three-column footer.
* **Mutations.** Each was put in by hand, gave the FAIL line below, and
  was then removed (checked by grep):

| Mutation | FAIL line |
|---|---|
| The line's cost copied into its description | `FAILED test_quotes_api.py::test_no_cost_figure_reaches_the_quote_the_page_or_the_snapshot - AssertionError: the cost side leaked into the detail: '4321.98'` |
| Download renders the quote again instead of reading the stored file | `FAILED test_quotes_api.py::test_the_download_is_the_stored_pdf_never_a_new_render - AssertionError: assert '3227494bbd4b...4392a3aaec86f' == '6927bc306869...057e3f2c3b3cf'` |
| `language_of` always returns German | `FAILED test_quotes_api.py::test_german_and_english_quotes_print_their_own_words_dates_and_money - AssertionError: assert ('Quote' in ' Angebot ENTWURF / DRAFT …` plus 5 FAIL lines in `test_quote_labels.py` (`'€ 1.234,56' == '€1,234.56'`, `'14.07.2026' == '14 July 2026'`, …) |
| Finalize without the row lock | `FAILED test_quotes_api.py::test_the_same_draft_finalized_twice_at_once_takes_one_number_and_the_other_is_told_why - AssertionError: [IntegrityError('(psycopg2.errors.UniqueViolation) duplicate key value violates unique constraint "uq_document_versions_document" …` |
| New version without the row lock | `FAILED test_quotes_api.py::test_new_version_clicked_twice_at_once_makes_one_draft_and_the_other_is_told_why - AssertionError: [IntegrityError('(psycopg2.errors.UniqueViolation) duplicate key value violates unique co…` |
| The quote lookup without its company filter | 16 FAIL lines in `test_company_isolation.py`, e.g. `FAILED …::test_naming_another_companys_row_while_correctly_scoped_is_404[POST /quotes/{quote_id}/lines] - AssertionError: POST /quotes/{quote_id}/lines reached a membership belonging to another company: 201` |
| The budget lookup on create without its company filter | `FAILED test_quotes_api.py::test_another_company_gets_404_on_every_quote_route - assert 201 == 404`. **Not** caught by the central isolation file: there `POST /quotes` names B's budget *and* B's customer, and the customer lookup alone returns the 404. The quote test sends our budget with the other company's own customer, so only the budget lookup can refuse it. |

### Statically checked only

* The generated API types (`pnpm gen:api`, additions only).
* The OpenAPI surface snapshot: 384 operations, 27 more.

### Not checked

* A real print in a real window envelope.
* A real browser and Safari: the screens were tested in vitest only.
* The server, and migration 0043 on the server's data.
* The default intro and closing texts: Mathias has not read them yet.

## CI floors

* API passed: **4212 → 4356** (4490 × 0.97, rounded up).
* `-m realdb`: **2434 → 2561** (2640 × 0.97, rounded up).

## Flagged

* The Form B positions are [Likely] until a real print is checked.
* The default texts are [Guessing].
* SCOPE's one-button "Finalize & …" group (§5.5) and email sending come
  with prompt 54.
* Q8 is still a question for the Steuerberater. Q1 only makes somebody
  confirm the earlier date and audits that confirmation.
