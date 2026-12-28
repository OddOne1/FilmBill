"""Plain letters (DD6e). Real PostgreSQL.

What these tests are about: the page carries **the contact, the subject and the
typed text** with the placeholders filled, **no number**; it is stored as made;
a deleted one is audited; another company gets 404.
"""

from __future__ import annotations

import hashlib
import uuid

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.letter import Letter

from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401


@pytest.fixture(autouse=True)
def _pdf_service(pg_client, gotenberg_stub, s3):
    """After `pg_client`, which stubs the object store with a mock of its own."""
    return gotenberg_stub


def _body(**over):
    return {
        "language": "de", "document_date": "2026-07-06", "subject": "Ihre Anfrage vom {document_date}",
        "body": "{salutation},\n\nwir melden uns.\nZweite Zeile <b>nicht fett</b>.", "closing": "Gruss, {company_name}", **over,
    }


def _make(client, world, party, expect=201, role="owner", **over):
    response = client.post(f"/parties/{party.id}/letters", headers=_h(world, role), json=_body(**over))
    assert response.status_code == expect, response.text
    return response.json()


def test_a_letter_prints_the_contact_the_subject_and_the_text_without_a_number(pg_client, world, gotenberg_stub):
    made = _make(pg_client, world, world["orf"])
    page = gotenberg_stub["pages"][-1].decode()
    assert made["subject"] == "Ihre Anfrage vom 06.07.2026"
    for text in (world["orf"].name, made["subject"], "wir melden uns.", "Gruss, "):
        assert text in page
    assert "&lt;b&gt;nicht fett&lt;/b&gt;" in page and "{" not in page.split("</style>")[-1]
    assert "ENTWURF" not in page and "<table class=\"items" not in page

    row = world["db"].get(Letter, uuid.UUID(made["id"]))
    pdf = pg_client.get(f"/letters/{made['id']}/pdf", headers=_h(world))
    assert pdf.status_code == 200 and hashlib.sha256(pdf.content).hexdigest() == row.pdf_sha256
    listed = pg_client.get(f"/parties/{world['orf'].id}/letters", headers=_h(world)).json()
    assert [x["id"] for x in listed["letters"]] == [made["id"]]
    main = {t["kind"]: t["body"] for t in listed["texts"] if t["is_main"]}
    assert main["intro"].endswith(",") and "{" not in main["intro"] + main["closing"]


def test_the_preview_saves_nothing_and_an_empty_letter_is_refused_in_words(pg_client, world, gotenberg_stub):
    path = f"/parties/{world['orf'].id}/letters/preview"
    assert pg_client.post(path, headers=_h(world), json=_body()).status_code == 200
    assert "ENTWURF" in gotenberg_stub["pages"][-1].decode()
    assert world["db"].query(Letter).count() == 0
    assert "no subject" in _make(pg_client, world, world["orf"], expect=422, subject=" ")["detail"]
    assert "no text" in _make(pg_client, world, world["orf"], expect=422, body="  ")["detail"]


def test_a_deleted_letter_is_gone_and_audited_and_others_cannot_reach_it(pg_client, world):
    made = _make(pg_client, world, world["orf"])
    for method, path in (
        ("get", f"/letters/{made['id']}/pdf"), ("delete", f"/letters/{made['id']}"),
        ("get", f"/parties/{world['orf'].id}/letters"),
    ):
        assert getattr(pg_client, method)(path, headers=_h(world, "stranger")).status_code == 404
    assert pg_client.delete(f"/letters/{made['id']}", headers=_h(world)).status_code == 204
    assert pg_client.get(f"/letters/{made['id']}/pdf", headers=_h(world)).status_code == 404
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "letter.deleted").count() == 1
