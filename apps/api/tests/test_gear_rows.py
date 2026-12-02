"""UI-2 part 5: what the one-row-per-booking Gear section needs from the API.

Restore (a removed booking back to scheduled), removed bookings on request
for the "Not on this strip" fold, and the picker's sort, limit and total.
Real PostgreSQL; the world is `test_gear_bookings`' (strip "Shoot" 6–10 July
with 8 July off; Camera A 3 owned, which always brings 2 Battery each;
Camera B 1; Battery 6; Charger 4; Filter 5; Light 2).
"""

from apps.api.models.audit import AuditEvent
from apps.api.models.gear import GearBooking

from .company_factories import make_company, make_device, make_gear_booking, make_project, make_project_block
from .test_gear_bookings import (  # noqa: F401
    ISO,
    JUL,
    _add,
    _availability,
    _by_device,
    _entry,
    _h,
    _ok,
    _remove,
    _status,
    world,
)


def _gear(pg_client, world, **params):
    response = pg_client.get(f"/projects/{world['film'].id}/gear", headers=_h(world), params=params)
    assert response.status_code == 200, response.text
    return response.json()["strips"][0]


def _picker(pg_client, world, **params):
    response = pg_client.get("/gear/availability", headers=_h(world), params={"from": ISO(6), "to": ISO(8), **params})
    assert response.status_code == 200, response.text
    return response.json()


# ─── Restore ────────────────────────────────────────────────────────────────


def test_a_removed_booking_is_restored_as_the_same_row_and_takes_its_pieces_back(pg_client, pg_db, world):
    light = _by_device(_ok(pg_client, world, _entry(world["light"], 2)))["Light"]
    _status(pg_client, world, light["id"], "booked", "by phone")
    assert _remove(pg_client, world, light["id"], {"note": "shoot cut"}).json()["removed"] is True
    assert _availability(pg_client, world, "light")["min_available"] == 2

    restored = _status(pg_client, world, light["id"], "scheduled", "back on")
    assert restored.status_code == 200, restored.text
    body = restored.json()
    assert (body["id"], body["status"], body["status_note"], body["removal_note"], body["booked_on"]) == (
        light["id"], "scheduled", "back on", None, None,
    )
    assert _availability(pg_client, world, "light")["min_available"] == 0
    actions = [e.action for e in pg_db.query(AuditEvent).filter(AuditEvent.entity_id == light["id"]).order_by(AuditEvent.created_at, AuditEvent.id)]
    assert actions == ["gear_booking.created", "gear_booking.status_changed", "gear_booking.removed", "gear_booking.status_changed"]


def test_a_removed_booking_is_not_restored_when_the_device_was_added_again(pg_client, pg_db, world):
    old = _by_device(_ok(pg_client, world, _entry(world["light"])))["Light"]["id"]
    _remove(pg_client, world, old)
    new = _by_device(_ok(pg_client, world, _entry(world["light"])))["Light"]["id"]
    refused = _status(pg_client, world, old, "scheduled")
    assert refused.status_code == 409
    assert refused.json()["detail"] == "Light is already on this strip again, added after this was removed. Change that booking instead."
    pg_db.expire_all()
    assert (pg_db.get(GearBooking, old).status, pg_db.get(GearBooking, new).status) == ("cancelled", "scheduled")


def test_a_dependent_comes_back_only_after_the_booking_it_came_with(pg_client, pg_db, world):
    rows = _by_device(_ok(pg_client, world, _entry(world["camera"], 1)))
    camera, battery = rows["Camera A"]["id"], rows["Battery"]["id"]
    assert _remove(pg_client, world, camera, {"dependents": "cancel"}).json()["removed"] is True

    refused = _status(pg_client, world, battery, "scheduled")
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "Battery was added with Camera A, which is no longer on this strip. Restore Camera A first, or add Battery on its own."
    )
    assert _status(pg_client, world, camera, "scheduled").status_code == 200
    assert _status(pg_client, world, battery, "scheduled").status_code == 200
    pg_db.expire_all()
    assert (pg_db.get(GearBooking, camera).status, pg_db.get(GearBooking, battery).status) == ("scheduled", "scheduled")


def test_a_restore_that_overbooks_says_so_in_its_answer(pg_client, pg_db, world):
    old = _by_device(_ok(pg_client, world, _entry(world["camera_b"])))["Camera B"]["id"]
    _remove(pg_client, world, old)
    # Meanwhile Doku took the only Camera B on 9 and 10 July.
    _ok(pg_client, world, _entry(world["camera_b"]), block=world["dreh"], project=world["doku"])
    restored = _status(pg_client, world, old, "scheduled")
    assert restored.status_code == 200, restored.text
    warning = restored.json()["warning"]
    assert warning is not None and (warning["device_name"], warning["shortage"]) == ("Camera B", 1)


