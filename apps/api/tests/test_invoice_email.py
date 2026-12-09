"""Emailing a finalized invoice and credit note (I2). Real PostgreSQL.

Q3 built the message and the worker for quotes; this proves the same path for
the other two document types, on the same real SMTP socket server
(`test_quote_email.SmtpServer`), so what is checked is what a mail server
receives: the stored PDF, the recipients, the wording of an invoice (its due
date) and of a credit note, the document's own audit actions and status.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, timedelta

import pytest

from apps.api.models.activity import Notification
from apps.api.models.audit import AuditEvent
from apps.api.models.document import Document, DocumentDispatch, DocumentText, DocumentVersion
from apps.api.models.mail_log import MailLog

from .test_invoices_api import SERVICE_PERIOD, _credit, _final_invoice, _fin, _inv_get, _pay  # noqa: F401
from .test_quote_email import (  # noqa: F401 — fixtures are used by name
    CUSTOMER_MAIL,
    TYPED_BODY,
    TYPED_SUBJECT,
    _address,
    _h,
    mailserver,
    queue_only,
    run_worker,
)
from .test_quotes_api import gotenberg_stub, s3, world  # noqa: F401

KINDS = ["invoices", "credit-notes"]


def _doc(client, world, kind: str):
    """A finalized invoice, or a finalized credit note of one."""
    invoice = _final_invoice(client, world)
    if kind == "invoices":
        return invoice
    note = _credit(client, world, invoice["id"])
    return _fin(client, world, note["id"], kind="credit-notes")


def _body(**over):
    body = {"to": [CUSTOMER_MAIL], "cc": [], "subject": TYPED_SUBJECT, "body": TYPED_BODY, "copy_to_me": False, "send_again": False}
    body.update(over)
    return body


def _send(client, world, kind, doc_id, expect=202, role="owner", **over):
    response = client.post(f"/{kind}/{doc_id}/send-email", headers=_h(world, role), json=_body(**over))
    assert response.status_code == expect, response.text
    return response.json()


def _draft(client, world, kind, doc_id, expect=200, role="owner"):
    response = client.get(f"/{kind}/{doc_id}/email-draft", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _mail(world, doc_id):
    world["db"].expire_all()
    return world["db"].query(MailLog).filter(MailLog.document_id == uuid.UUID(doc_id)).order_by(MailLog.created_at).all()


def _audit(world, doc_id, action):
    world["db"].expire_all()
    return (
        world["db"].query(AuditEvent)
        .filter(AuditEvent.entity_id == uuid.UUID(doc_id), AuditEvent.action == action)
        .all()
    )


def _stored(world, s3, doc_id):
    world["db"].expire_all()
    version = world["db"].query(DocumentVersion).filter(DocumentVersion.document_id == uuid.UUID(doc_id)).one()
    return version, s3.get_object(Bucket="filmbill-test", Key=version.pdf_key)["Body"].read()


@pytest.mark.parametrize("kind", KINDS)
def test_the_server_receives_the_stored_pdf_and_the_document_is_sent(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker, kind
):
    _address(world, world["orf"])
    doc = _doc(pg_client, world, kind)
    version, stored = _stored(world, s3, doc["id"])

    result = _send(pg_client, world, kind, doc["id"], cc=["buchhaltung@orf.example"], copy_to_me=True)
    assert result["email_pending"] is True

    assert len(mailserver.messages) == 1
    message = mailserver.parsed()
    assert [a.addr_spec for a in message["To"].addresses] == [CUSTOMER_MAIL]
    assert message["Subject"] == TYPED_SUBJECT
    assert message["Reply-To"] == "q1-owner@example.com"
    assert "q1-owner@example.com" in mailserver.messages[0]["rcpts"] and "q1-owner@example.com" not in str(message["To"]) + str(message["Cc"])
    (attachment,) = list(message.iter_attachments())
    assert attachment.get_filename() == f"{doc['number']}.pdf"
    assert attachment.get_content() == stored
    assert hashlib.sha256(attachment.get_content()).hexdigest() == version.pdf_sha256

    after = _inv_get(pg_client, world, doc["id"], kind)
    assert after["status"] == "sent"
    assert [e["status"] for e in after["emails"]] == ["sent"]
    singular = "invoice" if kind == "invoices" else "credit_note"
    assert len(_audit(world, doc["id"], f"{singular}.email_queued")) == 1
    assert len(_audit(world, doc["id"], f"{singular}.emailed")) == 1
    world["db"].expire_all()
    (dispatch,) = world["db"].query(DocumentDispatch).filter(
        DocumentDispatch.document_id == uuid.UUID(doc["id"]), DocumentDispatch.method == "emailed"
    ).all()
    assert dispatch.recipients["to"] == [CUSTOMER_MAIL] and dispatch.pdf_sha256 == version.pdf_sha256
    (row,) = _mail(world, doc["id"])
    assert row.subject == f"{'Invoice' if kind == 'invoices' else 'Credit note'} {doc['number']}"
    assert TYPED_SUBJECT not in (row.subject or "")


@pytest.mark.parametrize("kind", KINDS)
def test_a_draft_cannot_be_composed_or_sent_and_says_so_in_its_own_words(pg_client, world, s3, gotenberg_stub, queue_only, kind):
    _address(world, world["orf"])
    from .test_invoices_api import _invoice

    draft = _invoice(pg_client, world)
    if kind == "credit-notes":
        draft = _credit(pg_client, world, _final_invoice(pg_client, world)["id"])
    for response in (
        pg_client.get(f"/{kind}/{draft['id']}/email-draft", headers=_h(world)),
        pg_client.post(f"/{kind}/{draft['id']}/send-email", headers=_h(world), json=_body()),
    ):
        assert response.status_code == 409
        noun = "invoice" if kind == "invoices" else "credit note"
        assert f"This {noun} is a draft" in response.json()["detail"]
    assert queue_only == []


def test_the_invoice_wording_has_the_number_and_the_due_date_and_a_credit_note_has_no_due_date(
    pg_client, world, s3, gotenberg_stub
):
    _address(world, world["orf"])
    invoice = _doc(pg_client, world, "invoices")
    draft = _draft(pg_client, world, "invoices", invoice["id"])
    assert draft["subject"].startswith(f"Rechnung {invoice['number']}") or draft["subject"].startswith(f"Invoice {invoice['number']}")
    # The sentence is the one the PDF carries, with the number; its date is
    # there only when the invoice has a due date (this one has none).
    assert invoice["due_date"] is None
    assert invoice["number"] in draft["body"] and "bis ." not in draft["body"] and "by ." not in draft["body"]
    assert "{" not in draft["body"] and "{" not in draft["subject"]
    assert draft["attachment_name"] == f"{invoice['number']}.pdf"
    assert draft["to"] == [CUSTOMER_MAIL]

    note = _credit(pg_client, world, invoice["id"])
    note = _fin(pg_client, world, note["id"], kind="credit-notes")
    note_draft = _draft(pg_client, world, "credit-notes", note["id"])
    assert note["number"] in note_draft["subject"] and ("Gutschrift" in note_draft["subject"] or "Credit note" in note_draft["subject"])
    assert "{" not in note_draft["body"]


def test_an_invoice_with_a_due_date_names_it_in_the_email(pg_client, world, s3, gotenberg_stub):
    _address(world, world["orf"])
    invoice = _final_invoice(pg_client, world, due_date=(date.today() + timedelta(days=14)).isoformat())
    assert invoice["due_date"]
    draft = _draft(pg_client, world, "invoices", invoice["id"])
    year, month, day = invoice["due_date"].split("-")
    german = f"{day}.{month}.{year}"
    english = f"{int(day)} "
    assert german in draft["body"] or (english in draft["body"] and year in draft["body"])
    assert invoice["number"] in draft["body"] and "{" not in draft["body"]


def test_the_company_edits_the_invoice_wording_and_the_next_composer_uses_it(pg_client, world, s3, gotenberg_stub):
    _address(world, world["orf"])
    invoice = _doc(pg_client, world, "invoices")
    language = invoice["language"]
    put = pg_client.put(
        f"/company/document-texts/invoice/{language}/email_subject", headers=_h(world),
        json={"body": "Ihre Rechnung {number}, fällig {due_date}"},
    )
    assert put.status_code == 200, put.text
    assert "due_date" in put.json()["variables"] and "valid_until" not in put.json()["variables"]
    draft = _draft(pg_client, world, "invoices", invoice["id"])
    assert draft["subject"].startswith(f"Ihre Rechnung {invoice['number']}, fällig ")
    assert "{due_date}" not in draft["subject"]
    # A quote's wording is not the invoice's.
    texts = pg_client.get("/company/document-texts", headers=_h(world)).json()["texts"]
    kinds = {(t["document_type"], t["language"], t["kind"]) for t in texts}
    assert {("quote", "de", "intro"), ("invoice", "en", "email_body"), ("credit_note", "de", "closing")} <= kinds
    quote_subject = next(t for t in texts if (t["document_type"], t["language"], t["kind"]) == ("quote", language, "email_subject"))
    assert quote_subject["is_default"] is True and "valid_until" in quote_subject["variables"]
    # Back to the built-in text with an empty box.
    pg_client.put(f"/company/document-texts/invoice/{language}/email_subject", headers=_h(world), json={"body": ""})
    world["db"].expire_all()
    assert world["db"].query(DocumentText).filter(DocumentText.document_type == "invoice").count() == 0


def test_the_preview_fills_an_invoice_text_with_a_due_date(pg_client, world):
    response = pg_client.post(
        "/company/document-texts/preview", headers=_h(world),
        json={"body": "Nr {number}, fällig {due_date}", "language": "de", "kind": "email_subject", "document_type": "invoice"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["text"].startswith("Nr AR-2026-014, fällig ") and "{" not in response.json()["text"]
    # A credit note has no due date: the brace is printed as typed.
    note = pg_client.post(
        "/company/document-texts/preview", headers=_h(world),
        json={"body": "fällig {due_date}", "language": "de", "kind": "email_subject", "document_type": "credit_note"},
    ).json()
    assert note["text"] == "fällig {due_date}"


@pytest.mark.parametrize("kind", KINDS)
def test_a_refusal_after_every_retry_is_failed_notified_and_links_to_the_document(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker, kind
):
    _address(world, world["orf"])
    doc = _doc(pg_client, world, kind)
    mailserver.refuse_rcpt = True
    _send(pg_client, world, kind, doc["id"])
    (row,) = _mail(world, doc["id"])
    assert row.status == "failed"
    world["db"].expire_all()
    note = world["db"].query(Notification).order_by(Notification.created_at.desc()).first()
    assert note is not None and note.link == f"/{kind}/{doc['id']}"
    assert ("invoice" if kind == "invoices" else "credit note") in note.title
    after = _inv_get(pg_client, world, doc["id"], kind)
    assert after["status"] == "finalized", "nothing was sent, so the status stays"


@pytest.mark.parametrize("kind", KINDS)
def test_a_second_send_needs_send_again_and_a_waiting_mail_blocks_a_double_click(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker, kind
):
    _address(world, world["orf"])
    doc = _doc(pg_client, world, kind)
    _send(pg_client, world, kind, doc["id"])
    again = _send(pg_client, world, kind, doc["id"], expect=409)
    assert "already emailed" in str(again) and "Send again" in str(again)
    assert len(mailserver.messages) == 1


@pytest.mark.parametrize("kind", KINDS)
def test_what_a_person_can_fix_names_the_document(pg_client, world, s3, gotenberg_stub, queue_only, kind):
    _address(world, world["orf"])
    doc = _doc(pg_client, world, kind)
    noun = "invoice" if kind == "invoices" else "credit note"
    for over, fragment in (
        ({"to": []}, "no recipient"),
        ({"to": ["not-an-address"]}, "not an email address"),
        ({"subject": "a\nb"}, "one line"),
        ({"to": [f"a{i}@x.example" for i in range(11)]}, f"A {noun} goes to at most 10"),
        ({"body": " "}, f"to go with the {noun}"),
    ):
        response = pg_client.post(f"/{kind}/{doc['id']}/send-email", headers=_h(world), json=_body(**over))
        assert response.status_code == 409 or response.status_code == 422 or response.status_code == 400, response.text
        assert fragment in response.text, (over, response.text)
    assert queue_only == []


@pytest.mark.parametrize("kind", KINDS)
def test_another_company_a_reader_and_the_other_type_get_404(pg_client, world, s3, gotenberg_stub, queue_only, kind):
    _address(world, world["orf"])
    doc = _doc(pg_client, world, kind)
    for role in ("stranger", "accountant"):
        d = pg_client.get(f"/{kind}/{doc['id']}/email-draft", headers=_h(world, role))
        s = pg_client.post(f"/{kind}/{doc['id']}/send-email", headers=_h(world, role), json=_body())
        assert (d.status_code, s.status_code) == (404, 404), role
    other = "credit-notes" if kind == "invoices" else "invoices"
    assert pg_client.get(f"/{other}/{doc['id']}/email-draft", headers=_h(world)).status_code == 404
    assert pg_client.post(f"/{other}/{doc['id']}/send-email", headers=_h(world), json=_body()).status_code == 404
    # And a quote's route does not take an invoice.
    assert pg_client.get(f"/quotes/{doc['id']}/email-draft", headers=_h(world)).status_code == 404
    assert queue_only == []
    _send(pg_client, world, kind, doc["id"], role="producer")
    assert len(queue_only) == 1


def test_a_changed_stored_pdf_is_not_sent(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _address(world, world["orf"])
    doc = _doc(pg_client, world, "invoices")
    version, _ = _stored(world, s3, doc["id"])
    s3.put_object(Bucket="filmbill-test", Key=version.pdf_key, Body=b"%PDF-1.4 tampered")
    _send(pg_client, world, "invoices", doc["id"])
    assert mailserver.messages == []
    (row,) = _mail(world, doc["id"])
    assert row.status == "failed" and "invoice" in row.detail and "no longer matches" in row.detail
