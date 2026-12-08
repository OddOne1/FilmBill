# 54 — Q3: email a finalized quote (PDF attached), and the "Finalize & …" choice

Read CLAUDE.md first (all rules apply: company scoping + isolation tests, migrations only, generated API types, behavioural tests with real-FAIL mutation lines, three-tier report, audit in the caller's transaction, no hard delete, 17b a double is not the thing, 17c disabled controls say why, 17e raise CI floors, 17f messages name whose problem it is, missing permission → 404).

**Why.** Q1 shipped the quote with *Download PDF* and *Mark as sent* and left *Send via email* switched off "until prompt 54" (D226). SCOPE §5.5 decided one **"Finalize & …"** group: Finalize only · Download · **Send via email** · Mark as sent. M1 built the mail log and the visibility around it and said prompt 54 must reuse `record_mail`. This prompt connects the three: a finalized quote leaves the app as an email with its **stored PDF** attached, the attempt is in the mail log, the quote's own history says what happened, and a failed send is never silent (SCOPE §5.5b: FreeFrame swallowed mail errors for weeks once).

**Run order.** After M1 (55), Q1 (53) and Q2 (56), all merged. It touches `EmailService` (attachments, Cc/Bcc, Reply-To), `tasks/email_tasks.py`, `services/mail_log.py`, the quote router and the quote detail page. If another build merged first: rebase, renumber the migration (next free number), regenerate the API types, rerun CI.

## Step 0 — read first
`services/email_service.py` (`deliver`, `_send_via_smtp`, `_send_via_ses`, `Delivery`), `tasks/email_tasks.py` (`_send_logged`, `_log_failure`, retry rules), `tasks/celery_app.py` (`_dispatch_task`, `_mail_log_queued`, routing and the wiring test), `services/mail_log.py`, `models/document.py` (`DocumentDispatch` is append-only; `emailed` is already an allowed method), `services/quote_service.py` (`mark_sent`, `stored_pdf`, `_open`, `DEFAULT_TEXTS`, `fill_text`), `routers/quotes.py`, the web `quote-detail.tsx` and `quote-dialogs.tsx`, `settings/company/document-texts`, party contact points and `party_service.build_chain`. Report what you reused.

## 1. What is sent
- **One message** to the chosen *To* addresses, optional *Cc*, optional "send me a copy" (a Bcc to the signed-in person). The finalized quote's **stored PDF** is attached — the bytes written at finalize, hash-checked against `document_versions.pdf_sha256`, never a new render. A hash mismatch is not sent and is reported (the same sentence as the download's).
- From address = the instance's mail settings (per-company sender credentials are **not** built; say so). **From name = the company's name; Reply-To = the signed-in person's own address**, so a reply reaches a human and not the no-reply mailbox.
- Subject and body come from **company templates per language** (new kinds `email_subject` and `email_body` beside intro/closing in Settings → Company → Document texts, built-in German and English defaults marked [Guessing]), with the variables `{customer_name} {project_name} {number} {valid_until} {contact_name} {sender_name} {company_name}`. The composer shows them filled in and editable; what is sent is what the person saw. Plain text part and an HTML part built from the same text (escaped), no images, no tracking.
- Size guard: a PDF over **15 MB** is refused with a sentence that says to download it and use Mark as sent.
- Addresses are validated; a line break in any address or the subject is refused (header injection); at most 10 recipients in total.

## 2. The flow
- **Composer** ("Send via email…" on a finalized quote): To prefilled from the customer's email addresses (the party and, if it has none, its parents; every address on file is offered), Cc, subject, body, the attachment named (`AN-2026-014.pdf · 84 KB`), "Send me a copy", and the quote's earlier sends listed ("Already emailed to … on …"; a second send needs the box "Send again" ticked).
- **"Finalize & …"** on a draft: the Finalize dialog gains **After finalizing** — *Nothing more* (default), *Download the PDF*, *Send via email…*, and the existing *Mark as sent* stays a separate button. Finalize happens first and is complete on its own (number taken, PDF stored); the composer opens next. If the person closes the composer the quote simply stays finalized — nothing is sent without the composer being confirmed (a decision, D-row).
- Sending is **queued** (`email_low`, the existing worker) and answered at once ("Queued"); the page refreshes itself until the mail is `sent` or `failed`. The quote shows an **Emails** list: time, who sent it, To, status, and, for a failure, the server's error in plain words.
- Permissions: the same people who may mark a quote sent (`quotes.edit`). No new key. A missing permission is 404.

## 3. After the server accepts / after the last retry fails
- **Accepted:** mail log `sent` (the server's reply line), a dispatch entry `emailed` (recipients, version, SHA-256, user), the quote goes `finalized → sent` (`sent_at` set; accepted/declined stay), audit `quote.emailed`. Wording everywhere: **accepted by the mail server, not delivered** — the log shows hand-over; Microsoft 365's message trace is where delivery is checked.
- **Failed after retries:** mail log `failed` with the error, audit `quote.email_failed`, **a notification to the person who sent it** with a link to the quote. No dispatch entry (nothing was sent), the quote's status is unchanged.
- **Could not be queued** (broker down): the dispatcher already writes `failed`; the quote's Emails list shows it too.
- A second send while one is still queued is refused ("An email for this quote is already waiting to go out.").

## 4. The mail log
New kind `document`; new column `mail_log.document_id` (nullable, SET NULL) so a quote can list its own mail without reading the instance log. The admin log keeps its rules: no body, no PDF, no password. The logged **subject is "Quote AN-2026-014"**, not what the person typed (the log is instance-level and a company's wording is not the instance admin's business); recipients are logged (that is what "did it go to the right address" needs).

## Tests (behaviour; real FAIL on every mutation)
- The **received message** (a real SMTP socket server in the test, not only the fake): attachment bytes equal the stored PDF; To/Cc headers right, **Bcc not in any header but a recipient**; Reply-To, From name; umlauts in subject and body survive.
- Worker success → one `sent` row with `document_id`, a dispatch `emailed`, status `sent`, audit; failure after retries → `failed` row, notification, **no** dispatch, status unchanged; a retry keeps one row.
- A PDF that no longer matches its hash is **not sent**. Mutation: skip the check → the test fails.
- Refusals: draft, withdrawn, superseded, over-size, no recipient, bad address, line break in the subject, 11 recipients, second send while queued; each a message that names the quote.
- Isolation and permission rows: another company's quote 404 on the draft, send and list; a producer may, an accountant (view only) may not.
- Template kinds: editing the email text changes the next composer; the variables fill; an unknown brace prints as typed.
- Celery wiring: the task routes to a consumed queue.
- Web: composer prefill, validation messages, "Send again" gate, the Finalize dialog's After-finalizing choice (send opens the composer, download downloads), Emails list states incl. a failure, polling stops when settled, every disabled control says why.

## Not in this prompt
Per-company SMTP credentials or sender identity, BCC-to-company setting, bounce handling and delivery receipts (impossible without the provider), reminders, attaching other files, the invoice (it will reuse this), e-invoice XML, inbound mail.

## Report
`docs/reports/Q3-report.md`: what was reused; the numbered assumptions (marked as such); D-rows; migration number; the verification tiers; CI floors raised. Merge to main, push, report CI, give the server update steps.
