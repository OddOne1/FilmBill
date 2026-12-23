"""Emailing a finalized quote (Q3, prompt 54). Real PostgreSQL.

**The thing under test is the message that reaches a mail server**, so the
main tests talk to a real SMTP server on a local socket (`SmtpServer` below —
Python 3.13 has no `smtpd`) and read what it received: headers, recipients
of the envelope, the attachment. Rule 17b: a fake `smtplib` would prove the
harness. The tests that are about the *routing* of failures (refusals, hash
mismatch, retries) use the same server and make it say no.

The world, the budgets and the helpers are Q1's (`test_quotes_api.py`); the
worker runs in-process through Celery's eager mode with the real dispatcher
(`test_mail_log.py`'s `eager_celery`).
"""

from __future__ import annotations

import email as email_lib
import hashlib
import socketserver
import threading
import uuid
from contextlib import contextmanager
from email import policy
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import text

from apps.api.models.activity import Notification, NotificationType
from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.document import Document, DocumentDispatch, DocumentVersion
from apps.api.models.mail_log import MailLog
from apps.api.models.party import PartyContactPoint
from apps.api.models.user import User

from .company_factories import auth_headers, make_party
from .test_mail_log import ENV_MAIL, eager_celery
from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    _create,
    _factors_budget,
    _finalize,
    _get,
    _h,
    _post,
    gotenberg_stub,
    s3,
    world,
)

CUSTOMER_MAIL = "einkauf@orf.example"
TYPED_SUBJECT = "Angebot für die Sommerkampagne – bitte prüfen"
TYPED_BODY = "Guten Tag,\n\nanbei unser Angebot. Freundliche Grüße\nOwner Tester\n\n<script>alert(1)</script>"
REPLY = "250 2.0.0 Ok: queued as REALSERVER1"


# ─── A real SMTP server ─────────────────────────────────────────────────────


class SmtpServer:
    """A minimal SMTP server on 127.0.0.1. Records what it is given.

    `refuse_rcpt` answers every RCPT with a 550; `fail_data` makes the next N
    DATA commands answer 451 (a transient failure)."""

    def __init__(self):
        self.messages: list[dict] = []
        self.refuse_rcpt = False
        self.fail_data = 0
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def reply(self, text):
                self.wfile.write(text.encode() + b"\r\n")
                self.wfile.flush()

            def handle(self):
                self.reply("220 test ESMTP")
                sender, rcpts = None, []
                while True:
                    line = self.rfile.readline()
                    if not line:
                        return
                    command = line.decode("utf-8", "replace").strip()
                    upper = command.upper()
                    if upper.startswith(("EHLO", "HELO")):
                        self.reply("250 test")
                    elif upper.startswith("MAIL FROM"):
                        sender, rcpts = command.split(":", 1)[1].strip().strip("<>").split(">")[0].strip("<"), []
                        self.reply("250 2.1.0 Ok")
                    elif upper.startswith("RCPT TO"):
                        if outer.refuse_rcpt:
                            self.reply("550 5.1.1 Mailbox unavailable")
                        else:
                            rcpts.append(command.split(":", 1)[1].strip().strip("<>").split(">")[0].strip("<"))
                            self.reply("250 2.1.5 Ok")
                    elif upper == "DATA":
                        if outer.fail_data > 0:
                            outer.fail_data -= 1
                            self.reply("451 4.3.0 Try again later")
                            continue
                        self.reply("354 End data with <CR><LF>.<CR><LF>")
                        data = []
                        while True:
                            part = self.rfile.readline()
                            if part in (b".\r\n", b""):
                                break
                            data.append(part[1:] if part.startswith(b"..") else part)
                        outer.messages.append({"from": sender, "rcpts": list(rcpts), "data": b"".join(data)})
                        self.reply("250 2.0.0 Ok: queued as REALSERVER" + str(len(outer.messages)))
                    elif upper == "RSET":
                        sender, rcpts = None, []
                        self.reply("250 Ok")
                    elif upper == "NOOP":
                        self.reply("250 Ok")
                    elif upper == "QUIT":
                        self.reply("221 Bye")
                        return
                    else:
                        self.reply("502 not implemented")

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def parsed(self, index: int = -1):
        return email_lib.message_from_bytes(self.messages[index]["data"], policy=policy.default)

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def mailserver():
    server = SmtpServer()
    env = SimpleNamespace(**{**ENV_MAIL, "smtp_host": "127.0.0.1", "smtp_port": server.port, "smtp_security": "none"})
    try:
        with patch("apps.api.services.email_config.settings", env):
            yield server
    finally:
        server.close()