def test_bulk_does_not_restore_a_removed_booking(pg_client, pg_db, world):
    light = _by_device(_ok(pg_client, world, _entry(world["light"])))["Light"]["id"]
    _remove(pg_client, world, light)
    answer = pg_client.post(
        f"/projects/{world['film'].id}/gear/status", headers=_h(world), json={"booking_ids": [light], "status": "scheduled"}
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["changed"] == 0
    assert [s["reason"] for s in answer.json()["skipped"]] == ["Light was removed from this strip. Restore it on its own."]


# ─── The strip's list ───────────────────────────────────────────────────────


def test_removed_bookings_are_listed_only_on_request_never_counted_or_weighed(pg_client, pg_db, world):
    rows = _by_device(_ok(pg_client, world, _entry(world["battery"], 2), _entry(world["light"])))
    # A battery always brings a charger; both go.
    assert _remove(pg_client, world, rows["Battery"]["id"], {"note": "not needed", "dependents": "cancel"}).json()["removed"] is True

    plain = _gear(pg_client, world)
    assert [b["device_name"] for b in plain["bookings"]] == ["Light"]

    full = _gear(pg_client, world, include_cancelled="true")
    assert sorted((b["device_name"], b["status"], b["removal_note"]) for b in full["bookings"]) == [
        ("Battery", "cancelled", "not needed"),
        ("Charger", "cancelled", "not needed"),
        ("Light", "scheduled", None),
    ]
    assert full["counts"] == plain["counts"] == {"scheduled": 1, "booked": 0, "overbooked": 0}
    assert (full["total_weight_kg"], full["items_without_weight"]) == (plain["total_weight_kg"], plain["items_without_weight"])
    assert all(b["warning"] is None for b in full["bookings"] if b["status"] == "cancelled")


# ─── The picker: sort, limit, total ─────────────────────────────────────────


def _picker_world(pg_client, world):
    """6–8 July: Battery 2 of 6 scheduled (4 free), which brings 2 of the 4
    Chargers (2 free); Light 2 of 2 (0 free)."""
    _ok(pg_client, world, _entry(world["battery"], 2), _entry(world["light"], 2))


def _names(answer):
    return [d["name"] for d in answer["devices"]]


def test_each_gear_sort_is_its_own_order(pg_client, pg_db, world):
    _picker_world(pg_client, world)
    everything = ["Battery", "Camera A", "Camera B", "Charger", "Filter", "Light"]
    assert _names(_picker(pg_client, world)) == everything
    assert _names(_picker(pg_client, world, sort="name")) == everything
    # Most free first: Filter 5, Battery 4, Camera A 3, Charger 2, Camera B 1, Light 0.
    assert _names(_picker(pg_client, world, sort="available_first")) == ["Filter", "Battery", "Camera A", "Charger", "Camera B", "Light"]
    # Most taken first: Battery, Charger and Light 2 each (so by name), then the untouched by name.
    assert _names(_picker(pg_client, world, sort="booked_first")) == ["Battery", "Charger", "Light", "Camera A", "Camera B", "Filter"]
    assert pg_client.get("/gear/availability", headers=_h(world), params={"from": ISO(6), "to": ISO(8), "sort": "cheapest"}).status_code == 422


def test_the_gear_limit_cuts_after_sorting_and_total_says_how_many_matched(pg_client, pg_db, world):
    _picker_world(pg_client, world)
    first = _picker(pg_client, world, sort="available_first", limit="2")
    assert (_names(first), first["total"]) == (["Filter", "Battery"], 6)
    cams = _picker(pg_client, world, q="cam")
    assert cams["total"] == 2
    # The category filter lists every category, not only the ones in this answer.
    assert cams["categories"] == first["categories"] == ["Camera", "Light", "Optics", "Power"]
    assert pg_client.get("/gear/availability", headers=_h(world), params={"from": ISO(6), "to": ISO(8), "limit": "0"}).status_code == 422


# ─── Isolation ──────────────────────────────────────────────────────────────


def test_another_companys_removed_booking_and_devices_stay_theirs(pg_client, pg_db, world):
    other = make_company(pg_db, "Other Films GmbH")
    their_project = make_project(pg_db, other, name="Theirs", project_number="X-1")
    their_block = make_project_block(pg_db, other, their_project, start_date=JUL(6), end_date=JUL(8))
    their_device = make_device(pg_db, other, name="Their camera", quantity_owned=9, category="Secret rigs")
    their_booking = make_gear_booking(pg_db, other, their_project, their_block, their_device, dates=[JUL(7)])
    their_booking.status = "cancelled"
    pg_db.commit()

    assert _status(pg_client, world, their_booking.id, "scheduled").status_code == 404
    pg_db.expire_all()
    assert pg_db.get(GearBooking, their_booking.id).status == "cancelled"
    assert _gear(pg_client, world, include_cancelled="true")["bookings"] == []
    assert pg_client.get(f"/projects/{their_project.id}/gear", headers=_h(world), params={"include_cancelled": "true"}).status_code == 404
    # Their nine cameras are neither first by availability nor in our total.
    sorted_ = _picker(pg_client, world, sort="available_first")
    assert "Their camera" not in _names(sorted_) and sorted_["total"] == 6
    assert "Secret rigs" not in _picker(pg_client, world)["categories"]
