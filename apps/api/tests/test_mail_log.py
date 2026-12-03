"""M1 — mail you can see: the mail log, the configuration in effect, the
status of the mail worker, and the reset answer that says nothing.

Real Postgres throughout (`pg_db` / `pg_client`): the log is written by its
own session (`record_mail` opens one), and a MagicMock session would accept
every write and prove nothing about what is stored (CLAUDE.md 17b).

The SMTP server is the one thing replaced, by `FakeSMTP` below — at the
`smtplib` names `services/email_service.py` uses, so the real `EmailService`,
the real reply capture, the real tasks and the real dispatcher all run. The
fake records the host it was opened against, which is how "the next send
uses the environment host" is checked, and answers `data()` with a real
reply line, which is what the log must show.
"""

import smtplib
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.email_settings import EmailSettings
from apps.api.models.mail_log import MailLog
from apps.api.models.site_settings import SiteSettings
from apps.api.services import mail_log as mail_log_service
from apps.api.services.email_config import resolve_mail_config
from apps.api.services.mail_log import (
    CODE_MASK,
    REASON_MAGIC_CODE_DISABLED,
    REASON_NO_BACKUP_ADDRESS,
    mask_address,
    record_mail,
)
from apps.api.services.secrets_service import encrypt_secret

from .company_factories import auth_headers, grant, make_company, make_superadmin, make_user

SERVER_REPLY = (250, b"2.0.0 Ok: queued as 4F2A9C")
SERVER_REPLY_TEXT = "250 2.0.0 Ok: queued as 4F2A9C"
SMTP_SECRET = "hunter2-the-smtp-secret"
LOGIN_CODE = "482913"
RESET_CODE = "731406"
INVITE_TOKEN = "inv-tok-9f8e7d6c5b4a39281706"


# ─── the fake mail server ──────────────────────────────────────────────────


class FakeSMTP:
    """Stands in for `smtplib.SMTP` / `SMTP_SSL`. Class-level state, reset by
    the `smtp` fixture."""

    opened = []  # (host, port)
    delivered = []  # (from, to, message)
    fail_with = None  # an exception sendmail raises, or a list of them
    login_error = None

    def __init__(self, host, port):
        FakeSMTP.opened.append((host, port))

    def starttls(self):
        pass

    def login(self, user, password):
        if FakeSMTP.login_error is not None:
            raise FakeSMTP.login_error

    def data(self, message):
        return SERVER_REPLY

    def sendmail(self, from_addr, to_addrs, message):
        failure = FakeSMTP.fail_with
        if isinstance(failure, list):
            failure = failure.pop(0) if failure else None
        if failure is not None:
            raise failure
        # What the real sendmail does after MAIL and RCPT: data(), whose
        # reply it throws away. EmailService has to catch it on the way.
        self.data(message)
        FakeSMTP.delivered.append((from_addr, to_addrs, message))

    def quit(self):
        pass


@pytest.fixture
def smtp():
    FakeSMTP.opened = []
    FakeSMTP.delivered = []
    FakeSMTP.fail_with = None
    FakeSMTP.login_error = None
    with patch("apps.api.services.email_service.smtplib.SMTP", FakeSMTP), patch(
        "apps.api.services.email_service.smtplib.SMTP_SSL", FakeSMTP
    ):
        yield FakeSMTP


ENV_MAIL = dict(
    mail_provider="smtp",
    mail_from_address="noreply@filmbill.test",
    mail_from_name="FilmBill",
    aws_mail_access_key_id=None,
    aws_mail_secret_access_key=None,
    aws_mail_region="eu-central-1",
    smtp_host="mailpit",
    smtp_port=1025,
    smtp_user=None,
    smtp_password=None,
    smtp_use_tls=False,
    smtp_security="none",
)


@pytest.fixture
def env_mail():
    """The server environment's mail settings: Mailpit, like the dev stack."""
    fake = SimpleNamespace(**ENV_MAIL)
    with patch("apps.api.services.email_config.settings", fake):
        yield fake