@pytest.fixture
def run_worker():
    """`send_task_safe` without its thread, with the real dispatcher and
    Celery eager: the worker runs inside the request."""
    from apps.api.tasks.celery_app import _dispatch_task

    def inline(task, *args, **kwargs):
        _dispatch_task(task, args, kwargs)

    with eager_celery(), patch("apps.api.tasks.celery_app.send_task_safe", inline):
        yield


@pytest.fixture
def queue_only():
    """The task is handed over and nothing runs it (the worker is down)."""
    sent = []
    with patch("apps.api.tasks.celery_app.send_task_safe", lambda task, *a, **k: sent.append((task, a, k))):
        yield sent


# ─── The world ──────────────────────────────────────────────────────────────


def _address(world, party, value=CUSTOMER_MAIL, *, primary=True, purpose="general", label=None):
    world["db"].add(
        PartyContactPoint(
            company_id=world["company"].id, party_id=party.id, kind="email", value=value,
            is_primary=primary, purpose=purpose, label=label,
        )
    )
    world["db"].commit()


def _final(client, world, **create):
    quote = _create(client, world, _factors_budget(client, world), **create)
    return _finalize(client, world, quote["id"])


def _body(**over):
    body = {"to": [CUSTOMER_MAIL], "cc": [], "subject": TYPED_SUBJECT, "body": TYPED_BODY, "copy_to_me": False, "send_again": False}
    body.update(over)
    return body


def _send(client, world, quote_id, expect=202, role="owner", **over):
    response = client.post(f"/quotes/{quote_id}/send-email", headers=_h(world, role), json=_body(**over))
    assert response.status_code == expect, response.text
    return response.json()


def _rows(world, **filters):
    world["db"].expire_all()
    query = world["db"].query(MailLog).filter(MailLog.kind == "document")
    for key, value in filters.items():
        query = query.filter(getattr(MailLog, key) == value)
    return query.order_by(MailLog.created_at, MailLog.id).all()


def _dispatches(world, quote_id, method="emailed"):
    world["db"].expire_all()
    return (
        world["db"].query(DocumentDispatch)
        .filter(DocumentDispatch.document_id == uuid.UUID(quote_id), DocumentDispatch.method == method)
        .all()
    )


def _audit(world, quote_id, action):
    world["db"].expire_all()
    return (
        world["db"].query(AuditEvent)
        .filter(AuditEvent.entity_id == uuid.UUID(quote_id), AuditEvent.action == action)
        .all()
    )


def _stored_pdf(world, s3, quote_id):
    world["db"].expire_all()
    version = world["db"].query(DocumentVersion).filter(DocumentVersion.document_id == uuid.UUID(quote_id)).one()
    body = s3.get_object(Bucket="filmbill-test", Key=version.pdf_key)["Body"].read()
    return version, body


# ─── 1. What reaches the mail server ────────────────────────────────────────


