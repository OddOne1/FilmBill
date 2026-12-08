# Q3 — email a finalized quote: report

**In short.** A finalized quote can now be emailed from its page: one
message to the customer with the stored PDF attached, written from your
company's own wording and edited in a composer before anything goes out. The
"Finalize & …" choice is in the Finalize dialog. A mail that fails is never
silent: the quote's Emails list, the mail log and a notification all say so.

**Not opened in a real browser, and not sent through your real mail
server.** The message was received and read by a real SMTP server in the
tests (headers, recipients, the attachment byte for byte), but never through
Microsoft 365 and never shown in a real inbox. See "Verification".

## Assumptions I had to make (all marked [Guessing] in SCOPE)
1. **"Finalize & send" is two steps (D243).** Finalizing is complete on its
   own; the composer opens next and nothing is sent until you press Send.
   Reading SCOPE §5.5 literally ("finalizes if draft → composer") I did not
   send in the same click, because nobody would have read the wording of an
   email that already left.
2. **Sender identity (D244).** From address is the instance's mail setting;
   From name is the company's name; Reply-To is the person who sends. A
   per-company sender or SMTP login is not built.
3. **The email wording is mine (D245)**, German and English, in Settings →
   Company → Document texts. Please read both.
4. **Who may send:** the same people who may *Mark as sent* (`quotes.edit`:
   owner, admin, producer). An accountant can read a quote but not email it.
5. **The instance-level mail log shows "Quote AN-2026-0014", not what was
   typed (D248).** The admin of the whole installation can read recipients
   there; the wording and the PDF stay out.
6. **Limits:** 10 recipients, 15 MB of PDF, a second send needs "Send again",
   a 10-minute-old waiting mail stops blocking (D247). The numbers are mine.
7. **Customer addresses:** all email addresses on the customer (then on its
   parent organisation) are offered; the first — primary, "general" before
   "invoice" — is pre-filled. A quote goes to the person, not to accounts
   payable; change it in the box.

## What was built
* `EmailService.deliver_message`: Cc, Bcc, Reply-To, attachments, a
  Message-ID and Date, a refusal of any line break in a header value, SMTP
  and SES (raw message).
* `send_document_email` (queue `email_low`, same worker as every mail): reads
  the stored PDF, checks its SHA-256, sends, writes the mail log, a dispatch
  `emailed`, the audit and the status. Failure after the last retry:
  `failed` row, audit, a notification (new type `document`).
* `quote_email_service`, `GET /quotes/{id}/email-draft`,
  `POST /quotes/{id}/send-email` (202), `emails` and `email_pending` on the
  quote.
* Web: the composer, the Emails box (which refreshes itself every 3 s while
  a mail waits, for at most 5 minutes), the "After finalizing" choice, the
  email texts in Document texts.
* Migration **0045**: `mail_log.document_id`, `document_dispatches.recipients`,
  two new text kinds, notification type `document`. Up, check and down were
  run on a real database.

## Verification
**Run and observed**
* New API tests `test_quote_email.py`: 30, against real PostgreSQL and a
  **real SMTP server on a local socket**. They read the received message:
  To/Cc headers, Bcc only in the envelope, Reply-To, From name, umlauts, the
  attachment equal to the stored PDF and to its SHA-256; retry then one copy;
  refusal after every retry; changed PDF not sent and not retried;
  bookkeeping failure after acceptance does not send a second copy; queue
  failure; header injection (API and transport); SES raw message; isolation
  and permissions; the company's email texts.
* **Mutations, each a real FAIL line:** skip the hash check; attach other
  bytes; put Bcc in a header; drop the dispatch row; drop the in-flight
  guard; log the typed subject; mark the quote sent on failure; let a
  reader send. Web: drop the "Send again" gate; never stop polling; default
  to "write the email"; hide a failure's text.
* Web tests `quote-email.test.tsx`: 13.
* Migration 0045 upgrade, `alembic check`, downgrade, upgrade again.
* Full API suite in this sandbox (real PostgreSQL and Redis; **no Gotenberg,
  MinIO or Mailpit here**): 4595 passed, 19 skipped, 1 failed. The one
  failure is `POST /documents/preview/pdf` in the isolation file: it needs a
  real Gotenberg ("502, the PDF service did not answer") and Q3 does not
  touch it; CI starts a Gotenberg. Three guard tests failed on the first run
  and were fixed: the isolation file wants a case for each new route, the
  dependency check wants `socketserver` on its stdlib list, and the route
  snapshot wants the two new routes. Those three files pass now (1011
  tests).
* Web: 1381 passed in 111 files (Q2: 1363 in 110).
* **CI floors 4414 → 4443 and 2619 → 2645.** Q2's 4550 plus Q3's 30 is
  4580; 26 of the 30 are real-database tests. This sandbox's own count is
  not comparable with Q2's (different environment), so the floor is built
  from Q2's baseline, not from today's run.

**Statically checked only**
* `tsc --noEmit`, `next lint` (only warnings that were there before).
* The SES path against a stub client, not AWS.

**Not checked**
* Anything through Microsoft 365 or SES for real; an inbox; Safari.
* The page in a browser (the layout of the composer and the Emails box).
* Migration 0045 on the server's data.
* A real Gotenberg locally (the 4 tests that need one run in CI).

## Server note
The test server sends mail through whatever Settings → Email & SMTP says. If
that is Microsoft 365, **a quote emailed to a real customer address goes to
the real customer.** Try it first with your own address as the customer's
email.
