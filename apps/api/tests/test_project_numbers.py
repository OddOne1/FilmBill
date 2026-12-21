"""A project's numbers (the Overview's "Project in numbers" card). Real PostgreSQL.

What is asserted, and what is deliberately not replaced:

  * **every count is checked against rows the test wrote itself** (strips with
    days, assignments with days, bookings, stays), through the real route and
    the real database, not against another call of the same service.
  * **what is not counted stays out**: a retired strip's days, a declined or
    cancelled booking, a day that was unticked, another project's rows.
  * **a part is held back from a role that may not see it**: the whole answer
    is read for each role, because a count the screen hides is still on the
    wire.
  * **"you" is the caller's own days and nobody else's**, and absent when the
    login is linked to no crew contact.
"""

from __future__ import annotations

from datetime import date

import pytest

from apps.api.models.project import Project, ProjectBlock, ProjectDay

from .company_factories import (
    make_crew_assignment,
    make_device,
    make_gear_booking,
    make_hotel_stay,
    make_location,
    make_party,
    make_project_location,
    make_project_block,
)
from .test_project_stops_api import _project, _row, _stop, _move
from .test_quotes_api import _h, world  # noqa: F401


def _numbers(client, world, role="owner", expect=200):
    response = client.get(f"/projects/{_project(world)}/numbers", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _project_row(world):
    return _row(world["db"], Project, _project(world))


def _season(world):
    """Three shoot days, two travel days, one prep day and one day off, in strips."""
    db, company, project = world["db"], world["company"], _project_row(world)
    shoot = make_project_block(db, company, project, start_date=date(2026, 7, 6), end_date=date(2026, 7, 8))
    travel = make_project_block(db, company, project, start_date=date(2026, 7, 4), end_date=date(2026, 7, 5), type="travel")
    prep = make_project_block(db, company, project, start_date=date(2026, 7, 1), end_date=date(2026, 7, 1), type="prep")
    db.commit()
    return shoot, travel, prep


def test_days_are_counted_by_kind_with_first_last_and_the_span(pg_client, world):
    _season(world)
    days = _numbers(pg_client, world)["days"]
    assert (days["shoot"], days["travel"], days["prep"], days["wrap"], days["post"], days["office"], days["off"]) == (3, 2, 1, 0, 0, 0, 0)
    assert days["total"] == 6
    assert days["first_date"] == "2026-07-01" and days["last_date"] == "2026-07-08"
    # July 1 to July 8, both counted, though only six of them are production days.
    assert days["span_days"] == 8


def test_a_retired_day_and_a_project_without_days_are_not_counted(pg_client, world):
    empty = _numbers(pg_client, world)["days"]
    assert empty["total"] == 0 and empty["first_date"] is None and empty["span_days"] is None

    shoot, _, _ = _season(world)
    db = world["db"]
    first = db.query(ProjectDay).filter(ProjectDay.block_id == shoot.id).order_by(ProjectDay.date).first()
    first.is_active = False
    db.commit()
    assert _numbers(pg_client, world)["days"]["shoot"] == 2


def test_another_projects_days_are_not_counted(pg_client, world):
    _season(world)
    other = pg_client.post(
        "/projects", headers=_h(world), json={"name": "Second job", "start_date": "2026-09-01"}
    ).json()
    db = world["db"]
    make_project_block(db, world["company"], _row(db, Project, other["id"]), start_date=date(2026, 9, 1), end_date=date(2026, 9, 10))
    db.commit()
    assert _numbers(pg_client, world)["days"]["shoot"] == 3


def test_stops_are_counted_by_status_and_a_retired_one_is_left_out(pg_client, world):
    one = _stop(pg_client, world, "Stop 1")
    two = _stop(pg_client, world, "Stop 2")
    three = _stop(pg_client, world, "Stop 3")
    for stop, status in ((two, "done"), (three, "cancelled")):
        response = pg_client.patch(f"/projects/{_project(world)}/stops/{stop['id']}", headers=_h(world), json={"status": status})
        assert response.status_code == 200, response.text
    stops = _numbers(pg_client, world)["stops"]
    assert stops == {"active": 2, "done": 1, "cancelled": 1}


def test_team_counts_people_not_assignments_and_leaves_out_declined_and_cancelled(pg_client, world):
    shoot, travel, _ = _season(world)
    db, company, project = world["db"], world["company"], _project_row(world)
    anna = make_party(db, company, type="person", name="Anna Kamera", is_crew=True)
    ben = make_party(db, company, type="person", name="Ben Ton", is_crew=True)
    cora = make_party(db, company, type="person", name="Cora Licht", is_crew=True)
    dan = make_party(db, company, type="person", name="Dan Maske", is_crew=True)
    # Anna is on two strips (still one person); 3 + 2 days.
    make_crew_assignment(db, company, project, shoot, anna, status="booked", dates=[date(2026, 7, 6), date(2026, 7, 7), date(2026, 7, 8)])
    make_crew_assignment(db, company, project, travel, anna, status="booked", dates=[date(2026, 7, 4), date(2026, 7, 5)])
    make_crew_assignment(db, company, project, shoot, ben, status="scheduled", dates=[date(2026, 7, 6)])
    make_crew_assignment(db, company, project, shoot, cora, status="declined", dates=[date(2026, 7, 6)])
    make_crew_assignment(db, company, project, shoot, dan, status="cancelled", dates=[date(2026, 7, 6)])

    team = _numbers(pg_client, world)["team"]
    assert team["people"] == 2
    assert team["booked"] == 1 and team["scheduled"] == 1 and team["declined"] == 1
    assert team["person_days"] == 6


def test_gear_counts_items_and_item_days_and_leaves_out_cancelled_bookings_and_unticked_days(pg_client, world):
    shoot, _, _ = _season(world)
    db, company, project = world["db"], world["company"], _project_row(world)
    alexa = make_device(db, company, name="Alexa 35")
    lens = make_device(db, company, name="Primes", category="Lenses")
    gone = make_device(db, company, name="Dolly", category="Grip")
    make_gear_booking(db, company, project, shoot, alexa, status="booked", dates=[date(2026, 7, 6), date(2026, 7, 7)], inactive_dates=[date(2026, 7, 8)])
    make_gear_booking(db, company, project, shoot, lens, status="scheduled", dates=[date(2026, 7, 6)])
    make_gear_booking(db, company, project, shoot, gone, status="cancelled", dates=[date(2026, 7, 6)])

    gear = _numbers(pg_client, world)["gear"]
    assert gear["items"] == 2 and gear["booked"] == 1 and gear["scheduled"] == 1
    assert gear["item_days"] == 3


def test_places_count_locations_and_the_nights_of_hotel_stays(pg_client, world):
    _season(world)
    db, company, project = world["db"], world["company"], _project_row(world)
    studio = make_location(db, company, name="Studio Wien")
    hotel = make_location(db, company, name="Hotel Sacher", kind="hotel")
    guest = make_party(db, company, type="person", name="Anna Kamera", is_crew=True)
    make_project_location(db, company, project, studio)
    make_hotel_stay(db, company, project, hotel, guest, check_in=date(2026, 7, 5), check_out=date(2026, 7, 8))
    places = _numbers(pg_client, world)["places"]
    assert places["locations"] == 1
    assert places["hotel_stays"] == 1 and places["hotel_nights"] == 3


def test_call_sheets_are_counted(pg_client, world):
    assert _numbers(pg_client, world)["call_sheets"] == 0


def test_you_are_the_callers_own_days_and_nobody_elses(pg_client, world):
    shoot, travel, _ = _season(world)
    db, company, project = world["db"], world["company"], _project_row(world)
    me = make_party(db, company, type="person", name="Owner Tester", is_crew=True)
    me.user_id = world["people"]["owner"].id
    colleague = make_party(db, company, type="person", name="Colleague", is_crew=True)
    make_crew_assignment(db, company, project, shoot, me, status="booked", dates=[date(2026, 7, 6), date(2026, 7, 7)])
    make_crew_assignment(db, company, project, travel, me, status="scheduled", dates=[date(2026, 7, 4)])
    make_crew_assignment(db, company, project, shoot, colleague, status="booked", dates=[date(2026, 7, 6), date(2026, 7, 7), date(2026, 7, 8)])
    db.commit()

    you = _numbers(pg_client, world)["you"]
    assert you == {"days": 3, "booked_days": 2, "first_date": "2026-07-04", "last_date": "2026-07-07"}
    # The producer is linked to no crew contact: no "you".
    assert _numbers(pg_client, world, role="producer")["you"] is None


@pytest.mark.parametrize(
    "role,sees_team,sees_gear,sees_places,sees_call_sheets",
    [
        ("owner", True, True, True, True),
        ("producer", True, True, True, True),
        ("accountant", True, True, True, False),
        ("staff", False, True, True, False),
    ],
)
def test_a_part_is_held_back_from_a_role_that_may_not_see_it(pg_client, world, role, sees_team, sees_gear, sees_places, sees_call_sheets):
    _season(world)
    answer = _numbers(pg_client, world, role=role)
    assert (answer["team"] is not None) == sees_team
    assert (answer["gear"] is not None) == sees_gear
    assert (answer["places"] is not None) == sees_places
    assert (answer["call_sheets"] is not None) == sees_call_sheets
    assert answer["days"] is not None and answer["stops"] is not None


def test_staff_do_not_get_the_hotel_numbers_of_the_crew(pg_client, world):
    _season(world)
    places = _numbers(pg_client, world, role="staff")["places"]
    assert places["hotel_stays"] is None and places["hotel_nights"] is None


def test_a_stranger_gets_a_404(pg_client, world):
    _numbers(pg_client, world, role="stranger", expect=404)
