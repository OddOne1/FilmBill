"""CAT-1 part 1: ownership is part of the equipment item. Real PostgreSQL.

What this file is about is ONE RECORD: an equipment item with at most one
ownership (the B2b device row). "I own this" creates it, "I no longer own
this" retires it (never deletes it, refused while future bookings hold it),
the item detail carries it for whoever may see gear, list rows carry the
owned and available-today numbers, and the deprecated `/devices` routes
answer with the item's name and category and the same numbers as before.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.catalog import Item
from apps.api.models.company import CompanyRole
from apps.api.models.device import Device
from apps.api.models.site_settings import SiteSettings
from apps.api.services import catalog_service, number_series, tax_service
from apps.api.services.permissions import PERMISSIONS

from .company_factories import (
    auth_headers,
    grant,
    make_company,
    make_device,
    make_device_unit,
    make_gear_booking,
    make_item,
    make_project,
    make_project_block,
    make_superadmin,
    make_user,
)



@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    owner = make_user(pg_db, "own-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    tax_service.seed_tax_configuration(pg_db, company=company)
    catalog_service.seed_catalog(pg_db, company=company)
    number_series.seed_number_series(pg_db, company_id=company.id)
    pg_db.commit()
    return {"company": company, "owner": owner}


def _h(world, user=None, company=None):
    return auth_headers(user or world["owner"], company or world["company"])


def _member(pg_db, world, role, email=None):
    user = make_user(pg_db, email or f"own-member-{role.value}@example.com")
    grant(pg_db, world["company"], user, role)
    pg_db.commit()
    return user


def _lens(pg_db, world, name="Cooke S4 32mm"):
    return make_item(pg_db, world["company"], sku=None, name_de=name, name_en=None, bill_rate_day="80.00", cost_rate_day=None)


def _own(pg_client, world, item_id, headers=None, **body):
    return pg_client.post(f"/catalog/items/{item_id}/ownership", headers=headers or _h(world), json=body)


def _retire(pg_client, world, item_id, headers=None, note="Sold to a rental house"):
    return pg_client.post(f"/catalog/items/{item_id}/ownership/retire", headers=headers or _h(world), json={"note": note})


def _read(pg_client, world, item_id, headers=None):
    return pg_client.get(f"/catalog/items/{item_id}", headers=headers or _h(world))


def _events(pg_db, entity_id, action):
    return pg_db.query(AuditEvent).filter(AuditEvent.entity_id == entity_id, AuditEvent.action == action).all()


# ─── I own this ─────────────────────────────────────────────────────────────


def test_i_own_this_creates_one_ownership_and_a_second_call_is_refused(pg_client, pg_db, world):
    lens = _lens(pg_db, world)
    before = _read(pg_client, world, lens.id).json()
    assert (before["ownership_visible"], before["ownership"], before["owned_summary"]) == (True, None, None)

    made = _own(pg_client, world, lens.id, quantity_owned=2, purchase_price="1500.00", purchase_date="2026-03-01")
    assert made.status_code == 201, made.text
    ownership = made.json()["ownership"]
    assert (ownership["quantity_owned"], ownership["purchase_price"], ownership["purchase_date"]) == (2, "1500.00", "2026-03-01")
    assert ownership["is_active"] is True and ownership["available_today"] == 2
    pg_db.expire_all()
    rows = pg_db.query(Device).filter(Device.catalog_item_id == lens.id).all()
    assert len(rows) == 1 and str(rows[0].id) == ownership["device_id"]
    # The item is untouched: same name, same rate.
    assert [(r.rate_type, r.amount) for r in pg_db.get(Item, lens.id).rates] == [("bill", Decimal("80.00"))]
    event = _events(pg_db, lens.id, "item.ownership_created")
    assert len(event) == 1 and event[0].changes["quantity_owned"] == [None, 2]

    again = _own(pg_client, world, lens.id, quantity_owned=5)
    assert again.status_code == 409
    assert again.json()["detail"] == "You already own Cooke S4 32mm. Change the quantity on its Ownership tab instead."
    pg_db.expire_all()
    assert pg_db.query(Device).filter(Device.catalog_item_id == lens.id).count() == 1
    assert pg_db.query(Device).filter(Device.catalog_item_id == lens.id).one().quantity_owned == 2


def test_only_equipment_can_be_owned(pg_client, pg_db, world):
    studio = make_item(pg_db, world["company"], sku=None, name_de="Studio A", kind="space_rental")
    refused = _own(pg_client, world, studio.id, quantity_owned=1)
    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("Studio A is not equipment, so it cannot be owned here.")
    assert pg_db.query(Device).filter(Device.catalog_item_id == studio.id).count() == 0


def test_creating_an_equipment_item_with_i_own_this_is_one_call_and_one_transaction(pg_client, pg_db, world):
    body = {
        "name_en": "Aputure 600d", "name_de": "Aputure 600d",
        "kind": "equipment_rental",
        "owned": True,
        "ownership": {"quantity_owned": 4, "purchase_price": "1200.00"},
        "rates": [{"rate_type": "bill", "period_unit": "day", "amount": "60.00"}],
    }
    made = pg_client.post("/catalog/items", headers=_h(world), json=body)
    assert made.status_code == 201, made.text
    item = made.json()
    assert item["ownership"]["quantity_owned"] == 4 and item["owned_summary"]["quantity_owned"] == 4
    assert len(_events(pg_db, item["id"], "item.ownership_created")) == 1
    assert len(_events(pg_db, item["id"], "item.created")) == 1

    # Not owned: the same screen without the ownership (renting in).
    rented = pg_client.post(
        "/catalog/items", headers=_h(world), json={"name_en": "Hired crane", "name_de": "Hired crane", "kind": "equipment_rental", "owned": False}
    )
    assert rented.status_code == 201 and rented.json()["ownership"] is None

    # Owned but not equipment: refused, and NOTHING was written.
    count = pg_db.query(Item).filter(Item.company_id == world["company"].id).count()
    refused = pg_client.post(
        "/catalog/items", headers=_h(world), json={"name_en": "Studio B", "name_de": "Studio B", "kind": "space_rental", "owned": True}
    )
    assert refused.status_code == 422
    pg_db.expire_all()
    assert pg_db.query(Item).filter(Item.company_id == world["company"].id).count() == count

    # A negative quantity in the ownership part rolls the item back too.
    bad = pg_client.post(
        "/catalog/items",
        headers=_h(world),
        json={"name_en": "Bad", "name_de": "Bad", "kind": "equipment_rental", "owned": True, "ownership": {"quantity_owned": 1, "weight_kg": "-1"}},
    )
    assert bad.status_code == 422 and "cannot be negative" in bad.json()["detail"]
    pg_db.expire_all()
    assert pg_db.query(Item).filter(Item.company_id == world["company"].id, Item.name_de == "Bad").count() == 0


def test_an_owned_item_keeps_the_equipment_kind(pg_client, pg_db, world):
    device = make_device(pg_db, world["company"], name="Alexa 35")
    item = pg_db.get(Item, device.catalog_item_id)
    refused = pg_client.patch(
        f"/catalog/items/{item.id}", headers=_h(world), json={"name_en": "Alexa 35", "name_de": "Alexa 35", "kind": "labor"}
    )
    assert refused.status_code == 422 and "stays equipment" in refused.json()["detail"]


# ─── I no longer own this ───────────────────────────────────────────────────


def _booking(pg_db, world, device, days, status="booked"):
    project = make_project(pg_db, world["company"], name="1000m", project_number=f"PRJ-{days[0].isoformat()}")
    block = make_project_block(pg_db, world["company"], project, start_date=days[0], end_date=days[-1])
    return make_gear_booking(pg_db, world["company"], project, block, device, quantity=1, status=status, dates=days)


def test_retire_is_refused_while_a_future_booking_holds_it_and_lists_it(pg_client, pg_db, world):
    device = make_device(pg_db, world["company"], name="Alexa 35")
    soon = [date.today() + timedelta(days=10), date.today() + timedelta(days=11)]
    _booking(pg_db, world, device, soon, status="scheduled")

    refused = _retire(pg_client, world, device.catalog_item_id)
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert detail.startswith("Alexa 35 is still booked on 1 future strip: 1000m,")
    assert f"(from {soon[0].isoformat()})" in detail
    assert detail.endswith("Remove it from those strips first, then say you no longer own it.")
    pg_db.expire_all()
    assert pg_db.get(Device, device.id).is_active is True
    assert _events(pg_db, device.catalog_item_id, "item.ownership_retired") == []


def test_retire_is_allowed_with_only_past_and_cancelled_bookings_and_keeps_the_item(pg_client, pg_db, world):
    device = make_device(pg_db, world["company"], name="Alexa 35")
    _booking(pg_db, world, device, [date.today() - timedelta(days=30)])
    _booking(pg_db, world, device, [date.today() + timedelta(days=5)], status="cancelled")
    make_device_unit(pg_db, world["company"], device, serial_number="AX-1")

    done = _retire(pg_client, world, device.catalog_item_id, note="Sold to Ludwig Kameraverleih")
    assert done.status_code == 200, done.text
    ownership = done.json()["ownership"]
    assert (ownership["is_active"], ownership["retired_on"], ownership["retired_note"]) == (
        False, date.today().isoformat(), "Sold to Ludwig Kameraverleih",
    )
    assert done.json()["is_active"] is True  # the item stays in the catalog
    assert done.json()["owned_summary"] == {**done.json()["owned_summary"], "is_active": False, "available_today": 0}
    pg_db.expire_all()
    assert pg_db.get(Device, device.id) is not None  # never deleted
    assert len(_events(pg_db, device.catalog_item_id, "item.ownership_retired")) == 1
    twice = _retire(pg_client, world, device.catalog_item_id)
    assert twice.status_code == 422 and "nothing to retire" in twice.json()["detail"]

    # Owned again later: the SAME record, the serial number still on it.
    back = _own(pg_client, world, device.catalog_item_id, quantity_owned=1)
    assert back.status_code == 201, back.text
    assert back.json()["ownership"]["device_id"] == str(device.id)
    assert back.json()["ownership"]["units_recorded"] == 1
    assert back.json()["ownership"]["retired_note"] is None


# ─── Reading: ownership, owned summary, available today ─────────────────────


def test_list_rows_carry_owned_and_available_today(pg_client, pg_db, world):
    device = make_device(pg_db, world["company"], name="Alexa 35", quantity_owned=3)
    _booking(pg_db, world, device, [date.today()])
    _lens(pg_db, world)
    page = pg_client.get("/catalog/items?kind=equipment_rental", headers=_h(world)).json()
    rows = {row["name_de"]: row for row in page["items"]}
    summary = rows["Alexa 35"]["owned_summary"]
    assert {key: summary[key] for key in ("device_id", "is_active", "quantity_owned", "available_today", "thumbnail_url")} == {
        "device_id": str(device.id),
        "is_active": True,
        "quantity_owned": 3,
        "available_today": 2,
        "thumbnail_url": None,
    }
    assert (summary["counts"]["owned"], summary["counts"]["recorded"], summary["counts"]["not_yet_recorded"]) == (3, 0, 3)
    assert rows["Alexa 35"]["ownership"] is None  # the whole part only on the detail
    assert rows["Cooke S4 32mm"]["owned_summary"] is None


def test_without_devices_view_the_item_is_readable_without_ownership(pg_client, pg_db, world, monkeypatch):
    device = make_device(pg_db, world["company"], name="Alexa 35", quantity_owned=3)
    producer = _member(pg_db, world, CompanyRole.producer)
    monkeypatch.setitem(PERMISSIONS, "devices.view", {CompanyRole.owner, CompanyRole.admin})
    headers = _h(world, producer)
    read = _read(pg_client, world, device.catalog_item_id, headers)
    assert read.status_code == 200
    body = read.json()
    assert body["name_de"] == "Alexa 35"  # the positive marker: the item IS served
    assert (body["ownership_visible"], body["ownership"], body["owned_summary"]) == (False, None, None)
    assert str(device.id) not in read.text
    listed = pg_client.get("/catalog/items?kind=equipment_rental", headers=headers).json()["items"]
    assert [row["name_de"] for row in listed] == ["Alexa 35"]
    assert listed[0]["owned_summary"] is None
    assert pg_client.get(f"/catalog/items/by-device/{device.id}", headers=headers).status_code == 404


def test_staff_see_ownership_and_availability_but_no_purchase_price(pg_client, pg_db, world):
    device = make_device(pg_db, world["company"], name="Alexa 35", quantity_owned=3, purchase_price="65000.00")
    staff = _member(pg_db, world, CompanyRole.staff)
    body = _read(pg_client, world, device.catalog_item_id, _h(world, staff)).json()
    assert body["ownership"]["quantity_owned"] == 3 and body["ownership"]["available_today"] == 3
    assert body["ownership"]["price_visible"] is False and body["ownership"]["purchase_price"] is None
    assert "65000" not in _read(pg_client, world, device.catalog_item_id, _h(world, staff)).text


@pytest.mark.parametrize(
    "role, can_read, can_write",
    [
        (CompanyRole.owner, True, True),
        (CompanyRole.admin, True, True),
        (CompanyRole.producer, True, True),
        (CompanyRole.accountant, True, False),
        (CompanyRole.staff, True, False),
        (CompanyRole.tax_advisor, False, False),
    ],
    ids=lambda value: value.value if isinstance(value, CompanyRole) else str(value),
)
def test_the_ownership_permission_matrix(pg_client, pg_db, world, role, can_read, can_write):
    lens = _lens(pg_db, world)
    owned = make_device(pg_db, world["company"], name="Alexa 35")
    headers = _h(world, _member(pg_db, world, role))
    read = _read(pg_client, world, owned.catalog_item_id, headers)
    assert read.status_code == (200 if can_read else 404)
    if can_read:
        assert read.json()["ownership"]["device_id"] == str(owned.id)
    made = _own(pg_client, world, lens.id, headers, quantity_owned=1)
    assert made.status_code == (201 if can_write else 404)
    retired = _retire(pg_client, world, owned.catalog_item_id, headers)
    assert retired.status_code == (200 if can_write else 404)
    changed = pg_client.patch(
        f"/catalog/items/{lens.id}/ownership", headers=headers, json={"quantity_owned": 3}
    )
    assert changed.status_code == (200 if can_write else 404)
    pg_db.expire_all()
    assert pg_db.query(Device).filter(Device.catalog_item_id == lens.id).count() == (1 if can_write else 0)


def test_a_purchase_price_is_refused_from_a_role_without_budgets_view(pg_client, pg_db, world, monkeypatch):
    lens = _lens(pg_db, world)
    producer = _member(pg_db, world, CompanyRole.producer)
    monkeypatch.setitem(PERMISSIONS, "budgets.view", {CompanyRole.owner})
    refused = _own(pg_client, world, lens.id, _h(world, producer), quantity_owned=1, purchase_price="10.00")
    assert refused.status_code == 422 and "cannot enter a purchase price" in refused.json()["detail"]
    allowed = _own(pg_client, world, lens.id, _h(world, producer), quantity_owned=1)
    assert allowed.status_code == 201 and allowed.json()["ownership"]["price_visible"] is False


def test_the_ownership_part_is_edited_on_the_item(pg_client, pg_db, world):
    device = make_device(pg_db, world["company"], name="Alexa 35", quantity_owned=3)
    changed = pg_client.patch(
        f"/catalog/items/{device.catalog_item_id}/ownership",
        headers=_h(world),
        json={"quantity_owned": 4, "weight_kg": "3.5", "notes": "Shelf B"},
    )
    assert changed.status_code == 200, changed.text
    ownership = changed.json()["ownership"]
    assert (ownership["quantity_owned"], ownership["weight_kg"], ownership["notes"]) == (4, "3.500", "Shelf B")
    assert len(_events(pg_db, device.id, "device.quantity_set")) == 1
    lens = _lens(pg_db, world)
    not_owned = pg_client.patch(f"/catalog/items/{lens.id}/ownership", headers=_h(world), json={"quantity_owned": 1})
    assert not_owned.status_code == 422 and "Click I own this first" in not_owned.json()["detail"]


# ─── The old /devices routes ────────────────────────────────────────────────


def test_the_deprecated_device_routes_answer_from_the_item_with_the_same_numbers(pg_client, pg_db, world):
    device = make_device(pg_db, world["company"], name="Alexa 35", quantity_owned=3, category="Camera")
    make_device_unit(pg_db, world["company"], device, serial_number="AX-1")
    make_device_unit(pg_db, world["company"], device, serial_number="AX-2")
    item = pg_db.get(Item, device.catalog_item_id)
    item.name_en = "Alexa 35 Set"
    pg_db.commit()

    one = pg_client.get(f"/devices/{device.id}", headers=_h(world)).json()
    assert (one["name"], one["category"], one["catalog_item_id"]) == ("Alexa 35 Set", "Camera", str(item.id))
    # The same numbers as before CAT-1 for the same data: 3 owned, 2 serials.
    assert {k: one["counts"][k] for k in ("owned", "recorded", "in_hand", "not_yet_recorded", "beyond_quantity")} == {
        "owned": 3, "recorded": 2, "in_hand": 2, "not_yet_recorded": 1, "beyond_quantity": 0,
    }
    page = pg_client.get("/devices?search=set", headers=_h(world)).json()
    assert [row["name"] for row in page["devices"]] == ["Alexa 35 Set"] and page["total"] == 1
    assert pg_client.get("/devices?category=camera", headers=_h(world)).json()["total"] == 1

    # Renaming through the old route renames the ITEM.
    renamed = pg_client.patch(f"/devices/{device.id}", headers=_h(world), json={"name": "Alexa 35 Kit", "category": "Kamera"})
    assert renamed.status_code == 200, renamed.text
    pg_db.expire_all()
    item = pg_db.get(Item, device.catalog_item_id)
    assert item.name_en == "Alexa 35 Kit" and item.category_row.name == "Kamera"
    assert item.category_row.kind == "equipment_rental"
    assert pg_db.get(Device, device.id).legacy_name is None  # never written since CAT-1

    paths = pg_client.get("/openapi.json").json()["paths"]
    assert paths["/devices"]["get"]["deprecated"] is True
    assert paths["/devices/{device_id}"]["patch"]["deprecated"] is True
    assert "deprecated" not in paths["/devices/{device_id}/units"]["post"]

    # POST /devices still makes one item AND its ownership.
    made = pg_client.post("/devices", headers=_h(world), json={"name": "Venice 2", "category": "Camera", "quantity_owned": 1})
    assert made.status_code == 201, made.text
    pg_db.expire_all()
    new_item = pg_db.get(Item, made.json()["catalog_item_id"])
    assert (new_item.name_en, new_item.kind, new_item.category_row.name) == ("Venice 2", "equipment_rental", "Camera")


def test_an_old_gear_link_finds_its_item(pg_client, pg_db, world):
    device = make_device(pg_db, world["company"], name="Alexa 35")
    found = pg_client.get(f"/catalog/items/by-device/{device.id}", headers=_h(world))
    assert found.status_code == 200 and found.json() == {"item_id": str(device.catalog_item_id)}
    unknown = pg_client.get("/catalog/items/by-device/00000000-0000-0000-0000-000000000000", headers=_h(world))
    assert unknown.status_code == 404


# ─── Isolation ──────────────────────────────────────────────────────────────


def test_another_companys_item_and_device_are_not_found(pg_client, pg_db, world):
    other = make_company(pg_db, "Other Films GmbH", address_country="AT")
    theirs = make_device(pg_db, other, name="Alexa 35")
    their_lens = make_item(pg_db, other, sku=None, name_de="Their lens")
    pg_db.commit()
    assert _read(pg_client, world, theirs.catalog_item_id).status_code == 404
    assert _own(pg_client, world, their_lens.id, quantity_owned=1).status_code == 404
    assert _retire(pg_client, world, theirs.catalog_item_id).status_code == 404
    assert pg_client.patch(
        f"/catalog/items/{theirs.catalog_item_id}/ownership", headers=_h(world), json={"quantity_owned": 9}
    ).status_code == 404
    assert pg_client.get(f"/catalog/items/by-device/{theirs.id}", headers=_h(world)).status_code == 404
    pg_db.expire_all()
    assert pg_db.get(Device, theirs.id).is_active is True and pg_db.get(Device, theirs.id).quantity_owned == 3
    assert pg_db.query(Device).filter(Device.catalog_item_id == their_lens.id).count() == 0
    # Our list never carries their ownership.
    mine = pg_client.get("/catalog/items?kind=equipment_rental", headers=_h(world)).json()["items"]
    assert all(row["owned_summary"] is None or row["owned_summary"]["device_id"] != str(theirs.id) for row in mine)


# ─── The two list helpers the Catalog's tabs use ────────────────────────────


def test_a_list_can_ask_for_several_kinds_at_once(pg_client, pg_db, world):
    make_item(pg_db, world["company"], sku="T-1", name_de="Taxi", kind="travel")
    make_item(pg_db, world["company"], sku="F-1", name_de="Production fee", kind="fee")
    make_item(pg_db, world["company"], sku="L-1", name_de="Producer", kind="labor")
    other_tab = pg_client.get("/catalog/items?kind=travel&kind=fee", headers=_h(world)).json()
    assert sorted(row["name_de"] for row in other_tab["items"]) == ["Production fee", "Taxi"]
    one = pg_client.get("/catalog/items?kind=labor", headers=_h(world)).json()
    assert [row["name_de"] for row in one["items"]] == ["Producer"]


def test_the_items_export_is_the_imports_own_columns_and_reads_back(pg_client, pg_db, world):
    from apps.api.models.catalog import ItemCategory, Unit

    camera = pg_db.query(ItemCategory).filter(ItemCategory.company_id == world["company"].id).first()
    day = pg_db.query(Unit).filter(Unit.company_id == world["company"].id, Unit.key == "day").one()
    make_item(pg_db, world["company"], sku="CAM-9", name_de="Alexa 35 Paket", name_en="Alexa 35", category=camera, unit=day,
              bill_rate_day="1234.50", cost_rate_day="300.00")
    other = make_company(pg_db, "Other Films GmbH", address_country="AT")
    make_item(pg_db, other, sku="THEIRS", name_de="Their secret lens")
    pg_db.commit()

    response = pg_client.get("/catalog/items/export.csv", headers=_h(world))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    text = response.content.decode("utf-8")
    assert text.startswith("﻿sku;name_en;name_de;kind;category;unit;bill_rate_day;cost_rate_day;tax_class;active\r\n")
    assert f"CAM-9;Alexa 35;Alexa 35 Paket;equipment_rental;{camera.name};day;1234,50;300,00;;ja\r\n" in text
    assert "Their secret lens" not in text and "THEIRS" not in text

    # Read back by the import: the same row is an update of the same SKU.
    preview = pg_client.post(
        "/catalog/items/import/preview",
        headers=_h(world),
        files={"file": ("catalog.csv", response.content, "text/csv")},
    ).json()
    row = next(r for r in preview["rows"] if r["sku"] == "CAM-9")
    assert row["action"] == "update" and row["bill_rate_day"] == "1234.50"
