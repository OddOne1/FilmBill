"""Company entries (PL4). Real PostgreSQL.

What matters: whoever and whatever is on an entry counts as not available,
in the same places a booking does; a removed entry counts nowhere; only the
people who book may write one; and another company's people, equipment and
entries stay out.
"""

from datetime import date

from apps.api.models.company import CompanyRole
from apps.api.models.company_entry import CompanyEntry
from apps.api.services import calendar_feed_service as feed
from apps.api.services import crew_assignment_service, gear_booking_service

from .company_factories import auth_headers, make_company, make_crew_assignment, make_device, make_party
from .test_dashboard_calendar import END, START, _member, _strip, world  # noqa: F401


def _call(client, world, method, path, user=None, company="company", expect=200, **kwargs):
    response = client.request(method, path, headers=auth_headers(user or world["owner"], world[company]), **kwargs)
    assert response.status_code == expect, response.text
    return response.json() if response.content else None


def _body(title="Office closed", start=date(2026, 6, 3), end=date(2026, 6, 4), people=(), equipment=(), note=None):
    return {
        "title": title, "start_date": start.isoformat(), "end_date": end.isoformat(), "note": note,
        "people": [str(p.id) for p in people],
        "equipment": [{"device_id": str(d.id), "quantity": q} for d, q in equipment],
    }


def _make(client, world, expect=201, user=None, **fields):
    return _call(client, world, "POST", "/planner/entries", user=user, expect=expect, json=_body(**fields))


def _ana(world):
    return make_party(world["db"], world["company"], name="Ana", is_crew=True)


def _membership(world):
    return feed.membership_for(world["db"], world["owner"].id, world["company"].id)


def _events(client, world, user=None, **params):
    params.update(start=START.isoformat(), end=END.isoformat())
    return _call(client, world, "GET", "/planner/events", user=user, params=params)["events"]


def test_an_entry_makes_its_people_and_equipment_unavailable_and_removal_frees_them(pg_client, world):
    ana, camera = _ana(world), make_device(world["db"], world["company"], name="Camera", quantity_owned=2)
    made = _make(pg_client, world, title="Office closed", people=[ana], equipment=[(camera, 2)])
    assert made["warnings"] == []
    cid, days = world["company"].id, [date(2026, 6, 3)]

    clash = crew_assignment_service.clashes_for(world["db"], cid, [(None, ana.id, "Ana", days)])[None]
    assert [(c.kind, c.reason) for c in clash] == [("unavailable", "Office closed")]
    numbers = gear_booking_service.availability(world["db"], cid, [camera], days)[camera.id]
    assert (numbers.min_available, numbers.booked) == (0, 2)

    _call(pg_client, world, "POST", f"/planner/entries/{made['entry']['id']}/remove", expect=204)
    world["db"].expire_all()
    assert crew_assignment_service.clashes_for(world["db"], cid, [(None, ana.id, "Ana", days)])[None] == []
    assert gear_booking_service.availability(world["db"], cid, [camera], days)[camera.id].min_available == 2
    assert _events(pg_client, world, layer=["entries", "crew", "gear"]) == []


def test_saving_says_what_is_already_booked_and_saves_all_the_same(pg_client, world):
    ana, ben = _ana(world), make_party(world["db"], world["company"], name="Ben", is_crew=True)
    block = _strip(world, 3, 3)
    make_crew_assignment(world["db"], world["company"], world["project"], block, ana, status="booked", dates=[date(2026, 6, 3)])
    made = _make(pg_client, world, people=[ana, ben])
    assert len(made["warnings"]) == 1, made["warnings"]
    assert made["warnings"][0].startswith("Ana is already on ")
    assert [p["name"] for p in made["entry"]["people"]] == ["Ana", "Ben"]


def test_the_calendar_shows_the_entry_each_day_with_its_people_and_equipment(pg_client, world):
    ana, camera = _ana(world), make_device(world["db"], world["company"], name="Camera")
    made = _make(pg_client, world, title="Maintenance", people=[ana], equipment=[(camera, 1)])
    found = _events(pg_client, world, layer=["entries", "crew", "gear"], hide=[str(world["project"].id)])
    assert sorted((e["date"], e["kind"], e["label"]) for e in found) == [
        (f"2026-06-0{d}", kind, label)
        for d in (3, 4)
        for kind, label in (("crew_day", "Maintenance"), ("entry", "Maintenance"), ("gear_day", "Camera"))
    ]
    assert {e["link"] for e in found} == {f"/planner?entry={made['entry']['id']}"}
    # The people layer off: the entry stays, the person's row does not.
    assert {e["kind"] for e in _events(pg_client, world, layer=["entries"])} == {"entry"}


