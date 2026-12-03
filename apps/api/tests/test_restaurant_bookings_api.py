"""E-fixes part 3: table bookings at a restaurant the project uses. Real
PostgreSQL; the world is the project-locations one (project "1000m",
restaurant "Gasthaus Krone", hotel "Hotel Test", shooting location "Studio
Wien")."""

import json

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.location import RestaurantBooking
from apps.api.services import permissions

from .company_factories import make_company, make_location, make_project
from .test_project_locations_api import JUL, _entry, _h, _listed, _url, _user, world  # noqa: F401


def _book(pg_client, world, place=None, user=None, **body):
    body.setdefault("date", "2026-07-08")
    body.setdefault("booked_under", "YON Studio")
    return pg_client.post(
        _url(world, f"/locations/{(place or world['krone']).id}/bookings"), headers=_h(world, user), json=body
    )


def _bookings(body, name="Gasthaus Krone"):
    return _entry(body, name)["bookings"]


def test_a_booking_is_added_listed_edited_and_removed_with_audit(pg_client, pg_db, world):
    made = _book(pg_client, world, time="19:30:00", people=12, reference="Tisch 4", note="Vegetarisch x2")
    assert made.status_code == 200, made.text
    assert [(b["date"], b["time"], b["booked_under"], b["people"], b["reference"], b["note"]) for b in _bookings(made.json())] == [
        ("2026-07-08", "19:30:00", "YON Studio", 12, "Tisch 4", "Vegetarisch x2")
    ]
    # Adding a booking puts the restaurant on the project's list.
    assert [e["location"]["name"] for e in made.json()["locations"]] == ["Gasthaus Krone"]
    booking_id = _bookings(made.json())[0]["id"]
    changed = pg_client.patch(_url(world, f"/bookings/{booking_id}"), headers=_h(world), json={"booked_under": "Kern", "time": None, "people": 10})
    assert changed.status_code == 200, changed.text
    assert [(b["booked_under"], b["time"], b["people"], b["reference"]) for b in _bookings(changed.json())] == [("Kern", None, 10, "Tisch 4")]
    gone = pg_client.post(_url(world, f"/bookings/{booking_id}/remove"), headers=_h(world))
    assert _bookings(gone.json()) == []
    pg_db.expire_all()
    row = pg_db.get(RestaurantBooking, booking_id)
    assert row.is_active is False  # removed, never deleted
    actions = [
        e.action for e in pg_db.query(AuditEvent).filter(AuditEvent.entity_type == "restaurant_bookings")
        .order_by(AuditEvent.created_at, AuditEvent.id)
    ]
    assert sorted(actions) == ["restaurant_booking.added", "restaurant_booking.removed", "restaurant_booking.updated"]
    added = pg_db.query(AuditEvent).filter(AuditEvent.action == "restaurant_booking.added").one()
    assert (added.changes["booked_under"], added.changes["time"]) == ([None, "YON Studio"], [None, "19:30:00"])


def test_many_bookings_in_date_and_time_order(pg_client, world):
    _book(pg_client, world, date="2026-07-09", booked_under="Late")
    _book(pg_client, world, date="2026-07-08", time="20:00:00", booked_under="Second")
    body = _book(pg_client, world, date="2026-07-08", time="12:00:00", booked_under="First").json()
    assert [b["booked_under"] for b in _bookings(body)] == ["First", "Second", "Late"]


def test_a_booking_needs_a_name_and_a_restaurant(pg_client, world):
    empty = _book(pg_client, world, booked_under="   ")
    assert (empty.status_code, empty.json()["detail"]) == (
        422, "This booking has no name it is booked under. Enter the name the restaurant has the table under.",
    )
    not_one = _book(pg_client, world, place=world["studio"])
    assert (not_one.status_code, not_one.json()["detail"]) == (
        422, "“Studio Wien” is not marked as a restaurant. Tick “Restaurant” on it first, or pick a restaurant.",
    )
    assert _book(pg_client, world, people=0).status_code == 422


def test_who_may_not_see_hotels_sees_no_bookings_and_cannot_reach_them(pg_client, pg_db, world, monkeypatch):
    booking_id = _bookings(_book(pg_client, world, reference="R-77").json())[0]["id"]
    monkeypatch.setitem(
        permissions.PERMISSIONS, "parties.view", permissions.PERMISSIONS["parties.view"] - {CompanyRole.producer}
    )
    producer = _user(pg_db, world, CompanyRole.producer)
    body = _listed(pg_client, world, producer)
    # The restaurant is visible; who it is booked under is not.
    assert [(e["location"]["name"], e["bookings"]) for e in body["locations"]] == [("Gasthaus Krone", [])]
    assert "YON Studio" not in json.dumps(body) and "R-77" not in json.dumps(body)
    assert _book(pg_client, world, user=producer).status_code == 404
    assert pg_client.patch(_url(world, f"/bookings/{booking_id}"), headers=_h(world, producer), json={"note": "x"}).status_code == 404
    assert pg_client.post(_url(world, f"/bookings/{booking_id}/remove"), headers=_h(world, producer)).status_code == 404
    # Control: the owner still sees it.
    assert [b["reference"] for b in _bookings(_listed(pg_client, world))] == ["R-77"]


def test_a_restaurant_confirmation_follows_the_same_rule(pg_client, pg_db, world, monkeypatch):
    pg_client.post(_url(world, f"/locations/{world['krone'].id}/attachments/text"), headers=_h(world), json={"text": "Tisch für 12 auf Kern"})
    monkeypatch.setitem(
        permissions.PERMISSIONS, "parties.view", permissions.PERMISSIONS["parties.view"] - {CompanyRole.producer}
    )
    producer = _user(pg_db, world, CompanyRole.producer)
    assert _entry(_listed(pg_client, world, producer), "Gasthaus Krone")["attachments"] == []
    refused = pg_client.post(
        _url(world, f"/locations/{world['krone'].id}/attachments/text"), headers=_h(world, producer), json={"text": "x"}
    )
    assert refused.status_code == 404
    assert len(_entry(_listed(pg_client, world), "Gasthaus Krone")["attachments"]) == 1


def test_another_companys_booking_and_restaurant_are_not_found(pg_client, pg_db, world):
    other = make_company(pg_db, "Other Films GmbH")
    theirs = make_location(pg_db, other, name="Their restaurant", kind="restaurant")
    their_project = make_project(pg_db, other, name="Theirs", project_number="T-1", start_date=JUL(1))
    their_booking = RestaurantBooking(
        company_id=other.id, project_id=their_project.id, location_id=theirs.id, date=JUL(8), booked_under="Them",
    )
    pg_db.add(their_booking)
    pg_db.commit()
    assert _book(pg_client, world, place=theirs).status_code == 404
    # B's booking id under A's project, and under B's project: both 404.
    assert pg_client.patch(_url(world, f"/bookings/{their_booking.id}"), headers=_h(world), json={"note": "x"}).status_code == 404
    assert pg_client.patch(f"/projects/{their_project.id}/bookings/{their_booking.id}", headers=_h(world), json={"note": "x"}).status_code == 404
    assert pg_client.post(f"/projects/{their_project.id}/bookings/{their_booking.id}/remove", headers=_h(world)).status_code == 404
    pg_db.expire_all()
    assert (pg_db.get(RestaurantBooking, their_booking.id).note, pg_db.get(RestaurantBooking, their_booking.id).is_active) == (None, True)
