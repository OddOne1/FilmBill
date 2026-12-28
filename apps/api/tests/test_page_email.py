"""Emailing the pages beside the documents (DD7). Real PostgreSQL and a real SMTP server.

What these tests are about: the server **receives** the message with the page's
own PDF; what happened is listed on the page; a second send needs a tick; a
cancelled or deleted page does not go out, also when that happens after it was
queued; another company gets 404.
"""

from __future__ import annotations

import hashlib
import uuid

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.letter import Letter
from apps.api.tasks.celery_app import _dispatch_task

from .test_delivery_notes import _make as _make_note
from .test_delivery_notes import gear  # noqa: F401
from .test_order_confirmations import _accept, _make as _make_confirmation, quote  # noqa: F401
from .test_quote_email import _address, _h, eager_celery, mailserver, queue_only, run_worker  # noqa: F401
from .test_quotes_api import gotenberg_stub, s3, world  # noqa: F401


@pytest.fixture(autouse=True)
def _services(pg_client, gotenberg_stub, s3):
    """After `pg_client`, which stubs the object store with a mock of its own."""
    return gotenberg_stub


def _letter(client, world, **over):
    body = {"language": "en", "document_date": "2026-07-06", "subject": "Your dates", "body": "Hello.", **over}
    response = client.post(f"/parties/{world['orf'].id}/letters", headers=_h(world), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _draft(client, world, path, expect=200):
    response = client.get(f"{path}/email-draft", headers=_h(world))
    assert response.status_code == expect, response.text
    return response.json()


def _send(client, world, path, draft, expect=202, **over):
    body = {"to": draft["to"], "cc": [], "subject": draft["subject"], "body": draft["body"], **over}
    response = client.post(f"{path}/send-email", headers=_h(world), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _listed(client, world, letter):
    rows = client.get(f"/parties/{world['orf'].id}/letters", headers=_h(world)).json()["letters"]
    return [r for r in rows if r["id"] == letter["id"]][0]["emails"]


def test_the_server_receives_the_letter_and_a_second_send_needs_a_tick(pg_client, world, mailserver, run_worker):
    _address(world, world["orf"])
    letter = _letter(pg_client, world)
    path = f"/letters/{letter['id']}"
    draft = _draft(pg_client, world, path)
    assert draft["subject"] == "Your dates" and "{" not in draft["subject"] + draft["body"]
    assert draft["to"] and draft["attachment_name"].startswith("Letter-2026-07-06")

    sent = _send(pg_client, world, path, draft)
    message = mailserver.parsed()
    assert message["Subject"] == "Your dates"
    (attached,) = list(message.iter_attachments())
    row = world["db"].get(Letter, uuid.UUID(letter["id"]))
    assert attached.get_filename() == draft["attachment_name"]
    assert hashlib.sha256(attached.get_content()).hexdigest() == row.pdf_sha256
    assert [e["status"] for e in _listed(pg_client, world, letter)] == ["sent"]
    assert sent["id"] == letter["id"]

    again = _draft(pg_client, world, path)
    assert again["earlier"][0]["to"] == draft["to"]
    assert "Send again" in _send(pg_client, world, path, draft, expect=409)["detail"]
    _send(pg_client, world, path, draft, send_again=True)
    assert len(mailserver.messages) == 2


def test_a_letter_deleted_after_queueing_does_not_go_out(pg_client, world, mailserver, queue_only):
    _address(world, world["orf"])
    letter = _letter(pg_client, world)
    path = f"/letters/{letter['id']}"
    draft = _draft(pg_client, world, path)
    _send(pg_client, world, path, draft)
    assert [e["status"] for e in _listed(pg_client, world, letter)] == ["queued"]
    assert "waiting" in _send(pg_client, world, path, draft, expect=409)["detail"]
    assert pg_client.delete(path, headers=_h(world)).status_code == 204

    ((task, args, kwargs),) = queue_only
    with eager_celery():
        _dispatch_task(task, args, kwargs)
    assert mailserver.messages == []
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "letter.email_failed").count() == 1


def test_another_company_cannot_compose_or_send_it(pg_client, world):
    letter = _letter(pg_client, world)
    path = f"/letters/{letter['id']}"
    assert pg_client.get(f"{path}/email-draft", headers=_h(world, "stranger")).status_code == 404
    body = {"to": ["a@example.com"], "subject": "s", "body": "b"}
    assert pg_client.post(f"{path}/send-email", headers=_h(world, "stranger"), json=body).status_code == 404


def _designed(client, world, doc_type):
    made = client.post("/documents/mail/layouts", headers=_h(world), json={"name": f"For {doc_type}"})
    assert made.status_code == 201, made.text
    used = client.post(
        f"/documents/mail/layouts/{made.json()['id']}/use", headers=_h(world), json={"doc_type": doc_type, "language": None}
    )
    assert used.status_code == 200, used.text


def test_a_confirmation_goes_with_its_own_email_layout(pg_client, world, quote, mailserver, run_worker):
    _address(world, world["orf"])
    _accept(pg_client, world, quote)
    made = _make_confirmation(pg_client, world, quote)
    _designed(pg_client, world, "order_confirmation")
    path = f"/order-confirmations/{made['id']}"
    draft = _draft(pg_client, world, path)
    assert made["number"] in draft["subject"] and "{" not in draft["subject"] + draft["body"]

    _send(pg_client, world, path, draft)
    message = mailserver.parsed()
    page = message.get_body(("html",)).get_content()
    assert made["number"] in page and ("Order total incl. VAT" in page or "Auftragssumme brutto" in page)
    assert [a.get_filename() for a in message.iter_attachments() if a.get_filename()] == [f"{made['number']}.pdf"]
    listed = pg_client.get(f"/quotes/{quote['id']}/order-confirmations", headers=_h(world)).json()
    assert [e["status"] for e in listed["order_confirmations"][0]["emails"]] == ["sent"]


def test_a_delivery_note_goes_and_a_cancelled_one_is_refused(pg_client, world, gear, mailserver, run_worker):
    _address(world, world["orf"])
    made = _make_note(pg_client, world)
    path = f"/delivery-notes/{made['id']}"
    draft = _draft(pg_client, world, path)
    _send(pg_client, world, path, draft)
    assert mailserver.parsed()["Subject"].startswith(f"Lieferschein {made['number']}")
    assert pg_client.post(f"{path}/cancel", headers=_h(world), json={"reason": "wrong"}).status_code == 200
    assert "cancelled" in _draft(pg_client, world, path, expect=409)["detail"]
    assert "cancelled" in _send(pg_client, world, path, draft, expect=409, send_again=True)["detail"]
    assert len(mailserver.messages) == 1


def test_the_equipment_list_is_made_when_sent_and_listed_on_the_project(
    pg_client, world, gear, mailserver, run_worker, gotenberg_stub
):
    _address(world, world["orf"])
    path = f"/projects/{world['project']['id']}/equipment-list"
    draft = _draft(pg_client, world, path)
    assert draft["to"] and draft["attachment_name"].startswith("equipment-")
    _designed(pg_client, world, "equipment_list")

    sent = _send(pg_client, world, path, draft)
    assert "V-Mount Battery" in gotenberg_stub["pages"][-1].decode()
    message = mailserver.parsed()
    assert [a.get_filename() for a in message.iter_attachments() if a.get_filename()] == [draft["attachment_name"]]
    assert [e["status"] for e in sent["emails"]] == ["sent"]
    listed = pg_client.get(f"{path}/emails", headers=_h(world)).json()
    assert [e["to"] for e in listed["emails"]] == [", ".join(draft["to"])]
