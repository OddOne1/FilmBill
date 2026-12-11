"""Recurring invoices (D277). Real PostgreSQL.

The thing under test is what the daily run LEAVES: a draft invoice (never a
finalized or sent one), its service period moved on, the schedule moved
forward, and the person told. The run is the service's own `run_due` on the
test database, and the Celery task is called once for real to prove it opens
its own session and does the work.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest

from apps.api.models.activity import Notification
from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyMembership
from apps.api.models.document import Document
from apps.api.models.mail_log import MailLog
from apps.api.models.recurring import RecurringInvoice
from apps.api.services import recurring_service as rec

from .test_invoices_api import SERVICE_PERIOD, _final_invoice, _inv_get, _invoice, _patch  # noqa: F401
from .test_quote_email import _h  # noqa: F401
from .test_quotes_api import gotenberg_stub, s3, world  # noqa: F401


def _make(client, world, invoice_id, every=1, first=None, end=None, expect=201, role="owner"):
    response = client.post(
        f"/invoices/{invoice_id}/recurring", headers=_h(world, role),
        json={"every_months": every, "first_run": (first or date.today()).isoformat(), "end_date": end.isoformat() if end else None},
    )
    assert response.status_code == expect, response.text
    return response.json()


def _drafts(world, source_id):
    world["db"].expire_all()
    return (
        world["db"].query(Document)
        .filter(Document.type == "invoice", Document.status == "draft", Document.company_id == world["company"].id)
        .all()
    )


def _row(world, schedule_id):
    world["db"].expire_all()
    return world["db"].get(RecurringInvoice, uuid.UUID(schedule_id))


def _invoice_with_period(client, world):
    draft = _invoice(client, world)
    _patch(client, world, draft["id"], {"service_period_start": "2026-11-01", "service_period_end": "2026-11-30"})
    from .test_invoices_api import _fin

    return _fin(client, world, draft["id"])


# ─── Dates ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "start, months, expected",
    [
        (date(2027, 1, 31), 1, date(2027, 2, 28)),   # the last day stays the last day
        (date(2027, 2, 28), 1, date(2027, 3, 31)),
        (date(2027, 1, 30), 1, date(2027, 2, 28)),   # any other day is clamped
        (date(2026, 11, 1), 1, date(2026, 12, 1)),
        (date(2026, 11, 30), 3, date(2027, 2, 28)),
        (date(2026, 12, 15), 12, date(2027, 12, 15)),
        (date(2028, 1, 31), 1, date(2028, 2, 29)),   # leap year
    ],
)
def test_add_months(start, months, expected):
    assert rec.add_months(start, months) == expected


# ─── Making a schedule ──────────────────────────────────────────────────────


def test_a_finalized_invoice_can_repeat_once_and_the_reasons_it_cannot_are_in_words(pg_client, world, s3, gotenberg_stub):
    invoice = _invoice_with_period(pg_client, world)
    made = _make(pg_client, world, invoice["id"], every=3, first=date.today() + timedelta(days=10))
    assert made["source_number"] == invoice["number"] and made["every_months"] == 3 and made["is_active"] and made["runs"] == 0
    assert made["gross"] == invoice["totals"]["gross"]
    again = _make(pg_client, world, invoice["id"], expect=409)
    assert "already repeats" in again["detail"]

    draft = _invoice(pg_client, world)
    assert "still a draft" in _make(pg_client, world, draft["id"], expect=409)["detail"]
    other = _invoice_with_period(pg_client, world)
    assert "past" in _make(pg_client, world, other["id"], first=date.today() - timedelta(days=1), expect=422)["detail"]
    assert "end date" in _make(pg_client, world, other["id"], first=date.today() + timedelta(days=5), end=date.today(), expect=422)["detail"]
    assert _make(pg_client, world, other["id"], every=0, expect=422)
    world["db"].expire_all()
    assert world["db"].query(RecurringInvoice).count() == 1


def test_the_list_names_the_source_and_filters_by_it(pg_client, world, s3, gotenberg_stub):
    first = _invoice_with_period(pg_client, world)
    second = _invoice_with_period(pg_client, world)
    _make(pg_client, world, first["id"])
    _make(pg_client, world, second["id"], every=6)
    everything = pg_client.get("/recurring-invoices", headers=_h(world)).json()["schedules"]
    assert {s["source_number"] for s in everything} == {first["number"], second["number"]}
    one = pg_client.get("/recurring-invoices", headers=_h(world), params={"source_id": second["id"]}).json()["schedules"]
    assert [s["every_months"] for s in one] == [6]


def test_only_people_who_may_edit_invoices_can_make_or_change_one(pg_client, world, s3, gotenberg_stub):
    invoice = _invoice_with_period(pg_client, world)
    assert _make(pg_client, world, invoice["id"], expect=404, role="accountant")["detail"]
    made = _make(pg_client, world, invoice["id"])
    assert pg_client.get("/recurring-invoices", headers=_h(world, "accountant")).status_code == 200
    assert pg_client.get("/recurring-invoices", headers=_h(world, "staff")).status_code == 404
    patch = pg_client.patch(
        f"/recurring-invoices/{made['id']}", headers=_h(world, "accountant"),
        json={"every_months": 1, "next_run": date.today().isoformat(), "end_date": None, "is_active": False},
    )
    assert patch.status_code == 404


# ─── The daily run ──────────────────────────────────────────────────────────


def test_a_due_schedule_makes_one_unnumbered_draft_with_the_period_moved_on_and_tells_the_person(pg_client, world, s3, gotenberg_stub):
    invoice = _invoice_with_period(pg_client, world)
    made = _make(pg_client, world, invoice["id"], every=1)
    today = date.today()
    before_drafts = len(_drafts(world, invoice["id"]))

    result = rec.run_due(world["db"], today=today)
    assert result == {"due": 1, "made": 1, "failed": 0}

    drafts = _drafts(world, invoice["id"])
    assert len(drafts) == before_drafts + 1
    (draft,) = [d for d in drafts if d.service_period_start == date(2026, 12, 1)]
    assert draft.status == "draft" and draft.number is None and draft.type == "invoice"
    assert draft.service_period_end == date(2026, 12, 31)
    detail = _inv_get(pg_client, world, str(draft.id))
    assert detail["totals"]["gross"] == invoice["totals"]["gross"] and len(detail["lines"]) == len(_inv_get(pg_client, world, invoice["id"])["lines"])

    row = _row(world, made["id"])
    assert row.runs == 1 and row.last_run_on == today and row.last_document_id == draft.id and row.last_error is None
    assert row.next_run == rec.add_months(today, 1) and row.is_active and row.period_shift_months == 1
    world["db"].expire_all()
    note = world["db"].query(Notification).filter(Notification.link == f"/invoices/{draft.id}").one()
    assert invoice["number"] in note.title
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "recurring_invoice.ran").count() == 1
    # Nothing was finalized and nothing was sent.
    assert world["db"].query(MailLog).filter(MailLog.kind == "document").count() == 0

    # Run again the same day: nothing is due.
    assert rec.run_due(world["db"], today=today) == {"due": 0, "made": 0, "failed": 0}
    assert len(_drafts(world, invoice["id"])) == before_drafts + 1


def test_a_schedule_that_is_not_due_or_is_paused_makes_nothing(pg_client, world, s3, gotenberg_stub):
    invoice = _invoice_with_period(pg_client, world)
    later = _make(pg_client, world, invoice["id"], first=date.today() + timedelta(days=3))
    assert rec.run_due(world["db"], today=date.today())["due"] == 0
    # Paused and due: still nothing.
    patch = pg_client.patch(
        f"/recurring-invoices/{later['id']}", headers=_h(world),
        json={"every_months": 1, "next_run": (date.today() + timedelta(days=3)).isoformat(), "end_date": None, "is_active": False},
    )
    assert patch.status_code == 200 and patch.json()["is_active"] is False
    assert rec.run_due(world["db"], today=date.today() + timedelta(days=10)) == {"due": 0, "made": 0, "failed": 0}


def test_a_late_run_makes_one_draft_for_the_latest_period_and_says_it_skipped(pg_client, world, s3, gotenberg_stub):
    invoice = _invoice_with_period(pg_client, world)
    made = _make(pg_client, world, invoice["id"], every=1)
    # Beat was down: the run is three intervals late.
    row = _row(world, made["id"])
    row.next_run = date.today() - timedelta(days=75)
    world["db"].commit()

    assert rec.run_due(world["db"], today=date.today())["made"] == 1
    row = _row(world, made["id"])
    assert row.runs == 1 and row.next_run > date.today() and row.period_shift_months >= 3
    draft = world["db"].get(Document, row.last_document_id)
    assert draft.service_period_start == rec.add_months(date(2026, 11, 1), row.period_shift_months)
    note = world["db"].query(Notification).filter(Notification.link == f"/invoices/{draft.id}").one()
    assert "skipped" in note.body


def test_the_last_run_ends_the_schedule(pg_client, world, s3, gotenberg_stub):
    invoice = _invoice_with_period(pg_client, world)
    made = _make(pg_client, world, invoice["id"], every=1, end=date.today() + timedelta(days=5))
    assert rec.run_due(world["db"], today=date.today())["made"] == 1
    row = _row(world, made["id"])
    assert row.is_active is False
    note = world["db"].query(Notification).filter(Notification.link == f"/invoices/{row.last_document_id}").one()
    assert "last one" in note.body
    assert rec.run_due(world["db"], today=date.today() + timedelta(days=40)) == {"due": 0, "made": 0, "failed": 0}


def test_when_the_person_who_set_it_up_has_left_no_draft_is_made_and_they_are_told_once(pg_client, world, s3, gotenberg_stub):
    invoice = _invoice_with_period(pg_client, world)
    made = _make(pg_client, world, invoice["id"], every=1)
    row = _row(world, made["id"])
    membership = (
        world["db"].query(CompanyMembership)
        .filter(CompanyMembership.user_id == row.created_by, CompanyMembership.company_id == world["company"].id)
        .one()
    )
    from datetime import datetime, timezone

    membership.revoked_at = datetime.now(timezone.utc)
    world["db"].commit()
    drafts_before = len(_drafts(world, invoice["id"]))

    assert rec.run_due(world["db"], today=date.today()) == {"due": 1, "made": 0, "failed": 1}
    row = _row(world, made["id"])
    assert "no longer in the company" in row.last_error and row.is_active and row.runs == 0
    assert len(_drafts(world, invoice["id"])) == drafts_before
    notes = world["db"].query(Notification).filter(Notification.user_id == row.created_by, Notification.title.like("A repeating invoice%")).count()
    assert notes == 1
    rec.run_due(world["db"], today=date.today())
    assert world["db"].query(Notification).filter(Notification.user_id == row.created_by, Notification.title.like("A repeating invoice%")).count() == 1


def test_the_celery_task_opens_its_own_session_and_makes_the_draft(pg_client, world, s3, gotenberg_stub):
    from apps.api.tasks import recurring_tasks

    invoice = _invoice_with_period(pg_client, world)
    made = _make(pg_client, world, invoice["id"], every=1)
    result = recurring_tasks.run_due()
    assert result["made"] == 1
    assert _row(world, made["id"]).runs == 1