def test_staff_see_entries_without_names_and_may_not_write_them(pg_client, world):
    made = _make(pg_client, world, people=[_ana(world)])
    staff = _member(world, CompanyRole.staff)
    seen = _call(pg_client, world, "GET", f"/planner/entries/{made['entry']['id']}", user=staff)
    assert (seen["title"], seen["people"]) == ("Office closed", [])
    assert [e["kind"] for e in _events(pg_client, world, user=staff, layer=["entries", "crew"])] == ["entry", "entry"]
    _make(pg_client, world, user=staff, expect=404)
    _call(pg_client, world, "GET", "/planner/entries/options", user=staff, expect=404)
    assert _call(pg_client, world, "GET", "/planner", user=staff)["can_edit_entries"] is False
    advisor = _member(world, CompanyRole.tax_advisor)
    _call(pg_client, world, "GET", f"/planner/entries/{made['entry']['id']}", user=advisor, expect=404)


def test_a_change_replaces_everything_and_is_checked(pg_client, world):
    camera = make_device(world["db"], world["company"], name="Camera", quantity_owned=2)
    made = _make(pg_client, world, people=[_ana(world)], equipment=[(camera, 1)])
    url = f"/planner/entries/{made['entry']['id']}"
    changed = _call(pg_client, world, "PATCH", url, json=_body(title="Workshop", equipment=[(camera, 2)]))
    assert (changed["entry"]["title"], changed["entry"]["people"]) == ("Workshop", [])
    assert [i["quantity"] for i in changed["entry"]["equipment"]] == [2]

    for body, words in (
        (_body(title="  "), "no title"),
        (_body(end=date(2026, 6, 1)), "ends before"),
        (_body(equipment=[(camera, 3)]), "owns 2 of Camera"),
        (_body(equipment=[(camera, 1), (camera, 1)]), "listed twice"),
        (_body(people=[make_party(world["db"], world["company"], name="Client")]), "not an active crew contact"),
    ):
        refused = _call(pg_client, world, "PATCH", url, expect=422, json=body)
        assert words in refused["detail"], refused
    assert _call(pg_client, world, "GET", url)["title"] == "Workshop"


def test_another_companys_people_and_equipment_cannot_be_put_on_an_entry(pg_client, world):
    other = make_company(world["db"], "Other")
    theirs = make_party(world["db"], other, name="Theirs", is_crew=True)
    camera = make_device(world["db"], other, name="Their camera")
    _make(pg_client, world, people=[theirs], expect=404)
    _make(pg_client, world, equipment=[(camera, 1)], expect=404)
    assert world["db"].query(CompanyEntry).count() == 0


def test_the_calendar_feed_holds_entries_only_when_chosen_and_names_nobody(pg_client, world):
    ana = _ana(world)
    _make(pg_client, world, title="Office closed", people=[ana], note="Keys with Ana")
    membership = _membership(world)
    today = date(2026, 6, 1)
    assert not [e for e in feed.collect(world["db"], membership, today=today) if e.category == "entries"]
    found = [e for e in feed.collect(world["db"], membership, today=today, calendar="company") if e.category == "entries"]
    assert [(e.summary, e.start, e.end) for e in found] == [("Office closed", date(2026, 6, 3), date(2026, 6, 4))]
    assert "Ana" not in found[0].summary + found[0].description


def test_moving_keeps_the_length_and_frees_the_old_days(pg_client, world):
    ana = _ana(world)
    made = _make(pg_client, world, people=[ana])
    url = f"/planner/entries/{made['entry']['id']}/move"
    moved = _call(pg_client, world, "POST", url, json={"days": 7})["entry"]
    assert (moved["start_date"], moved["end_date"], [p["name"] for p in moved["people"]]) == ("2026-06-10", "2026-06-11", ["Ana"])
    world["db"].expire_all()
    cid = world["company"].id
    assert crew_assignment_service.clashes_for(world["db"], cid, [(None, ana.id, "Ana", [date(2026, 6, 3)])])[None] == []
    _call(pg_client, world, "POST", url, user=_member(world, CompanyRole.staff), expect=404, json={"days": 1})
    _call(pg_client, world, "POST", url, expect=422, json={"days": 100000})


def test_a_task_in_the_calendar_says_which_task_it_is(pg_client, world):
    made = _call(pg_client, world, "POST", "/tasks", expect=201, json={"title": "Permit", "due_date": "2026-06-05"})
    assert [e["subject_id"] for e in _events(pg_client, world, layer=["tasks"])] == [made["id"]]
