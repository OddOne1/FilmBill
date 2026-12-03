# 55 — M1: mail you can see (what was used, what was sent, why nothing came)

Read CLAUDE.md first (all rules apply: company scoping where it applies, migrations only, generated API types, behavioural tests with real-FAIL mutation lines, three-tier report, audit in the caller's transaction, no hard delete, 17c, 17e, missing permission → 404, B1.2 message rule).

**Why (diagnosed 2026-12-03 with Mathias, server logs and database read).** Login codes, reset codes, invites and test mails all go through `EmailService`, whose configuration is **database settings over environment** (`services/email_config.py::load_mail_config`, field by field). On the test server the saved settings were `smtp.office365.com:587 STARTTLS office@yon.studio` (saved 2026-12-01), so every mail left through Microsoft 365 and **Mailpit stayed empty**, while the admin screen said only "Using the settings saved here. Any field you leave empty falls back to the server environment." Nothing on any screen told him which server a mail would use or had used. Other findings:
- The test mail is sent synchronously and reports success when the **server accepts** the message. Login and reset codes are queued (`send_task_safe` → Celery `email_high` → `email_worker`); the API **always answers "Magic code sent"**, and `_dispatch_task` only logs a warning if queuing fails. The worker's log is the only record, and it says `sent` when the server accepts.
- A **password reset code is deliberately sent only to a verified backup address** (§200): without one, nothing is queued and the screen answers with the same neutral sentence as for an unknown account. This is by design and nothing tells anyone it happened.
Net effect: three different "nothing arrived" causes look identical. This prompt makes each one visible, without weakening the anti-enumeration rule on the public screens. Prompt 54 (document email) will reuse what is built here.

**Run order.** Small and independent of 42–53. It may run in parallel with anything except 54, which must come after it. If another build merged first: rebase, renumber your migration (next free number), regenerate API types, rerun CI.

## Step 0 — read first
`services/email_config.py`, `services/email_service.py`, `routers/email_settings.py` (GET, PUT, test), `tasks/email_tasks.py` (every task and what it returns), `tasks/celery_app.py` (`send_task_safe`, `_dispatch_task`), the auth routes that send mail (magic code, reset, backup-address code, invite, security notice, 2FA mail), the web email settings screen, the health/status page (P0b-3), and how admin-only screens and routes are guarded. Report every place a mail is sent, with its `kind`.

## 1. A mail log (instance level, admin only)
- Table `mail_log`: `id`, `created_at`, `kind` (`login_code | reset_code | backup_code | two_factor | invite | security_notice | test | other`, extend as you find kinds), `to_address`, `from_address`, `subject` **with any code replaced by `••••••`**, `status` (`queued | sent | failed | not_sent`), `transport` (`smtp host:port security` or `ses region`, **never credentials**), `detail` (the server's reply line or the exception text, truncated to 500 characters), `task_id`, `attempts`, `user_id` (nullable, the account concerned), `company_id` nullable. **Never store a body, a code or a link token.** Retention 90 days: a beat task prunes older rows (add it to the routed schedule, with the wiring test's rules).
- Written in **one place**: a small `record_mail(...)` helper called by the worker tasks (queued → sent/failed with the attempt count; a task that raises and retries updates the same row), by the test route, and by the API when queuing itself fails (`_dispatch_task`'s failure path must write a `failed` row with `detail = "could not be queued: <cause>"` as well as the warning).
- **`not_sent` rows with a reason**, for cases where the system decided not to send, written by the API at the moment of the decision: `reset_code` with detail `no verified backup address for this account`; `login_code` refused because magic-code sign-in is disabled instance-wide; rate-limited requests. These rows are visible **only in the admin log**, never in any public response.
- Admin-only routes (`GET /mail-log?kind=&status=&q=&limit=`, newest first, paged); a role without access gets 404. No write routes besides the internal helper. No delete route.

## 2. The admin screen tells the truth about configuration
On Settings → Email & SMTP:
- A read-only box **"In effect right now"** from `load_mail_config()`: provider, host, port, security, from address, user name (not password), and for **each field where it came from: "saved here" or "server default"**. The existing sentence "Any field you leave empty falls back…" stays but the box makes it concrete. If the effective host is not the server's environment default, a plain line says so: "These saved settings override the server's default (mailpit:1025)." 
- A button **Use server defaults** that clears the saved row's fields (confirm dialog naming what will be cleared; audit entry) so the environment applies again. After it, the box shows every field as "server default".
- **Send test** keeps working and its result becomes explicit: "Accepted by smtp.office365.com:587 (STARTTLS) as office@yon.studio for <address>. The mail server's reply: <reply line>. Accepted means the server took the message; it does not show that it arrived. See Recent mail below." Failure shows the provider's error text as today. The recipient field defaults to the signed-in admin's address.
- A section **Recent mail** (the log from part 1: time, kind, to, status, transport, detail), filters for status and kind, a refresh button, and a line for each `not_sent` with its reason in plain words. Empty state: "No mail yet."

## 3. Status page
On the existing status/health page: **Mail worker** (alive via a Celery ping, last seen), **Last mail** (time, kind, status, transport), **Last failure** (time, kind, detail) if any in the last 7 days, and the **effective SMTP host**. The status page already reports other services; follow its format. A worker that is down is shown as down; today nothing says.

## 4. The reset screens: say what is true without revealing accounts
Public wording only, identical for every address:
- On the reset request screen, under the form: "The reset code goes to your **verified backup address**. If you have not set one up, ask an administrator to reset your password." The neutral confirmation message stays word for word, so nothing about any account is revealed.
- For admins, in Admin → Users, a per-user note when a user **has no verified backup address**: "Password reset by email is not possible for this account (no verified backup address)." Use the existing admin escape hatch's wording and link to it. (Admin-only; it is the same fact the admin log shows.)

## 5. Do not weaken the security properties
No code, token or link ever enters the log, a response or a notification. Public routes still answer the same way for every address. The admin log is the only place that learns why a mail was not sent. `kind=reset_code` rows never reveal the backup address itself.

## Tests
- Worker success writes `queued → sent` with the server reply line in `detail` (fake transport); failure after retries writes `failed` with the exception text; queue failure from `_dispatch_task` writes `failed` ("could not be queued"); a retry updates the same row, attempts counted.
- **No secrets in the log (mutation, real FAIL):** search every `mail_log` column and every API response for the code, the token and the SMTP password after a login, a reset and a test mail; none present. Mutation: store the subject unredacted → the test fails.
- `not_sent` rows: reset with no verified backup address (detail as written); magic code refused by the 2FA policy; both visible in the admin route only. **The public response is byte-identical** for an existing account with no backup address, an account with one, and an unknown address (mutation: the response differs → test fails).
- Effective-config box equals `load_mail_config()` for: all from the database, all from the environment, mixed; per-field origin labels correct; **Use server defaults** clears exactly the mail fields (not other settings), is audited, and the next send uses the environment host (fake transport records the host).
- Test result text names host, port, security, from address and the server's reply; failure shows the provider's error.
- Prune task deletes rows older than 90 days and nothing else; it is routed to a consumed queue (the existing wiring test).
- Status page: worker down → shown as down (stub the ping); last failure shown for 7 days only.
- Permission rows: a non-admin gets 404 on the log, the effective-config box and Use server defaults. Isolation rows where `company_id` is set.
- **Mutations, a real FAIL line each:** a failed send recorded as `sent`; a queue failure not recorded; the reset-skip row missing; the public response leaking whether a backup address exists; the log route open to a non-admin.
- Web tests: the "in effect" box with origins, Use server defaults flow, test result wording, Recent mail with a `not_sent` row, the reset screen's new sentence, the admin user note.

## Not in this prompt
Document email (54, which must reuse `record_mail` and the log), bounce handling, delivery receipts from Microsoft 365 or SES (impossible without the provider's own tools; say in the report that the log shows hand-over to the mail server, not delivery, and that Microsoft 365's **message trace** is where delivery is checked), changing who receives reset codes, moving the test server back to Mailpit (the new button lets Mathias do it himself).

## Report
`docs/reports/M1-report.md`: the list of mail kinds found; every place a mail is sent and how each now writes the log; what the status page shows; migration number; D-rows (log never holds secrets; `not_sent` is admin-only; reset-screen wording); CI floors raised. Merge to main, push, report CI.