def test_the_message_the_server_receives_carries_the_stored_pdf_to_the_right_people(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    version, stored = _stored_pdf(world, s3, quote["id"])

    result = _send(
        pg_client, world, quote["id"], to=[CUSTOMER_MAIL, "chef@orf.example"], cc=["buchhaltung@orf.example"], copy_to_me=True
    )
    assert result["email_pending"] is True

    assert len(mailserver.messages) == 1, "exactly one message, not one per recipient"
    raw = mailserver.messages[0]
    message = mailserver.parsed()

    # The envelope has everyone, including the blind copy; the headers do not.
    assert sorted(raw["rcpts"]) == sorted([CUSTOMER_MAIL, "chef@orf.example", "buchhaltung@orf.example", "q1-owner@example.com"])
    assert "q1-owner@example.com" not in str(message["To"]) + str(message["Cc"])
    assert message["Bcc"] is None
    assert [a.addr_spec for a in message["To"].addresses] == [CUSTOMER_MAIL, "chef@orf.example"]
    assert [a.addr_spec for a in message["Cc"].addresses] == ["buchhaltung@orf.example"]

    # A person can reply; the sender line is the company, not "FilmBill".
    assert message["Reply-To"] == "q1-owner@example.com"
    assert message["From"].addresses[0].display_name == "YON Studio OG"
    assert message["Subject"] == TYPED_SUBJECT  # umlauts and the dash survived
    assert message["Date"] and message["Message-ID"]

    # What was typed is what was sent, as text and as escaped HTML.
    text = message.get_body(preferencelist=("plain",)).get_content()
    page = message.get_body(preferencelist=("html",)).get_content()
    assert "Freundliche Grüße" in text and "<script>alert(1)</script>" in text
    assert "<script>" not in page and "&lt;script&gt;" in page

    # THE attachment is the file stored at finalize, byte for byte.
    attachments = list(message.iter_attachments())
    assert len(attachments) == 1
    assert attachments[0].get_content_type() == "application/pdf"
    assert attachments[0].get_filename() == f"{_get(pg_client, world, quote['id'])['number']}.pdf"
    assert attachments[0].get_content() == stored
    assert hashlib.sha256(attachments[0].get_content()).hexdigest() == version.pdf_sha256


def test_an_accepted_mail_is_logged_dispatched_and_the_quote_is_sent(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    _send(pg_client, world, quote["id"], cc=["cc@orf.example"], copy_to_me=True)

    (row,) = _rows(world)
    assert row.status == "sent"
    assert row.detail == REPLY
    assert row.document_id == uuid.UUID(quote["id"])
    assert row.company_id == world["company"].id and row.user_id == world["people"]["owner"].id
    assert row.transport == f"smtp 127.0.0.1:{mailserver.port} none"
    assert row.attempts == 1
    # The instance-level log says WHICH document, never what was written.
    number = _get(pg_client, world, quote["id"])["number"]
    assert row.subject == f"Quote {number}"
    for column in (row.subject, row.detail, row.to_address, row.from_address, row.transport):
        assert TYPED_SUBJECT not in (column or "") and "Freundliche" not in (column or "")

    (dispatch,) = _dispatches(world, quote["id"])
    assert dispatch.recipients == {"to": [CUSTOMER_MAIL], "cc": ["cc@orf.example"], "copy_to_sender": True}
    assert dispatch.user_id == world["people"]["owner"].id
    assert dispatch.pdf_sha256 == _stored_pdf(world, s3, quote["id"])[0].pdf_sha256

    detail = _get(pg_client, world, quote["id"])
    assert detail["status"] == "sent"
    assert [(e["status"], e["to"], e["user_name"]) for e in detail["emails"]] == [("sent", CUSTOMER_MAIL, "Owner Tester")]
    assert detail["emails"][0]["detail"] is None  # a success shows no server text on the quote
    assert detail["email_pending"] is False
    assert [d["method"] for d in detail["dispatches"]] == ["emailed"]
    assert [a.changes["to"][1] for a in _audit(world, quote["id"], "quote.emailed")] == [[CUSTOMER_MAIL]]
    assert len(_audit(world, quote["id"], "quote.email_queued")) == 1


def test_a_transient_failure_is_retried_and_the_customer_gets_one_copy(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    mailserver.fail_data = 1
    _send(pg_client, world, quote["id"])

    (row,) = _rows(world)
    assert (row.status, row.attempts, row.detail) == ("sent", 2, REPLY)
    assert len(mailserver.messages) == 1
    assert len(_dispatches(world, quote["id"])) == 1


def test_a_refusal_after_every_retry_is_failed_notified_and_not_dispatched(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    from apps.api.tasks.email_tasks import send_document_email

    _address(world, world["orf"])
    quote = _final(pg_client, world)
    mailserver.refuse_rcpt = True
    _send(pg_client, world, quote["id"])

    (row,) = _rows(world)
    assert row.status == "failed"
    assert "Mailbox unavailable" in row.detail
    assert row.attempts == send_document_email.max_retries + 1
    assert mailserver.messages == []
    assert _dispatches(world, quote["id"]) == []

    detail = _get(pg_client, world, quote["id"])
    assert detail["status"] == "finalized", "a mail that was not sent does not make the quote 'sent'"
    assert detail["emails"][0]["status"] == "failed" and "Mailbox unavailable" in detail["emails"][0]["detail"]
    assert detail["email_pending"] is False
    assert len(_audit(world, quote["id"], "quote.email_failed")) == 1

    world["db"].expire_all()
    note = world["db"].query(Notification).filter(Notification.user_id == world["people"]["owner"].id).one()
    assert note.type == NotificationType.document
    assert note.link == f"/quotes/{quote['id']}" and CUSTOMER_MAIL in note.body and "Mailbox unavailable" in note.body


def test_a_stored_pdf_that_changed_is_not_sent_and_not_retried(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    version, _ = _stored_pdf(world, s3, quote["id"])
    s3.put_object(Bucket="filmbill-test", Key=version.pdf_key, Body=b"%PDF-1.4 somebody edited this")

    _send(pg_client, world, quote["id"])

    assert mailserver.messages == []
    (row,) = _rows(world)
    assert row.status == "failed" and "no longer matches" in row.detail and row.attempts == 1
    assert _dispatches(world, quote["id"]) == []
    world["db"].expire_all()
    assert world["db"].query(Notification).filter(Notification.user_id == world["people"]["owner"].id).count() == 1


def test_bookkeeping_that_fails_after_the_server_accepted_never_sends_a_second_copy(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    with patch("apps.api.services.quote_email_service.after_accepted", side_effect=RuntimeError("db hiccup")):
        _send(pg_client, world, quote["id"])
    assert len(mailserver.messages) == 1
    (row,) = _rows(world)
    assert row.status == "sent" and row.attempts == 1


def test_a_mail_that_could_not_be_queued_shows_failed_on_the_quote(pg_client, world, s3, gotenberg_stub):
    from kombu.exceptions import OperationalError

    from apps.api.tasks import celery_app as celery_module
    from apps.api.tasks.email_tasks import send_document_email

    _address(world, world["orf"])
    quote = _final(pg_client, world)

    def inline(task, *args, **kwargs):
        celery_module._dispatch_task(task, args, kwargs)

    with patch("apps.api.tasks.celery_app.send_task_safe", inline), patch.object(
        send_document_email, "apply_async", side_effect=RuntimeError("broker said no")
    ):
        _send(pg_client, world, quote["id"])

    (row,) = _rows(world)
    assert row.status == "failed" and row.detail == "could not be queued: broker said no"
    assert row.document_id == uuid.UUID(quote["id"])
    detail = _get(pg_client, world, quote["id"])
    assert detail["emails"][0]["status"] == "failed" and detail["email_pending"] is False
    assert detail["status"] == "finalized"


# ─── 2. What is refused, in words that name the quote ───────────────────────


def test_a_draft_cannot_be_emailed_or_composed(pg_client, world, s3, gotenberg_stub, queue_only):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    refused = pg_client.post(f"/quotes/{quote['id']}/send-email", headers=_h(world), json=_body())
    assert refused.status_code == 409 and "This quote is a draft" in refused.json()["detail"]
    assert pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world)).status_code == 409
    assert queue_only == [] and _rows(world) == []


def test_a_withdrawn_and_a_superseded_quote_cannot_be_emailed(pg_client, world, s3, gotenberg_stub, queue_only):
    old = _final(pg_client, world)
    _post(pg_client, world, f"/quotes/{old['id']}/withdraw", {"reason": "Postponed"}, expect=200)
    assert "was withdrawn" in pg_client.post(f"/quotes/{old['id']}/send-email", headers=_h(world), json=_body()).json()["detail"]

    first = _final(pg_client, world)
    # New versions are separate quotes now; a quote superseded before that
    # change is the only way into this state.
    from datetime import datetime, timezone

    row = world["db"].get(Document, uuid.UUID(first["id"]))
    row.superseded_at = datetime.now(timezone.utc)
    world["db"].commit()
    world["db"].expire_all()
    refused = pg_client.post(f"/quotes/{first['id']}/send-email", headers=_h(world), json=_body())
    assert refused.status_code == 409 and "A later version of this quote exists" in refused.json()["detail"]
    assert queue_only == []


@pytest.mark.parametrize(
    ("over", "fragment"),
    [
        ({"to": []}, "no recipient"),
        ({"to": ["not-an-address"]}, "is not an email address"),
        ({"to": ["a@b.example\nBcc: evil@x.example"]}, "is not an email address"),
        ({"cc": ["a b@c.example"]}, "Check the Cc field"),
        ({"to": [f"p{i}@x.example" for i in range(11)]}, "at most 10 addresses"),
        ({"subject": "  "}, "no subject"),
        ({"subject": "Line one\nBcc: evil@x.example"}, "one line"),
        ({"body": "   "}, "no text"),
        ({"body": "x" * 10_001}, "longer than 10000"),
    ],
    ids=["no recipient", "not an address", "header injection in To", "space in Cc", "11 recipients", "no subject", "line break in subject", "no text", "too long"],
)
def test_what_a_person_can_fix_is_refused_with_a_sentence(pg_client, world, s3, gotenberg_stub, queue_only, over, fragment):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    response = pg_client.post(f"/quotes/{quote['id']}/send-email", headers=_h(world), json=_body(**over))
    assert response.status_code == 422, response.text
    assert fragment in response.json()["detail"]
    assert queue_only == []
    assert _audit(world, quote["id"], "quote.email_queued") == []


def test_a_pdf_over_the_size_limit_is_refused_with_the_way_out(pg_client, world, s3, gotenberg_stub, queue_only):
    quote = _final(pg_client, world)
    with patch("apps.api.services.quote_email_service.MAX_PDF_BYTES", 10):
        draft = pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world)).json()
        refused = pg_client.post(f"/quotes/{quote['id']}/send-email", headers=_h(world), json=_body())
    assert any("Download the PDF" in w for w in draft["warnings"])
    assert refused.status_code == 422 and "Mark as sent" in refused.json()["detail"]
    assert queue_only == []


def test_a_second_send_needs_send_again(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    _send(pg_client, world, quote["id"])
    with patch("apps.api.services.quote_email_service.DOUBLE_CLICK_SECONDS", 0):
        refused = pg_client.post(f"/quotes/{quote['id']}/send-email", headers=_h(world), json=_body())
        assert refused.status_code == 409
        assert f"already emailed to {CUSTOMER_MAIL}" in refused.json()["detail"] and "Send again" in refused.json()["detail"]
        again = _send(pg_client, world, quote["id"], send_again=True)
    assert len(mailserver.messages) == 2 and len(_dispatches(world, quote["id"])) == 2
    assert [e["status"] for e in again["emails"]] == ["queued", "sent"] or [e["status"] for e in again["emails"]] == ["sent", "sent"]
    draft = pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world)).json()
    assert len(draft["earlier"]) == 2 and draft["earlier"][0]["to"] == [CUSTOMER_MAIL]


def test_a_double_click_and_a_waiting_mail_do_not_send_twice(pg_client, world, s3, gotenberg_stub, queue_only):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    _send(pg_client, world, quote["id"])
    assert len(queue_only) == 1
    just = pg_client.post(f"/quotes/{quote['id']}/send-email", headers=_h(world), json=_body(send_again=True))
    assert just.status_code == 409 and "just queued" in just.json()["detail"]

    # A mail that is waiting for the worker blocks, until it is stale.
    from apps.api.services.mail_log import record_mail

    with patch("apps.api.services.quote_email_service.DOUBLE_CLICK_SECONDS", 0):
        record_mail(kind="document", status="queued", to_address=CUSTOMER_MAIL, task_id="waiting-1", document_id=uuid.UUID(quote["id"]))
        waiting = pg_client.post(f"/quotes/{quote['id']}/send-email", headers=_h(world), json=_body(send_again=True))
        assert waiting.status_code == 409 and "already waiting to go out" in waiting.json()["detail"]
        world["db"].execute(text("UPDATE mail_log SET updated_at = now() - interval '11 minutes' WHERE task_id = 'waiting-1'"))
        world["db"].commit()
        _send(pg_client, world, quote["id"], send_again=True)
    assert len(queue_only) == 2


# ─── 3. The composer ────────────────────────────────────────────────────────


def test_the_composer_starts_with_the_customers_address_and_the_companys_wording(pg_client, world, s3, gotenberg_stub):
    _address(world, world["orf"], label="Einkauf")
    _address(world, world["orf"], "zweite@orf.example", primary=False)
    quote = _final(pg_client, world, language="de")
    number = _get(pg_client, world, quote["id"])["number"]
    draft = pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world)).json()

    assert draft["to"] == [CUSTOMER_MAIL]
    assert [s["address"] for s in draft["suggestions"]] == [CUSTOMER_MAIL, "zweite@orf.example"]
    assert draft["suggestions"][0]["label"] == "ORF Enterprise · Einkauf"
    assert draft["subject"] == f"Angebot {number} – Spot Sommer 2026"
    assert number in draft["body"] and "Owner Tester" in draft["body"] and "YON Studio OG" in draft["body"]
    assert "{" not in draft["body"] and "{" not in draft["subject"]
    assert draft["attachment_name"] == f"{number}.pdf" and draft["attachment_bytes"] > 0
    assert draft["reply_to"] == "q1-owner@example.com" and draft["from_name"] == "YON Studio OG"
    assert draft["earlier"] == [] and draft["warnings"] == []


