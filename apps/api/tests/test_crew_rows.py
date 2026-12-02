"""UI-2 part 4: what the one-row-per-person strip needs from the API.

Restore (declined or cancelled back to scheduled), cancelled rows on
request for the "Not on this strip" fold, the Team flag on a row, and the
picker's sort, limit, total and a search that also finds a role or a tag.
Real PostgreSQL; the world is `test_crew_assignments`' (Spot Sommer's
strip "Shoot" 6–10 July, Doku Herbst's "Dreh" 9–12 July; Anna and Cleo are
DoPs, Ben a gaffer).
"""

from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.crew import CrewAssignment

from .company_factories import (
    grant,
    make_company,
    make_crew_assignment,
    make_crew_role,
    make_crew_unavailability,
    make_item,
    make_party,
    make_project,
    make_project_block,
    make_user,
)
from .test_crew_assignments import JUL, _add, _availability, _h, _ok_add, _person, _status, world  # noqa: F401


def _crew(pg_client, world, **params):
    response = pg_client.get(f"/projects/{world['spot'].id}/crew", headers=_h(world), params=params)
    assert response.status_code == 200, response.text
    return response.json()["strips"][0]


# ─── Restore ────────────────────────────────────────────────────────────────


def test_a_declined_person_is_restored_to_scheduled_with_the_note_and_an_audit_event(pg_client, pg_db, world):
    spot = world["spot"]
    ben = _ok_add(pg_client, world, world["shoot"], spot, _person(world["ben"]))["assignments"][0]["id"]
    assert _status(pg_client, world, spot, ben, "declined", "on holiday").json()["status"] == "declined"

    restored = _status(pg_client, world, spot, ben, "scheduled", "back after all")
    assert restored.status_code == 200, restored.text
    assert (restored.json()["status"], restored.json()["status_note"]) == ("scheduled", "back after all")
    pg_db.expire_all()
    assert pg_db.get(CrewAssignment, ben).status == "scheduled"
    events = pg_db.query(AuditEvent).filter(AuditEvent.entity_id == ben, AuditEvent.action == "crew_assignment.status_changed").all()
    assert len(events) == 2


def test_a_cancelled_booking_is_restored_as_the_same_row(pg_client, pg_db, world):
    spot = world["spot"]
    anna = _ok_add(pg_client, world, world["shoot"], spot, _person(world["anna"]))["assignments"][0]["id"]
    _status(pg_client, world, spot, anna, "booked", "by phone")
    assert _status(pg_client, world, spot, anna, "cancelled", "shoot moved").json()["status"] == "cancelled"

    restored = _status(pg_client, world, spot, anna, "scheduled")
    assert restored.status_code == 200, restored.text
    assert (restored.json()["id"], restored.json()["status"], restored.json()["booked_on"]) == (anna, "scheduled", None)
    assert [a["id"] for a in _crew(pg_client, world)["assignments"]] == [anna]


def test_a_cancelled_person_added_again_since_is_not_restored_twice(pg_client, pg_db, world):
    spot, shoot = world["spot"], world["shoot"]
    old = _ok_add(pg_client, world, shoot, spot, _person(world["anna"]))["assignments"][0]["id"]
    assert pg_client.post(f"/projects/{spot.id}/crew/{old}/remove", headers=_h(world)).json()["status"] == "cancelled"
    new = _ok_add(pg_client, world, shoot, spot, _person(world["anna"]))["assignments"][0]["id"]

    refused = _status(pg_client, world, spot, old, "scheduled")
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "Anna Huber is already on this strip again, added after this was cancelled. Change that entry instead."
    )
    pg_db.expire_all()
    assert (pg_db.get(CrewAssignment, old).status, pg_db.get(CrewAssignment, new).status) == ("cancelled", "scheduled")


def test_a_declined_person_cannot_be_added_a_second_time_restore_is_the_way_back(pg_client, pg_db, world):
    spot, shoot = world["spot"], world["shoot"]
    ben = _ok_add(pg_client, world, shoot, spot, _person(world["ben"]))["assignments"][0]["id"]
    _status(pg_client, world, spot, ben, "declined")
    again = _add(pg_client, world, shoot, spot, _person(world["ben"]))
    assert again.status_code == 409 and "already on the strip" in again.json()["detail"]


# ─── The strip's list ───────────────────────────────────────────────────────


