"""Crew confirm links (CL1): the no-login page and the producer's side. Real PostgreSQL.

What this file is ABOUT, and what it deliberately does not replace:

  * **a read changes nothing.** Mail scanners open links. The page is fetched
    and the booking, the events and the notifications are compared before and
    after; only a diagnostic timestamp may move.
  * **an answer is a real booking change.** It goes through the producers' own
    status path, so the assignment row, the audit log (with no user), the
    dashboard to-dos and the producers' notifications are read back from the
    database, not from the response.
  * **an answer binds to what the person saw.** The terms are changed behind
    the person's back and the stale answer is refused, with the booking untouched.
  * **the address is a credential.** Wrong, replaced and cancelled addresses
    are a 404 (or the "no longer valid" page for a known one), many wrong
    ones a 429, and a link answers for ITS job only.
  * **the mail is real.** The producer's "Ask" goes through the real Celery
    task and a real SMTP server (`test_quote_email.py`'s) and the message that
    arrives is read back: one address, the link in the text, the history
    written only when the server took it.
  * **no rate, no other person** anywhere on the page's JSON.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from icalendar import Calendar

from apps.api.models.activity import Notification, NotificationType
from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.crew import CrewAssignment
from apps.api.models.crew_link import CrewLink, CrewLinkEvent
from apps.api.models.mail_log import MailLog
from apps.api.models.project import Project
from apps.api.services import crew_link_service as service

from .company_factories import make_crew_assignment, make_party, make_project, make_project_block
from .test_quote_email import mailserver, queue_only, run_worker  # noqa: F401
from .test_mail_layouts import _blocks, _make as _layout, _use
from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401 — fixtures are used by name

START = date.today() + timedelta(days=30)
DAYS = [START, START + timedelta(days=1), START + timedelta(days=2)]
VIENNA = ZoneInfo("Europe/Vienna")


def _ip():
    return {"x-real-ip": f"10.9.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}"}


@pytest.fixture
def job(pg_client, world):
    """Anna, crew with an email and a rate, `scheduled` on three days of a strip;
    Ben on the same strip; and a second company's crew member with a job of its own."""
    db, company = world["db"], world["company"]
    company.timezone = "Europe/Vienna"
    project = db.get(Project, uuid.UUID(world["project"]["id"]))
    block = make_project_block(db, company, project, start_date=DAYS[0], end_date=DAYS[-1], label="Graz shoot")
    block.default_call_time = time(7, 0)
    block.default_wrap_time = time(19, 0)
    block.location = "Studio 3, Grazer Straße 5, Graz"
    anna = make_party(db, company, type="person", name="Anna Berger", is_crew=True, email="anna@example.com")
    anna.first_name, anna.last_name, anna.language = "Anna", "Berger", "en"
    ben = make_party(db, company, type="person", name="Ben Huber", is_crew=True, email="ben@example.com")
    ben.first_name, ben.last_name = "Ben", "Huber"
    db.commit()
    a = make_crew_assignment(db, company, project, block, anna, dates=DAYS)
    a.day_rate = 450
    b = make_crew_assignment(db, company, project, block, ben, dates=DAYS[:1])
    db.commit()
    other = world["other"]
    other_project = make_project(db, other, name="Fremdprojekt", project_number="PRJ-2026-901", start_date=DAYS[0])
    other_block = make_project_block(db, other, other_project, start_date=DAYS[0], end_date=DAYS[0])
    other_party = make_party(db, other, name="Clara Fremd", is_crew=True, email="clara@example.com")
    other_assignment = make_crew_assignment(db, other, other_project, other_block, other_party, dates=DAYS[:1])
    return {
        "project": project, "block": block, "anna": anna, "ben": ben, "a": a, "b": b,
        "other_project": other_project, "other_assignment": other_assignment,
    }


def _make(client, world, job, which="a", role="owner", expect=200):
    response = client.post(
        f"/projects/{job['project'].id}/crew/{job[which].id}/link", headers=_h(world, role)
    )
    assert response.status_code == expect, response.text
    return response.json()


def _token(info):
    return info["url"].rsplit("/c/", 1)[1]


def _page(client, token, expect=200, lang=None):
    response = client.get(f"/confirm/{token}" + (f"?lang={lang}" if lang else ""), headers=_ip())
    assert response.status_code == expect, response.text
    return response.json() if expect == 200 else response


def _answer(client, token, page, answer="yes", expect=200, reason=None, hash_=None):
    response = client.post(
        f"/confirm/{token}/answer", headers=_ip(),
        json={"answer": answer, "terms_hash": hash_ or page["terms_hash"], "reason": reason},
    )
    assert response.status_code == expect, response.text
    return response.json()


