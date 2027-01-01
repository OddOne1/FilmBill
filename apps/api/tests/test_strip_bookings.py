"""Crew and gear bookings follow their strip (D374). Real PostgreSQL.

Reported by Mathias: after deleting a shoot and booking the same date again,
"my calendar" showed two bookings and warned about a clash, while the project
calendar showed one. The leftovers asserted here are the ones the other
calendars read, so the checks go through those calendars.
"""

from datetime import date, timedelta

import pytest

from apps.api.models.company import CompanyRole
from apps.api.models.crew import CrewAssignment, CrewAssignmentDay
from apps.api.models.gear import GearBooking, GearBookingDay
from apps.api.models.project import ProjectBlock
from apps.api.models.site_settings import SiteSettings
from apps.api.scripts import clear_leftover_bookings as cleanup

from .company_factories import (
    auth_headers,
    grant,
    make_company,
    make_device,
    make_party,
    make_project,
    make_superadmin,
    make_user,
)

FIRST = date.today() + timedelta(days=10)


def _day(offset: int) -> date:
    return FIRST + timedelta(days=offset)


@pytest.fixture
def world(pg_db, pg_client):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    owner = make_user(pg_db, "strips-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    project = make_project(pg_db, company, name="Spot")
    me = make_party(pg_db, company, type="person", name="Mathias", is_crew=True)
    me.user_id = owner.id
    camera = make_device(pg_db, company, quantity_owned=1)
    pg_db.commit()
    return {
        "db": pg_db, "client": pg_client, "company": company, "project": project, "me": me,
        "camera": camera, "h": auth_headers(owner, company),
    }


def _post(world, path, body=None):
    answer = world["client"].post(f"/projects/{world['project'].id}{path}", headers=world["h"], json=body)
    assert answer.status_code in (200, 201), answer.text
    return answer.json()


def _strip(world, first: int, last: int) -> str:
    body = {"type": "shoot", "start_date": str(_day(first)), "end_date": str(_day(last))}
    return _post(world, "/blocks", body)["strip"]["id"]


def _book(world, strip: str) -> dict:
    """The person and the camera on the strip; returns both answers."""
    crew = _post(world, f"/blocks/{strip}/crew", {"people": [{"party_id": str(world["me"].id)}]})
    gear = _post(world, f"/blocks/{strip}/gear", {"bookings": [{"device_id": str(world["camera"].id), "quantity": 1}]})
    return {"crew": crew["assignments"][0], "gear": gear["bookings"][0], "clashes": crew["clashes"], "warnings": gear["warnings"]}


def _confirm(world, booked: dict) -> None:
    _post(world, f"/crew/{booked['crew']['id']}/status", {"status": "booked", "note": "by phone"})
    _post(world, f"/gear/{booked['gear']['id']}/status", {"status": "booked", "note": "by phone"})


def _events(world, calendar: str, day: int) -> list[str]:
    params = {"start": str(_day(day)), "end": str(_day(day)), "calendar": calendar}
    answer = world["client"].get("/dashboard/calendar", headers=world["h"], params=params)
    assert answer.status_code == 200, answer.text
    return sorted(event["kind"] for event in answer.json()["events"])


def _dates(world, model, key, row_id) -> list[date]:
    world["db"].expire_all()
    rows = world["db"].query(model).filter(getattr(model, key) == row_id, model.is_active.is_(True)).all()
    return sorted(row.date for row in rows)


def _state(world, booked: dict):
    crew_days = _dates(world, CrewAssignmentDay, "assignment_id", booked["crew"]["id"])
    gear_days = _dates(world, GearBookingDay, "booking_id", booked["gear"]["id"])
    crew = world["db"].get(CrewAssignment, booked["crew"]["id"])
    gear = world["db"].get(GearBooking, booked["gear"]["id"])
    return (crew.status, crew_days), (gear.status, gear_days)


def _assert_one_of_each(world, day: int) -> None:
    assert _events(world, "mine", day) == ["my_day"]
    assert _events(world, "people", day) == ["crew_day"]
    assert _events(world, "equipment", day) == ["gear_day"]


def test_removing_a_strip_cancels_its_bookings(world):
    first = _strip(world, 0, 0)
    old = _book(world, first)
    _confirm(world, old)

    answer = _post(world, f"/blocks/{first}/remove")
    assert "bookings were cancelled" in answer["detail"]
    new = _book(world, _strip(world, 0, 0))

    assert new["clashes"] == [] and new["warnings"] == []
    assert _state(world, old) == (("cancelled", [_day(0)]), ("cancelled", [_day(0)]))
    _assert_one_of_each(world, 0)
    todos = world["client"].get("/dashboard/todos", headers=world["h"]).json()["items"]
    assert [t["kind"] for t in todos] == ["crew_unconfirmed"]


@pytest.mark.parametrize("offset", [1, -1, 7])
def test_moving_a_strip_moves_its_booked_days_and_unbooks_them(world, offset):
    strip = _strip(world, 0, 2)
    booked = _book(world, strip)
    _confirm(world, booked)

    answer = _post(world, f"/blocks/{strip}/move", {"start_date": str(_day(offset))})

    moved = [_day(offset), _day(offset + 1), _day(offset + 2)]
    assert _state(world, booked) == (("scheduled", moved), ("scheduled", moved))
    assert "confirm the new dates" in answer["detail"]
    note = world["db"].get(CrewAssignment, booked["crew"]["id"]).status_note
    assert note.startswith("The strip moved") and note.endswith("Confirm the new dates.")


def test_the_old_dates_of_a_moved_strip_are_free(world):
    strip = _strip(world, 0, 1)
    _book(world, strip)
    _post(world, f"/blocks/{strip}/move", {"start_date": str(_day(7))})

    new = _book(world, _strip(world, 0, 0))

    assert new["clashes"] == [] and new["warnings"] == []
    _assert_one_of_each(world, 0)


def test_a_removed_persons_days_move_too_so_restore_gives_the_new_dates(world):
    strip = _strip(world, 0, 0)
    booked = _book(world, strip)
    _post(world, f"/crew/{booked['crew']['id']}/remove")

    _post(world, f"/blocks/{strip}/move", {"start_date": str(_day(3))})
    _post(world, f"/crew/{booked['crew']['id']}/status", {"status": "scheduled"})

    assert _state(world, booked)[0] == ("scheduled", [_day(3)])


def test_shortening_a_strip_unticks_the_days_that_left(world):
    strip = _strip(world, 0, 2)
    booked = _book(world, strip)
    _confirm(world, booked)

    _post(world, f"/blocks/{strip}/resize", {"start_date": str(_day(1)), "end_date": str(_day(2))})

    kept = [_day(1), _day(2)]
    assert _state(world, booked) == (("booked", kept), ("booked", kept))
    new = _book(world, _strip(world, 0, 0))
    assert new["clashes"] == [] and new["warnings"] == []
    _assert_one_of_each(world, 0)


def test_a_shortening_that_still_asks_changes_no_booking(world):
    strip = _strip(world, 0, 1)
    booked = _book(world, strip)
    day_id = world["client"].get(
        f"/projects/{world['project'].id}/calendar", headers=world["h"]
    ).json()["strips"][0]["days"][1]["id"]
    saved = world["client"].patch(
        f"/projects/{world['project'].id}/days/{day_id}", headers=world["h"], json={"notes": "Bring the ladder"}
    )
    assert saved.status_code == 200, saved.text

    answer = _post(world, f"/blocks/{strip}/resize", {"end_date": str(_day(0))})

    assert answer["needs_confirm"] is True
    assert _state(world, booked)[0][1] == [_day(0), _day(1)]


# ─── The cleanup of what was left behind before ─────────────────────────────


def _old_behaviour(world):
    """A healthy strip, one removed without touching its bookings and one
    shortened without touching them: what the server holds today."""
    healthy_strip, gone_strip, short_strip = _strip(world, 20, 20), _strip(world, 0, 0), _strip(world, 30, 31)
    healthy, gone, short = _book(world, healthy_strip), _book(world, gone_strip), _book(world, short_strip)
    db = world["db"]
    db.get(ProjectBlock, gone_strip).is_active = False
    db.get(ProjectBlock, short_strip).end_date = _day(30)
    db.commit()
    return healthy, gone, short


def test_the_cleanup_lists_without_writing_and_then_clears_only_leftovers(world):
    healthy, gone, short = _old_behaviour(world)
    before = [_state(world, b) for b in (healthy, gone, short)]

    listed = cleanup.run(world["db"], write=False)

    assert [line.split()[0] for line in listed].count("CANCEL") == 2
    assert [line.split()[0] for line in listed].count("UNTICK") == 2
    assert len(listed) == 4 and not any(str(_day(20)) in line for line in listed)
    assert [_state(world, b) for b in (healthy, gone, short)] == before

    assert cleanup.run(world["db"], write=True) == listed

    assert _state(world, healthy) == before[0]
    assert _state(world, gone) == (("cancelled", [_day(0)]), ("cancelled", [_day(0)]))
    assert _state(world, short) == (("scheduled", [_day(30)]), ("scheduled", [_day(30)]))
    assert cleanup.run(world["db"], write=False) == []
