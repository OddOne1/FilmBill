# M1 — mail you can see

Prompt: [`docs/prompts/55-filmbill-M1-mail-visibility.md`](../prompts/55-filmbill-M1-mail-visibility.md).

**In short.** Every mail FilmBill sends — or decides not to send — now leaves
a row in an admin-only **Recent mail** list on Settings → Email & SMTP, with
the server it went through and what that server answered. The same screen
shows which mail settings are in effect and where each came from, a **Use
server defaults** button that puts the server's own settings (Mailpit on the
test server) back in charge, and whether the mail worker is running. The
password-reset request now gives exactly the same answer whatever the
address, and the admin log is the only place that says why nothing was sent.

Two things found on the way, both fixed: the reset request used to answer
differently for an account **with** a verified backup address (an account
leak), and every mail dispatched from the API went first to an unconfigured
Celery app pointing at `localhost` before a fallback rescued it.

---

## Mail kinds found (Step 0)

| Kind | Where it is sent from | Task |
|---|---|---|
| `login_code` | `POST /auth/send-magic-code` (purpose `login`) | `send_magic_code_email` |
| `reset_code` | `POST /auth/send-magic-code` (purpose `password_reset`) → the verified **backup** address only | `send_magic_code_email` |
| `two_factor` | `_send_2fa_email_code` (purposes `two_factor_challenge`, `two_factor`, `two_factor_reauth`, `two_factor_setup`): login challenge, email fallback, re-auth for 2FA changes, enrolment | `send_magic_code_email` |
| `backup_code` | `_send_backup_email_code` (propose / resend a backup address) | `send_backup_email_code_email` |
| `security_notice` | `_notify_both_addresses` (password changed, backup verified, 2FA off, backup codes regenerated) — one task per address | `send_security_notice_email` |
| `invite` | `POST /users/invite`, `services/invite_service.py` (company members) | `send_invite_email` |
| `test` | `POST /email-settings/test`, synchronous | — |
| `other` | fallback for anything unrecognised (prompt 54's document mail will add its own kind) | — |

`EmailService.send_comment_notification` / `send_mention_notification` /
`send_assignment_notification` / `send_approval_notification` /
`send_invite_email` (the service methods) are FreeFrame leftovers with **no
caller**; untouched.

## How each place now writes the log

All through one helper, `services/mail_log.record_mail` (own short session,
never raises — a log that cannot be written is a warning, never a lost code):

- **Dispatcher** (`tasks/celery_app._dispatch_task`): for a mail task it
  chooses the Celery task id itself, writes `queued` with it, then dispatches
  with that id. If the broker refuses (either branch), the same row becomes
  `failed` with `could not be queued: <cause>`, as well as the existing
  warning. Non-mail tasks are untouched (`.delay()` as before).
- **Worker** (each task in `tasks/email_tasks.py`): `_send_logged` sends and
  writes `sent` with the server's reply line, transport, from address,
  redacted subject and attempt count; `_log_failure` (in the task's `except`)
  writes `queued` + "attempt n failed, trying again: …" while retries remain
  and `failed` with the error on the last one. The row is found by task id,
  which a Celery retry keeps — one row per mail.
- **Test mail**: `sent`/`failed`, synchronously, with the admin as `user_id`.
- **Decisions not to send** (`routers/auth.send_magic_code`): `not_sent`
  with a reason — no verified backup address; no account with this address;
  magic-code sign-in turned off because two-factor is required; rate limit
  (via a new optional `on_refused` hook on `rate_limit`, used only here).

The SMTP reply line is captured by wrapping `data()` on the one connection,
so `smtplib.sendmail` itself (ESMTP options, refusal handling) is unchanged;
SES records its MessageId. `EmailService.deliver()` returns a `Delivery`
that is truthy when accepted, so `if not sent:` callers keep working.

**Never stored:** body, code, link token, credential. Subjects are stored
with the code (and any standalone six-digit run, but not a document number
like `RE-2026-000123`) replaced by `••••••`. A `reset_code` row shows the
backup address masked (`b•••@e•••.com`); a not-sent reset row shows the
login address that was typed.

**Accepted is not delivered.** The log shows hand-over to the mail server.
Whether Microsoft 365 then delivered it is only visible in **Microsoft 365's
message trace** (Exchange admin center → Mail flow → Message trace); FilmBill
cannot see bounces or delivery receipts (not in this prompt).

## Screens

- **Settings → Email & SMTP**: the existing sentence stays; below it **In
  effect right now** (every field, "saved here" / "server default", password
  only as set / not set, "These saved settings override the server's default
  (mailpit:1025)." when the saved host differs), **Use server defaults**
  (confirm names the saved fields; disabled with a reason when nothing is
  saved; audited), **Mail status**, the test box (recipient defaults to the
  signed-in admin; result sentence names server, security, sender, recipient
  and reply, and says accepted ≠ arrived), and **Recent mail** (status and
  kind filters, Refresh, "Not sent: <reason>.", "No mail yet.").
- **Mail status** (`GET /health/mail`): mail worker alive only if a worker
  answers `inspect().active_queues()` for `email_high` (not a bare ping —
  every worker answers that); when it last finished a mail; last mail (time,
  kind, status, transport); last failure of the last 7 days; server in
  effect. **Deviation:** the prompt says "on the existing status/health
  page" — the web app has none (only API `/health*` routes), so this sits in
  the Email & SMTP section.
- **Reset wording. Deviation:** there is no public "forgot password" screen;
  the reset-code flow is Settings → Profile → Change Password, for a
  signed-in person. The sentence is there, adapted to that screen: "The
  confirmation code goes to your verified backup address. If you have not
  set one up yet, add it under Password Reset Address below first." (the
  prompt's "ask an administrator to reset your password" would point at
  something that does not exist — admins cannot set another person's
  password). Their **own** missing backup address is named, since it is their
  account. The public `/auth/send-magic-code` answer is the neutral sentence
  for every reset request.
- **Admin → Users**: "Password reset by email is not possible for this
  account (no verified backup address)." under the address of every such
  account, next to the existing Clear Setup Block button.

## Routes (all superadmin; anyone else gets 404)

`GET /mail-log?kind=&status=&q=&limit=&offset=` · `GET /email-settings/effective` ·
`POST /email-settings/use-server-defaults` · `GET /health/mail`. No write or
delete route for the log. The two older routes (`GET/PATCH /email-settings`,
`POST /email-settings/test`) keep their 403.

## Migration

`0041_mail_log` — one table, indexes on created_at, kind, status, user_id,
company_id; unique task_id; FKs SET NULL. Down drops it. Retention: beat
entry `mail-log-prune`, daily, task `mail_log.prune` routed to `maintenance`
(pinned in `test_celery_wiring.py`).

## Found and fixed on the way

1. **The reset answer leaked whether an address had a verified backup
   address.** Unknown address and no-backup account: "If that email has an
   account, a code has been sent"; account with a backup address: "Magic code
   sent to your email". Now all three are byte-identical (test + mutation).
   `test_magic_code_closed_when_2fa_required.py` pinned the old sentence and
   was updated with the reason.
2. **Every mail dispatch first hit an unconfigured Celery app.**
   `shared_task` resolves through Celery's *thread-local* current app;
   `send_task_safe` dispatches from a new thread, where that is Celery's
   on-demand default app with no configuration (AMQP on localhost). It worked
   only because the connection error fell into `_dispatch_task`'s retry
   branch, which borrows FilmBill's producer. Fixed with
   `celery_app.set_default()`; pinned by a thread test. [Likely] this also
   cost each login code a failed connection attempt (kombu's retries) on the
   server before it was queued — not measured there.

## D-rows

D212 (the log never holds secrets; accepted ≠ delivered), D213 (`not_sent`
is admin-only; identical public answers; 404), D214 (reset-screen wording),
D215 (In effect, Use server defaults, test result, Mail status, Recent mail).

## Mutations (each a real FAIL line, run on its own copy)

| Mutation | Caught by |
|---|---|
| subject stored unredacted | `test_no_code_token_or_password_reaches_the_log_or_any_response` — `'…code: 482913' == '…code: ••••••'` |
| a failed send recorded as `sent` | `test_a_failure_after_every_retry_is_failed_with_the_error_on_one_row` — `'sent' == 'failed'` |
| a queue failure not recorded | `test_a_mail_that_could_not_be_queued_is_failed[any error]` — `('queued', …) != ('failed', …)` |
| the reset-skip row missing | `test_a_reset_without_a_verified_backup_address_is_logged_not_sent` — `[] == [('not_sent', …)]` |
| the public response leaking a backup address | `test_the_reset_answer_is_byte_identical_for_every_kind_of_address` — second answer "Magic code sent…" |
| the log routes open to a non-admin | `test_a_non_admin_gets_404[…]` ×3, `test_the_admin_log_is_the_only_place_that_says_why`, `test_a_company_owner_cannot_read_rows_about_their_own_company` — `200 == 404` |

## Verification

**Run & observed**
- API, full suite (dev-stack Postgres + Redis, no Gotenberg/MinIO): 4255
  passed, 31 skipped; 6 failed/errored only for want of Gotenberg or MinIO
  (PDF preview, page-break, real-store tests — CI starts both). `-m realdb`
  collects 2472 (UI3: 2448).
- `test_mail_log.py` 34 passed against real Postgres, real `EmailService`,
  real tasks run eagerly through the real dispatcher, a fake SMTP server at
  the `smtplib` names (records the host, answers `data()` with a real reply).
- Migration: `alembic upgrade head`, `alembic check` (no drift), downgrade to
  0040 and up again, `downgrade base` — on an empty database.
- Web: 1274 passed / 105 files (UI3: 1259 / 104), also via `pnpm ci:web`
  (Linux, node 20, clean export of HEAD: lint, typecheck, test, build); `tsc --noEmit` clean; `next lint` no new warnings.
- The six mutations above.

**Statically checked only**
- Generated API types (`openapi.json` → `types/api.gen.ts`) regenerated in
  this commit.

**Not checked**
- The server, a real browser, a real Microsoft 365 or SES send, a real Celery
  worker answering `inspect` (stubbed in tests; the call itself is Celery's).
- Gotenberg / MinIO tests (no such services reachable from the local run;
  CI runs them) — unrelated to M1.

## CI floors

Raised in the closing commit: passed **4101 → 4128** (4255 × 0.97), real
database **2375 → 2398** (2472 × 0.97).

## For Mathias

To send mail through Mailpit again on the test server: Settings → Email &
SMTP → **Use server defaults** → confirm. The box then shows every field as
"server default" and the host as the server's own. Prompt 54 (document mail)
must write through `record_mail` and add its own kind.
