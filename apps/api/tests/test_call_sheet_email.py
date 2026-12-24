"""Emailing a released call sheet revision (review-and-send window). Real PostgreSQL.

**The thing under test is the message that reaches a mail server**, so the
main tests talk to the same local SMTP server as `test_quote_email.py` and
read what it received: the envelope, the headers, the attachment. The world is
the call sheet suite's (a strip with Anna and Ben booked, Clara scheduled);
the worker runs in-process through Celery's eager mode with the real
dispatcher.
"""

from __future__ import annotations

import hashlib
import uuid
from unittest.mock import patch

import pytest

from apps.api.models.activity import Notification, NotificationType
from apps.api.models.audit import AuditEvent
from apps.api.models.call_sheet import CallSheetEvent, CallSheetRevision
from apps.api.models.mail_log import MailLog

from .test_call_sheets_api import (  # noqa: F401 — fixtures are used by name
    _create,
    _h,
    _release,
    gotenberg_stub,
    s3,
    world,
)
from .test_quote_email import mailserver, queue_only, run_worker  # noqa: F401
from .test_mail_layouts import _blocks, _make as _layout, _use


def _body(**over):
    body = {"to": ["anna@example.com"], "cc": [], "subject": "Call sheet r1", "body": "Hello crew,\n\nsee attached.", "copy_to_me": False, "send_again": False}
    body.update(over)
    return body


def _send(client, world, sheet_id, number=1, expect=202, role="producer", **over):
    response = client.post(f"/call-sheets/{sheet_id}/revisions/{number}/send-email", headers=_h(world, role), json=_body(**over))
    assert response.status_code == expect, response.text
    return response.json()


def _released(client, world):
    sheet = _create(client, world, days=["2026-07-14"])
    _release(client, world, sheet["id"])
    return sheet


def _events(world, sheet_id, kind="marked_sent"):
    world["db"].expire_all()
    return (
        world["db"].query(CallSheetEvent)
        .filter(CallSheetEvent.call_sheet_id == uuid.UUID(sheet_id), CallSheetEvent.kind == kind)
        .order_by(CallSheetEvent.at)
        .all()
    )


def _mail_rows(world):
    world["db"].expire_all()
    return world["db"].query(MailLog).filter(MailLog.kind == "call_sheet").order_by(MailLog.created_at, MailLog.id).all()


def _stored(world, s3, sheet_id):
    world["db"].expire_all()
    rev = world["db"].query(CallSheetRevision).filter(CallSheetRevision.call_sheet_id == uuid.UUID(sheet_id)).one()
    return rev, s3.get_object(Bucket="filmbill-test", Key=rev.pdf_key)["Body"].read()


# ─── The window's starting point ────────────────────────────────────────────


def test_the_draft_offers_the_booked_crew_with_an_email_and_preselects_nobody(pg_client, world, s3, gotenberg_stub):
    sheet = _released(pg_client, world)
    draft = pg_client.get(f"/call-sheets/{sheet['id']}/revisions/1/email-draft", headers=_h(world)).json()
    assert draft["to"] == []
    # Booked crew of THIS strip only: not Clara (scheduled), Dora, Emil or Felix (other strip).
    assert sorted(s["address"] for s in draft["suggestions"]) == ["anna@example.com", "ben@example.com"]
    assert {s["label"] for s in draft["suggestions"]} == {"Anna Berger · Producer", "Ben Huber · DoP"}
    assert "Shoot call sheet" in draft["subject"] and "revision 1" in draft["subject"]
    assert "1000m" in draft["body"] and draft["attachment_name"] == "Shoot call sheet - revision 1.pdf"
    rev, stored = _stored(world, s3, sheet["id"])
    assert draft["attachment_bytes"] == len(stored) == rev.pdf_bytes
    assert draft["reply_to"] == "cs-producer@example.com" and draft["from_name"] == "YON Studio OG"
    assert draft["earlier"] == [] and draft["warnings"] == []


def test_a_german_sheet_gets_german_words_and_the_change_sentences(pg_client, world, s3, gotenberg_stub):
    sheet = _create(pg_client, world, days=["2026-07-14"], language="de")
    _release(pg_client, world, sheet["id"])
    pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"days": ["2026-07-14", "2026-07-15"]})
    second = _release(pg_client, world, sheet["id"])
    assert second["changes"], "the second revision should say what changed"
    draft = pg_client.get(f"/call-sheets/{sheet['id']}/revisions/2/email-draft", headers=_h(world)).json()
    assert draft["subject"].startswith("Call Sheet ") and "Revision 2" in draft["subject"]
    assert "Guten Tag" in draft["body"] and "geändert" in draft["body"] and second["changes"][0] in draft["body"]


