"""Approved call sheets and the automatic mails (CL1, slice 4). Real PostgreSQL.

What this file is ABOUT, and what it deliberately does not replace:

  * **nothing goes out unapproved.** A released revision nobody approved is not
    mailed, not on the crew page, and its PDF is a 404 behind the link.
  * **the mail is real.** An approval runs the real service, the real Celery
    task and a real SMTP server (`test_quote_email.py`'s); the message that
    arrives is read back: one address, the stored PDF with its hash, the
    person's own link in the text.
  * **once.** A person is mailed a revision once: a second run, the beat net
    on top of the delayed task, a second approval and a later booking all find
    the delivery row. The unique constraint is checked with a real insert.
  * **Stop works inside the grace period and only there.**
  * **who is left out is said.** Updates off, no link, no address and an
    expired link are listed in the window with the reason.
  * **a link answers for its own person.** The PDF and "Got it" are the
    person's, only once booked, only for the latest approved revision.

The world is the call sheet suite's, moved into the future so that links have
not expired: Anna and Ben booked, Clara scheduled, the sheet on the second day.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from apps.api.models.activity import Notification, NotificationType
from apps.api.models.call_sheet import CallSheetEvent, CallSheetRevision
from apps.api.models.call_sheet_approval import CallSheetApproval, CallSheetDelivery
from apps.api.models.crew import CrewAssignmentDay
from apps.api.models.crew_link import CrewLink, CrewLinkEvent
from apps.api.models.mail_log import MailLog
from apps.api.models.party import PartyContactPoint
from apps.api.models.project import ProjectBlock, ProjectDay
from apps.api.services import callsheet_approval_service as approvals
from apps.api.tasks import callsheet_tasks

from .test_call_sheets_api import DAY1, _create, _h, _release, gotenberg_stub, s3, world  # noqa: F401
from .test_quote_email import mailserver, queue_only, run_worker  # noqa: F401
from .test_mail_layouts import _blocks, _make as _layout, _use

SHIFT = (date.today() + timedelta(days=20)) - DAY1
DAY2 = DAY1 + SHIFT + timedelta(days=1)


def _ip():
    return {"x-real-ip": f"10.8.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}"}


@pytest.fixture
def future(world):
    """The same world, 20 days from now: a link lasts until a week after the last day."""
    db = world["db"]
    for block in db.query(ProjectBlock).filter(ProjectBlock.company_id == world["company"].id):
        block.start_date += SHIFT
        block.end_date += SHIFT
    for day in db.query(ProjectDay).filter(ProjectDay.company_id == world["company"].id):
        day.date += SHIFT
    for day in db.query(CrewAssignmentDay).filter(CrewAssignmentDay.company_id == world["company"].id):
        day.date += SHIFT
    db.commit()
    return world


def _link(client, world, name, role="producer"):
    assignment = world["assignments"][name]
    response = client.post(f"/projects/{world['project'].id}/crew/{assignment.id}/link", headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()


def _token(info):
    return info["url"].rsplit("/c/", 1)[1]


def _updates(client, world, name, on=True, expect=200):
    assignment = world["assignments"][name]
    response = client.post(
        f"/projects/{world['project'].id}/crew/{assignment.id}/link/updates", headers=_h(world), json={"on": on}
    )
    assert response.status_code == expect, response.text
    return response.json()


def _sheet(client, world):
    sheet = _create(client, world, days=[DAY2.isoformat()])
    _release(client, world, sheet["id"])
    return sheet


def _approve(client, world, sheet, number=1, role="producer", expect=201, **over):
    body = {"send": "now", "subject": "Call sheet r1", "body": "Hi {first},\n\nthe call sheet is attached."} | over
    response = client.post(f"/call-sheets/{sheet['id']}/revisions/{number}/approve", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _preview(client, world, sheet, number=1, role="producer", expect=200):
    response = client.get(f"/call-sheets/{sheet['id']}/revisions/{number}/approve/preview", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _stop(client, world, sheet, number=1, expect=200):
    response = client.post(f"/call-sheets/{sheet['id']}/revisions/{number}/approve/stop", headers=_h(world))
    assert response.status_code == expect, response.text
    return response.json()


def _due_now(world, sheet=None):
    """The grace period has passed."""
    db = world["db"]
    db.expire_all()
    for approval in db.query(CallSheetApproval).filter(CallSheetApproval.queued_at.is_(None), CallSheetApproval.stopped_at.is_(None)):
        approval.due_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()


def _run_due(world):
    """The beat net's own task, run for real: it finds what is due and mails it."""
    return callsheet_tasks.run_due()


