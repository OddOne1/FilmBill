"""E-fixes part 4: a hotel stay where the person is — the crew row and the
Locations tab's guest row show directions BOTH ways, or say why there are
none; dates are edited from the crew row through the same stay; a new guest
starts with suggested dates. Real PostgreSQL; the world is the location-links
one (Hotel Test 48.1986, 16.3417; Barn Tulln 48.3297, 16.0542; Studio Wien
with an address only; Anna on the strip 7–9 July)."""

import json

from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.location import HotelStay
from apps.api.services import location_service, permissions

from .company_factories import make_location
from .test_location_links_api import ISO, _bulk, _crew, _h, _set_strip, _stay, _user, world  # noqa: F401


def _guest(pg_client, world, user=None):
    got = pg_client.get(f"/projects/{world['film'].id}/locations", headers=_h(world, user))
    assert got.status_code == 200, got.text
    body = got.json()
    return body, [s for e in body["locations"] for s in e["stays"]]


def test_both_positions_give_two_links_with_the_right_ends(pg_client, world):
    _bulk(pg_client, world, [7, 8, 9], world["barn"])
    _stay(pg_client, world, world["hotel"])
    stay = _crew(pg_client, world)["hotel_stays"][0]
    hotel, barn = "48.1986,16.3417", "48.3297,16.0542"
    assert stay["route_link"] == f"https://maps.google.com/?saddr={hotel}&daddr={barn}"
    assert stay["route_back_link"] == f"https://maps.google.com/?saddr={barn}&daddr={hotel}"
    assert stay["route_missing"] is None
    # The Locations tab's guest row: the same two links.
    _body, guests = _guest(pg_client, world)
    assert (guests[0]["route_link"], guests[0]["route_back_link"], guests[0]["route_missing"]) == (
        stay["route_link"], stay["route_back_link"], None,
    )