def test_cancelled_rows_are_listed_only_on_request_and_never_counted(pg_client, pg_db, world):
    spot, shoot = world["spot"], world["shoot"]
    made = _ok_add(pg_client, world, shoot, spot, _person(world["anna"]), _person(world["ben"]))["assignments"]
    anna, ben = made[0]["id"], made[1]["id"]
    _status(pg_client, world, spot, anna, "booked")
    _status(pg_client, world, spot, anna, "cancelled", "shoot moved")
    _status(pg_client, world, spot, ben, "declined")

    plain = _crew(pg_client, world)
    assert [(a["party_name"], a["status"]) for a in plain["assignments"]] == [("Ben Ohr", "declined")]

    full = _crew(pg_client, world, include_cancelled="true")
    # Both were added in one request, so their order is by id; compare as a set.
    assert sorted((a["party_name"], a["status"], a["status_note"]) for a in full["assignments"]) == [
        ("Anna Huber", "cancelled", "shoot moved"),
        ("Ben Ohr", "declined", None),
    ]
    assert full["counts"] == {"scheduled": 0, "booked": 0, "declined": 1, "with_clashes": 0}


def test_a_row_says_whether_the_person_is_on_the_team(pg_client, pg_db, world):
    world["anna"].user_id = world["owner"].id
    pg_db.commit()
    made = _ok_add(pg_client, world, world["shoot"], world["spot"], _person(world["anna"]), _person(world["ben"]))
    assert sorted((a["party_name"], a["is_team_member"]) for a in made["assignments"]) == [("Anna Huber", True), ("Ben Ohr", False)]
    listed = _crew(pg_client, world)
    assert sorted((a["party_name"], a["is_team_member"]) for a in listed["assignments"]) == [("Anna Huber", True), ("Ben Ohr", False)]


# ─── The picker: sort, limit, total ─────────────────────────────────────────


def _picker_world(pg_client, pg_db, world):
    """6–12 July: Anna is scheduled on Dreh 11–12 (5 free), Ben has nothing
    (7 free), Cleo is away 6–10 (2 free)."""
    _ok_add(pg_client, world, world["dreh"], world["doku"], _person(world["anna"], dates=[JUL(11), JUL(12)]))
    make_crew_unavailability(pg_db, world["company"], world["cleo"], JUL(6), JUL(10))


def _names(answer):
    return [p["name"] for p in answer["people"]]


def test_each_sort_is_its_own_order(pg_client, pg_db, world):
    _picker_world(pg_client, pg_db, world)
    assert [p["free_days"] for p in _availability(pg_client, world)["people"]] == [5, 7, 2]
    assert _names(_availability(pg_client, world)) == ["Anna Huber", "Ben Ohr", "Cleo Lang"]
    assert _names(_availability(pg_client, world, sort="name")) == ["Anna Huber", "Ben Ohr", "Cleo Lang"]
    assert _names(_availability(pg_client, world, sort="free_first")) == ["Ben Ohr", "Anna Huber", "Cleo Lang"]
    assert _names(_availability(pg_client, world, sort="booked_first")) == ["Cleo Lang", "Anna Huber", "Ben Ohr"]
    # Effective day rate, lowest first: Ben 400 (gaffer), Cleo 600 (DoP), Anna 650 (her own).
    by_rate = _availability(pg_client, world, sort="rate")
    assert [(p["name"], p["rate"]) for p in by_rate["people"]] == [("Ben Ohr", "400.00"), ("Cleo Lang", "600.00"), ("Anna Huber", "650.00")]
    unknown = pg_client.get("/crew/availability", headers=_h(world), params={"from": "2026-07-06", "to": "2026-07-12", "sort": "cheapest"})
    assert unknown.status_code == 422


def test_ties_keep_the_alphabetical_order(pg_client, pg_db, world):
    # Nobody busy: everyone has 7 free days.
    assert _names(_availability(pg_client, world, sort="free_first")) == ["Anna Huber", "Ben Ohr", "Cleo Lang"]
    assert _names(_availability(pg_client, world, sort="booked_first")) == ["Anna Huber", "Ben Ohr", "Cleo Lang"]


def test_the_limit_cuts_after_sorting_and_total_says_how_many_matched(pg_client, pg_db, world):
    _picker_world(pg_client, pg_db, world)
    first = _availability(pg_client, world, sort="free_first", limit="2")
    assert _names(first) == ["Ben Ohr", "Anna Huber"]
    assert (first["total"], first["days_in_range"]) == (3, 7)
    assert _availability(pg_client, world)["total"] == 3
    too_many = pg_client.get("/crew/availability", headers=_h(world), params={"from": "2026-07-06", "to": "2026-07-12", "limit": "501"})
    assert too_many.status_code == 422


