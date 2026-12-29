"""Calendar sync, first step (CAL1): what goes into my calendar, and the ICS feed. Real PostgreSQL.

What this file is about, and what it deliberately does not replace:

  * **the feed is read back with a parser that is not ours.** `icalendar` parses
    what `services/ics.py` wrote, so a wrong all-day end, a broken fold or a
    time off by an hour is a failure here, not a thing the writer agrees with
    itself about. The expected instants are computed with `zoneinfo`, not by
    calling the code under test.
  * **the choice decides the content.** The global categories and a project's
    own choice are set through the API and the feed is fetched again; the
    events that stay and the events that go are both asserted (a positive
    marker, never "nothing contains X").
  * **the address is a credential.** It is shown once, only its hash is stored,
    a new one stops the old one at once, revoking stops it, a wrong one is a
    404 and, repeated, a 429; losing access or a permission changes the
    feed on the very next request.
  * **crew see their own bookings and nobody else's.**
  * **every UID carries the FilmBill suffix**, which is what keeps a calendar
    that is both subscribed to the feed and read for busy times from colliding
    with itself.
  * **cross-company**: a project of another company answers 404 on the
    project route, and a feed holds only its own company's rows. The generic
    cases are in `test_company_isolation.py`.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from icalendar import Calendar

from apps.api.models.audit import AuditEvent
from apps.api.models.calendar_sync import CalendarFeedToken, CalendarProjectOverride
from apps.api.models.company import CompanyMembership, CompanyRole
from apps.api.models.document import Document
from apps.api.models.project import Project, ProjectBlock

from .company_factories import make_crew_assignment, make_party, make_project_block
from .test_invoices_api import _final_invoice  # noqa: F401
from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401 — fixtures are used by name

VIENNA = ZoneInfo("Europe/Vienna")
BASE = date.today() + timedelta(days=30)


def _settings(client, world, role="owner"):
    response = client.get("/me/calendar", headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()


def _set_categories(client, world, categories, role="owner", expect=200):
    response = client.put("/me/calendar/categories", headers=_h(world, role), json={"categories": categories})
    assert response.status_code == expect, response.text
    return response.json()


def _make_feed(client, world, role="owner"):
    response = client.post("/me/calendar/feed", headers=_h(world, role))
    assert response.status_code == 201, response.text
    return response.json()


def _path(url: str) -> str:
    """The address as this API serves it (the proxy strips `/api`)."""
    return "/" + url.split("/api/", 1)[1]


def _read(client, url, expect=200, **headers):
    response = client.get(_path(url), headers=headers)
    assert response.status_code == expect, response.text
    return response


def _events(client, url):
    response = _read(client, url)
    assert response.headers["content-type"].startswith("text/calendar")
    calendar = Calendar.from_ical(response.content)
    return [c for c in calendar.walk() if c.name == "VEVENT"]


def _by_summary(events, needle):
    found = [e for e in events if needle in str(e["SUMMARY"])]
    assert found, f"no event with {needle!r} in {[str(e['SUMMARY']) for e in events]}"
    return found


@pytest.fixture
def plan(pg_client, world):
    """The project has a strip, a day with call and wrap, and a second
    project of the same company has a strip of its own."""
    db, company = world["db"], world["company"]
    company.timezone = "Europe/Vienna"
    db.commit()
    project = db.get(Project, __import__("uuid").UUID(world["project"]["id"]))
    block = make_project_block(db, company, project, start_date=BASE, end_date=BASE + timedelta(days=2), label="Dreh Wien, Tag 1; Süd")
    block.default_call_time = time(7, 0)
    block.default_wrap_time = time(19, 30)
    other = pg_client.post("/projects", headers=_h(world), json={"name": "Imagefilm Herbst", "start_date": BASE.isoformat()})
    assert other.status_code == 201, other.text
    other_project = db.get(Project, __import__("uuid").UUID(other.json()["id"]))
    other_block = make_project_block(db, company, other_project, start_date=BASE + timedelta(days=5), end_date=BASE + timedelta(days=5), label="Interview")
    db.commit()
    return {"project": project, "block": block, "other_project": other_project, "other_block": other_block}


# ─── The choice ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "role,expected",
    [
        ("owner", ["strips", "days", "crew", "equipment", "entries", "due_dates"]),
        ("producer", ["strips", "days", "crew", "equipment", "entries", "due_dates"]),
        ("accountant", ["crew", "equipment", "entries", "due_dates"]),
        # Staff may open the equipment list (devices.view) but not the crew list or any project planning.
        ("staff", ["equipment", "entries"]),
    ],
)
def test_a_person_can_choose_only_what_their_role_may_see(pg_client, world, role, expected):
    assert _settings(pg_client, world, role)["available"] == expected


def test_a_category_the_role_does_not_allow_is_not_stored_as_chosen(pg_client, world):
    # The staff member holds no project-planning permission: asking for strips is dropped.
    saved = _set_categories(pg_client, world, ["strips", "days", "due_dates"], role="staff")
    assert saved["categories"] == []
    assert saved["available"] == ["equipment", "entries"]


def test_without_a_choice_everything_the_role_allows_is_on(pg_client, world):
    settings = _settings(pg_client, world, "owner")
    assert settings["categories"] == ["strips", "days", "due_dates"]
    assert settings["feed"] is None
    assert settings["projects"] == []


def test_the_global_choice_is_saved_and_audited(pg_client, world):
    _set_categories(pg_client, world, ["due_dates"])
    assert _settings(pg_client, world)["categories"] == ["due_dates"]
    event = (
        world["db"].query(AuditEvent)
        .filter(AuditEvent.action == "calendar.categories_changed", AuditEvent.company_id == world["company"].id)
        .one()
    )
    assert event.changes["categories"][1] == ["due_dates"]


# ─── The feed: lifecycle and the address ────────────────────────────────────


def test_the_address_is_shown_once_and_only_its_hash_is_stored(pg_client, world):
    made = _make_feed(pg_client, world)
    token = re.search(r"/api/calendar/feed/(.+)\.ics$", made["url"]).group(1)
    assert len(token) >= 43
    row = world["db"].query(CalendarFeedToken).one()
    assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in row.token_hash
    # The settings answer says a feed exists and never gives the address again.
    settings = _settings(pg_client, world)
    assert settings["feed"]["created_at"]
    assert token not in str(settings)
    # And the audit log records that it happened without the address.
    events = world["db"].query(AuditEvent).filter(AuditEvent.action == "calendar.feed_created").all()
    assert len(events) == 1
    assert token not in str(events[0].changes)


def test_a_new_address_stops_the_old_one_and_revoking_stops_them_all(pg_client, world, plan):
    first = _make_feed(pg_client, world)
    _read(pg_client, first["url"])
    second = _make_feed(pg_client, world)
    assert second["url"] != first["url"]
    _read(pg_client, first["url"], expect=404)
    _read(pg_client, second["url"])
    revoked = pg_client.post("/me/calendar/feed/revoke", headers=_h(world))
    assert revoked.status_code == 200 and revoked.json()["feed"] is None
    _read(pg_client, second["url"], expect=404)
    actions = {e.action for e in world["db"].query(AuditEvent).filter(AuditEvent.action.like("calendar.feed_%"))}
    assert actions == {"calendar.feed_created", "calendar.feed_replaced", "calendar.feed_revoked"}


def test_a_wrong_address_is_a_404_and_many_wrong_ones_are_a_429(pg_client, world):
    assert pg_client.get("/calendar/feed/not-a-token.ics").status_code == 404
    codes = [pg_client.get(f"/calendar/feed/guess-{n}.ics").status_code for n in range(40)]
    assert 429 in codes, codes


def test_the_feed_has_an_etag_and_answers_304_to_it(pg_client, world, plan):
    url = _make_feed(pg_client, world)["url"]
    first = _read(pg_client, url)
    etag = first.headers["etag"]
    assert etag and "private" in first.headers["cache-control"]
    again = pg_client.get(_path(url), headers={"If-None-Match": etag})
    assert again.status_code == 304
    assert _read(pg_client, url).headers["etag"] == etag


# ─── The feed: what is in it ────────────────────────────────────────────────


def test_a_strip_is_an_all_day_event_that_ends_the_day_after_its_last_day(pg_client, world, plan):
    events = _events(pg_client, _make_feed(pg_client, world)["url"])
    strips = [e for e in events if str(e["UID"]).startswith("strip-")]
    assert len(strips) == 2
    strip = _by_summary(strips, "Dreh Wien")[0]
    # Commas and semicolons in a title survive the escaping, and the project
    # name leads the title.
    assert str(strip["SUMMARY"]).startswith("Spot Sommer 2026")
    assert "Dreh Wien, Tag 1; Süd" in str(strip["SUMMARY"])
    assert strip["DTSTART"].dt == BASE
    assert strip["DTEND"].dt == BASE + timedelta(days=3)  # exclusive: last day + 1
    assert not isinstance(strip["DTSTART"].dt, datetime)
    assert str(strip["URL"]).endswith(f"/projects/{plan['project'].id}?tab=calendar&strip={plan['block'].id}")


def test_a_day_with_call_and_wrap_is_a_timed_event_in_the_companys_zone(pg_client, world, plan):
    events = _events(pg_client, _make_feed(pg_client, world)["url"])
    days = [e for e in events if str(e["UID"]).startswith("day-") and "Spot Sommer 2026" in str(e["SUMMARY"])]
    assert len(days) == 3
    first = sorted(days, key=lambda e: e["DTSTART"].dt)[0]
    want_start = datetime.combine(BASE, time(7, 0), tzinfo=VIENNA).astimezone(timezone.utc)
    want_end = datetime.combine(BASE, time(19, 30), tzinfo=VIENNA).astimezone(timezone.utc)
    assert first["DTSTART"].dt == want_start
    assert first["DTEND"].dt == want_end
    assert want_start.hour in (5, 6)  # Vienna is one or two hours ahead of UTC, never zero


def test_a_wrap_before_the_call_ends_on_the_next_day(pg_client, world, plan):
    block = plan["block"]
    block.default_call_time, block.default_wrap_time = time(20, 0), time(4, 0)
    world["db"].commit()
    events = _events(pg_client, _make_feed(pg_client, world)["url"])
    days = sorted(
        (e for e in events if str(e["UID"]).startswith("day-") and "Spot Sommer 2026" in str(e["SUMMARY"])),
        key=lambda e: e["DTSTART"].dt,
    )
    want_end = datetime.combine(BASE + timedelta(days=1), time(4, 0), tzinfo=VIENNA).astimezone(timezone.utc)
    assert days[0]["DTEND"].dt == want_end


def test_a_day_without_both_times_is_all_day_and_names_the_call(pg_client, world, plan):
    block = plan["block"]
    block.default_call_time, block.default_wrap_time = time(6, 45), None
    world["db"].commit()
    events = _events(pg_client, _make_feed(pg_client, world)["url"])
    day = sorted(
        (e for e in events if str(e["UID"]).startswith("day-") and "Spot Sommer 2026" in str(e["SUMMARY"])),
        key=lambda e: e["DTSTART"].dt,
    )[0]
    assert day["DTSTART"].dt == BASE and not isinstance(day["DTSTART"].dt, datetime)
    assert "Call 06:45" in str(day["DESCRIPTION"])


def test_a_long_title_is_folded_and_read_back_whole(pg_client, world, plan):
    long_name = "Ä" * 120
    plan["block"].label = long_name
    world["db"].commit()
    url = _make_feed(pg_client, world)["url"]
    raw = _read(pg_client, url).text
    assert all(len(line.encode("utf-8")) <= 75 for line in raw.split("\r\n")), "a line is longer than 75 octets"
    strip = [e for e in _events(pg_client, url) if str(e["UID"]).startswith("strip-")]
    assert any(long_name in str(e["SUMMARY"]) for e in strip)


def test_every_uid_carries_the_filmbill_suffix(pg_client, world, plan):
    events = _events(pg_client, _make_feed(pg_client, world)["url"])
    assert len(events) >= 6
    assert all(str(e["UID"]).endswith("@filmbill") for e in events)


def test_open_invoice_due_dates_and_quote_expiries_appear_as_all_day_events(pg_client, world, gotenberg_stub, s3):
    invoice = _final_invoice(pg_client, world)
    # The fixture company has no payment terms, so the finalized invoice has no due
    # date of its own; set one, the way terms would have.
    due = date.today() + timedelta(days=10)
    row = world["db"].get(Document, __import__("uuid").UUID(invoice["id"]))
    row.due_date = due
    world["db"].commit()

    events = _events(pg_client, _make_feed(pg_client, world)["url"])
    due_events = [e for e in events if str(e["UID"]).startswith("invoice_due-")]
    assert len(due_events) == 1
    assert invoice["number"] in str(due_events[0]["SUMMARY"])
    assert due_events[0]["DTSTART"].dt == due
    assert not isinstance(due_events[0]["DTSTART"].dt, datetime)
    assert str(due_events[0]["URL"]).endswith(f"/invoices/{invoice['id']}")
    # The quote the invoice was made from is still open and expires.
    expiries = [e for e in events if str(e["UID"]).startswith("quote_expires-")]
    assert len(expiries) == 1 and "ORF Enterprise" in str(expiries[0]["SUMMARY"])


def test_a_role_without_invoice_and_quote_permission_gets_no_due_dates(pg_client, world, gotenberg_stub, s3):
    _final_invoice(pg_client, world)
    # Staff hold neither permission: no due dates on offer, nothing in the feed.
    assert "due_dates" not in _settings(pg_client, world, "staff")["available"]
    assert _events(pg_client, _make_feed(pg_client, world, "staff")["url"]) == []


def test_the_feed_is_written_in_the_language_of_the_screen(pg_client, world, plan):
    english = _events(pg_client, _make_feed(pg_client, world)["url"])
    assert any("Shoot" in str(e["DESCRIPTION"]) for e in english)
    response = pg_client.post("/me/calendar/feed", headers={**_h(world), "Accept-Language": "de"})
    german = _events(pg_client, response.json()["url"])
    assert any("Dreh" in str(e["DESCRIPTION"]) for e in german)


# ─── The choice decides the content ─────────────────────────────────────────


def test_the_global_choice_decides_which_categories_are_in_the_feed(pg_client, world, plan):
    url = _make_feed(pg_client, world)["url"]
    _set_categories(pg_client, world, ["strips"])
    kinds = {str(e["UID"]).split("-")[0] for e in _events(pg_client, url)}
    assert kinds == {"strip"}
    _set_categories(pg_client, world, ["days"])
    kinds = {str(e["UID"]).split("-")[0] for e in _events(pg_client, url)}
    assert kinds == {"day"}
    _set_categories(pg_client, world, [])
    assert _events(pg_client, url) == []


def test_a_project_can_follow_nothing_or_only_chosen_categories(pg_client, world, plan):
    url = _make_feed(pg_client, world)["url"]
    first, second = str(plan["project"].id), str(plan["other_project"].id)

    # Everything globally; on the first project nothing at all.
    response = pg_client.put(f"/projects/{first}/calendar-sync", headers=_h(world), json={"mode": "none"})
    assert response.status_code == 200 and response.json()["effective"] == []
    summaries = [str(e["SUMMARY"]) for e in _events(pg_client, url)]
    assert summaries and all("Spot Sommer 2026" not in s for s in summaries)
    assert any("Imagefilm Herbst" in s for s in summaries)

    # On the second project only the strips.
    response = pg_client.put(
        f"/projects/{second}/calendar-sync", headers=_h(world), json={"mode": "only", "categories": ["strips"]}
    )
    assert response.status_code == 200
    assert response.json()["effective"] == ["strips"]
    other = [e for e in _events(pg_client, url) if "Imagefilm Herbst" in str(e["SUMMARY"])]
    assert {str(e["UID"]).split("-")[0] for e in other} == {"strip"}

    # The settings list the two choices, and following again removes the first.
    listed = {p["project_name"]: p["mode"] for p in _settings(pg_client, world)["projects"]}
    assert listed == {"Spot Sommer 2026": "none", "Imagefilm Herbst": "only"}
    pg_client.put(f"/projects/{first}/calendar-sync", headers=_h(world), json={"mode": "follow"})
    assert any("Spot Sommer 2026" in str(e["SUMMARY"]) for e in _events(pg_client, url))
    assert world["db"].query(CalendarProjectOverride).filter(CalendarProjectOverride.project_id == plan["project"].id).count() == 0


def test_a_project_choice_overrides_the_global_choice_both_ways(pg_client, world, plan):
    url = _make_feed(pg_client, world)["url"]
    _set_categories(pg_client, world, ["due_dates"])
    assert _events(pg_client, url) == []
    pg_client.put(
        f"/projects/{plan['project'].id}/calendar-sync", headers=_h(world),
        json={"mode": "only", "categories": ["strips"]},
    )
    kinds = {str(e["UID"]).split("-")[0] for e in _events(pg_client, url)}
    assert kinds == {"strip"}


def test_only_with_no_categories_is_refused_in_a_sentence_that_says_what_to_do(pg_client, world, plan):
    response = pg_client.put(
        f"/projects/{plan['project'].id}/calendar-sync", headers=_h(world), json={"mode": "only", "categories": []}
    )
    assert response.status_code == 422
    assert "Nothing from this project" in response.json()["detail"]


def test_the_project_view_says_what_the_project_puts_in_the_calendar(pg_client, world, plan):
    response = pg_client.get(f"/projects/{plan['project'].id}/calendar-sync", headers=_h(world))
    body = response.json()
    assert body["mode"] == "follow"
    assert body["effective"] == ["strips", "days", "due_dates"]
    assert body["preview"]["strips"] == 1 and body["preview"]["days"] == 3


def test_the_settings_preview_counts_what_the_feed_holds(pg_client, world, plan):
    settings = _settings(pg_client, world)
    events = _events(pg_client, _make_feed(pg_client, world)["url"])
    assert settings["total"] == len(events)
    assert settings["preview"]["strips"] == 2
    assert settings["preview"]["days"] == 4


# ─── Permissions are re-checked on every request ────────────────────────────


def test_a_lost_permission_changes_the_next_fetch_not_the_next_login(pg_client, world, plan):
    db = world["db"]
    producer = world["people"]["producer"]
    url = _make_feed(pg_client, world, "producer")["url"]
    assert any(str(e["UID"]).startswith("strip-") for e in _events(pg_client, url))
    membership = (
        db.query(CompanyMembership)
        .filter(CompanyMembership.user_id == producer.id, CompanyMembership.company_id == world["company"].id)
        .one()
    )
    membership.role = CompanyRole.staff
    db.commit()
    # Strips and days are still in the stored choice, and still gone from the feed.
    assert _events(pg_client, url) == []


def test_a_person_who_lost_access_has_no_feed(pg_client, world, plan):
    db = world["db"]
    url = _make_feed(pg_client, world, "producer")["url"]
    _read(pg_client, url)
    membership = (
        db.query(CompanyMembership)
        .filter(CompanyMembership.user_id == world["people"]["producer"].id, CompanyMembership.company_id == world["company"].id)
        .one()
    )
    membership.revoked_at = datetime.now(timezone.utc)
    db.commit()
    _read(pg_client, url, expect=404)


# ─── Crew see their own bookings, and only those ────────────────────────────


@pytest.fixture
def crew(pg_client, world, plan):
    db, company = world["db"], world["company"]
    staff = world["people"]["staff"]
    me = make_party(db, company, type="person", name="Fiona Fuchs", is_crew=True)
    me.user_id = staff.id
    colleague = make_party(db, company, type="person", name="Gregor Graf", is_crew=True)
    db.commit()
    days = [BASE, BASE + timedelta(days=1)]
    booked = make_crew_assignment(db, company, plan["project"], plan["block"], me, status="booked", dates=days)
    other = make_crew_assignment(db, company, plan["other_project"], plan["other_block"], me, status="scheduled", dates=[BASE + timedelta(days=5)])
    reshoot = make_project_block(db, company, plan["project"], start_date=BASE + timedelta(days=10), end_date=BASE + timedelta(days=10), label="Nachdreh")
    declined = make_crew_assignment(db, company, plan["project"], reshoot, me, status="declined", dates=[BASE + timedelta(days=10)])
    theirs = make_crew_assignment(db, company, plan["project"], plan["block"], colleague, status="booked", dates=days)
    return {"me": me, "colleague": colleague, "booked": booked, "other": other, "declined": declined, "theirs": theirs}


def test_a_crew_member_chooses_my_bookings_and_gets_their_own_days(pg_client, world, plan, crew):
    assert _settings(pg_client, world, "staff")["available"] == ["my_bookings", "equipment", "entries"]
    events = _events(pg_client, _make_feed(pg_client, world, "staff")["url"])
    uids = sorted(str(e["UID"]) for e in events)
    assert len(uids) == 3, uids  # two booked days and one scheduled day
    assert all(uid.startswith("booking-") for uid in uids)
    booked = {e["STATUS"] for e in events if str(crew["booked"].id) in str(e["UID"])}
    scheduled = {e["STATUS"] for e in events if str(crew["other"].id) in str(e["UID"])}
    assert booked == {"CONFIRMED"} and scheduled == {"TENTATIVE"}
    # The declined booking and the colleague's booking are not in this feed.
    assert not any(str(crew["declined"].id) in uid or str(crew["theirs"].id) in uid for uid in uids)
    assert not any("Gregor" in str(e["SUMMARY"]) + str(e.get("DESCRIPTION", "")) for e in events)


def test_a_booking_carries_the_days_call_and_wrap(pg_client, world, plan, crew):
    events = _events(pg_client, _make_feed(pg_client, world, "staff")["url"])
    day = sorted((e for e in events if str(crew["booked"].id) in str(e["UID"])), key=lambda e: e["DTSTART"].dt)[0]
    assert day["DTSTART"].dt == datetime.combine(BASE, time(7, 0), tzinfo=VIENNA).astimezone(timezone.utc)
    assert day["DTEND"].dt == datetime.combine(BASE, time(19, 30), tzinfo=VIENNA).astimezone(timezone.utc)


def test_a_projects_choice_applies_to_the_crew_members_bookings_too(pg_client, world, plan, crew):
    url = _make_feed(pg_client, world, "staff")["url"]
    pg_client.put(f"/projects/{plan['project'].id}/calendar-sync", headers=_h(world, "staff"), json={"mode": "none"})
    uids = [str(e["UID"]) for e in _events(pg_client, url)]
    assert len(uids) == 1 and str(crew["other"].id) in uids[0]


# ─── Other companies ────────────────────────────────────────────────────────


def test_another_companys_project_is_a_404_and_its_rows_never_reach_a_feed(pg_client, world, plan):
    db = world["db"]
    other_project = Project(
        company_id=world["other"].id, project_number="PRJ-2026-900", name="Fremdprojekt", start_date=BASE, status="active"
    )
    db.add(other_project)
    db.flush()
    foreign = ProjectBlock(
        company_id=world["other"].id, project_id=other_project.id, type="shoot", label="Fremder Dreh",
        start_date=BASE, end_date=BASE, is_active=True,
    )
    db.add(foreign)
    db.commit()

    path = f"/projects/{other_project.id}/calendar-sync"
    assert pg_client.get(path, headers=_h(world)).status_code == 404
    assert pg_client.put(path, headers=_h(world), json={"mode": "none"}).status_code == 404
    assert db.query(CalendarProjectOverride).filter(CalendarProjectOverride.project_id == other_project.id).count() == 0

    events = _events(pg_client, _make_feed(pg_client, world)["url"])
    assert events, "the feed has the company's own rows"
    assert not any("Fremd" in str(e["SUMMARY"]) for e in events)


def test_deleting_a_project_removes_the_choices_about_it(pg_client, world, plan):
    db = world["db"]
    project_id = plan["other_project"].id
    pg_client.put(f"/projects/{project_id}/calendar-sync", headers=_h(world), json={"mode": "none"})
    assert db.query(CalendarProjectOverride).filter(CalendarProjectOverride.project_id == project_id).count() == 1
    check = pg_client.get(f"/projects/{project_id}/delete-check", headers=_h(world))
    assert check.status_code == 200 and check.json()["can_delete"] is True, check.text
    response = pg_client.post(f"/projects/{project_id}/discard", headers=_h(world))
    assert response.status_code in (200, 204), response.text
    db.expire_all()
    assert db.query(CalendarProjectOverride).filter(CalendarProjectOverride.project_id == project_id).count() == 0


# ─── Everybody's crew and the equipment, and one address per calendar (COMP2) ──


def _make_calendar_feed(client, world, calendar, role="owner", expect=201):
    response = client.post(f"/me/calendar/feed?calendar={calendar}", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _uid_kinds(events):
    return sorted({str(e["UID"]).split("-", 1)[0] for e in events})


def test_crew_and_equipment_are_off_until_a_person_switches_them_on(pg_client, world, plan, crew):
    from .company_factories import make_device, make_gear_booking

    device = make_device(world["db"], world["company"], name="Alexa 35")
    make_gear_booking(world["db"], world["company"], plan["project"], plan["block"], device, status="booked", dates=[BASE])
    settings = _settings(pg_client, world)
    assert "crew" in settings["available"] and "equipment" in settings["available"]
    assert settings["categories"] == ["strips", "days", "due_dates"]
    assert _uid_kinds(_events(pg_client, _make_feed(pg_client, world)["url"])) == ["day", "strip"]


def test_a_person_who_switches_them_on_gets_everybodys_crew_and_the_equipment(pg_client, world, plan, crew):
    from .company_factories import make_device, make_gear_booking

    db = world["db"]
    device = make_device(db, world["company"], name="Alexa 35")
    make_gear_booking(db, world["company"], plan["project"], plan["block"], device, quantity=2, status="booked", dates=[BASE, BASE + timedelta(days=1), BASE + timedelta(days=3)])
    make_gear_booking(db, world["company"], plan["project"], plan["block"], make_device(db, world["company"], name="Gestrichen"), status="cancelled", dates=[BASE])
    _set_categories(pg_client, world, ["crew", "equipment"])
    events = _events(pg_client, _make_feed(pg_client, world)["url"])

    colleague = [e for e in events if str(e["UID"]).startswith(f"crew-{crew['theirs'].id}-")]
    assert len(colleague) == 2 and all("Gregor Graf" in str(e["SUMMARY"]) for e in colleague)
    assert {str(e["STATUS"]) for e in colleague} == {"CONFIRMED"}
    first = sorted(colleague, key=lambda e: e["DTSTART"].dt)[0]
    assert first["DTSTART"].dt == datetime.combine(BASE, time(7, 0), tzinfo=VIENNA).astimezone(timezone.utc)
    assert not any(str(crew["declined"].id) in str(e["UID"]) for e in events)
    assert {str(e["STATUS"]) for e in events if str(crew["other"].id) in str(e["UID"])} == {"TENTATIVE"}

    gear = [e for e in events if str(e["UID"]).startswith("gear-")]
    # Two runs of days (the 1st and 2nd, then the 4th), one entry each, nothing for the cancelled booking.
    assert len(gear) == 2, [str(e["SUMMARY"]) for e in gear]
    assert all(str(e["SUMMARY"]).startswith("Alexa 35 ×2") for e in gear)
    run = sorted(gear, key=lambda e: e["DTSTART"].dt)[0]
    assert (run["DTSTART"].dt, run["DTEND"].dt) == (BASE, BASE + timedelta(days=2))  # all-day, exclusive end
    assert not any("Gestrichen" in str(e["SUMMARY"]) for e in events)


def test_nobody_without_the_crew_list_can_choose_it_or_get_a_name(pg_client, world, plan, crew):
    _set_categories(pg_client, world, ["crew"], role="staff")
    events = _events(pg_client, _make_feed(pg_client, world, "staff")["url"])
    assert not any("Gregor" in str(e["SUMMARY"]) for e in events)
    assert _settings(pg_client, world, "staff")["categories"] == []


def test_a_calendar_address_shows_what_its_calendar_shows(pg_client, world, plan, crew):
    from .company_factories import make_device, make_gear_booking

    make_gear_booking(world["db"], world["company"], plan["project"], plan["block"], make_device(world["db"], world["company"], name="Alexa 35"), status="booked", dates=[BASE])
    people = _events(pg_client, _make_calendar_feed(pg_client, world, "people")["url"])
    equipment = _events(pg_client, _make_calendar_feed(pg_client, world, "equipment")["url"])
    company = _events(pg_client, _make_calendar_feed(pg_client, world, "company")["url"])
    projects = _events(pg_client, _make_calendar_feed(pg_client, world, "projects")["url"])
    assert _uid_kinds(people) == ["crew"]
    assert _uid_kinds(equipment) == ["gear"]
    assert _uid_kinds(projects) == ["day", "strip"]
    assert _uid_kinds(company) == ["crew", "day", "gear", "strip"]
    # The person's own choices are untouched by all of this.
    assert _settings(pg_client, world)["categories"] == ["strips", "days", "due_dates"]


def test_the_address_of_my_own_calendar_holds_only_my_bookings(pg_client, world, plan, crew):
    _make_calendar_feed(pg_client, world, "mine", role="owner", expect=422)  # no crew contact, nothing to hold
    events = _events(pg_client, _make_calendar_feed(pg_client, world, "mine", role="staff")["url"])
    assert _uid_kinds(events) == ["booking"] and len(events) == 3
    assert not any("Gregor" in str(e["SUMMARY"]) for e in events)


def test_a_projects_own_choice_does_not_change_a_calendar_address(pg_client, world, plan, crew):
    url = _make_calendar_feed(pg_client, world, "people")["url"]
    pg_client.put(f"/projects/{plan['project'].id}/calendar-sync", headers=_h(world), json={"mode": "none"})
    assert any(str(crew["theirs"].id) in str(e["UID"]) for e in _events(pg_client, url))


def test_every_calendar_has_its_own_address_and_replacing_one_leaves_the_others(pg_client, world, plan, crew):
    mine = _make_feed(pg_client, world)["url"]
    people = _make_calendar_feed(pg_client, world, "people")["url"]
    equipment = _make_calendar_feed(pg_client, world, "equipment")["url"]
    assert len({mine, people, equipment}) == 3
    settings = _settings(pg_client, world)
    assert settings["feed"]["calendar"] == "choice"
    assert sorted(f["calendar"] for f in settings["calendar_feeds"]) == ["equipment", "people"]
    newer = _make_calendar_feed(pg_client, world, "people")["url"]
    _read(pg_client, people, expect=404)
    _read(pg_client, newer)
    _read(pg_client, mine)
    _read(pg_client, equipment)
    revoked = pg_client.post("/me/calendar/feed/revoke?calendar=equipment", headers=_h(world))
    assert revoked.status_code == 200, revoked.text
    _read(pg_client, equipment, expect=404)
    _read(pg_client, newer)
    # Only hashes are stored, one row per calendar.
    rows = world["db"].query(CalendarFeedToken).all()
    assert sorted(r.calendar for r in rows) == ["choice", "people"]
    assert all(len(r.token_hash) == 64 for r in rows)


def test_a_calendar_a_person_has_nothing_in_cannot_get_an_address(pg_client, world, plan):
    body = _make_calendar_feed(pg_client, world, "people", role="staff", expect=422)
    assert body["detail"].startswith("This calendar is not available to you")
    assert _settings(pg_client, world, "staff")["feed_calendars"] == ["company", "equipment"]
    assert _settings(pg_client, world)["feed_calendars"] == ["company", "projects", "people", "equipment"]


def test_a_people_address_stops_showing_names_when_the_role_loses_the_crew_list(pg_client, world, plan, crew):
    url = _make_calendar_feed(pg_client, world, "people", role="producer")["url"]
    assert _events(pg_client, url)
    membership = (
        world["db"].query(CompanyMembership)
        .filter(CompanyMembership.user_id == world["people"]["producer"].id, CompanyMembership.company_id == world["company"].id)
        .one()
    )
    membership.role = CompanyRole.staff
    world["db"].commit()
    assert _events(pg_client, url) == []


def test_another_companys_bookings_are_never_in_a_calendar_address(pg_client, world, plan):
    from .company_factories import make_company, make_device, make_gear_booking, make_project

    db = world["db"]
    other = make_company(db, "Fremd Films GmbH", address_country="AT")
    foreign = make_project(db, other, name="Fremdprojekt", project_number="PRJ-9")
    block = make_project_block(db, other, foreign, start_date=BASE, end_date=BASE)
    party = make_party(db, other, type="person", name="Fremde Person", is_crew=True)
    make_crew_assignment(db, other, foreign, block, party, status="booked", dates=[BASE])
    make_gear_booking(db, other, foreign, block, make_device(db, other, name="Fremdkamera"), status="booked", dates=[BASE])
    text = "".join(str(e["SUMMARY"]) for e in _events(pg_client, _make_calendar_feed(pg_client, world, "company")["url"]))
    assert "Fremd" not in text
