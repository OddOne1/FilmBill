"""Sending a stored document, and a contact's Documents tab (V3). Real PostgreSQL and a real SMTP server.

What these tests are about: the server **receives** the very bytes that are
stored, with their own file type; who may send (edit rights on the folder, and
a folder nobody may open does not exist for the caller); a second send needs a
tick; a document trashed after it was queued does not go out; and the contact's
tab lists only the documents of that contact that the caller may open.
"""

from __future__ import annotations

import hashlib
import uuid

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.services import quote_email_service as qe
from apps.api.tasks.celery_app import _dispatch_task

from .test_quote_email import _address, _h, eager_celery, mailserver, queue_only, run_worker  # noqa: F401
from .test_vault import PDF, _setup, _share, _upload, _user, png, s3, world  # noqa: F401


@pytest.fixture(autouse=True)
def _services(pg_client, s3):  # noqa: F811 - the vault's fake store replaces pg_client's mock
    return s3


def _stored(client, world, folder="Quotes received", data=PDF, filename="offer.pdf", **form):
    folders = _setup(client, world)
    made = _upload(client, world, folders[folder]["id"], data=data, filename=filename, party_id=str(world["orf"].id), **form)
    return folders, made["file"]


def _draft(client, world, file_id, role="owner", expect=200):
    response = client.get(f"/vault/files/{file_id}/email-draft", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _send(client, world, file_id, draft, role="owner", expect=202, **over):
    body = {"to": draft["to"], "cc": [], "subject": draft["subject"], "body": draft["body"], **over}
    response = client.post(f"/vault/files/{file_id}/send-email", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def test_the_server_receives_the_stored_bytes_and_a_second_send_needs_a_tick(pg_client, world, mailserver, run_worker):
    _address(world, world["orf"])
    _, file = _stored(pg_client, world)
    draft = _draft(pg_client, world, file["id"])
    assert draft["to"] and draft["attachment_name"] == "offer.pdf" and draft["attachment_bytes"] == len(PDF)
    assert "offer.pdf" in draft["subject"] and "{" not in draft["subject"] + draft["body"]

    sent = _send(pg_client, world, file["id"], draft)
    message = mailserver.parsed()
    (attached,) = list(message.iter_attachments())
    assert attached.get_filename() == "offer.pdf" and attached.get_content_type() == "application/pdf"
    assert hashlib.sha256(attached.get_content()).hexdigest() == hashlib.sha256(PDF).hexdigest()
    assert sent["id"] == file["id"]
    assert [e["status"] for e in pg_client.get(f"/vault/files/{file['id']}", headers=_h(world)).json()["emails"]] == ["sent"]

    assert _draft(pg_client, world, file["id"])["earlier"][0]["to"] == draft["to"]
    assert "Send again" in _send(pg_client, world, file["id"], draft, expect=409)["detail"]
    _send(pg_client, world, file["id"], draft, send_again=True)
    assert len(mailserver.messages) == 2


def test_a_picture_goes_with_its_own_file_type_and_what_the_person_typed_is_filled_in(pg_client, world, mailserver, run_worker):
    _address(world, world["orf"])
    _, file = _stored(pg_client, world, folder="Images", data=png(), filename="recce.png", kind="photo")
    draft = _draft(pg_client, world, file["id"])
    _send(pg_client, world, file["id"], draft, subject="Photo {file_name}", body="{salutation}\nFile: {file_name} {not_a_word}")
    message = mailserver.parsed()
    assert message["Subject"] == "Photo recce.png"
    (attached,) = list(message.iter_attachments())
    assert attached.get_content_type() == "image/png" and attached.get_filename() == "recce.png"
    text = message.get_body(("plain", "html")).get_content()
    assert "File: recce.png {not_a_word}" in text


def test_who_may_send(pg_client, world, mailserver, queue_only):
    _address(world, world["orf"])
    folders, file = _stored(pg_client, world, folder="Contracts")  # restricted: owner, admin, producer by default
    draft = _draft(pg_client, world, file["id"])
    # Someone who cannot open the folder gets what a stranger gets.
    assert _draft(pg_client, world, file["id"], role="accountant", expect=404)
    assert pg_client.post(
        f"/vault/files/{file['id']}/send-email", headers=_h(world, "accountant"),
        json={"to": ["a@example.com"], "subject": "s", "body": "b"},
    ).status_code == 404
    # Someone who may only look cannot send.
    _share(pg_client, world, folders["Contracts"]["id"], [{"user_id": _user(world, "accountant"), "level": "view"}])
    assert _draft(pg_client, world, file["id"], role="accountant", expect=404)
    assert queue_only == []
    # Someone who may edit can.
    _share(pg_client, world, folders["Contracts"]["id"], [{"user_id": _user(world, "accountant"), "level": "edit"}])
    assert _draft(pg_client, world, file["id"], role="accountant")["attachment_name"] == "offer.pdf"
    _send(pg_client, world, file["id"], draft, role="accountant")
    assert len(queue_only) == 1


def test_a_document_trashed_after_queueing_does_not_go_out(pg_client, world, mailserver, queue_only):
    _address(world, world["orf"])
    _, file = _stored(pg_client, world)
    draft = _draft(pg_client, world, file["id"])
    _send(pg_client, world, file["id"], draft)
    assert [e["status"] for e in pg_client.get(f"/vault/files/{file['id']}", headers=_h(world)).json()["emails"]] == ["queued"]
    assert "waiting" in _send(pg_client, world, file["id"], draft, expect=409)["detail"]
    assert pg_client.delete(f"/vault/files/{file['id']}", headers=_h(world)).status_code == 204

    ((task, args, kwargs),) = queue_only
    with eager_celery():
        _dispatch_task(task, args, kwargs)
    assert mailserver.messages == []
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "vault_file.email_failed").count() == 1


def _big(megabytes: float, extra: int = 0) -> bytes:
    """A real PDF-shaped body of exactly this size: the stored size is what the rule reads, so nothing is faked."""
    size = int(megabytes * 1024 * 1024) + extra
    return PDF + b"%" + b"x" * (size - len(PDF) - 1)


def test_a_file_without_a_contact_says_what_to_do(pg_client, world):
    folders = _setup(pg_client, world)
    made = _upload(pg_client, world, folders["Quotes received"]["id"], filename="loose.pdf")["file"]
    draft = _draft(pg_client, world, made["id"])
    assert draft["to"] == [] and "not linked to a contact" in draft["warnings"][0]
    assert draft["needs_approval"] is False


def test_a_large_file_needs_a_tick_and_the_server_receives_all_of_it(pg_client, world, mailserver, run_worker):
    """D367: above 15 MB the sender must confirm; then the very bytes arrive (the mail is about a third bigger than the file)."""
    _address(world, world["orf"])
    data = _big(16)
    _, file = _stored(pg_client, world, data=data, filename="showreel.pdf")
    draft = _draft(pg_client, world, file["id"])
    assert draft["attachment_bytes"] == len(data) and draft["needs_approval"] is True and draft["warnings"] == []
    asked = _send(pg_client, world, file["id"], draft, expect=409)
    assert "16.0 MB" in asked["detail"] and "Tick" in asked["detail"]
    assert mailserver.messages == []
    _send(pg_client, world, file["id"], draft, confirm_large=True)
    (attached,) = list(mailserver.parsed().iter_attachments())
    assert hashlib.sha256(attached.get_content()).hexdigest() == hashlib.sha256(data).hexdigest()


def test_the_edges_of_the_two_limits(pg_client, world, queue_only):
    """Exactly 15 MB goes without a tick; exactly 20 MB goes with one; a byte more than 20 MB never goes."""
    _address(world, world["orf"])
    folders = _setup(pg_client, world)
    where = folders["Quotes received"]["id"]

    def stored(data, name):
        return _upload(pg_client, world, where, data=data, filename=name, party_id=str(world["orf"].id))["file"]

    fifteen = stored(_big(15), "fifteen.pdf")
    assert _draft(pg_client, world, fifteen["id"])["needs_approval"] is False
    _send(pg_client, world, fifteen["id"], _draft(pg_client, world, fifteen["id"]))

    twenty = stored(_big(20), "twenty.pdf")
    draft = _draft(pg_client, world, twenty["id"])
    assert draft["needs_approval"] is True and draft["warnings"] == []
    _send(pg_client, world, twenty["id"], draft, expect=409)
    _send(pg_client, world, twenty["id"], draft, confirm_large=True)

    over = stored(_big(20, extra=1), "over.pdf")
    draft = _draft(pg_client, world, over["id"])
    assert draft["needs_approval"] is False and any("up to 20 MB" in w for w in draft["warnings"])
    refused = _send(pg_client, world, over["id"], draft, expect=422, confirm_large=True)  # a tick does not lift the limit
    assert "20.0 MB" in refused["detail"] and "another way" in refused["detail"]
    assert len(queue_only) == 2


def test_the_other_pages_keep_their_15_mb_and_ask_nothing(pg_client, world):
    from apps.api.services import page_email_service as pages

    assert pages.limit_for("letter") == qe.MAX_PDF_BYTES == 15 * 1024 * 1024
    assert pages.limit_for(pages.VAULT) == 20 * 1024 * 1024


def test_another_company_cannot_compose_or_send_it(pg_client, world):
    _, file = _stored(pg_client, world)
    assert pg_client.get(f"/vault/files/{file['id']}/email-draft", headers=_h(world, "stranger")).status_code == 404
    body = {"to": ["a@example.com"], "subject": "s", "body": "b"}
    assert pg_client.post(f"/vault/files/{file['id']}/send-email", headers=_h(world, "stranger"), json=body).status_code == 404


# ─── A contact's Documents tab ──────────────────────────────────────────────


def _tab(client, world, party_id, role="owner", expect=200):
    response = client.get("/vault/search", headers=_h(world, role), params={"party_id": str(party_id)})
    assert response.status_code == expect, response.text
    return response.json()["files"] if expect == 200 else None


def test_a_contacts_tab_lists_only_its_own_documents_that_the_caller_may_open(pg_client, world):
    folders = _setup(pg_client, world)
    mine = _upload(pg_client, world, folders["Quotes received"]["id"], filename="offer.pdf", party_id=str(world["orf"].id))["file"]
    secret = _upload(pg_client, world, folders["Contracts"]["id"], filename="contract.pdf", party_id=str(world["orf"].id))["file"]
    _upload(pg_client, world, folders["Quotes received"]["id"], filename="other.pdf")  # no contact
    assert {f["id"] for f in _tab(pg_client, world, world["orf"].id)} == {mine["id"], secret["id"]}
    # The accountant cannot open Contracts, so it is not on the tab (and not counted anywhere).
    assert {f["id"] for f in _tab(pg_client, world, world["orf"].id, role="accountant")} == {mine["id"]}
    # A contact that is not in the caller's company does not exist.
    _tab(pg_client, world, uuid.uuid4(), expect=404)


def test_a_contact_of_another_company_has_no_tab(pg_client, world):
    folders = _setup(pg_client, world)
    _upload(pg_client, world, folders["Quotes received"]["id"], filename="offer.pdf", party_id=str(world["orf"].id))
    _tab(pg_client, world, world["orf"].id, role="stranger", expect=404)