def _status(client, world, job, which="a", status="booked", note=None):
    """The producer's own route."""
    response = client.post(
        f"/projects/{job['project'].id}/crew/{job[which].id}/status", headers=_h(world), json={"status": status, "note": note}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _chips(client, world, job):
    response = client.get(f"/projects/{job['project'].id}/crew-links", headers=_h(world))
    assert response.status_code == 200, response.text
    return {c["assignment_id"]: c for c in response.json()["chips"]}


def _reload(world, row):
    world["db"].expire_all()
    return world["db"].get(CrewAssignment, row.id)


def _events(world, kind=None):
    world["db"].expire_all()
    query = world["db"].query(CrewLinkEvent).order_by(CrewLinkEvent.at, CrewLinkEvent.id)
    return [e for e in query if kind is None or e.kind == kind]


# ─── Making the link ────────────────────────────────────────────────────────


def test_a_producer_makes_one_link_per_person_and_asking_again_returns_the_same_one(pg_client, world, job):
    first = _make(pg_client, world, job)
    again = _make(pg_client, world, job)
    assert first["url"] == again["url"] and "/c/" in first["url"]
    other = _make(pg_client, world, job, which="b")
    assert other["url"] != first["url"]
    assert world["db"].query(CrewLink).filter(CrewLink.company_id == world["company"].id).count() == 2
    # The message is ready to paste, in the person's language, with the link in it.
    assert "Hi Anna" in first["message"] and first["url"] in first["message"] and "Graz shoot" in first["message"]
    # Only the hash is the lookup; the token itself is stored encrypted, never in the clear.
    row = world["db"].query(CrewLink).filter(CrewLink.assignment_id == job["a"].id).one()
    assert _token(first) not in row.token_enc and _token(first) != row.token_hash
    assert service.token_of(row) == _token(first)


def test_staff_and_other_companies_cannot_make_a_link_and_a_cancelled_person_has_none(pg_client, world, job):
    _make(pg_client, world, job, role="staff", expect=404)
    _make(pg_client, world, job, role="stranger", expect=404)
    response = pg_client.post(
        f"/projects/{job['project'].id}/crew/{job['b'].id}/remove", headers=_h(world)
    )
    assert response.status_code == 200, response.text
    gone = _make(pg_client, world, job, which="b", expect=422)
    assert "no longer on this strip" in gone["detail"]


# ─── The page ───────────────────────────────────────────────────────────────


def test_the_page_shows_the_job_and_nothing_that_is_worth_stealing(pg_client, world, job):
    info = _make(pg_client, world, job)
    page = _page(pg_client, _token(info))
    assert page["state"] == "ask" and page["person_name"] == "Anna" and page["role_name"] is None
    assert page["project_name"] == "Spot Sommer 2026" and page["strip_name"] == "Graz shoot"
    assert [d["date"] for d in page["days"]] == [d.isoformat() for d in DAYS]
    assert page["days"][0]["call_time"] == "07:00:00" and page["days"][0]["wrap_time"] == "19:00:00"
    assert page["location"] == "Studio 3, Grazer Straße 5, Graz"
    assert page["map_url"].startswith("https://osm.org/search?query=Studio")
    assert page["google_map_url"].startswith("https://maps.google.com/?q=Studio")
    assert page["company_name"] == "YON Studio OG" and page["company_phone"] == "+43 1 2345678"
    assert page["contact_name"] == "Owner Tester"
    # Without the SHA-256 of the terms: its random hex contains "450" now and then.
    raw = re.sub(r"[0-9a-f]{64}", "", str(page))
    for secret in ("450", "day_rate", "rate", "Ben", "Huber", "ben@example.com", "budget"):
        assert secret not in raw, f"{secret!r} must not be on the public page"


def test_opening_the_page_changes_no_booking_no_event_and_tells_nobody(pg_client, world, job):
    """The mail-scanner case: a GET is a read."""
    info = _make(pg_client, world, job)
    token = _token(info)
    world["db"].expire_all()
    before = (
        job["a"].status, job["a"].status_note, world["db"].query(CrewLinkEvent).count(),
        world["db"].query(Notification).count(), world["db"].query(AuditEvent).count(),
    )
    for _ in range(3):
        _page(pg_client, token)
        pg_client.get(f"/confirm/{token}/job.ics", headers=_ip())
    world["db"].expire_all()
    after = (
        _reload(world, job["a"]).status, _reload(world, job["a"]).status_note, world["db"].query(CrewLinkEvent).count(),
        world["db"].query(Notification).count(), world["db"].query(AuditEvent).count(),
    )
    assert after == before == ("scheduled", None, 1, 0, before[4])


def test_the_page_follows_the_language_and_the_hash_does_not(pg_client, world, job):
    info = _make(pg_client, world, job)
    token = _token(info)
    english, german = _page(pg_client, token), _page(pg_client, token, lang="de")
    assert english["language"] == "en" and german["language"] == "de"
    assert english["terms_hash"] == german["terms_hash"]
    assert _page(pg_client, token, lang="xx")["language"] == "en"


# ─── Answering ──────────────────────────────────────────────────────────────


def test_yes_books_nobody_it_records_that_they_are_available_and_switches_updates_on(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    page = _page(pg_client, token)
    done = _answer(pg_client, token, page, "yes")
    assert done["state"] == "available" and done["updates_on"] is True and done["answered_at"]

    row = _reload(world, job["a"])
    assert row.status == "scheduled" and row.booked_on is None and row.booked_by is None and row.status_note is None
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "crew_assignment.status_changed").count() == 0
    answered = world["db"].query(AuditEvent).filter(AuditEvent.action == "crew_link.answered").one()
    assert answered.user_id is None, "nobody logged in, and the audit log says so"
    link = world["db"].query(CrewLink).filter(CrewLink.assignment_id == row.id).one()
    assert link.updates_on is True
    assert [e.kind for e in _events(world)] == ["created", "answered_yes", "updates_on"]
    # The producers are told, and told that booking is still theirs to do.
    notes = world["db"].query(Notification).filter(Notification.type == NotificationType.crew).all()
    assert notes and all("Anna Berger is available for" in n.title and "not booked yet" in n.body for n in notes)
    assert world["people"]["owner"].id in {n.user_id for n in notes}
    assert world["people"]["staff"].id not in {n.user_id for n in notes}, "staff may not edit projects"


def test_several_people_can_say_yes_and_the_producer_books_the_one_they_want(pg_client, world, job):
    anna = _token(_make(pg_client, world, job))
    ben = _token(_make(pg_client, world, job, which="b"))
    for token in (anna, ben):
        assert _answer(pg_client, token, _page(pg_client, token), "yes")["state"] == "available"
    _status(pg_client, world, job, which="a")
    assert _page(pg_client, anna)["state"] == "yes"
    assert _page(pg_client, ben)["state"] == "available", "the other one is not booked by anything that happened to Anna"
    chips = _chips(pg_client, world, job)
    assert (chips[str(job["a"].id)]["answer"], chips[str(job["a"].id)]["status"]) == ("yes", "booked")
    assert (chips[str(job["b"].id)]["answer"], chips[str(job["b"].id)]["status"]) == ("yes", "scheduled")


def test_a_yes_holds_only_for_the_job_as_it_stood(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    _answer(pg_client, token, _page(pg_client, token), "yes")
    assert _chips(pg_client, world, job)[str(job["a"].id)]["changed"] is False
    job["block"].default_call_time = time(9, 30)
    world["db"].commit()
    page = _page(pg_client, token)
    assert page["state"] == "ask" and page["changed"] is True
    chip = _chips(pg_client, world, job)[str(job["a"].id)]
    assert chip["answer"] == "yes" and chip["changed"] is True
    assert _answer(pg_client, token, page, "yes")["state"] == "available"
    assert _chips(pg_client, world, job)[str(job["a"].id)]["changed"] is False


def test_somebody_the_producer_declines_is_not_told_that_they_said_no(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    _answer(pg_client, token, _page(pg_client, token), "yes")
    _status(pg_client, world, job, status="declined")
    page = _page(pg_client, token)
    assert page["state"] == "cancelled" and page["project_name"] is None and page["days"] == []
    assert pg_client.get(f"/confirm/{token}/job.ics", headers=_ip()).status_code == 409


def test_no_declines_with_the_reason_and_leaves_updates_off(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    page = _page(pg_client, token)
    done = _answer(pg_client, token, page, "no", reason="family event")
    assert done["state"] == "no" and done["reason"] == "family event" and done["updates_on"] is False
    row = _reload(world, job["a"])
    assert row.status == "declined" and "family event" in row.status_note and row.booked_by is None
    assert "declined" in world["db"].query(Notification).filter(Notification.type == NotificationType.crew).first().title


def test_a_second_answer_is_refused_and_changing_it_only_tells_the_producer(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    page = _page(pg_client, token)
    _answer(pg_client, token, page, "yes")
    refused = _answer(pg_client, token, page, "no", expect=409)
    assert "answered already" in refused["detail"]
    assert _reload(world, job["a"]).status == "scheduled"

    asked = pg_client.post(f"/confirm/{token}/change-request", headers=_ip(), json={"note": "My flight moved"})
    assert asked.status_code == 200 and asked.json()["change_requested"] is True
    assert _reload(world, job["a"]).status == "scheduled", "a change request moves nothing by itself"
    titles = [n.title for n in world["db"].query(Notification).filter(Notification.type == NotificationType.crew)]
    assert any("wants to change their answer" in t for t in titles)
    early = _token(_make(pg_client, world, job, which="b"))
    nothing = pg_client.post(f"/confirm/{early}/change-request", headers=_ip(), json={})
    assert nothing.status_code == 409 and "no answer to change" in nothing.json()["detail"]


def test_an_answer_to_terms_that_changed_is_refused_and_nothing_moves(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    seen = _page(pg_client, token)
    # The producer moves the call time of the strip after the person looked.
    job["block"].default_call_time = time(9, 30)
    world["db"].commit()
    refused = _answer(pg_client, token, seen, "yes", expect=409)
    assert "changed since you opened it" in refused["detail"]
    assert _reload(world, job["a"]).status == "scheduled"
    assert _events(world, "answered_yes") == []
    fresh = _page(pg_client, token)
    assert fresh["days"][0]["call_time"] == "09:30:00" and fresh["terms_hash"] != seen["terms_hash"]
    assert _answer(pg_client, token, fresh, "yes")["state"] == "available"


def test_the_page_says_when_the_job_changed_after_the_person_was_asked(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    assert _page(pg_client, token)["changed"] is False
    # Nobody has been told about this job yet, so nothing can have changed since.
    job["block"].default_wrap_time = time(20, 0)
    world["db"].commit()
    assert _page(pg_client, token)["changed"] is False
    pg_client.post(f"/projects/{job['project'].id}/crew/{job['a'].id}/link/copied", headers=_h(world), json={"what": "link"})
    assert _page(pg_client, token)["changed"] is False
    job["block"].default_wrap_time = time(21, 0)
    world["db"].commit()
    assert _page(pg_client, token)["changed"] is True
    chips = pg_client.get(f"/projects/{job['project'].id}/crew-links", headers=_h(world)).json()["chips"]
    assert {c["assignment_id"]: c["changed"] for c in chips}[str(job["a"].id)] is True


def test_somebody_else_cannot_answer_for_another_job_through_this_link(pg_client, world, job):
    """A link answers for ITS assignment: Ben's link never moves Anna."""
    ben_token = _token(_make(pg_client, world, job, which="b"))
    _make(pg_client, world, job)
    page = _page(pg_client, ben_token)
    assert page["person_name"] == "Ben" and len(page["days"]) == 1
    _answer(pg_client, ben_token, page, "no")
    assert _reload(world, job["b"]).status == "declined" and _reload(world, job["a"]).status == "scheduled"


def test_the_answer_route_is_limited_per_link(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    page = _page(pg_client, token)
    codes = [
        pg_client.post(f"/confirm/{token}/change-request", headers=_ip(), json={}).status_code for _ in range(14)
    ]
    assert 429 in codes, codes
    assert page["state"] == "ask"


# ─── When the link stops working ────────────────────────────────────────────


def test_a_cancelled_person_and_an_expired_link_get_a_page_that_shows_no_job(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    seen = _page(pg_client, token)
    link = world["db"].query(CrewLink).filter(CrewLink.assignment_id == job["a"].id).one()
    link.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    world["db"].commit()
    expired = _page(pg_client, token)
    assert expired["state"] == "expired" and expired["project_name"] is None and expired["days"] == []
    assert expired["company_name"] == "YON Studio OG" and expired["contact_name"] == "Owner Tester"
    assert _answer(pg_client, token, seen, "yes", expect=409)["detail"].startswith("This link is no longer valid")
    assert pg_client.get(f"/confirm/{token}/job.ics", headers=_ip()).status_code == 409
    assert _reload(world, job["a"]).status == "scheduled"

    link = world["db"].query(CrewLink).filter(CrewLink.assignment_id == job["a"].id).one()
    link.expires_at = datetime.now(timezone.utc) + timedelta(days=3)
    world["db"].commit()
    removed = pg_client.post(f"/projects/{job['project'].id}/crew/{job['a'].id}/remove", headers=_h(world))
    assert removed.status_code == 200, removed.text
    cancelled = _page(pg_client, token)
    assert cancelled["state"] == "cancelled" and cancelled["project_name"] is None and cancelled["days"] == []
    assert _answer(pg_client, token, seen, "yes", expect=409)["detail"].startswith("This job is no longer going ahead")


def test_the_link_lasts_a_week_past_the_last_day_and_follows_the_days(pg_client, world, job):
    info = _make(pg_client, world, job)
    row = world["db"].query(CrewLink).filter(CrewLink.assignment_id == job["a"].id).one()
    assert row.expires_at.date() == DAYS[-1] + timedelta(days=7)
    assert datetime.fromisoformat(info["expires_at"]) == row.expires_at


def test_a_new_link_stops_the_old_one_at_once_and_keeps_the_answers(pg_client, world, job):
    info = _make(pg_client, world, job)
    old = _token(info)
    _answer(pg_client, old, _page(pg_client, old), "yes")
    rotated = pg_client.post(f"/projects/{job['project'].id}/crew/{job['a'].id}/link/rotate", headers=_h(world))
    assert rotated.status_code == 200, rotated.text
    new = _token(rotated.json())
    assert new != old
    _page(pg_client, old, expect=404)
    page = _page(pg_client, new)
    assert page["state"] == "available" and page["updates_on"] is True, "the answer and the updates survive a new address"
    chip = _chips(pg_client, world, job)[str(job["a"].id)]
    assert chip["answer"] == "yes" and chip["answered_at"]
    assert [e.kind for e in _events(world, "rotated")] == ["rotated"]


def test_wrong_addresses_are_a_404_and_many_wrong_ones_a_429(pg_client, world):
    ip = {"x-real-ip": "10.77.1.1"}
    assert pg_client.get("/confirm/not-a-token", headers=ip).status_code == 404
    codes = [pg_client.get(f"/confirm/guess-{n}", headers=ip).status_code for n in range(40)]
    assert 429 in codes, codes


def test_the_page_is_never_cached_indexed_or_sent_in_a_referrer(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    for path in (f"/confirm/{token}", f"/confirm/{token}/job.ics"):
        response = pg_client.get(path, headers=_ip())
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["referrer-policy"] == "no-referrer"
    assert "noindex" in pg_client.get(f"/confirm/{token}", headers=_ip()).headers["x-robots-tag"]


# ─── Updates ────────────────────────────────────────────────────────────────


def test_stopping_the_emails_tells_the_producer_and_leaves_the_booking_alone(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    _answer(pg_client, token, _page(pg_client, token), "yes")
    stopped = pg_client.post(f"/confirm/{token}/updates", headers=_ip(), json={"on": False})
    assert stopped.status_code == 200 and stopped.json()["updates_on"] is False
    assert _reload(world, job["a"]).status == "scheduled"
    assert [e.kind for e in _events(world, "updates_off")] == ["updates_off"]
    assert any("stopped the emails" in n.title for n in world["db"].query(Notification).filter(Notification.type == NotificationType.crew))
    again = pg_client.post(f"/confirm/{token}/updates", headers=_ip(), json={"on": True})
    assert again.json()["updates_on"] is True


# ─── The calendar entry ─────────────────────────────────────────────────────


def test_the_calendar_entry_is_read_back_by_a_parser_that_is_not_ours(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    response = pg_client.get(f"/confirm/{token}/job.ics", headers=_ip())
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/calendar")
    events = [c for c in Calendar.from_ical(response.content).walk() if c.name == "VEVENT"]
    assert len(events) == 3
    first = sorted(events, key=lambda e: e["DTSTART"].dt)[0]
    expected = datetime.combine(DAYS[0], time(7, 0), tzinfo=VIENNA).astimezone(timezone.utc)
    assert first["DTSTART"].dt == expected
    assert first["DTEND"].dt == datetime.combine(DAYS[0], time(19, 0), tzinfo=VIENNA).astimezone(timezone.utc)
    assert "Spot Sommer 2026" in str(first["SUMMARY"]) and "Graz" in str(first["LOCATION"])
    assert str(first["STATUS"]) == "TENTATIVE"
    assert all(str(e["UID"]).endswith("@filmbill") for e in events)
    # No day rate in the entry. The UID carries a random id, which holds "450"
    # now and then, so those lines are not searched.
    lines = response.text.replace("\r\n ", "").splitlines()
    assert not [line for line in lines if "450" in line and not line.startswith("UID:")]


# ─── The producer's overview ────────────────────────────────────────────────


def test_the_chips_say_who_was_asked_how_and_what_they_answered(pg_client, world, job):
    def chips():
        response = pg_client.get(f"/projects/{job['project'].id}/crew-links", headers=_h(world))
        assert response.status_code == 200, response.text
        return {c["assignment_id"]: c for c in response.json()["chips"]}

    start = chips()
    assert start[str(job["a"].id)]["has_link"] is False and start[str(job["a"].id)]["asked_via"] is None
    token = _token(_make(pg_client, world, job))
    copied = pg_client.post(
        f"/projects/{job['project'].id}/crew/{job['a'].id}/link/copied", headers=_h(world), json={"what": "message"}
    )
    assert copied.status_code == 204
    now = chips()[str(job["a"].id)]
    assert now["has_link"] and now["asked_via"] == "copied" and now["answer"] is None
    _answer(pg_client, token, _page(pg_client, token), "yes")
    done = chips()[str(job["a"].id)]
    assert done["answer"] == "yes" and done["updates_on"] is True and done["status"] == "scheduled"
    assert chips()[str(job["b"].id)]["has_link"] is False


# ─── The email ──────────────────────────────────────────────────────────────


def _compose(client, world, job, kind="ask", which="a", role="owner", expect=200):
    response = client.post(
        f"/projects/{job['project'].id}/crew/{job[which].id}/ask/compose?kind={kind}", headers=_h(world, role)
    )
    assert response.status_code == expect, response.text
    return response.json()


def _ask(client, world, job, expect=202, which="a", role="owner", **over):
    draft = _compose(client, world, job, which=which)
    body = {"to": draft["to"], "subject": draft["subject"], "body": draft["body"], "kind": "ask"}
    body.update(over)
    response = client.post(f"/projects/{job['project'].id}/crew/{job[which].id}/ask", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def test_the_window_offers_the_persons_address_and_wording_with_the_link_in_it(pg_client, world, job):
    draft = _compose(pg_client, world, job)
    assert draft["to"] == ["anna@example.com"] and [s["address"] for s in draft["suggestions"]] == ["anna@example.com"]
    assert draft["subject"] == "Are you free? Spot Sommer 2026, Graz shoot"
    assert draft["link"] in draft["body"] and "Hi Anna" in draft["body"] and "Studio 3" in draft["body"]
    assert "07:00–19:00" in draft["body"] and draft["warnings"] == []
    remind = _compose(pg_client, world, job, kind="remind")
    assert remind["subject"].startswith("Reminder:") and remind["link"] == draft["link"]
    german = job["anna"]
    german.language = "de"
    world["db"].commit()
    assert _compose(pg_client, world, job)["subject"] == "Sind Sie frei? Spot Sommer 2026, Graz shoot"


def test_a_person_without_an_address_gets_a_warning_and_the_copy_button_still_works(pg_client, world, job):
    from apps.api.models.party import PartyContactPoint

    world["db"].query(PartyContactPoint).filter(PartyContactPoint.party_id == job["anna"].id).delete()
    world["db"].commit()
    draft = _compose(pg_client, world, job)
    assert draft["to"] == [] and any("no email address" in w for w in draft["warnings"])
    assert _make(pg_client, world, job)["url"] == draft["link"]


def test_the_message_that_reaches_the_server_is_one_address_with_the_link_and_the_history_follows(
    pg_client, world, job, mailserver, run_worker
):
    assert _ask(pg_client, world, job) == {"queued": 1}
    assert len(mailserver.messages) == 1
    message = mailserver.parsed(0)
    assert [a.addr_spec for a in message["To"].addresses] == ["anna@example.com"]
    assert message["Cc"] is None and message["Bcc"] is None
    assert message["Reply-To"] == "cs-owner@example.com" or "owner" in str(message["Reply-To"]).lower()
    assert message["From"].addresses[0].display_name == "YON Studio OG"
    text = message.get_body(preferencelist=("plain",)).get_content()
    link = world["db"].query(CrewLink).filter(CrewLink.assignment_id == job["a"].id).one()
    assert service.address(service.token_of(link)) in text and "Hi Anna" in text
    # The history is written when the server took it, and the mail log has the kind but not the words.
    assert [e.kind for e in _events(world)] == ["created", "sent_email"]
    assert _events(world, "sent_email")[0].payload == {"to": "anna@example.com"}
    rows = world["db"].query(MailLog).filter(MailLog.kind == "crew_link").all()
    assert [r.status for r in rows] == ["sent"] and all("Hi Anna" not in (r.subject or "") + (r.detail or "") for r in rows)
    chip = pg_client.get(f"/projects/{job['project'].id}/crew-links", headers=_h(world)).json()["chips"]
    assert {c["assignment_id"]: c["asked_via"] for c in chip}[str(job["a"].id)] == "email"


def test_nothing_is_recorded_as_sent_while_the_message_is_only_queued(pg_client, world, job, queue_only):
    assert _ask(pg_client, world, job) == {"queued": 1}
    assert len(queue_only) == 1, "the task is handed over"
    assert [e.kind for e in _events(world)] == ["created"], "queued is not sent"


def test_a_message_that_lost_its_link_is_refused_and_so_are_bad_addresses(pg_client, world, job, queue_only):
    gone = _ask(pg_client, world, job, expect=422, body="Hi Anna, are you free?")
    assert "lost the link" in gone["detail"]
    bad = _ask(pg_client, world, job, expect=422, to=["not an address"])
    assert "is not an email address" in bad["detail"]
    empty = _ask(pg_client, world, job, expect=422, to=[])
    assert "no recipient" in empty["detail"]
    assert queue_only == []


def test_asking_twice_in_a_row_is_stopped_and_staff_cannot_ask(pg_client, world, job, queue_only):
    assert _ask(pg_client, world, job) == {"queued": 1}
    again = _ask(pg_client, world, job, expect=422)
    assert "just asked" in again["detail"]
    _compose(pg_client, world, job, role="staff", expect=404)
    assert len(queue_only) == 1


def test_a_refused_message_tells_the_sender_and_writes_no_history(pg_client, world, job, mailserver, run_worker):
    mailserver.refuse_rcpt = True
    _ask(pg_client, world, job)
    assert [e.kind for e in _events(world)] == ["created"]
    titles = [n.title for n in world["db"].query(Notification).filter(Notification.type == NotificationType.crew)]
    assert titles == ["The email to Anna Berger was not sent"]
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "crew_link.email_failed").count() == 1


# ─── Companies ──────────────────────────────────────────────────────────────


def test_another_companys_producer_sees_nothing_and_a_link_never_shows_another_company(pg_client, world, job):
    token = _token(_make(pg_client, world, job))
    foreign = pg_client.get(f"/projects/{job['project'].id}/crew-links", headers=_h(world, "stranger"))
    assert foreign.status_code == 404
    mine = pg_client.get(f"/projects/{job['other_project'].id}/crew-links", headers=_h(world, "stranger"))
    assert mine.status_code == 200 and [c["party_id"] for c in mine.json()["chips"]] == [str(job["other_assignment"].party_id)]
    asked = pg_client.post(
        f"/projects/{job['other_project'].id}/crew/{job['a'].id}/link", headers=_h(world, "stranger")
    )
    assert asked.status_code == 404, "an assignment of another company is not found through your own project"
    page = _page(pg_client, token)
    assert page["company_name"] == "YON Studio OG" and "Fremd" not in str(page) and "Clara" not in str(page)


# ─── "You're booked" and "not this time" ─────────────────────────────────────


def _say_yes(client, token):
    assert _answer(client, token, _page(client, token), "yes")["state"] == "available"


def test_after_choosing_the_producer_mails_the_outcome_and_the_page_and_chips_follow(
    pg_client, world, job, mailserver, run_worker
):
    anna = _token(_make(pg_client, world, job))
    ben = _token(_make(pg_client, world, job, which="b"))
    _say_yes(pg_client, anna)
    _say_yes(pg_client, ben)
    _status(pg_client, world, job, which="a")

    booked = _compose(pg_client, world, job, kind="booked")
    assert booked["subject"] == "You are booked: Spot Sommer 2026, Graz shoot"
    assert "you are booked for" in booked["body"] and booked["link"] in booked["body"]
    assert "call sheets" in booked["body"], "she said yes, so call sheet emails are on"
    filled = _compose(pg_client, world, job, kind="filled", which="b")
    assert filled["subject"] == "Diesmal nicht: Spot Sommer 2026, Graz shoot", "Ben's company writes German"
    assert "brauchen wir Sie diesmal nicht" in filled["body"] and filled["link"] not in filled["body"]
    # Writing the window tells nobody and changes nothing.
    assert mailserver.messages == [] and _page(pg_client, ben)["state"] == "available"

    _ask(pg_client, world, job, subject=booked["subject"], body=booked["body"], kind="booked")
    response = pg_client.post(
        f"/projects/{job['project'].id}/crew/{job['b'].id}/ask", headers=_h(world),
        json={"to": filled["to"], "subject": filled["subject"], "body": filled["body"], "kind": "filled"},
    )
    assert response.status_code == 202, response.text
    assert [m["rcpts"] for m in mailserver.messages] == [["anna@example.com"], ["ben@example.com"]]
    assert [e.kind for e in _events(world) if e.kind.startswith("told")] == ["told_booked", "told_filled"]
    assert _page(pg_client, anna)["state"] == "yes"
    gone = _page(pg_client, ben)
    assert gone["state"] == "cancelled" and gone["days"] == []
    # The booking itself is not touched by the message.
    assert _reload(world, job["b"]).status == "scheduled"
    chips = _chips(pg_client, world, job)
    assert chips[str(job["a"].id)]["told"] == "booked" and chips[str(job["a"].id)]["told_at"]
    assert chips[str(job["b"].id)]["told"] == "filled"
    # Booking him after all wins over the earlier "not this time".
    _status(pg_client, world, job, which="b")
    assert _page(pg_client, ben)["state"] == "yes"
    assert _chips(pg_client, world, job)[str(job["b"].id)]["told"] is None


def test_asking_again_after_not_this_time_opens_the_page_again(pg_client, world, job, mailserver, run_worker):
    ben = _token(_make(pg_client, world, job, which="b"))
    filled = _compose(pg_client, world, job, kind="filled", which="b")
    _ask_as(pg_client, world, job, filled, "filled", which="b")
    assert _page(pg_client, ben)["state"] == "cancelled"
    pg_client.post(f"/projects/{job['project'].id}/crew/{job['b'].id}/link/copied", headers=_h(world), json={"what": "link"})
    assert _page(pg_client, ben)["state"] == "ask"
    assert _chips(pg_client, world, job)[str(job["b"].id)]["told"] is None


def _ask_as(client, world, job, draft, kind, which="a", expect=202):
    response = client.post(
        f"/projects/{job['project'].id}/crew/{job[which].id}/ask", headers=_h(world),
        json={"to": draft["to"] or ["x@example.com"], "subject": draft["subject"], "body": draft["body"], "kind": kind},
    )
    assert response.status_code == expect, response.text
    return response.json()


def test_the_outcome_can_only_be_told_when_it_is_true(pg_client, world, job, queue_only):
    assert "is not booked" in _compose(pg_client, world, job, kind="booked", expect=422)["detail"]
    draft = {"to": ["anna@example.com"], "subject": "x", "body": "y"}
    assert "is not booked" in _ask_as(pg_client, world, job, draft, "booked", expect=422)["detail"]
    token = _token(_make(pg_client, world, job, which="b"))
    _answer(pg_client, token, _page(pg_client, token), "no")
    assert "said no" in _compose(pg_client, world, job, kind="filled", which="b", expect=422)["detail"]
    _status(pg_client, world, job, which="a")
    assert "is booked" in _compose(pg_client, world, job, kind="filled", expect=422)["detail"]
    assert queue_only == []


# ─── A designed mail (DD4c) ─────────────────────────────────────────────────


def _crew_layout(client, world):
    layout = _layout(client, world, blocks=_blocks(
        {"id": "b", "type": "button", "settings": {"label_en": "Answer here", "url": "{link}"}},
        {"id": "t", "type": "text", "settings": {"text_en": "Good to have you, {first_name}."}},
    ))
    _use(client, world, layout["id"], doc_type="crew")
    return layout


def test_a_chosen_email_layout_dresses_the_crew_mail_with_the_job_and_the_persons_own_button(
    pg_client, world, job, mailserver, run_worker
):
    _crew_layout(pg_client, world)
    link = _make(pg_client, world, job)["url"]
    assert _ask(pg_client, world, job) == {"queued": 1}

    message = mailserver.parsed(0)
    html = message.get_body(preferencelist=("html",)).get_content()
    text = message.get_body(preferencelist=("plain",)).get_content()
    assert 'role="presentation"' in html
    assert f'href="{link}"' in html and f"Answer here: {link}" in text
    assert "Graz shoot" in html and "Studio 3, Grazer Stra" in html
    assert "Good to have you, Anna." in html
    assert link in text


def test_not_this_time_has_no_button_and_no_dates_in_the_designed_mail(pg_client, world, job, mailserver, run_worker):
    _crew_layout(pg_client, world)
    _make(pg_client, world, job)
    _ask_as(pg_client, world, job, _compose(pg_client, world, job, kind="filled"), "filled")

    html = mailserver.parsed(0).get_body(preferencelist=("html",)).get_content()
    assert 'role="presentation"' in html and "Graz shoot" in html
    assert "Answer here" not in html and "/c/" not in html and "Studio 3" not in html