@contextmanager
def eager_celery():
    """Tasks dispatched by the REAL `_dispatch_task` run in this process.

    `task_always_eager` turns `apply_async(task_id=…)` into `apply(task_id=…)`,
    so the dispatcher's pre-chosen id, the worker's update and Celery's own
    retry chain all happen as they would across processes.
    """
    from apps.api.tasks.celery_app import celery_app

    previous = celery_app.conf.task_always_eager
    celery_app.conf.task_always_eager = True
    try:
        yield
    finally:
        celery_app.conf.task_always_eager = previous


def _inline_send_task_safe(task, *args, **kwargs):
    """`send_task_safe` without its thread: the real `_dispatch_task`, now."""
    from apps.api.tasks.celery_app import _dispatch_task

    _dispatch_task(task, args, kwargs)


def _rows(pg_db, **filters):
    pg_db.expire_all()
    query = pg_db.query(MailLog)
    for key, value in filters.items():
        query = query.filter(getattr(MailLog, key) == value)
    return query.order_by(MailLog.created_at, MailLog.id).all()


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    root = make_superadmin(pg_db)
    member = make_user(pg_db, "member@example.com")
    company = make_company(pg_db, "YON Studio OG")
    owner = make_user(pg_db, "owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    pg_db.commit()
    return SimpleNamespace(root=root, member=member, owner=owner, company=company)


# ─── 1. the worker writes queued → sent / failed ───────────────────────────


def _invite_args(to="new@example.com"):
    return (to, "Root Admin", "YON Studio", f"https://filmbill.test/invite/{INVITE_TOKEN}")


def test_a_worker_send_turns_the_queued_row_into_sent_with_the_server_reply(pg_db, world, smtp, env_mail):
    from apps.api.tasks.email_tasks import send_invite_email

    with eager_celery():
        _inline_send_task_safe(send_invite_email, *_invite_args())

    rows = _rows(pg_db, kind="invite")
    assert len(rows) == 1
    row = rows[0]
    assert row.status == "sent"
    assert row.detail == SERVER_REPLY_TEXT
    assert row.transport == "smtp mailpit:1025 none"
    assert row.from_address == "noreply@filmbill.test"
    assert row.to_address == "new@example.com"
    assert row.attempts == 1
    assert row.task_id  # chosen by the dispatcher, kept by the worker
    assert smtp.opened == [("mailpit", 1025)]


def test_the_dispatcher_writes_queued_before_the_broker_sees_the_task(pg_db, world):
    """The row exists, `queued`, under the very id the task is sent with."""
    from apps.api.tasks.celery_app import _dispatch_task
    from apps.api.tasks.email_tasks import send_invite_email

    seen = {}

    def _apply_async(*, args, kwargs, task_id, **options):
        seen["task_id"] = task_id
        seen["rows"] = [(r.status, r.task_id) for r in _rows(pg_db, kind="invite")]

    with patch.object(send_invite_email, "apply_async", side_effect=_apply_async):
        _dispatch_task(send_invite_email, _invite_args(), {})

    assert seen["rows"] == [("queued", seen["task_id"])]


def test_a_failure_after_every_retry_is_failed_with_the_error_on_one_row(pg_db, world, smtp, env_mail):
    from apps.api.tasks.email_tasks import send_invite_email

    smtp.fail_with = smtplib.SMTPDataError(554, b"5.7.1 Relay access denied")
    with eager_celery():
        _inline_send_task_safe(send_invite_email, *_invite_args())

    rows = _rows(pg_db, kind="invite")
    assert len(rows) == 1, "a retry must update the task's own row, not add one"
    row = rows[0]
    assert row.status == "failed"
    assert "5.7.1 Relay access denied" in row.detail
    assert row.attempts == send_invite_email.max_retries + 1
    assert row.transport == "smtp mailpit:1025 none"


def test_a_retry_that_succeeds_counts_its_attempts_on_the_same_row(pg_db, world, smtp, env_mail):
    from apps.api.tasks.email_tasks import send_invite_email

    smtp.fail_with = [smtplib.SMTPServerDisconnected("Connection unexpectedly closed")]
    with eager_celery():
        _inline_send_task_safe(send_invite_email, *_invite_args())

    rows = _rows(pg_db, kind="invite")
    assert len(rows) == 1
    assert rows[0].status == "sent"
    assert rows[0].attempts == 2
    assert rows[0].detail == SERVER_REPLY_TEXT


class _BrokenTask:
    """A mail task whose broker is gone. Named like the real one, so the
    dispatcher treats it as mail."""

    name = "apps.api.tasks.email_tasks.send_invite_email"

    def __init__(self, error):
        self.error = error

    def apply_async(self, *args, **kwargs):
        raise self.error

    def delay(self, *args, **kwargs):
        raise self.error


@pytest.mark.parametrize(
    "error",
    [RuntimeError("broker said no"), ConnectionError("broker said no")],
    ids=["any error", "connection error after the retry"],
)
def test_a_mail_that_could_not_be_queued_is_failed(pg_db, world, error):
    from apps.api.tasks.celery_app import _dispatch_task

    _dispatch_task(_BrokenTask(error), _invite_args("lost@example.com"), {})

    rows = _rows(pg_db, kind="invite")
    assert [(r.status, r.to_address) for r in rows] == [("failed", "lost@example.com")]
    assert rows[0].detail == "could not be queued: broker said no"


def test_a_task_that_is_not_mail_writes_nothing(pg_db, world):
    from apps.api.tasks.celery_app import _dispatch_task

    class _Other:
        name = "tax_id_checks.run_due"
        called = False

        def delay(self, *a, **k):
            _Other.called = True

    _dispatch_task(_Other(), (), {})
    assert _Other.called
    assert _rows(pg_db) == []


# ─── 2. no secrets anywhere ────────────────────────────────────────────────


def _every_value(row) -> str:
    return " | ".join(str(getattr(row, c.name)) for c in MailLog.__table__.columns)


def test_no_code_token_or_password_reaches_the_log_or_any_response(pg_client, pg_db, world, smtp, env_mail):
    """After a login code, a reset code, an invite and a test mail: none of
    the code, the reset code, the invite token or the SMTP password is in
    any column of any row, nor in any response the admin screens read.

    Positive markers too, so an empty log cannot pass: every mail is there,
    the login subject shows the mask where its code was, and the reset row
    names the masked backup address.
    """
    from apps.api.tasks.email_tasks import send_invite_email

    # Saved settings with a password, so a send really uses one.
    pg_db.add(EmailSettings(smtp_user="mailer", smtp_password_encrypted=encrypt_secret(SMTP_SECRET)))
    pg_db.commit()
    member = world.member
    admin_headers = auth_headers(world.root)

    responses = []
    with eager_celery(), patch("apps.api.routers.auth.send_task_safe", _inline_send_task_safe), patch(
        "apps.api.routers.auth.generate_magic_code", return_value=LOGIN_CODE
    ), patch("apps.api.routers.auth.store_magic_code"), patch(
        "apps.api.routers.auth.generate_password_reset_code", return_value=RESET_CODE
    ), patch("apps.api.routers.auth.store_password_reset_code"):
        responses.append(pg_client.post("/auth/send-magic-code", json={"email": member.email}))
        responses.append(
            pg_client.post("/auth/send-magic-code", json={"email": member.email, "purpose": "password_reset"})
        )
        _inline_send_task_safe(send_invite_email, *_invite_args())
    responses.append(pg_client.post("/email-settings/test", json={"to_email": "root@example.com"}, headers=admin_headers))
    responses.append(pg_client.get("/mail-log", headers=admin_headers))
    responses.append(pg_client.get("/health/mail", headers=admin_headers))
    responses.append(pg_client.get("/email-settings/effective", headers=admin_headers))
    assert all(r.status_code == 200 for r in responses), [(r.status_code, r.text[:200]) for r in responses]

    rows = _rows(pg_db)
    assert sorted(r.kind for r in rows) == ["invite", "login_code", "reset_code", "test"]
    assert all(r.status == "sent" for r in rows), [(r.kind, r.status, r.detail) for r in rows]
    login = next(r for r in rows if r.kind == "login_code")
    assert login.subject == f"Your FilmBill login code: {CODE_MASK}"
    reset = next(r for r in rows if r.kind == "reset_code")
    assert reset.to_address == mask_address(member.backup_email)
    # The mail really did carry the code, so its absence from the log is
    # redaction and not an empty message.
    assert any(LOGIN_CODE in m for _, _, m in smtp.delivered)

    secrets = (LOGIN_CODE, RESET_CODE, INVITE_TOKEN, SMTP_SECRET, member.backup_email)
    for row in rows:
        stored = _every_value(row)
        for secret in secrets:
            assert secret not in stored, f"{secret!r} stored in the {row.kind} row: {stored}"
    for response in responses:
        for secret in secrets:
            assert secret not in response.text, f"{secret!r} in a response: {response.text[:300]}"


def test_a_subject_is_stored_with_its_code_masked():
    assert mail_log_service.redact_subject("Password reset code: 731406", "731406") == (
        f"Password reset code: {CODE_MASK}"
    )
    # The backstop: a code nobody passed in is still masked …
    assert mail_log_service.redact_subject("Your code: 123456") == f"Your code: {CODE_MASK}"
    # … but a document number is not a code.
    assert mail_log_service.redact_subject("Invoice RE-2026-000123") == "Invoice RE-2026-000123"


# ─── 3. not_sent, and the public answer that says nothing ──────────────────


def _reset(pg_client, email):
    with patch("apps.api.routers.auth.send_task_safe"), patch("apps.api.routers.auth.store_password_reset_code"):
        return pg_client.post("/auth/send-magic-code", json={"email": email, "purpose": "password_reset"})


def test_a_reset_without_a_verified_backup_address_is_logged_not_sent(pg_client, pg_db, world):
    member = world.member
    member.backup_email_verified_at = None
    pg_db.commit()

    response = _reset(pg_client, member.email)
    assert response.status_code == 200

    rows = _rows(pg_db, kind="reset_code")
    assert [(r.status, r.detail, r.to_address, r.user_id) for r in rows] == [
        ("not_sent", REASON_NO_BACKUP_ADDRESS, member.email, member.id)
    ]
    # Never the backup address itself, even unverified.
    assert member.backup_email not in _every_value(rows[0])
    # And the admin route shows it.
    listed = pg_client.get("/mail-log", params={"status": "not_sent"}, headers=auth_headers(world.root)).json()
    assert [i["detail"] for i in listed["items"]] == [REASON_NO_BACKUP_ADDRESS]


def test_a_magic_code_refused_by_the_two_factor_policy_is_logged_not_sent(pg_client, pg_db, world):
    site = pg_db.query(SiteSettings).first()
    site.require_2fa = True
    pg_db.commit()

    with patch("apps.api.routers.auth.send_task_safe") as sent:
        response = pg_client.post("/auth/send-magic-code", json={"email": world.member.email})
    assert response.status_code == 403
    assert not sent.called

    rows = _rows(pg_db, kind="login_code")
    assert [(r.status, r.detail) for r in rows] == [("not_sent", REASON_MAGIC_CODE_DISABLED)]
    listed = pg_client.get("/mail-log", params={"kind": "login_code"}, headers=auth_headers(world.root)).json()
    assert listed["total"] == 1


def test_the_reset_answer_is_byte_identical_for_every_kind_of_address(pg_client, pg_db, world):
    """No backup address, a verified one, no account at all: one answer.

    Compared byte for byte with the echoed address replaced — the response
    repeats the address it was given, which reveals nothing.
    """
    without = make_user(pg_db, "without@example.com")
    without.backup_email_verified_at = None
    pg_db.commit()
    with_backup = world.member

    answers = []
    for email in (without.email, with_backup.email, "nobody@example.com"):
        response = _reset(pg_client, email)
        answers.append((response.status_code, response.content.replace(email.encode(), b"<address>")))

    assert answers[0] == answers[1] == answers[2], answers
    assert b"If that email has an account, a code has been sent" in answers[0][1]


def test_the_admin_log_is_the_only_place_that_says_why(pg_client, pg_db, world):
    """The member's own request gets the neutral answer; the reason is in
    the log, and the log is closed to them."""
    member = world.member
    member.backup_email_verified_at = None
    pg_db.commit()
    response = _reset(pg_client, member.email)
    assert REASON_NO_BACKUP_ADDRESS not in response.text
    # Another non-admin: this one is held at the account gate, which would
    # answer 403 for a reason of its own.
    assert pg_client.get("/mail-log", headers=auth_headers(world.owner)).status_code == 404


# ─── 4. the configuration in effect ────────────────────────────────────────


def _row(**over):
    fields = {c.name: None for c in EmailSettings.__table__.columns}
    fields.update(over)
    return SimpleNamespace(**fields)


def _by_field(effective):
    return {f.field: f for f in effective.fields}


@pytest.mark.parametrize(
    "row,expected_origin",
    [
        (None, "server_default"),
        (_row(), "server_default"),
        (
            _row(
                mail_provider="smtp",
                mail_from_address="office@yon.studio",
                mail_from_name="YON",
                smtp_host="smtp.office365.com",
                smtp_port=587,
                smtp_user="office@yon.studio",
                smtp_security="starttls",
            ),
            "saved",
        ),
    ],
    ids=["no row", "empty row", "all saved"],
)
def test_the_box_equals_load_mail_config_with_origins(env_mail, row, expected_origin):
    from apps.api.routers.email_settings import mail_config_in_effect

    effective = mail_config_in_effect(row)
    resolved = resolve_mail_config(row)
    fields = _by_field(effective)

    assert fields["provider"].value == resolved.provider
    assert fields["smtp_host"].value == resolved.smtp_host
    assert fields["smtp_port"].value == str(resolved.smtp_port)
    assert fields["smtp_user"].value == resolved.smtp_user
    assert fields["from_address"].value == resolved.from_address
    assert fields["from_name"].value == resolved.from_name
    for name in ("provider", "smtp_host", "smtp_port", "smtp_security", "smtp_user", "from_address", "from_name"):
        assert fields[name].origin == expected_origin, name
    assert effective.transport == mail_log_service.transport_label(resolved)


def test_a_mixed_configuration_labels_each_field(env_mail):
    from apps.api.routers.email_settings import mail_config_in_effect

    row = _row(smtp_host="smtp.office365.com", smtp_port=587, smtp_password_encrypted=encrypt_secret(SMTP_SECRET))
    effective = mail_config_in_effect(row)
    fields = _by_field(effective)

    assert (fields["smtp_host"].value, fields["smtp_host"].origin) == ("smtp.office365.com", "saved")
    assert (fields["smtp_port"].value, fields["smtp_port"].origin) == ("587", "saved")
    assert (fields["smtp_password"].value, fields["smtp_password"].origin) == ("set", "saved")
    assert (fields["from_address"].value, fields["from_address"].origin) == ("noreply@filmbill.test", "server_default")
    assert (fields["smtp_security"].value, fields["smtp_security"].origin) == ("no encryption", "server_default")
    assert effective.overrides_server_default is True
    assert effective.override_note == "These saved settings override the server's default (mailpit:1025)."
    assert SMTP_SECRET not in effective.model_dump_json()


def test_settings_that_only_change_the_sender_do_not_claim_to_override_the_server(env_mail):
    from apps.api.routers.email_settings import mail_config_in_effect

    effective = mail_config_in_effect(_row(mail_from_address="office@yon.studio"))
    assert effective.overrides_server_default is False
    assert effective.override_note is None


def test_use_server_defaults_clears_exactly_the_mail_fields_and_is_audited(pg_client, pg_db, world, smtp, env_mail):
    from apps.api.services.email_service import EmailService

    pg_db.add(
        EmailSettings(
            mail_provider="smtp",
            mail_from_address="office@yon.studio",
            mail_from_name="YON",
            smtp_host="smtp.office365.com",
            smtp_port=587,
            smtp_user="office@yon.studio",
            smtp_password_encrypted=encrypt_secret(SMTP_SECRET),
            smtp_use_tls=True,
            smtp_security="starttls",
            aws_mail_region="eu-west-1",
        )
    )
    pg_db.commit()
    EmailService().deliver("a@example.com", "before", "<p>x</p>")
    assert smtp.opened[-1] == ("smtp.office365.com", 587)

    response = pg_client.post("/email-settings/use-server-defaults", headers=auth_headers(world.root))
    assert response.status_code == 200, response.text
    body = response.json()
    assert {f["origin"] for f in body["fields"]} == {"server_default"}
    assert body["override_note"] is None

    pg_db.expire_all()
    row = pg_db.query(EmailSettings).one()
    cleared = (
        "mail_provider mail_from_address mail_from_name aws_mail_access_key_id "
        "aws_mail_secret_access_key_encrypted aws_mail_region smtp_host smtp_port smtp_user "
        "smtp_password_encrypted smtp_use_tls smtp_security"
    ).split()
    assert {c: getattr(row, c) for c in cleared} == {c: None for c in cleared}
    # Not other settings: the site's own row is untouched.
    assert pg_db.query(SiteSettings).one().org_name == "YON Studio"

    events = pg_db.query(AuditEvent).filter(AuditEvent.action == "email_settings_reset_to_server_defaults").all()
    assert len(events) == 1
    assert events[0].user_id == world.root.id
    assert SMTP_SECRET not in str(events[0].changes)

    EmailService().deliver("a@example.com", "after", "<p>x</p>")
    assert smtp.opened[-1] == ("mailpit", 1025)


# ─── 5. the test mail says what happened ───────────────────────────────────


def test_the_test_result_names_server_sender_recipient_and_reply(pg_client, pg_db, world, smtp, env_mail):
    response = pg_client.post(
        "/email-settings/test", json={"to_email": "root@example.com"}, headers=auth_headers(world.root)
    )
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["detail"] == (
        "Accepted by mailpit:1025 (no encryption) as noreply@filmbill.test for root@example.com. "
        f"The mail server's reply: {SERVER_REPLY_TEXT}. "
        "Accepted means the server took the message; it does not show that it arrived. "
        "See Recent mail below."
    )
    rows = _rows(pg_db, kind="test")
    assert [(r.status, r.detail, r.user_id) for r in rows] == [("sent", SERVER_REPLY_TEXT, world.root.id)]


def test_a_refused_test_mail_shows_the_providers_error(pg_client, pg_db, world, smtp, env_mail):
    pg_db.add(EmailSettings(smtp_host="smtp.office365.com", smtp_port=587, smtp_security="starttls",
                            smtp_user="office@yon.studio", smtp_password_encrypted=encrypt_secret("wrong")))
    pg_db.commit()
    smtp.login_error = smtplib.SMTPAuthenticationError(535, b"5.7.3 Authentication unsuccessful")

    body = pg_client.post(
        "/email-settings/test", json={"to_email": "root@example.com"}, headers=auth_headers(world.root)
    ).json()
    assert body["success"] is False
    assert body["detail"].startswith("smtp.office365.com:587 (STARTTLS) did not accept the test email: ")
    assert "5.7.3 Authentication unsuccessful" in body["detail"]
    rows = _rows(pg_db, kind="test")
    assert rows[0].status == "failed" and "5.7.3 Authentication unsuccessful" in rows[0].detail


# ─── 6. retention ──────────────────────────────────────────────────────────


def test_prune_deletes_rows_older_than_90_days_and_nothing_else(pg_db, world):
    from apps.api.tasks.email_tasks import prune_mail_log

    now = datetime.now(timezone.utc)
    for days, kind in ((91, "invite"), (89, "login_code"), (1, "test")):
        record_mail(kind=kind, status="sent", to_address=f"{kind}@example.com")
        row = _rows(pg_db, kind=kind)[0]
        row.created_at = now - timedelta(days=days)
        pg_db.commit()

    assert prune_mail_log.run() == {"deleted": 1}
    assert sorted(r.kind for r in _rows(pg_db)) == ["login_code", "test"]


# ─── 7. the status of mail ─────────────────────────────────────────────────


def test_a_mail_worker_that_does_not_answer_is_shown_as_down(pg_client, world):
    with patch("apps.api.routers.health.mail_worker_state", return_value=(False, [], "No worker answered for the mail queue.")):
        body = pg_client.get("/health/mail", headers=auth_headers(world.root)).json()
    assert body["worker"]["alive"] is False
    assert body["worker"]["detail"] == "No worker answered for the mail queue."


def test_the_worker_check_asks_celery_and_reads_the_mail_queue():
    """`mail_worker_state` itself, with Celery's inspect answered by a stub."""
    from apps.api.routers.health import mail_worker_state
    from apps.api.tasks.celery_app import celery_app

    class _Inspect:
        def __init__(self, answer):
            self.answer = answer

        def active_queues(self):
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

    up = {"celery@email": [{"name": "email_high"}, {"name": "email_low"}], "celery@docs": [{"name": "documents"}]}
    with patch.object(celery_app.control, "inspect", return_value=_Inspect(up)):
        assert mail_worker_state() == (True, ["celery@email"], None)
    only_docs = {"celery@docs": [{"name": "documents"}]}
    with patch.object(celery_app.control, "inspect", return_value=_Inspect(only_docs)):
        assert mail_worker_state()[0] is False
    with patch.object(celery_app.control, "inspect", return_value=_Inspect(OSError("connection refused"))):
        alive, names, detail = mail_worker_state()
        assert (alive, names) == (False, [])
        assert detail.startswith("The queue (Redis) could not be reached")


def test_the_last_failure_is_shown_for_seven_days_only(pg_client, pg_db, world, env_mail):
    record_mail(kind="invite", status="failed", to_address="old@example.com", detail="old failure", task_id="t-old")
    old = _rows(pg_db, task_id="t-old")[0]
    old.updated_at = datetime.now(timezone.utc) - timedelta(days=8)
    pg_db.commit()

    headers = auth_headers(world.root)
    with patch("apps.api.routers.health.mail_worker_state", return_value=(True, ["celery@email"], None)):
        body = pg_client.get("/health/mail", headers=headers).json()
        assert body["last_failure"] is None
        assert body["last_mail"]["detail"] == "old failure"
        assert body["effective_smtp_host"] == "mailpit"
        assert body["transport"] == "smtp mailpit:1025 none"

        record_mail(kind="login_code", status="failed", to_address="new@example.com", detail="535 no", task_id="t-new")
        body = pg_client.get("/health/mail", headers=headers).json()
    assert body["last_failure"]["detail"] == "535 no"
    assert body["worker"]["alive"] is True


# ─── 8. who may see any of it ──────────────────────────────────────────────


M1_ROUTES = [
    ("get", "/mail-log"),
    ("get", "/email-settings/effective"),
    ("post", "/email-settings/use-server-defaults"),
    ("get", "/health/mail"),
]


@pytest.mark.parametrize("method,path", M1_ROUTES)
def test_a_non_admin_gets_404(pg_client, world, method, path):
    for who, company in ((world.member, None), (world.owner, world.company)):
        response = getattr(pg_client, method)(path, headers=auth_headers(who, company))
        assert response.status_code == 404, (who.email, path, response.text)
    response = getattr(pg_client, method)(path, headers=auth_headers(world.root))
    assert response.status_code == 200, response.text


def test_a_company_owner_cannot_read_rows_about_their_own_company(pg_client, pg_db, world):
    """The log is the installation's. A row with `company_id` set (prompt 54's
    document mail) is not a way for that company's owner into it."""
    record_mail(kind="other", status="sent", to_address="customer@example.com", company_id=world.company.id)
    assert pg_client.get("/mail-log", headers=auth_headers(world.owner, world.company)).status_code == 404
    listed = pg_client.get("/mail-log", headers=auth_headers(world.root)).json()
    assert [i["company_id"] for i in listed["items"]] == [str(world.company.id)]


def test_the_log_lists_newest_first_and_filters(pg_client, pg_db, world):
    now = datetime.now(timezone.utc)
    for i, (kind, status_) in enumerate((("invite", "sent"), ("login_code", "failed"), ("test", "sent"))):
        record_mail(kind=kind, status=status_, to_address=f"p{i}@example.com", task_id=f"t{i}")
        row = _rows(pg_db, task_id=f"t{i}")[0]
        row.created_at = now - timedelta(minutes=10 - i)
        pg_db.commit()
    headers = auth_headers(world.root)

    listed = pg_client.get("/mail-log", headers=headers).json()
    assert [i["kind"] for i in listed["items"]] == ["test", "login_code", "invite"]
    assert listed["total"] == 3
    assert [i["kind"] for i in pg_client.get("/mail-log", params={"status": "sent"}, headers=headers).json()["items"]] == ["test", "invite"]
    assert [i["to_address"] for i in pg_client.get("/mail-log", params={"q": "p1@"}, headers=headers).json()["items"]] == ["p1@example.com"]
    page = pg_client.get("/mail-log", params={"limit": 1, "offset": 1}, headers=headers).json()
    assert [i["kind"] for i in page["items"]] == ["login_code"]
    assert pg_client.get("/mail-log", params={"kind": "nonsense"}, headers=headers).status_code == 400


def test_there_is_no_route_that_writes_or_deletes_the_log():
    from apps.api.main import app

    writers = [
        (sorted(r.methods), r.path)
        for r in app.routes
        if getattr(r, "path", "").startswith("/mail-log") and set(getattr(r, "methods", ())) - {"GET", "HEAD"}
    ]
    readers = [r.path for r in app.routes if getattr(r, "path", "") == "/mail-log"]
    assert readers == ["/mail-log"]
    assert writers == []


def test_record_mail_never_raises():
    """A log that cannot be written is a warning, not a lost login code."""
    with patch("apps.api.database.SessionLocal", side_effect=RuntimeError("db down")):
        assert record_mail(kind="login_code", status="sent", to_address="x@example.com") is None


def test_a_task_dispatched_from_another_thread_uses_filmbills_celery_app():
    """`send_task_safe` dispatches from a thread. There, a `shared_task` must
    still resolve to FilmBill's configured app, not Celery's empty default
    one (which points at AMQP on localhost)."""
    import threading

    from apps.api.tasks.celery_app import celery_app
    from apps.api.tasks.email_tasks import send_magic_code_email

    seen = {}

    def _look():
        seen["app"] = send_magic_code_email.app
        seen["broker"] = send_magic_code_email.app.conf.broker_url

    thread = threading.Thread(target=_look)
    thread.start()
    thread.join()
    assert seen["app"] is celery_app
    assert seen["broker"] == celery_app.conf.broker_url
