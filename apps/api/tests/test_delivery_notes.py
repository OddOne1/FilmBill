"""Delivery notes and equipment lists (DD6). Real PostgreSQL.

What these tests are about:

* both pages list **what the Gear tab holds**: scheduled and booked, never
  cancelled, never a removed strip, a device once with its highest day;
* **no price** reaches either page;
* a delivery note is **numbered when made**, stored, and never changes; a
  failed PDF gives the number back; cancelling keeps it;
* the person can **change the lines and texts** before it is made;
* **another company gets 404** on every route (rule 6).
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date

import pytest

from apps.api.billing.documents.letter import default_layout
from apps.api.models.audit import AuditEvent
from apps.api.models.delivery_note import DeliveryNote
from apps.api.models.gear import GearBooking
from apps.api.models.project import Project

from .company_factories import make_device, make_gear_booking, make_project_block
from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401

JUL = lambda day: date(2026, 7, day)  # noqa: E731


@pytest.fixture(autouse=True)
def _pdf_service(pg_client, gotenberg_stub, s3):
    """After `pg_client`, which stubs the object store with a mock of its own."""
    return gotenberg_stub


@pytest.fixture
def gear(world):
    """Two strips. Camera: 1 on the shoot (6-7 July) and 2 on the pickup
    (13 July). Batteries: 4 on the shoot. A cancelled Drone."""
    db, company = world["db"], world["company"]
    project = db.get(Project, uuid.UUID(world["project"]["id"]))
    shoot = make_project_block(db, company, project, start_date=JUL(6), end_date=JUL(8), label="Shoot")
    pickup = make_project_block(db, company, project, start_date=JUL(13), end_date=JUL(13), label="Pickup")
    camera = make_device(db, company, name="Alexa 35", category="Camera")
    battery = make_device(db, company, name="V-Mount Battery", category="Power", quantity_owned=10)
    drone = make_device(db, company, name="Drone", category="Camera")
    make_gear_booking(db, company, project, shoot, camera, quantity=1, status="booked", dates=[JUL(6), JUL(7)])
    make_gear_booking(db, company, project, pickup, camera, quantity=2, dates=[JUL(13)])
    make_gear_booking(db, company, project, shoot, battery, quantity=4, dates=[JUL(6)])
    make_gear_booking(db, company, project, shoot, drone, quantity=1, status="cancelled", dates=[JUL(6)])
    db.commit()
    return {"project": project, "shoot": shoot, "pickup": pickup}


def _base(world):
    return f"/projects/{world['project']['id']}"


def _draft(client, world, **params):
    response = client.get(f"{_base(world)}/delivery-note-draft", headers=_h(world), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _note_body(world, **over):
    return {
        "party_id": str(world["orf"].id), "document_date": "2026-07-06", "language": "de",
        "lines": [{"name": "Alexa 35", "quantity": "2", "unit": "Stk.", "category": "Camera"}],
        **over,
    }


def _make(client, world, expect=201, **over):
    response = client.post(f"{_base(world)}/delivery-notes", headers=_h(world), json=_note_body(world, **over))
    assert response.status_code == expect, response.text
    return response.json()


def _page(stub) -> str:
    return stub["pages"][-1].decode()


# ─── What is on the list ────────────────────────────────────────────────────


def test_the_draft_lists_each_held_device_once_with_its_highest_day(pg_client, world, gear):
    draft = _draft(pg_client, world)
    assert [(l["name"], l["quantity"], l["category"]) for l in draft["lines"]] == [
        ("Alexa 35", "2", "Camera"), ("V-Mount Battery", "4", "Power"),
    ], "cancelled gear is left out and a camera on two strips is not added up"
    assert draft["party_name"] == "ORF Enterprise" and draft["language"] == "de"
    texts = {t["kind"]: t["body"] for t in draft["texts"] if t["is_main"]}
    assert "Spot Sommer 2026" in texts["intro"] and "{" not in texts["intro"] and texts["closing"]


def test_a_strip_or_a_date_range_narrows_the_list(pg_client, world, gear):
    only = _draft(pg_client, world, block_id=str(gear["pickup"].id))
    assert [(l["name"], l["quantity"]) for l in only["lines"]] == [("Alexa 35", "2")]
    early = _draft(pg_client, world, date_from="2026-07-06", date_to="2026-07-10")
    assert [(l["name"], l["quantity"]) for l in early["lines"]] == [("Alexa 35", "1"), ("V-Mount Battery", "4")]
    half = pg_client.get(f"{_base(world)}/delivery-note-draft", headers=_h(world), params={"date_from": "2026-07-06"})
    assert half.status_code == 422 and "both days" in half.json()["detail"]


def test_a_removed_strip_leaves_the_list(pg_client, world, gear):
    gear["pickup"].is_active = False
    world["db"].commit()
    assert [(l["name"], l["quantity"]) for l in _draft(pg_client, world)["lines"]] == [
        ("Alexa 35", "1"), ("V-Mount Battery", "4"),
    ]


def test_the_equipment_list_prints_quantities_and_days_and_no_money(pg_client, world, gear, gotenberg_stub):
    response = pg_client.get(f"{_base(world)}/equipment-list", headers=_h(world), params={"language": "de"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    page = _page(gotenberg_stub)
    assert "Geräteliste" in page and "Alexa 35" in page and "V-Mount Battery" in page and "Drone" not in page
    assert "06.07.2026 – 07.07.2026, 13.07.2026" in page
    assert "€" not in page and "Summe" not in page, "an equipment list states no money"
    assert world["db"].query(DeliveryNote).count() == 0


def test_an_equipment_list_with_nothing_booked_says_so(pg_client, world):
    response = pg_client.get(f"{_base(world)}/equipment-list", headers=_h(world))
    assert response.status_code == 422 and "no gear booked" in response.json()["detail"]


# ─── The delivery note ──────────────────────────────────────────────────────


def test_a_delivery_note_is_numbered_stored_and_prints_what_was_entered(pg_client, world, gear, gotenberg_stub):
    note = _make(
        pg_client, world,
        lines=[
            {"name": "Alexa 35", "quantity": "2", "unit": "Stk.", "category": "Camera", "note": "with PL mount"},
            {"name": "Gaffer tape", "quantity": "1.5", "unit": "rolls"},
        ],
        intro_text="Hallo {customer_name}, Lieferschein {number}.",
    )
    assert note["number"] == f"LS-{date.today().year}-0001" or note["number"].startswith("LS-2026-")
    assert note["status"] == "issued" and note["lines"] == 2 and note["party_name"] == "ORF Enterprise"
    page = _page(gotenberg_stub)
    assert "Lieferschein-Nr." in page and note["number"] in page
    assert "with PL mount" in page and "Gaffer tape" in page and "1,5 rolls" in page
    # A line without a category stands under its own heading, not under Camera, and no serial column is promised.
    assert page.index("Camera") < page.index("Sonstiges") < page.index("Gaffer tape")
    assert "Hinweis" in page and "Seriennr" not in page
    assert f"Hallo ORF Enterprise, Lieferschein {note['number']}." in page
    assert "Übergeben von" in page and "Übernommen von" in page
    assert "Würzburggasse 30" in page
    assert "€" not in page and "ENTWURF" not in page

    row = world["db"].get(DeliveryNote, uuid.UUID(note["id"]))
    pdf = pg_client.get(f"/delivery-notes/{note['id']}/pdf", headers=_h(world))
    assert pdf.status_code == 200 and hashlib.sha256(pdf.content).hexdigest() == row.pdf_sha256
    assert row.snapshot["number"] == note["number"]
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "delivery_note.issued").count() == 1


def test_the_preview_is_watermarked_and_takes_no_number(pg_client, world, gear, gotenberg_stub):
    response = pg_client.post(f"{_base(world)}/delivery-notes/preview", headers=_h(world), json=_note_body(world))
    assert response.status_code == 200, response.text
    assert "ENTWURF" in _page(gotenberg_stub) and "LS-2026" not in _page(gotenberg_stub)
    assert world["db"].query(DeliveryNote).count() == 0
    assert _make(pg_client, world)["number"].endswith("-0001")


def test_a_pdf_service_that_fails_gives_the_number_back(pg_client, world, gear, gotenberg_stub):
    gotenberg_stub["fail"] = True
    _make(pg_client, world, expect=502)
    assert world["db"].query(DeliveryNote).count() == 0
    gotenberg_stub["fail"] = False
    assert _make(pg_client, world)["number"].endswith("-0001")


def test_a_note_without_lines_says_why(pg_client, world, gear):
    response = pg_client.post(f"{_base(world)}/delivery-notes", headers=_h(world), json=_note_body(world, lines=[]))
    assert response.status_code == 422 and "no lines" in response.json()["detail"]


def test_cancelling_keeps_the_note_and_its_number(pg_client, world, gear):
    note = _make(pg_client, world)
    path = f"/delivery-notes/{note['id']}/cancel"
    assert pg_client.post(path, headers=_h(world), json={"reason": " "}).status_code == 422
    done = pg_client.post(path, headers=_h(world), json={"reason": "Wrong camera"})
    assert done.status_code == 200 and done.json()["status"] == "cancelled" and done.json()["number"] == note["number"]
    assert pg_client.post(path, headers=_h(world), json={"reason": "again"}).status_code == 409
    assert pg_client.get(f"/delivery-notes/{note['id']}/pdf", headers=_h(world)).status_code == 200
    assert _make(pg_client, world)["number"].endswith("-0002")


def test_a_project_with_a_delivery_note_cannot_be_deleted(pg_client, world, gear):
    note = _make(pg_client, world)
    check = pg_client.get(f"{_base(world)}/delete-check", headers=_h(world)).json()
    assert any(note["number"] in b for b in check["blockers"]), check


def test_another_company_gets_404_on_every_route(pg_client, world, gear):
    note = _make(pg_client, world)
    stranger = _h(world, "stranger")
    project = _base(world)
    for method, path, body in (
        ("get", f"{project}/equipment-list", None),
        ("get", f"{project}/delivery-note-draft", None),
        ("get", f"{project}/delivery-notes", None),
        ("post", f"{project}/delivery-notes", _note_body(world)),
        ("post", f"{project}/delivery-notes/preview", _note_body(world)),
        ("get", f"/delivery-notes/{note['id']}/pdf", None),
        ("post", f"/delivery-notes/{note['id']}/cancel", {"reason": "x"}),
    ):
        kwargs = {"headers": stranger}
        if body is not None:
            kwargs["json"] = body
        response = getattr(pg_client, method)(path, **kwargs)
        assert response.status_code == 404, (path, response.status_code, response.text)
    # A contact of the other company cannot be named either.
    assert pg_client.post(
        f"{project}/delivery-notes", headers=_h(world), json=_note_body(world, party_id=str(world["other_customer"].id))
    ).status_code == 404


def test_the_company_layout_for_delivery_notes_is_used(pg_client, world, gear, gotenberg_stub):
    base = "/documents/letter"
    blocks = [b for b in default_layout("delivery_note")["blocks"] if b["type"] != "signature"]
    saved = pg_client.post(f"{base}/layouts", headers=_h(world), json={"name": "Without signatures", "blocks": blocks})
    assert saved.status_code == 201, saved.text
    used = pg_client.post(f"{base}/layouts/{saved.json()['id']}/use", headers=_h(world), json={"doc_type": "delivery_note"})
    assert used.status_code == 200, used.text
    _make(pg_client, world)
    assert "Übergeben von" not in _page(gotenberg_stub) and "Alexa 35" in _page(gotenberg_stub)