def test_a_customer_without_an_address_says_so_and_a_person_borrows_the_organisations(pg_client, world, s3, gotenberg_stub):
    budget = _factors_budget(pg_client, world)
    quote = _create(pg_client, world, budget)
    _finalize(pg_client, world, quote["id"])
    draft = pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world)).json()
    assert draft["to"] == [] and "no email address on file" in draft["warnings"][0]

    _address(world, world["orf"])
    person = make_party(world["db"], world["company"], type="person", name="Maria Huber", parent=world["orf"], is_customer=True)
    world["db"].commit()
    second = _create(pg_client, world, budget, party=person)
    _finalize(pg_client, world, second["id"])
    borrowed = pg_client.get(f"/quotes/{second['id']}/email-draft", headers=_h(world)).json()
    assert borrowed["to"] == [CUSTOMER_MAIL]


def test_the_company_edits_the_email_wording_and_the_next_composer_uses_it(pg_client, world, s3, gotenberg_stub):
    _address(world, world["orf"])
    quote = _final(pg_client, world, language="en")
    number = _get(pg_client, world, quote["id"])["number"]
    saved = pg_client.put(
        "/company/document-texts/quote/en/email_subject", headers=_h(world),
        json={"body": "Offer {number} for {customer_name} {unknown}"},
    )
    assert saved.status_code == 200, saved.text
    assert "number" in saved.json()["variables"] and "sender_name" in saved.json()["variables"]
    draft = pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world)).json()
    assert draft["subject"] == f"Offer {number} for ORF Enterprise {{unknown}}", "an unknown brace is printed as typed"

    listed = pg_client.get("/company/document-texts", headers=_h(world)).json()
    kinds = {(t["language"], t["kind"]) for t in listed["texts"]}
    assert {("de", "email_subject"), ("de", "email_body"), ("en", "email_subject"), ("en", "email_body")} <= kinds
    intro = next(t for t in listed["texts"] if t["kind"] == "intro")
    # The number is filled when the document is printed; who sends an email is not part of it.
    assert "number" in intro["variables"] and "sender_name" not in intro["variables"]

    preview = pg_client.post(
        "/company/document-texts/preview", headers=_h(world),
        json={"language": "en", "kind": "email_body", "body": "{number} from {company_name} by {sender_name}"},
    ).json()
    assert preview["text"] == "AN-2026-014 from YON Studio OG by Owner Tester"
    # A document's own text knows the number, and not who sends an email.
    plain = pg_client.post(
        "/company/document-texts/preview", headers=_h(world), json={"language": "en", "body": "{number} {sender_name}"}
    ).json()
    assert plain["text"] == "AN-2026-014 {sender_name}"