def test_sorting_by_rate_is_not_found_without_budgets_view(pg_client, pg_db, world):
    staff = make_user(pg_db, "rows-staff@example.com")
    grant(pg_db, world["company"], staff, CompanyRole.staff)
    pg_db.commit()
    response = pg_client.get(
        "/crew/availability", headers=_h(world, staff), params={"from": "2026-07-06", "to": "2026-07-12", "sort": "rate"}
    )
    # Staff may not see the crew grid at all, or may not see rates: either
    # way, sorting by a rate they cannot see tells them nothing.
    assert response.status_code in (403, 404)


# ─── The picker: search by role and tag ─────────────────────────────────────


def test_the_search_finds_a_role_by_either_name_and_a_tag(pg_client, pg_db, world):
    sound = make_item(pg_db, world["company"], sku="L-SND", name_en="Sound mixer", name_de="Tonmeister", kind="labor", bill_rate_day="700.00", cost_rate_day="500.00")
    make_crew_role(pg_db, world["company"], world["cleo"], sound)
    world["ben"].tags = ["Steadicam", "drone"]
    pg_db.commit()

    assert _names(_availability(pg_client, world, search="tonmeister")) == ["Cleo Lang"]
    assert _names(_availability(pg_client, world, search="Sound")) == ["Cleo Lang"]
    assert _names(_availability(pg_client, world, search="gaffer")) == ["Ben Ohr"]
    assert _names(_availability(pg_client, world, search="steadi")) == ["Ben Ohr"]
    assert _names(_availability(pg_client, world, search="dop")) == ["Anna Huber", "Cleo Lang"]
    # The name still works, and nothing matches nothing.
    assert _names(_availability(pg_client, world, search="ohr")) == ["Ben Ohr"]
    assert _availability(pg_client, world, search="caterer")["people"] == []


# ─── Isolation ──────────────────────────────────────────────────────────────


def test_another_companys_roles_tags_and_rows_stay_theirs(pg_client, pg_db, world):
    other = make_company(pg_db, "Other Films GmbH")
    their_project = make_project(pg_db, other, name="Theirs", project_number="X-1")
    their_block = make_project_block(pg_db, other, their_project, start_date=JUL(6), end_date=JUL(8))
    pg_db.commit()
    their_sound = make_item(pg_db, other, sku="L-SND", name_en="Sound mixer", name_de="Tonmeister", kind="labor")
    theirs = make_party(pg_db, other, type="person", name="Their mixer", is_crew=True, tags=["Steadicam"])
    make_crew_role(pg_db, other, theirs, their_sound)
    their_row = make_crew_assignment(pg_db, other, their_project, their_block, theirs, dates=[JUL(7)])
    their_row.status = "cancelled"
    pg_db.commit()

    # Their role name and their tag find nobody here.
    assert _availability(pg_client, world, search="tonmeister")["people"] == []
    assert _availability(pg_client, world, search="steadicam")["people"] == []
    assert _availability(pg_client, world, sort="free_first")["total"] == 3
    # Their cancelled row cannot be restored through our project, nor listed.
    assert _status(pg_client, world, world["spot"], their_row.id, "scheduled").status_code == 404
    pg_db.expire_all()
    assert pg_db.get(CrewAssignment, their_row.id).status == "cancelled"
    assert _crew(pg_client, world, include_cancelled="true")["assignments"] == []
    assert pg_client.get(f"/projects/{their_project.id}/crew", headers=_h(world), params={"include_cancelled": "true"}).status_code == 404


def test_bulk_does_not_restore_a_cancelled_row_restore_is_one_at_a_time(pg_client, pg_db, world):
    spot, shoot = world["spot"], world["shoot"]
    old = _ok_add(pg_client, world, shoot, spot, _person(world["anna"]))["assignments"][0]["id"]
    pg_client.post(f"/projects/{spot.id}/crew/{old}/remove", headers=_h(world))
    _ok_add(pg_client, world, shoot, spot, _person(world["anna"]))
    answer = pg_client.post(
        f"/projects/{spot.id}/crew/status", headers=_h(world), json={"assignment_ids": [old], "status": "scheduled"}
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["changed"] == 0
    assert [s["reason"] for s in answer.json()["skipped"]] == ["Anna Huber was cancelled on this strip. Restore them on their own."]
    pg_db.expire_all()
    assert pg_db.get(CrewAssignment, old).status == "cancelled"