def test_a_company_on_openstreetmap_gets_openstreetmap_routes_on_both_rows(pg_client, world):
    changed = pg_client.patch("/company", headers=_h(world), json={"map_provider": "osm"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["map_provider"] == "osm"
    _bulk(pg_client, world, [7, 8, 9], world["barn"])
    _stay(pg_client, world, world["hotel"])
    stay = _crew(pg_client, world)["hotel_stays"][0]
    route = "https://osm.org/directions?engine=fossgis_osrm_car&route="
    assert stay["route_link"] == f"{route}48.1986%2C16.3417%3B48.3297%2C16.0542"
    _body, guests = _guest(pg_client, world)
    assert guests[0]["route_link"] == stay["route_link"]


def test_no_strip_location_says_so_instead_of_nothing(pg_client, world):
    _stay(pg_client, world, world["hotel"])
    stay = _crew(pg_client, world)["hotel_stays"][0]
    assert (stay["route_link"], stay["route_back_link"]) == (None, None)
    assert stay["route_missing"] == "No route: the strip has no location with a position. Set it under Locations."
    _body, guests = _guest(pg_client, world)
    assert guests[0]["route_missing"] == "No route: the strip has no location with a position. Set it under Locations."


def test_a_hotel_without_a_position_says_so(pg_client, pg_db, world):
    bare = make_location(pg_db, world["company"], name="Pension Ohne", kind="hotel", city=None)
    _bulk(pg_client, world, [7, 8, 9], world["barn"])
    _stay(pg_client, world, bare)
    stay = _crew(pg_client, world)["hotel_stays"][0]
    assert (stay["route_link"], stay["route_missing"]) == (None, "No route: the hotel has no position. Set it under Locations.")


def test_the_guest_row_route_uses_the_first_day_inside_the_stay(pg_client, world):
    _set_strip(pg_client, world, world["studio"])
    _bulk(pg_client, world, [9], world["barn"])
    _stay(pg_client, world, world["hotel"], 9, 10)
    _body, guests = _guest(pg_client, world)
    assert guests[0]["route_link"].endswith("&daddr=48.3297,16.0542")
    assert guests[0]["route_back_link"].startswith("https://maps.google.com/?saddr=48.3297,16.0542&daddr=")


def test_a_stay_with_no_working_day_inside_it_says_so_on_the_guest_row(pg_client, world):
    _bulk(pg_client, world, [7, 8, 9], world["barn"])
    _stay(pg_client, world, world["hotel"], 1, 3)
    _body, guests = _guest(pg_client, world)
    assert guests[0]["route_missing"] == "No route: Anna Kern has no day on this project inside the stay."


def test_dates_edited_from_the_crew_row_change_the_same_stay_with_one_audit_entry(pg_client, pg_db, world):
    _stay(pg_client, world, world["hotel"])
    stay_id = _crew(pg_client, world)["hotel_stays"][0]["stay_id"]
    before = pg_db.query(AuditEvent).filter(AuditEvent.action == "hotel_stay.updated").count()
    moved = pg_client.patch(f"/projects/{world['film'].id}/stays/{stay_id}", headers=_h(world), json={"check_in": ISO(6)})
    assert moved.status_code == 200, moved.text
    row = _crew(pg_client, world)["hotel_stays"][0]
    assert (row["stay_id"], row["check_in"], row["check_out"], row["nights"]) == (stay_id, ISO(6), ISO(10), 4)
    pg_db.expire_all()
    assert pg_db.query(HotelStay).count() == 1
    # Ordered: "last" is a property of an ORDER BY (trap 20).
    events = pg_db.query(AuditEvent).filter(AuditEvent.action == "hotel_stay.updated").order_by(AuditEvent.created_at).all()
    assert len(events) - before == 1
    assert events[-1].changes["check_in"] == [ISO(7), ISO(6)]


def test_a_new_guest_is_offered_with_the_dates_the_stay_will_get(pg_client, world):
    body, _guests = _guest(pg_client, world)
    assert [(g["party_name"], g["check_in"], g["check_out"]) for g in body["guest_suggestions"]] == [
        ("Anna Kern", ISO(7), ISO(10))
    ]
    # Added without dates: exactly the suggested ones.
    made = _stay(pg_client, world, world["hotel"])
    stay = [s for e in made.json()["locations"] for s in e["stays"]][0]
    assert (stay["check_in"], stay["check_out"]) == (ISO(7), ISO(10))


def test_who_may_not_see_hotels_gets_no_stays_routes_or_reasons(pg_client, pg_db, world, monkeypatch):
    _bulk(pg_client, world, [7, 8, 9], world["barn"])
    _stay(pg_client, world, world["hotel"])
    # Staff see the project's places but no crew: no guests, no suggestions.
    staff = _user(pg_db, world, CompanyRole.staff)
    body, guests = _guest(pg_client, world, staff)
    assert guests == [] and body["guest_suggestions"] == []
    # A producer narrowed to no `locations.view` still sees the crew row
    # (it needs `parties.view`), but not the hotel rule's half: no stay, no
    # route, no reason that would tell a hotel exists.
    monkeypatch.setitem(
        permissions.PERMISSIONS, "locations.view", permissions.PERMISSIONS["locations.view"] - {CompanyRole.producer}
    )
    producer = _user(pg_db, world, CompanyRole.producer)
    row = _crew(pg_client, world, producer)
    assert (row["hotel_visible"], row["hotel_stays"]) == (False, [])
    text = json.dumps(body) + json.dumps(row)
    for leak in ("Hotel Test", "No route", "48.1986", "maps/dir"):
        assert leak not in text, leak
    # Control: the owner sees all of it.
    assert _crew(pg_client, world)["hotel_stays"][0]["route_back_link"]


def test_the_reasons_are_the_service_sentences():
    assert location_service.stay_route(None, None, has_day=False, person="Anna", provider="google").missing == (
        "No route: Anna has no day on this project inside the stay."
    )