# ─── 4. Who may, and for whom ───────────────────────────────────────────────


def test_another_company_and_a_reader_get_404(pg_client, world, s3, gotenberg_stub, queue_only):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    for role in ("stranger", "accountant"):
        draft = pg_client.get(f"/quotes/{quote['id']}/email-draft", headers=_h(world, role))
        send = pg_client.post(f"/quotes/{quote['id']}/send-email", headers=_h(world, role), json=_body())
        assert (draft.status_code, send.status_code) == (404, 404), role
    assert queue_only == [] and _audit(world, quote["id"], "quote.email_queued") == []
    # The people who may mark a quote sent may send it.
    _send(pg_client, world, quote["id"], role="producer")
    assert len(queue_only) == 1


def test_the_admin_log_shows_the_document_mail_and_never_what_was_written(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    _send(pg_client, world, quote["id"])
    root = world["db"].query(User).filter(User.email == "installation-root@example.com").one()
    response = pg_client.get("/mail-log?kind=document", headers=auth_headers(root))
    assert response.status_code == 200, response.text
    text = response.text
    assert CUSTOMER_MAIL in text and "Quote AN-" in text
    for secret in (TYPED_SUBJECT, "Freundliche", "alert(1)", "%PDF"):
        assert secret not in text
    owner = pg_client.get("/mail-log?kind=document", headers=_h(world))
    assert owner.status_code == 404


# ─── 5. The transport itself ────────────────────────────────────────────────


def test_a_line_break_in_any_header_value_is_refused_by_the_transport_too(mailserver):
    from apps.api.services.email_service import EmailService

    service = EmailService()
    for kwargs in (
        {"subject": "ok\r\nBcc: evil@x.example"},
        {"to": ["a@x.example\nBcc: evil@x.example"]},
        {"reply_to": "a@x.example\nX: y"},
        {"from_name": "Name\nX: y"},
    ):
        base = {"to": ["a@x.example"], "subject": "Hello", "html_body": "<p>x</p>", "text_body": "x"}
        delivery = service.deliver_message(**{**base, **kwargs})
        assert not delivery and "line break" in delivery.error
    assert mailserver.messages == []


def test_through_ses_the_raw_message_carries_the_attachment_and_the_blind_copy():
    from apps.api.services.email_service import Attachment, EmailService

    sent = {}

    class Ses:
        def send_raw_email(self, **kwargs):
            sent.update(kwargs)
            return {"MessageId": "ses-123"}

    service = EmailService()
    service.provider = "ses"
    service.config = SimpleNamespace(**{**vars(service.config), "provider": "ses", "aws_access_key_id": "k", "aws_secret_access_key": "s", "aws_region": "eu-west-1"})
    with patch.object(EmailService, "_get_ses_client", lambda self: Ses()):
        delivery = service.deliver_message(
            to=["a@x.example"], cc=["c@x.example"], bcc=["me@x.example"], subject="Hi", html_body="<p>x</p>",
            text_body="x", attachments=[Attachment("q.pdf", b"%PDF-1.4 bytes")],
        )
    assert delivery and delivery.reply == "SES accepted the message (MessageId ses-123)"
    assert sent["Destinations"] == ["a@x.example", "c@x.example", "me@x.example"]
    message = email_lib.message_from_string(sent["RawMessage"]["Data"], policy=policy.default)
    assert message["Bcc"] is None
    assert next(message.iter_attachments()).get_content() == b"%PDF-1.4 bytes"


def test_the_html_is_the_same_words_escaped():
    from apps.api.services.quote_email_service import html_from_text

    page = html_from_text("Hallo <b>Welt</b> & Co\nzweite Zeile\n\nAbsatz")
    assert "&lt;b&gt;Welt&lt;/b&gt; &amp; Co<br>zweite Zeile" in page and "<p>Absatz</p>" in page
    assert "<b>" not in page


def test_the_document_task_goes_to_the_mail_queue():
    from apps.api.tasks.celery_app import celery_app
    from apps.api.tasks.email_tasks import send_document_email

    route = celery_app.amqp.router.route({}, send_document_email.name)
    assert route["queue"].name == "email_low"


def test_a_placeholder_typed_into_the_send_window_is_filled(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _address(world, world["orf"])
    quote = _final(pg_client, world)
    _send(pg_client, world, quote["id"], subject="Angebot {number}", body="An {customer_name}: {total_gross}. {unknown}")
    message = mailserver.parsed()
    text_part = message.get_body(("plain",)).get_content()
    assert f"An ORF Enterprise: € 34.475,74. {{unknown}}" in text_part
    assert message["Subject"] == f"Angebot {quote['number']}"
