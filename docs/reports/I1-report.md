# I1 — invoices and credit notes, first slice: report

**In short.** FilmBill can now make an invoice from a finalized quote or from
nothing, number it `AR-…` without gaps when it is finalized, store its PDF (German
or English), record payments by hand, and correct it with a credit note
(`KR-…`) that mirrors the invoice to the cent. The quote editor you already use
edits all three. Sending by email is still off (prompt 54); partial and advance
invoices are the next slice.

Commits: `04435b0` (prompt 57, migration 0046, shared editing made type-aware)
· `441e1c3` (services, routes, PDF, web) · closing commit (this report, SCOPE,
INDEX, README, CI floors). SCOPE rows **D242–D250**.

**One migration:** `0046_invoices_credit_notes` (down revision `0045_quote_email`;
`alembic upgrade` and `alembic check` clean). Renumbered from 0045 when the
quote-emailing work (Q3, #22) merged first.

## What was built
* **API.** `/invoices` and `/credit-notes` (one router on two prefixes),
  `POST /quotes/{id}/invoice`, payments and voiding, credit note creation,
  copy as new draft, finalize check and finalize, preview, draft and stored PDF,
  mark sent. Permissions `invoices.view`, `invoices.edit`, `payments.record`.
* **Calc engine.** One rule added: a negative line with an amount discount mirrors
  the discount (fixture `credit-note-mirror.json`). No other money code was written.
* **PDF.** Same renderer as the quote with type-driven labels, a due date, "Bezug
  Angebot", the payment request sentence and, on a credit note, the correction
  block with the reason. A layout bug (the nine-row information block ran into the
  title) was found by rendering, and fixed.
* **Web.** Documents → Invoices (tabs Invoices and Credit notes), invoice and
  credit-note screens on the same lines editor, payments, credit-note dialog,
  finalize dialog with due date and the server's checklist, "Create invoice" and
  "Invoices from this quote" on the quote. Every disabled control says why.

## Verification
**Run and observed**
* API suite against the real Postgres and Redis: **4803 passed, 21 skipped,
  1 failed**. The failure is `POST /documents/preview/pdf` (502, no Gotenberg here); it
  is environmental and fails the same way without this change. `-m realdb`:
  2934 collected, about 2922 passing here.
* New API tests: 57 in `test_invoices_api.py` (55 run, 2 need Gotenberg), the
  isolation matrix now covers all `/invoices` and `/credit-notes` routes with B's
  invoice, B's credit note and B's payment, and the tag set.
* Web: **1403 tests in 112 files**, `tsc`, `next lint` (two warnings that were
  there before) and `next build` clean. Generated types and OpenAPI snapshot in sync
  after bringing the local venv to the pinned pydantic 2.13.5.
* **Mutation checks, each a real FAIL line:** credit-note quantities not negated
  (6 tests fail), over-credit check removed (`test_a_partial_credit_note_and_the_limit_on_what_is_left`),
  overpayment check removed (`test_payments_derive_the_state_and_never_exceed_what_is_open`),
  company scope removed from the invoice lookup (`test_another_companys_invoices_and_quotes_answer_404_on_every_route`
  and the isolation matrix cases for `/credit-notes/{doc_id}`).
* Invoice and credit-note previews rendered to PNG with Chromium and looked at.

**Statically checked only:** nothing was run on a real server; 0046's downgrade.

**Not checked:** the stored-PDF path against real Gotenberg (those tests skip
here and run in CI), the screens in a real browser or Safari, the migration on the
server's data, the web suite under `pnpm ci:web` (no Docker here).

## Assumptions (please overrule)
* Service date: first slice blocked a missing one; Mathias replaced that on 2026-12-09 with a default plus a confirmation (D258, migration 0047). Follow-up the same day: Mathias confirmed a quote inside a project takes the project's calendar window; order is the quote's own period, then the project window, then today (confirmed at finalize). [Guessing] A quote's explicit service period still wins over the project window.
* [Guessing] "Part paid", "Open" (finalized) and "Cancelled" (credited in full) as status wording.
* [Guessing] One draft credit note per invoice at a time.
* [Guessing] A payment may not be dated in the future.
* [Likely] A correction is credit note plus new invoice; Revise (r2 under one number) is not built for invoices.
* CI floors raised to 4659 and 2834 from local counts; the CI numbers may differ by the few Gotenberg tests that skip here.

## What is left (the rest of P2/P3)
Partial, advance and final invoices and billing plans; sending by email and the
"Finalize & …" group (prompt 54); Revise r2; EPC QR; e-invoice XML and PDF/A; dunning;
journal posting; the project's Invoices tab; company text templates for invoices in
Settings; the FilmBill v1 import (release gate R1).

## Follow-up, 2026-12-09: the service date
No invoice starts without a service date. Quote: its own period, else today. Free invoice: the project's calendar window (one day gives one date), else today. When FilmBill chose today, the finalize dialog asks the user to confirm it (D258). +11 API tests (65 pass in `test_invoices_api.py`, 2 need Gotenberg), +4 web tests (26 in the invoice folder); three mutation checks (confirmation gate removed, flag not cleared on typing, project window ignored) each gave real FAIL lines. CI floors 4669 / 2844 (previous counts plus the delta, not a fresh full run).
