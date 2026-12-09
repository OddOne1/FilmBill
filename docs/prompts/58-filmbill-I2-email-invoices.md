# 58 — I2: email an invoice and a credit note

Written by Claude from the open items in `docs/reports/I1-report.md`, D257 and Mathias's answers of 2026-12-09 (a message the coordinator relayed in the project thread). All of CLAUDE.md applies.

**Why.** I1 left "Send via email" disabled on invoices and credit notes (D257). Q3 built the message, the worker, the mail log and the composer for quotes and said the invoice would reuse them. Mathias also asked that addresses in the composer be bubbles with a cross, preselected contact included, for every email the app sends.

## What
1. Q3's service, task and composer serve the three document types. The wording, the messages, the audit actions, the log subject and the notification link are named for the type. No second implementation.
2. Routes `GET …/email-draft` and `POST …/send-email` under `/invoices/{id}` and `/credit-notes/{id}`; `invoices.edit`; 404 for another company, a reader, the other type's id and a quote's route.
3. Company wording per type and language: Settings → Company → Document texts gets Invoices and Credit notes groups. An invoice's email has `{due_date}` and `{payment_request}`.
4. `AddressChips` replaces the To and Cc text boxes.

## Not in this prompt
The "checkout" window (final document, then Download, Print, Send) — recorded in D261; "Finalize & send" on invoices; call sheet, equipment list and rental list emails (they will use `AddressChips`).

## Tests
The real SMTP socket server of `test_quote_email.py`, for both types: attachment bytes equal the stored PDF; recipients; Bcc; status and dispatch; failure after retries (failed row, notification with the right link, status unchanged); hash mismatch not sent; refusals name the document; isolation and permission rows; wording and due date; settings. Web: composer on the right route, bubbles, polling, reasons.