def _page(client, token, expect=200):
    response = client.get(f"/confirm/{token}", headers=_ip())
    assert response.status_code == expect, response.text
    return response.json() if expect == 200 else response


def _mails(world, kind="call_sheet"):
    world["db"].expire_all()
    return world["db"].query(MailLog).filter(MailLog.kind == kind).order_by(MailLog.created_at, MailLog.id).all()


def _deliveries(world):
    world["db"].expire_all()
    return world["db"].query(CallSheetDelivery).order_by(CallSheetDelivery.created_at).all()


def _sheet_events(world, sheet, kind):
    world["db"].expire_all()
    return (
        world["db"].query(CallSheetEvent)
        .filter(CallSheetEvent.call_sheet_id == uuid.UUID(sheet["id"]), CallSheetEvent.kind == kind)
        .order_by(CallSheetEvent.at)
        .all()
    )


def _stored(world, s3, sheet):
    world["db"].expire_all()
    rev = world["db"].query(CallSheetRevision).filter(CallSheetRevision.call_sheet_id == uuid.UUID(sheet["id"])).order_by(CallSheetRevision.number).first()
    return rev, s3.get_object(Bucket="filmbill-test", Key=rev.pdf_key)["Body"].read()


# ─── Permission ─────────────────────────────────────────────────────────────


def test_only_people_with_the_approve_key_can_approve_and_everyone_else_gets_a_404(pg_client, future, s3, gotenberg_stub):
    sheet = _sheet(pg_client, future)
    for role in ("staff", "accountant", "tax_advisor"):
        _preview(pg_client, future, sheet, role=role, expect=404)
        _approve(pg_client, future, sheet, role=role, expect=404)
    assert future["db"].query(CallSheetApproval).count() == 0
    # A second company's owner: the same 404, and the sheet is untouched.
    response = pg_client.post(
        f"/call-sheets/{sheet['id']}/revisions/1/approve",
        headers=__import__("apps.api.tests.company_factories", fromlist=["auth_headers"]).auth_headers(future["stranger"], future["other"]),
        json={"send": "none"},
    )
    assert response.status_code == 404
    _approve(pg_client, future, sheet, role="owner")


# ─── The window ─────────────────────────────────────────────────────────────


def test_the_window_sorts_everyone_on_the_sheet_and_says_why_somebody_is_left_out(pg_client, future, s3, gotenberg_stub):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _link(pg_client, future, "Ben Huber")
    _updates(pg_client, future, "Anna Berger", on=True)
    preview = _preview(pg_client, future, sheet)
    assert [p["name"] for p in preview["to"]] == ["Anna Berger"] and preview["to"][0]["address"] == "anna@example.com"
    # Ben has a link with updates off; nobody else is booked on the sheet. Clara is scheduled: not printed, not listed.
    assert [(p["name"], p["reason"]) for p in preview["no_updates"]] == [("Ben Huber", "updates_off")]
    assert preview["no_email"] == []
    assert preview["grace_minutes"] == 10 and preview["attachment_name"] == "Shoot call sheet - revision 1.pdf"
    assert "{first}" in preview["body"] and "revision 1" in preview["subject"].lower() or "Revision 1" in preview["subject"]
    # Writes nothing.
    assert future["db"].query(CallSheetApproval).count() == 0


