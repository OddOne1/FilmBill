"""Deliverables and review rounds (B3, D284). Real PostgreSQL.

The status moves by the actions; these tests drive the actions and read the
status, the rounds and the audit trail back. Dates are computed inside each
test, never at import.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.deliverable import Deliverable

from .test_quotes_api import _h, world  # noqa: F401


def _add(client, world, name="Main film 60 s", expect=201, role="owner", **extra):
    body = {"name": name, "format": "ProRes 422 HQ, 1920x1080", "due_date": (date.today() + timedelta(days=30)).isoformat(), "notes": None, **extra}
    response = client.post(f"/projects/{world['project']['id']}/deliverables", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _act(client, world, path, body, expect=200, role="owner", method="post"):
    response = getattr(client, method)(path, headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _send(client, world, d, expect=201, **over):
    body = {"sent_on": date.today().isoformat(), "feedback_due": (date.today() + timedelta(days=3)).isoformat(), "note": "v1 on Frame.io", **over}
    return _act(client, world, f"/deliverables/{d['id']}/rounds", body, expect=expect)


def _close(client, world, d, number, outcome, expect=200, **over):
    body = {"outcome": outcome, "closed_on": date.today().isoformat(), "feedback": "Please shorten the intro", **over}
    return _act(client, world, f"/deliverables/{d['id']}/rounds/{number}/close", body, expect=expect)


def _list(client, world, **params):
    response = client.get(f"/projects/{world['project']['id']}/deliverables", headers=_h(world), params=params)
    assert response.status_code == 200, response.text
    return response.json()["deliverables"]


def test_a_deliverable_starts_planned_and_is_listed_by_due_date_with_late_ones_marked(pg_client, world):
    later = _add(pg_client, world, "Stills package", due_date=(date.today() + timedelta(days=60)).isoformat())
    late = _add(pg_client, world, "Teaser", due_date=(date.today() - timedelta(days=2)).isoformat())
    nodate = _add(pg_client, world, "Behind the scenes", due_date=None)
    assert later["status"] == "planned" and later["late"] is False and later["rounds"] == []
    listed = _list(pg_client, world)
    assert [d["name"] for d in listed] == ["Teaser", "Stills package", "Behind the scenes"]
    assert [d["late"] for d in listed] == [True, False, False]
    assert nodate["due_date"] is None


def test_a_nameless_deliverable_is_refused_in_words(pg_client, world):
    response = pg_client.post(f"/projects/{world['project']['id']}/deliverables", headers=_h(world), json={"name": "   "})
    assert response.status_code == 422 and "no name" in response.json()["detail"]


def test_the_status_moves_by_the_actions_through_two_rounds_to_delivered(pg_client, world):
    d = _add(pg_client, world)
    sent = _send(pg_client, world, d)
    assert sent["status"] == "in_review" and [r["outcome"] for r in sent["rounds"]] == ["open"] and sent["rounds"][0]["number"] == 1
    # One round at a time.
    assert "already waiting" in _send(pg_client, world, d, expect=409)["detail"]
    # Delivered is refused while a round waits.
    assert "still waiting" in _act(pg_client, world, f"/deliverables/{d['id']}/delivered", {"delivered_on": date.today().isoformat()}, expect=409)["detail"]
    changes = _close(pg_client, world, d, 1, "changes")
    assert changes["status"] == "in_progress" and changes["rounds"][0]["outcome"] == "changes" and changes["rounds"][0]["feedback"] == "Please shorten the intro"
    second = _send(pg_client, world, d, note="v2")
    assert second["status"] == "in_review" and [r["number"] for r in second["rounds"]] == [1, 2]
    approved = _close(pg_client, world, d, 2, "approved", feedback=None)
    assert approved["status"] == "approved"
    done = _act(pg_client, world, f"/deliverables/{d['id']}/delivered", {"delivered_on": date.today().isoformat()})
    assert done["status"] == "delivered" and done["delivered_on"] == date.today().isoformat() and done["late"] is False
    # Delivered is final.
    assert "final" in _send(pg_client, world, d, expect=409)["detail"]
    assert "final" in _act(pg_client, world, f"/deliverables/{d['id']}/delivered", {"delivered_on": date.today().isoformat()}, expect=409)["detail"]
    world["db"].expire_all()
    actions = [e.action for e in world["db"].query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(d["id"])).order_by(AuditEvent.created_at)]
    assert actions == [
        "deliverable.created", "deliverable.round_sent", "deliverable.round_closed", "deliverable.round_sent",
        "deliverable.round_closed", "deliverable.delivered",
    ]


def test_a_round_cannot_be_closed_twice_or_before_it_was_sent_and_dates_are_checked(pg_client, world):
    d = _add(pg_client, world)
    assert "before the day" in _send(pg_client, world, d, feedback_due=(date.today() - timedelta(days=1)).isoformat(), expect=422)["detail"]
    _send(pg_client, world, d)
    assert "before the day the round was sent" in _close(pg_client, world, d, 1, "approved", closed_on=(date.today() - timedelta(days=1)).isoformat(), expect=422)["detail"]
    _close(pg_client, world, d, 1, "approved")
    assert "already closed" in _close(pg_client, world, d, 1, "approved", expect=409)["detail"]
    assert _act(pg_client, world, f"/deliverables/{d['id']}/rounds/9/close", {"outcome": "approved", "closed_on": date.today().isoformat()}, expect=404)
    # An outcome other than the two is refused by the shape.
    assert pg_client.post(f"/deliverables/{d['id']}/rounds/1/close", headers=_h(world), json={"outcome": "open", "closed_on": date.today().isoformat()}).status_code == 422


def test_a_round_waiting_past_its_feedback_date_is_marked(pg_client, world):
    d = _add(pg_client, world)
    sent = _send(pg_client, world, d, sent_on=(date.today() - timedelta(days=9)).isoformat(), feedback_due=(date.today() - timedelta(days=2)).isoformat())
    assert sent["rounds"][0]["waiting_late"] is True
    closed = _close(pg_client, world, d, 1, "changes")
    assert closed["rounds"][0]["waiting_late"] is False


def test_changing_and_archiving_a_deliverable(pg_client, world):
    d = _add(pg_client, world)
    changed = _act(pg_client, world, f"/deliverables/{d['id']}", {"name": "Main film 90 s", "format": None, "due_date": None, "notes": "Longer cut", "is_active": True}, method="patch")
    assert changed["name"] == "Main film 90 s" and changed["due_date"] is None and changed["notes"] == "Longer cut"
    _send(pg_client, world, d)
    refused = _act(pg_client, world, f"/deliverables/{d['id']}", {"name": "x", "is_active": False}, method="patch", expect=409)
    assert "waiting for feedback" in refused["detail"]
    _close(pg_client, world, d, 1, "changes")
    gone = _act(pg_client, world, f"/deliverables/{d['id']}", {"name": "Main film 90 s", "is_active": False}, method="patch")
    assert gone["is_active"] is False and gone["late"] is False
    assert _list(pg_client, world) == []
    assert [x["id"] for x in _list(pg_client, world, include_archived=True)] == [d["id"]]
    assert "archived" in _send(pg_client, world, d, expect=409)["detail"]


def test_staff_may_read_but_only_people_who_edit_projects_may_change(pg_client, world):
    d = _add(pg_client, world)
    assert pg_client.get(f"/projects/{world['project']['id']}/deliverables", headers=_h(world, "staff")).status_code == 200
    assert _add(pg_client, world, expect=404, role="staff")["detail"]
    assert _act(pg_client, world, f"/deliverables/{d['id']}/rounds", {"sent_on": date.today().isoformat()}, expect=404, role="staff")["detail"]
    assert pg_client.get(f"/projects/{world['project']['id']}/deliverables", headers=_h(world, "stranger")).status_code == 404
    world["db"].expire_all()
    assert world["db"].query(Deliverable).count() == 1


def test_a_deliverable_handed_over_after_its_due_date_is_no_longer_marked_late(pg_client, world):
    d = _add(pg_client, world, due_date=(date.today() - timedelta(days=3)).isoformat())
    assert d["late"] is True
    done = _act(pg_client, world, f"/deliverables/{d['id']}/delivered", {"delivered_on": date.today().isoformat()})
    assert done["status"] == "delivered" and done["late"] is False