# ─── What reaches the mail server ───────────────────────────────────────────


def test_each_address_gets_its_own_message_with_the_stored_pdf(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _released(pg_client, world)
    rev, stored = _stored(world, s3, sheet["id"])
    assert _send(pg_client, world, sheet["id"], to=["anna@example.com", "ben@example.com"], copy_to_me=True) == {"queued": 3}

    assert len(mailserver.messages) == 3, "two crew members and the sender's copy, one message each"
    envelopes = sorted(tuple(m["rcpts"]) for m in mailserver.messages)
    assert envelopes == [("anna@example.com",), ("ben@example.com",), ("cs-producer@example.com",)]
    for index in range(3):
        message = mailserver.parsed(index)
        # Nobody sees who else got it: one address in To, no Cc, no Bcc.
        assert len(message["To"].addresses) == 1 and message["Cc"] is None and message["Bcc"] is None
        assert message["Reply-To"] == "cs-producer@example.com"
        assert message["From"].addresses[0].display_name == "YON Studio OG"
        assert message["Subject"] == "Call sheet r1"
        attachment = list(message.iter_attachments())[0]
        assert attachment.get_filename() == "Shoot call sheet - revision 1.pdf"
        assert attachment.get_content() == stored and hashlib.sha256(attachment.get_content()).hexdigest() == rev.pdf_sha256


def test_the_release_log_says_sent_via_email_for_each_crew_member_but_not_for_the_copy(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _released(pg_client, world)
    _send(pg_client, world, sheet["id"], to=["anna@example.com", "ben@example.com"], copy_to_me=True)
    entries = _events(world, sheet["id"])
    assert sorted(e.payload["to"][0] for e in entries) == ["anna@example.com", "ben@example.com"]
    assert all(e.payload["via"] == "email" and e.payload["number"] == 1 and e.payload["automatic"] for e in entries)
    shown = pg_client.get(f"/call-sheets/{sheet['id']}/events", headers=_h(world)).json()["events"]
    assert [e["payload"]["via"] for e in shown if e["kind"] == "marked_sent"] == ["email", "email"]
    rows = _mail_rows(world)
    assert [r.status for r in rows] == ["sent"] * 3
    assert all(r.subject == "Call sheet revision 1" and r.company_id == world["company"].id for r in rows)
    assert all("see attached" not in (r.subject or "") + (r.detail or "") for r in rows)  # never the wording
    audits = world["db"].query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(sheet["id"])).all()
    assert sorted(a.action for a in audits).count("call_sheet.emailed") == 2 and any(a.action == "call_sheet.email_queued" for a in audits)


def test_downloading_is_logged_but_looking_in_the_window_is_not(pg_client, world, s3, gotenberg_stub):
    sheet = _released(pg_client, world)
    looked = pg_client.get(f"/call-sheets/{sheet['id']}/revisions/1/pdf", headers=_h(world), params={"log_download": "false"})
    assert looked.status_code == 200 and looked.json()["url"]
    assert _events(world, sheet["id"], "downloaded") == []
    assert pg_client.get(f"/call-sheets/{sheet['id']}/revisions/1/pdf", headers=_h(world)).status_code == 200
    assert len(_events(world, sheet["id"], "downloaded")) == 1


# ─── Refusals, each saying what to do ───────────────────────────────────────


def test_what_a_person_can_fix_is_refused_with_a_message_and_nothing_is_queued(pg_client, world, s3, gotenberg_stub, queue_only):
    sheet = _released(pg_client, world)
    cases = [
        ({"to": []}, "no recipient"),
        ({"to": ["not-an-address"]}, "is not an email address"),
        ({"subject": "  "}, "no subject"),
        ({"subject": "a\nb"}, "one line"),
        ({"body": " "}, "no text"),
        ({"cc": ["x@example.com"]}, "no Cc"),
        ({"to": [f"p{i}@example.com" for i in range(61)]}, "at most 60"),
    ]
    for over, fragment in cases:
        response = pg_client.post(f"/call-sheets/{sheet['id']}/revisions/1/send-email", headers=_h(world), json=_body(**over))
        assert response.status_code == 422, (over, response.text)
        assert fragment in response.json()["detail"], (over, response.json())
    assert queue_only == []
    assert [e.action for e in world["db"].query(AuditEvent).filter(AuditEvent.action == "call_sheet.email_queued")] == []


def test_a_revision_is_not_sent_twice_to_the_same_person_unless_asked(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _released(pg_client, world)
    _send(pg_client, world, sheet["id"])
    with patch("apps.api.services.callsheet_email_service.DOUBLE_CLICK_SECONDS", 0):
        again = _send(pg_client, world, sheet["id"], expect=409)
        assert "already emailed to anna@example.com" in again["detail"] and "Send again" in again["detail"]
        draft = pg_client.get(f"/call-sheets/{sheet['id']}/revisions/1/email-draft", headers=_h(world)).json()
        assert [e["to"] for e in draft["earlier"]] == [["anna@example.com"]]
        # Someone else on the same revision is fine; so is "Send again".
        assert _send(pg_client, world, sheet["id"], to=["ben@example.com"]) == {"queued": 1}
        assert _send(pg_client, world, sheet["id"], send_again=True) == {"queued": 1}


def test_two_clicks_in_a_row_are_one_send(pg_client, world, s3, gotenberg_stub, queue_only):
    sheet = _released(pg_client, world)
    _send(pg_client, world, sheet["id"])
    again = _send(pg_client, world, sheet["id"], to=["ben@example.com"], expect=409)
    assert "just queued" in again["detail"]
    assert len(queue_only) == 1


def test_an_unknown_revision_and_an_archived_sheet_are_refused(pg_client, world, s3, gotenberg_stub):
    sheet = _released(pg_client, world)
    assert pg_client.get(f"/call-sheets/{sheet['id']}/revisions/9/email-draft", headers=_h(world)).status_code == 404
    pg_client.post(f"/call-sheets/{sheet['id']}/archive", headers=_h(world))
    archived = _send(pg_client, world, sheet["id"], expect=422)
    assert "archived" in archived["detail"]


@pytest.mark.parametrize("role,allowed", [("producer", True), ("admin", True), ("staff", False), ("accountant", False)])
def test_who_may_email_a_call_sheet(pg_client, world, s3, gotenberg_stub, queue_only, role, allowed):
    sheet = _released(pg_client, world)
    response = pg_client.post(f"/call-sheets/{sheet['id']}/revisions/1/send-email", headers=_h(world, role), json=_body())
    assert response.status_code == (202 if allowed else 404), response.text


# ─── Failures are never silent ──────────────────────────────────────────────


def test_a_refusing_mail_server_tells_the_sender_and_writes_no_sent_line(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _released(pg_client, world)
    mailserver.refuse_rcpt = True
    _send(pg_client, world, sheet["id"])
    assert _events(world, sheet["id"]) == []
    (row,) = _mail_rows(world)
    assert row.status == "failed" and "550" in (row.detail or "")
    note = world["db"].query(Notification).filter(Notification.type == NotificationType.document).one()
    assert note.user_id == world["people"]["producer"].id and "anna@example.com" in note.title
    assert note.link == f"/projects/{world['project'].id}/call-sheets/{sheet['id']}"
    assert any(a.action == "call_sheet.email_failed" for a in world["db"].query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(sheet["id"])))


def test_a_stored_pdf_that_changed_is_never_sent(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _released(pg_client, world)
    rev, _ = _stored(world, s3, sheet["id"])
    s3.objects[rev.pdf_key] = b"%PDF-1.4 tampered"
    _send(pg_client, world, sheet["id"])
    assert mailserver.messages == []
    (row,) = _mail_rows(world)
    assert row.status == "failed" and "no longer matches" in row.detail
    assert _events(world, sheet["id"]) == []


# ─── A designed mail (DD4c) ─────────────────────────────────────────────────


def test_a_chosen_email_layout_dresses_the_call_sheet_mail_and_keeps_the_pdf(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    layout = _layout(pg_client, world, blocks=_blocks(
        {"id": "b", "type": "button", "settings": {"label_en": "Answer", "url": "{link}"}},
        {"id": "t", "type": "text", "settings": {"text_en": "For {project_name}"}},
    ))
    _use(pg_client, world, layout["id"], doc_type="call_sheet")
    sheet = _released(pg_client, world)
    rev, stored = _stored(world, s3, sheet["id"])
    _send(pg_client, world, sheet["id"], to=["anna@example.com"], body="Hello Anna, see attached.")

    message = mailserver.parsed(0)
    html = message.get_body(preferencelist=("html",)).get_content()
    assert 'role="presentation"' in html
    assert "Call sheet Shoot call sheet" in html and "Revision" in html and "14 July 2026" in html
    assert f"For {world['project'].name}" in html and "Hello Anna, see attached." in html
    # This send has no personal link, so the button that wants one is left out.
    assert "Answer" not in html and "{link}" not in html
    assert list(message.iter_attachments())[0].get_content() == stored