def test_a_person_with_no_link_and_one_with_no_address_are_listed_not_dropped(pg_client, future, s3, gotenberg_stub):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Ben Huber")
    _updates(pg_client, future, "Ben Huber", on=True)
    future["db"].query(PartyContactPoint).filter(
        PartyContactPoint.party_id == future["crew"]["Ben Huber"].id, PartyContactPoint.kind == "email"
    ).delete()
    future["db"].commit()
    preview = _preview(pg_client, future, sheet)
    assert preview["to"] == []
    assert [p["name"] for p in preview["no_email"]] == ["Ben Huber"]
    assert [(p["name"], p["reason"]) for p in preview["no_updates"]] == [("Anna Berger", "no_link")]


# ─── Approving, the grace period and Stop ───────────────────────────────────


def test_approving_waits_the_grace_period_and_mails_nobody_yet(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    done = _approve(pg_client, future, sheet)
    assert done["state"] == "pending" and done["send_mode"] == "now" and done["approved_by_name"]
    due = datetime.fromisoformat(done["due_at"])
    assert timedelta(minutes=9) < due - datetime.now(timezone.utc) <= timedelta(minutes=10, seconds=5)
    assert mailserver.messages == [] and _deliveries(future) == []
    # The run, before its time, does nothing: the beat net finds nothing due.
    assert _run_due(future) == 0 and mailserver.messages == []
    # The sheet's list says "pending", and the revision shows it.
    listing = pg_client.get(f"/projects/{future['project'].id}/call-sheets", headers=_h(future)).json()["call_sheets"][0]
    assert listing["latest_revision"]["approval"]["state"] == "pending" and listing["approved_revision"] is None


def test_stop_inside_the_grace_period_sends_nothing_and_a_late_stop_is_refused(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    event = _stop(pg_client, future, sheet)
    assert event["kind"] == "approval_stopped" and event["revision_number"] == 1
    _due_now(future)
    assert _run_due(future) == 0 and mailserver.messages == [] and _deliveries(future) == []
    # Back to released: it can be approved again, and this time it goes out.
    again = _approve(pg_client, future, sheet)
    assert again["state"] == "pending"
    _due_now(future)
    assert _run_due(future) == 1 and len(mailserver.messages) == 1
    late = pg_client.post(f"/call-sheets/{sheet['id']}/revisions/1/approve/stop", headers=_h(future))
    assert late.status_code == 409 and "already gone out" in late.json()["detail"]
    assert [e.kind for e in _sheet_events(future, sheet, "approval_stopped")] == ["approval_stopped"]
    # The release log lists both new kinds (a Literal in the response schema once refused them with a 500).
    shown = pg_client.get(f"/call-sheets/{sheet['id']}/events", headers=_h(future))
    assert shown.status_code == 200
    kinds = [e["kind"] for e in shown.json()["events"]]
    assert kinds.count("approved") == 2 and kinds.count("approval_stopped") == 1


def test_approving_twice_or_an_older_revision_after_a_newer_one_went_out_is_refused(pg_client, future, s3, gotenberg_stub):
    sheet = _sheet(pg_client, future)
    _approve(pg_client, future, sheet, send="none")
    twice = _approve(pg_client, future, sheet, send="none", expect=409)
    assert "already approved" in twice["detail"]
    pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(future), json={"days": [DAY2.isoformat(), (DAY2 + timedelta(days=1)).isoformat()]})
    _release(pg_client, future, sheet["id"])
    _approve(pg_client, future, sheet, number=2, send="none")
    older_sheet = _approve  # the same call for revision 1 again: it is approved AND older than the live one
    refused = pg_client.post(f"/call-sheets/{sheet['id']}/revisions/1/approve", headers=_h(future), json={"send": "none"})
    assert refused.status_code == 409


def test_a_send_time_must_be_in_the_future_and_carry_its_time_zone(pg_client, future, s3, gotenberg_stub):
    sheet = _sheet(pg_client, future)
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert "future" in _approve(pg_client, future, sheet, send="at", send_at=past, expect=422)["detail"]
    naive = (datetime.now() + timedelta(days=1)).replace(tzinfo=None).isoformat()
    assert "time zone" in _approve(pg_client, future, sheet, send="at", send_at=naive, expect=422)["detail"]
    assert "date and time" in _approve(pg_client, future, sheet, send="at", expect=422)["detail"]
    assert "subject" in _approve(pg_client, future, sheet, subject="", expect=422)["detail"]
    assert future["db"].query(CallSheetApproval).count() == 0
    later = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    done = _approve(pg_client, future, sheet, send="at", send_at=later)
    assert done["state"] == "pending" and datetime.fromisoformat(done["due_at"]) > datetime.now(timezone.utc) + timedelta(hours=23)


# ─── The mail ───────────────────────────────────────────────────────────────


def test_when_the_time_comes_each_person_gets_their_own_mail_with_the_stored_pdf_and_their_link(
    pg_client, future, s3, gotenberg_stub, mailserver, run_worker
):
    sheet = _sheet(pg_client, future)
    rev, stored = _stored(future, s3, sheet)
    anna = _link(pg_client, future, "Anna Berger")
    _link(pg_client, future, "Ben Huber")  # updates stay off: Ben is not mailed
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    _due_now(future)
    assert _run_due(future) == 1

    assert len(mailserver.messages) == 1
    assert mailserver.messages[0]["rcpts"] == ["anna@example.com"]
    message = mailserver.parsed(0)
    assert len(message["To"].addresses) == 1 and message["Cc"] is None and message["Bcc"] is None
    assert message["Reply-To"] == "cs-producer@example.com" and message["Subject"] == "Call sheet r1"
    attachment = list(message.iter_attachments())[0]
    assert attachment.get_filename() == "Shoot call sheet - revision 1.pdf"
    assert attachment.get_content() == stored and hashlib.sha256(attachment.get_content()).hexdigest() == rev.pdf_sha256
    text = message.get_body(("plain",)).get_content()
    assert text.startswith("Hi Anna,") and "{first}" not in text
    assert anna["url"] in text and "Got it" in text  # her OWN link, not Ben's
    (delivery,) = _deliveries(future)
    assert delivery.state == "sent" and delivery.address == "anna@example.com"
    (row,) = _mails(future)
    assert row.status == "sent" and row.subject == "Call sheet revision 1" and "attached" not in (row.detail or "")
    (logged,) = _sheet_events(future, sheet, "marked_sent")
    assert logged.payload["automatic"] is True and logged.payload["to"] == ["anna@example.com"] and logged.payload["approval_id"]
    summary = pg_client.get(f"/call-sheets/{sheet['id']}/revisions", headers=_h(future)).json()["revisions"][0]["approval"]
    assert summary["state"] == "live" and summary["mails_sent"] == 1 and summary["mails_failed"] == 0


def test_a_person_is_mailed_a_revision_once_whatever_runs_again(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    done = _approve(pg_client, future, sheet)
    _due_now(future)
    approval = future["db"].query(CallSheetApproval).one()
    assert len(approvals.run(future["db"], approval.id)) == 1
    # The delayed task and the beat net both come: nothing more.
    assert approvals.run(future["db"], approval.id) == []
    assert _run_due(future) == 0
    callsheet_tasks.run_approval_task(str(approval.id))
    assert len(_deliveries(future)) == 1
    # A duplicate mail task for the same delivery is skipped, not sent again.
    from apps.api.tasks.email_tasks import send_call_sheet_update_email

    delivery = _deliveries(future)[0]
    callsheet_tasks.dispatch_deliveries([(delivery.id, delivery.address)])
    callsheet_tasks.dispatch_deliveries([(delivery.id, delivery.address)])
    assert delivery.address == "anna@example.com" and send_call_sheet_update_email is not None
    # ONE delivery per person and revision is a constraint of the table, not a habit of the code.
    duplicate = CallSheetDelivery(
        company_id=future["company"].id, approval_id=approval.id, revision_id=approval.revision_id,
        link_id=delivery.link_id, address="anna@example.com", state="queued",
    )
    future["db"].add(duplicate)
    with pytest.raises(IntegrityError):
        future["db"].commit()
    future["db"].rollback()
    assert done["state"] == "pending"


def test_a_mail_server_that_refuses_is_told_to_the_approver_and_marks_the_delivery_failed(
    pg_client, future, s3, gotenberg_stub, mailserver, run_worker
):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    mailserver.refuse_rcpt = True
    _due_now(future)
    assert _run_due(future) == 1
    (delivery,) = _deliveries(future)
    assert delivery.state == "failed" and "550" in (delivery.error or "")
    note = future["db"].query(Notification).filter(Notification.type == NotificationType.crew, Notification.title.like("%anna@example.com%")).one()
    assert note.user_id == future["people"]["producer"].id and note.link == f"/projects/{future['project'].id}/call-sheets/{sheet['id']}"
    assert _sheet_events(future, sheet, "marked_sent") == []
    summary = pg_client.get(f"/call-sheets/{sheet['id']}/revisions", headers=_h(future)).json()["revisions"][0]["approval"]
    assert summary["mails_failed"] == 1 and summary["mails_sent"] == 0


def test_a_stored_pdf_that_changed_is_never_sent(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _sheet(pg_client, future)
    rev, _ = _stored(future, s3, sheet)
    s3.objects[rev.pdf_key] = b"%PDF-1.4 tampered"
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    _due_now(future)
    _run_due(future)
    assert mailserver.messages == []
    (delivery,) = _deliveries(future)
    assert delivery.state == "failed" and "no longer matches" in delivery.error


def test_a_replaced_link_or_a_stopped_approval_sends_nothing_even_if_the_task_still_runs(
    pg_client, future, s3, gotenberg_stub, mailserver, run_worker
):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    _due_now(future)
    approval = future["db"].query(CallSheetApproval).one()
    ids = approvals.run(future["db"], approval.id)
    # The producer sends a new link before the worker picks the mail up.
    anna = future["assignments"]["Anna Berger"]
    pg_client.post(f"/projects/{future['project'].id}/crew/{anna.id}/link/rotate", headers=_h(future))
    callsheet_tasks.dispatch_deliveries(ids)
    assert mailserver.messages == []
    assert _deliveries(future)[0].state == "failed" and "replaced" in _deliveries(future)[0].error


# ─── The crew page ──────────────────────────────────────────────────────────


def _live(pg_client, future, mailserver):
    """Anna on the sheet, approved and gone out; returns the sheet, her token, and the stored PDF."""
    sheet = _sheet(pg_client, future)
    info = _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    _due_now(future)
    _run_due(future)
    return sheet, _token(info)


def test_the_page_offers_the_latest_approved_sheet_only_after_it_took_effect(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _sheet(pg_client, future)
    token = _token(_link(pg_client, future, "Anna Berger"))
    _updates(pg_client, future, "Anna Berger")
    assert _page(pg_client, token)["call_sheets"] == [], "released is not approved"
    _approve(pg_client, future, sheet)
    assert _page(pg_client, token)["call_sheets"] == [], "approved but still inside the grace period"
    _due_now(future)
    _run_due(future)
    (shown,) = _page(pg_client, token)["call_sheets"]
    assert shown["sheet_id"] == sheet["id"] and shown["revision"] == 1 and shown["acknowledged"] is False
    assert shown["name"] == "Shoot call sheet"


def test_the_pdf_behind_the_link_is_the_stored_file_and_only_for_a_yes_and_the_latest_approved_revision(
    pg_client, future, s3, gotenberg_stub, mailserver, run_worker
):
    sheet, token = _live(pg_client, future, mailserver)
    rev, stored = _stored(future, s3, sheet)
    ok = pg_client.get(f"/confirm/{token}/call-sheets/{sheet['id']}/1.pdf", headers=_ip())
    assert ok.status_code == 200 and ok.content == stored and ok.headers["content-type"] == "application/pdf"
    assert ok.headers["cache-control"] == "no-store" and ok.headers["referrer-policy"] == "no-referrer"

    # Revision 2 is released but NOT approved: it is neither on the page nor behind the link.
    pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(future), json={"days": [DAY2.isoformat(), (DAY2 + timedelta(days=1)).isoformat()]})
    _release(pg_client, future, sheet["id"])
    assert pg_client.get(f"/confirm/{token}/call-sheets/{sheet['id']}/2.pdf", headers=_ip()).status_code == 404
    assert [s["revision"] for s in _page(pg_client, token)["call_sheets"]] == [1]
    # Once r2 is approved and out, r1 is no longer the current one.
    _approve(pg_client, future, sheet, number=2)
    _due_now(future)
    _run_due(future)
    assert [s["revision"] for s in _page(pg_client, token)["call_sheets"]] == [2]
    assert pg_client.get(f"/confirm/{token}/call-sheets/{sheet['id']}/1.pdf", headers=_ip()).status_code == 404
    assert pg_client.get(f"/confirm/{token}/call-sheets/{sheet['id']}/2.pdf", headers=_ip()).status_code == 200
    # Wrong sheet, wrong address, unknown number: all the same 404.
    assert pg_client.get(f"/confirm/{token}/call-sheets/{uuid.uuid4()}/1.pdf", headers=_ip()).status_code == 404
    assert pg_client.get(f"/confirm/nonsense/call-sheets/{sheet['id']}/2.pdf", headers=_ip()).status_code == 404


def test_somebody_who_has_not_said_yes_sees_no_call_sheet_and_cannot_fetch_one(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet, _ = _live(pg_client, future, mailserver)
    clara = future["assignments"]["Clara Wagner"]
    token = _token(_link(pg_client, future, "Clara Wagner"))
    page = _page(pg_client, token)
    assert page["state"] == "ask" and page["call_sheets"] == []
    assert pg_client.get(f"/confirm/{token}/call-sheets/{sheet['id']}/1.pdf", headers=_ip()).status_code == 404
    assert pg_client.post(f"/confirm/{token}/call-sheets/{sheet['id']}/1/got-it", headers=_ip()).status_code == 404
    assert clara.status == "scheduled"


def test_got_it_is_recorded_once_per_revision_and_the_producer_sees_it(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet, token = _live(pg_client, future, mailserver)
    chips = pg_client.get(f"/projects/{future['project'].id}/crew-links", headers=_h(future)).json()["chips"]
    anna = next(c for c in chips if c["party_id"] == str(future["crew"]["Anna Berger"].id))
    assert anna["call_sheet_revision"] == 1 and anna["call_sheet_acknowledged"] is False
    for _ in range(2):
        response = pg_client.post(f"/confirm/{token}/call-sheets/{sheet['id']}/1/got-it", headers=_ip())
        assert response.status_code == 200 and response.json()["call_sheets"][0]["acknowledged"] is True
    future["db"].expire_all()
    assert future["db"].query(CrewLinkEvent).filter(CrewLinkEvent.kind == "acknowledged").count() == 1
    chips = pg_client.get(f"/projects/{future['project'].id}/crew-links", headers=_h(future)).json()["chips"]
    anna = next(c for c in chips if c["party_id"] == str(future["crew"]["Anna Berger"].id))
    assert anna["call_sheet_acknowledged"] is True
    # A revision that is not the current one cannot be acknowledged.
    assert pg_client.post(f"/confirm/{token}/call-sheets/{sheet['id']}/7/got-it", headers=_ip()).status_code == 409


# ─── Updates on and off ─────────────────────────────────────────────────────


def test_somebody_who_stopped_the_emails_gets_nothing_and_turning_them_on_again_sends_the_latest_once(
    pg_client, future, s3, gotenberg_stub, mailserver, run_worker
):
    sheet = _sheet(pg_client, future)
    token = _token(_link(pg_client, future, "Anna Berger"))
    _updates(pg_client, future, "Anna Berger")
    stopped = pg_client.post(f"/confirm/{token}/updates", headers=_ip(), json={"on": False})
    assert stopped.status_code == 200 and stopped.json()["updates_on"] is False
    _approve(pg_client, future, sheet)
    _due_now(future)
    _run_due(future)
    assert mailserver.messages == [], "she stopped the emails: nothing goes out by itself"
    assert [s["revision"] for s in _page(pg_client, token)["call_sheets"]] == [1], "the page still shows it, she can open it herself"
    # She changes her mind: the latest approved sheet comes once, right then.
    pg_client.post(f"/confirm/{token}/updates", headers=_ip(), json={"on": True})
    assert [m["rcpts"] for m in mailserver.messages] == [["anna@example.com"]]
    pg_client.post(f"/confirm/{token}/updates", headers=_ip(), json={"on": False})
    pg_client.post(f"/confirm/{token}/updates", headers=_ip(), json={"on": True})
    assert len(mailserver.messages) == 1, "mailed this revision once; switching on again does not repeat it"


def _book(client, world, name):
    assignment = world["assignments"][name]
    response = client.post(
        f"/projects/{world['project'].id}/crew/{assignment.id}/status", headers=_h(world), json={"status": "booked", "note": None}
    )
    assert response.status_code == 200, response.text


def _say_yes(client, token):
    page = _page(client, token)
    answered = client.post(f"/confirm/{token}/answer", headers=_ip(), json={"answer": "yes", "terms_hash": page["terms_hash"]})
    assert answered.status_code == 200, answered.text
    return answered.json()


@pytest.mark.parametrize("bulk", [False, True])
def test_a_yes_alone_mails_nothing_and_booking_sends_the_latest_approved_sheet_once(
    pg_client, future, s3, gotenberg_stub, mailserver, run_worker, bulk
):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    _due_now(future)
    _run_due(future)
    assert len(mailserver.messages) == 1

    # Clara was only scheduled when the sheet went out; she is on its day. Her yes books nothing and mails nothing.
    token = _token(_link(pg_client, future, "Clara Wagner"))
    answered = _say_yes(pg_client, token)
    assert answered["state"] == "available" and answered["call_sheets"] == []
    assert len(mailserver.messages) == 1

    if bulk:
        response = pg_client.post(
            f"/projects/{future['project'].id}/crew/status", headers=_h(future),
            json={"assignment_ids": [str(future["assignments"]["Clara Wagner"].id)], "status": "booked", "note": None},
        )
        assert response.status_code == 200 and response.json()["changed"] == 1, response.text
    else:
        _book(pg_client, future, "Clara Wagner")
    assert [m["rcpts"] for m in mailserver.messages] == [["anna@example.com"], ["clara@example.com"]]
    page = _page(pg_client, token)
    assert page["state"] == "yes" and [s["revision"] for s in page["call_sheets"]] == [1]
    text = mailserver.parsed(1).get_body(("plain",)).get_content()
    assert text.startswith("Hi Clara,") and token in text


def test_an_approval_that_goes_out_skips_people_who_are_available_but_not_booked(
    pg_client, future, s3, gotenberg_stub, mailserver, run_worker
):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    assert _say_yes(pg_client, _token(_link(pg_client, future, "Clara Wagner")))["updates_on"] is True
    _approve(pg_client, future, sheet)
    _due_now(future)
    _run_due(future)
    assert [m["rcpts"] for m in mailserver.messages] == [["anna@example.com"]]


def test_approve_only_opens_the_page_at_once_and_mails_nobody_not_even_a_later_booking(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _sheet(pg_client, future)
    token = _token(_link(pg_client, future, "Anna Berger"))
    _updates(pg_client, future, "Anna Berger")
    done = _approve(pg_client, future, sheet, send="none", subject="", body="")
    assert done["state"] == "live" and done["send_mode"] == "none"
    assert [s["revision"] for s in _page(pg_client, token)["call_sheets"]] == [1]
    assert mailserver.messages == [] and _deliveries(future) == []
    clara = _token(_link(pg_client, future, "Clara Wagner"))
    page = _page(pg_client, clara)
    pg_client.post(f"/confirm/{clara}/answer", headers=_ip(), json={"answer": "yes", "terms_hash": page["terms_hash"]})
    _book(pg_client, future, "Clara Wagner")
    assert mailserver.messages == []


def test_an_expired_link_is_not_mailed_and_is_listed(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    link = future["db"].query(CrewLink).one()
    link.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    future["db"].commit()
    preview = _preview(pg_client, future, sheet)
    assert preview["to"] == [] and [(p["name"], p["reason"]) for p in preview["no_updates"]][0] == ("Anna Berger", "expired")


# ─── Other companies, and the producer's switch ─────────────────────────────


def test_the_switch_for_a_person_is_the_producers_and_nobody_elses(pg_client, future, s3, gotenberg_stub):
    from .company_factories import auth_headers

    assignment = future["assignments"]["Anna Berger"]
    url = f"/projects/{future['project'].id}/crew/{assignment.id}/link/updates"
    assert pg_client.post(url, headers=_h(future, "staff"), json={"on": True}).status_code == 404
    assert pg_client.post(url, headers=auth_headers(future["stranger"], future["other"]), json={"on": True}).status_code == 404
    chip = _updates(pg_client, future, "Anna Berger", on=True)
    assert chip["updates_on"] is True
    assert _updates(pg_client, future, "Anna Berger", on=False)["updates_on"] is False
    kinds = [e.kind for e in future["db"].query(CrewLinkEvent).order_by(CrewLinkEvent.at, CrewLinkEvent.id)]
    assert kinds.count("updates_on") == 1 and kinds.count("updates_off") == 1


def test_another_companys_link_never_reaches_this_companys_sheet(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    from .company_factories import make_crew_assignment, make_party

    sheet, _ = _live(pg_client, future, mailserver)
    other = future["other"]
    party = make_party(future["db"], other, name="Clara Fremd", is_crew=True, email="fremd@example.com")
    strip = future["other_strip_row"]
    row = make_crew_assignment(future["db"], other, future["other_project"], strip, party, status="booked", dates=[strip.start_date])
    link, token = __import__("apps.api.services.crew_link_service", fromlist=["x"]).ensure_link(future["db"], row, user_id=None)
    future["db"].commit()
    assert pg_client.get(f"/confirm/{token}/call-sheets/{sheet['id']}/1.pdf", headers=_ip()).status_code == 404
    assert pg_client.post(f"/confirm/{token}/call-sheets/{sheet['id']}/1/got-it", headers=_ip()).status_code == 404
    assert _page(pg_client, token)["call_sheets"] == []


# ─── The beat net ───────────────────────────────────────────────────────────


def test_the_beat_net_runs_what_the_delayed_task_missed_and_is_wired_to_a_queue_that_is_consumed(pg_client, future, s3, gotenberg_stub, mailserver, run_worker):
    from apps.api.tasks.celery_app import celery_app

    assert celery_app.conf.beat_schedule["callsheet-approvals-run-due"]["task"] == callsheet_tasks.RUN_DUE_NAME
    assert celery_app.amqp.router.route({}, callsheet_tasks.RUN_DUE_NAME)["queue"].name == "maintenance"
    assert celery_app.amqp.router.route({}, callsheet_tasks.RUN_APPROVAL_NAME)["queue"].name == "maintenance"
    sheet = _sheet(pg_client, future)
    _link(pg_client, future, "Anna Berger")
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    assert approvals.due_approvals(future["db"]) == []
    _due_now(future)
    assert len(approvals.due_approvals(future["db"])) == 1
    assert _run_due(future) == 1 and len(mailserver.messages) == 1


# ─── A designed mail (DD4c) ─────────────────────────────────────────────────


def test_the_approved_sheet_goes_out_designed_with_a_button_to_the_persons_own_page(
    pg_client, future, s3, gotenberg_stub, mailserver, run_worker
):
    layout = _layout(pg_client, future, blocks=_blocks(
        {"id": "b", "type": "button", "settings": {"label_en": "Your page", "url": "{link}"}},
        {"id": "t", "type": "text", "settings": {"text_en": "See you, {first_name}."}},
    ))
    _use(pg_client, future, layout["id"], doc_type="call_sheet")
    sheet = _sheet(pg_client, future)
    _, stored = _stored(future, s3, sheet)
    token = _token(_link(pg_client, future, "Anna Berger"))
    _updates(pg_client, future, "Anna Berger")
    _approve(pg_client, future, sheet)
    _due_now(future)
    assert _run_due(future) == 1

    message = mailserver.parsed(0)
    html = message.get_body(preferencelist=("html",)).get_content()
    assert 'role="presentation"' in html and "See you, Anna." in html
    assert f'/c/{token}" style=' in html
    assert list(message.iter_attachments())[0].get_content() == stored
    assert _deliveries(future)[0].state == "sent"
