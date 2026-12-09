# I2 — email an invoice and a credit note

**In plain words.** An invoice or credit note can now be emailed from its page the same way a quote is: one message, the stored PDF attached, a mail log entry, a list of emails on the document, and a failure that is never silent. The To and Cc fields show addresses as bubbles with a cross, the customer's contact already in as a bubble that can be removed. The company's wording for invoices and credit notes is edited next to the quote's in Settings → Company → Document texts. No database migration.

## What was built
* One email service for three document types (`quote_email_service.py`, `tasks/email_tasks.py`): wording, messages, audit actions (`invoice.emailed` …), the mail-log subject (`Invoice AR-…`) and the notification link are named for the type.
* `GET/POST /invoices/{id}/email-draft|send-email` and the same under `/credit-notes`; permission `invoices.edit`.
* Document texts per type: `quote`, `invoice`, `credit_note`, each with intro, closing, email subject, email text in German and English. An invoice email knows `{due_date}` and `{payment_request}` (the sentence the PDF carries, with or without the date).
* `AddressChips` in the composer (D261). The manual click-through list `docs/manual-test-checklist.md` was added.
* SCOPE D260, D261; D257 points to D260.

## Verification
**Run and observed**
* API suite against real Postgres and Redis: 4845 passed, 21 skipped, 1 failed (`POST /documents/preview/pdf`: needs Gotenberg, fails the same way without this change). `-m realdb`: 2976 collected.
* 17 new tests in `test_invoice_email.py` against a real SMTP socket server: attachment bytes equal the stored PDF, recipients and Bcc, status, dispatch, failure after retries with notification and link, changed PDF not sent, refusals, due-date wording, settings, isolation and permission rows. Isolation matrix extended by four routes.
* Mutation checks, each with a real FAIL line: audit action fixed to `quote.emailed`; log subject fixed to "Quote"; the changed-PDF message fixed to "quote".
* Web: 1424 tests in 115 files pass; `tsc` clean; `next lint` shows only warnings that were already there. New: invoice email tests (route, polling, reasons, credit note), bubbles (Enter, comma, blur, remove, typed text still sent), settings groups.
* Generated types and OpenAPI snapshot regenerated with Python 3.15.

**Statically checked only:** nothing was run in a real browser or against a real mail account (Microsoft 365).
**Not checked:** the screens in a browser or Safari; the PDF text of an invoice mail on a real inbox.

## Assumptions (please overrule)
* [Guessing] German and English default wording of the invoice and credit-note emails.
* [Guessing] Whoever may mark an invoice sent (`invoices.edit`) may email it.
* [Guessing] A credit note has no due date in its email.
* The "checkout" window (final document with Download, Print and Send) is **not** built; it is recorded in D261 as the next step.

CI floors 4669 → 4700 and 2844 → 2876.
