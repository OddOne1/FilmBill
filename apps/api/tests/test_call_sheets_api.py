"""Call sheets through the API (C1 part 2). Real PostgreSQL.

**The world.** Project "1000m", a shoot strip 14–16 July 2026 at "Studio
Wien" (with a position, in Austria), day 1 with call 08:00 / wrap 19:00, day 2
with no times anywhere, day 3 with call 07:00. On the strip:

* Anna Berger — booked, Producer (category Produktion, position 20), all days;
* Ben Huber — booked, DoP (category Kamera, position 10), own call 07:30 on
  day 1 only;
* Clara Wagner — scheduled (not booked), Gaffer (no category);
* Dora Gruber — declined; Emil Pichler — cancelled;
* Felix Steiner — booked on ANOTHER strip of the same project (the strip
  guard's row), with a stay in the same hotel.

Hotel Post holds Anna (13–16 July) and Felix; the AKH hospital is on the
project, not verified. Every person has a phone; Ben's is the one hidden.

The bucket is the in-memory `FakeS3`; Gotenberg is stubbed at
`pdf_service.requests.post` (the last call before the network) where a test
is about what is SENT and STORED — the stub's PDF bytes embed a hash of the
HTML, so two different pages give two different PDFs. The real Gotenberg is
used by the one test that reads the PDF's text, skipped locally without one
and FAILED in CI without one, like `test_documents_gotenberg.py`.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import uuid
from datetime import date, time

import pytest
import requests
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from apps.api.models.audit import AuditEvent
from apps.api.models.call_sheet import CallSheet, CallSheetEvent, CallSheetRevision
from apps.api.models.company import CompanyRole
from apps.api.models.crew import CrewAssignmentDay
from apps.api.models.party import PartyContactPoint
from apps.api.models.project import ProjectBlock, ProjectDay
from apps.api.models.site_settings import SiteSettings
from apps.api.services import callsheet_service

from .company_factories import (
    auth_headers,
    grant,
    make_company,
    make_crew_assignment,
    make_hotel_stay,
    make_item,
    make_item_category,
    make_location,
    make_party,
    make_project,
    make_project_block,
    make_project_location,
    make_superadmin,
    make_user,
)
from .document_helpers import remote_references
from .test_device_picture import FakeS3

DAY1, DAY2, DAY3 = date(2026, 7, 14), date(2026, 7, 15), date(2026, 7, 16)
PHONES = {
    "Anna Berger": "+43 660 1111111",
    "Ben Huber": "+43 660 2222222",
    "Clara Wagner": "+43 660 3333333",
    "Dora Gruber": "+43 660 4444444",
    "Emil Pichler": "+43 660 5555555",
    "Felix Steiner": "+43 660 6666666",
}


@pytest.fixture
def s3(monkeypatch):
    fake = FakeS3()
    monkeypatch.setattr("apps.api.services.s3_service.get_s3_client", lambda *a, **k: fake)
    monkeypatch.setattr("apps.api.routers.files.get_s3_client", lambda *a, **k: fake)
    return fake


class _PdfResponse:
    def __init__(self, html: bytes):
        self.status_code = 200
        self.content = b"%PDF-1.4 stub " + hashlib.sha256(html).hexdigest().encode()
        self.text = ""


@pytest.fixture
def gotenberg_stub(monkeypatch):
    """What the PDF route SENDS: every index.html, in order."""
    sent: list[bytes] = []

    def post(url, files=None, data=None, timeout=None):
        page = next(f[1][1] for f in files if f[1][0] == "index.html")
        footer = next((f[1][1] for f in files if f[1][0] == "footer.html"), b"")
        sent.append(page)
        sent_footers.append(footer)
        return _PdfResponse(page + footer)

    sent_footers: list[bytes] = []
    monkeypatch.setattr("apps.api.services.pdf_service.requests.post", post)
    return {"pages": sent, "footers": sent_footers}


def _person(db, company, name):
    first, last = name.split(" ", 1)
    party = make_party(db, company, type="person", name=name, is_crew=True)
    party.first_name, party.last_name = first, last
    db.add(PartyContactPoint(company_id=company.id, party_id=party.id, kind="phone", value=PHONES[name], purpose="general", is_primary=True))
    db.add(
        PartyContactPoint(
            company_id=company.id, party_id=party.id, kind="email",
            value=f"{first.lower()}@example.com", purpose="general", is_primary=True,
        )
    )
    db.commit()
    return party


@pytest.fixture
def world(pg_db):
    db = pg_db
    db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(db)
    company = make_company(db, "YON Studio OG", address_country="AT")
    other = make_company(db, "Other Films GmbH", address_country="DE")
    people = {}
    for role in (CompanyRole.owner, CompanyRole.admin, CompanyRole.producer, CompanyRole.staff, CompanyRole.accountant, CompanyRole.tax_advisor):
        user = make_user(db, f"cs-{role.value}@example.com")
        grant(db, company, user, role)
        people[role.value] = user
    stranger = make_user(db, "cs-other-owner@example.com")
    grant(db, other, stranger, CompanyRole.owner)

    project = make_project(db, company, name="1000m", project_number="P-1000")
    studio = make_location(db, company, name="Studio Wien", latitude="48.208200", longitude="16.373800", country="AT", street="Spitalgasse 23", zip="1090")
    hotel = make_location(db, company, name="Hotel Post", kind="hotel", phone="+43 316 123456")
    hospital = make_location(db, company, name="AKH Wien", kind="hospital", phone="+43 1 40400")
    for place in (studio, hotel, hospital):
        make_project_location(db, company, project, place)
    strip = make_project_block(db, company, project, start_date=DAY1, end_date=DAY3, label="Shoot")
    strip.location_id = studio.id
    other_strip = make_project_block(db, company, project, start_date=DAY1, end_date=DAY1, label="BTS")
    days = {d.date: d for d in db.query(ProjectDay).filter(ProjectDay.block_id == strip.id)}
    days[DAY1].call_time, days[DAY1].wrap_time = time(8, 0), time(19, 0)
    days[DAY3].call_time = time(7, 0)
    db.commit()

    kamera = make_item_category(db, company, name="Kamera", kind="labor", position=10)
    produktion = make_item_category(db, company, name="Produktion", kind="labor", position=20)
    dop = make_item(db, company, sku="L-DOP", name_de="Kameramann", name_en="DoP", kind="labor", category=kamera)
    producer = make_item(db, company, sku="L-PRD", name_de="Produzentin", name_en="Producer", kind="labor", category=produktion)
    gaffer = make_item(db, company, sku="L-GAF", name_de="Oberbeleuchter", name_en="Gaffer", kind="labor")

    crew = {name: _person(db, company, name) for name in PHONES}
    all_days = (DAY1, DAY2, DAY3)
    assignments = {
        "Anna Berger": make_crew_assignment(db, company, project, strip, crew["Anna Berger"], status="booked", dates=all_days, role=producer),
        "Ben Huber": make_crew_assignment(db, company, project, strip, crew["Ben Huber"], status="booked", dates=all_days, role=dop),
        "Clara Wagner": make_crew_assignment(db, company, project, strip, crew["Clara Wagner"], status="scheduled", dates=all_days, role=gaffer),
        "Dora Gruber": make_crew_assignment(db, company, project, strip, crew["Dora Gruber"], status="declined", dates=all_days),
        "Emil Pichler": make_crew_assignment(db, company, project, strip, crew["Emil Pichler"], status="cancelled", dates=all_days),
        "Felix Steiner": make_crew_assignment(db, company, project, other_strip, crew["Felix Steiner"], status="booked", dates=(DAY1,), role=dop),
    }
    ben_day1 = (
        db.query(CrewAssignmentDay)
        .filter(CrewAssignmentDay.assignment_id == assignments["Ben Huber"].id, CrewAssignmentDay.date == DAY1)
        .one()
    )
    ben_day1.call_time = time(7, 30)
    db.commit()
    make_hotel_stay(db, company, project, hotel, crew["Anna Berger"], check_in=date(2026, 7, 13), check_out=DAY3)
    make_hotel_stay(db, company, project, hotel, crew["Felix Steiner"], check_in=date(2026, 7, 13), check_out=DAY2)

    # The other company: its own project, strip, person and sheet.
    other_project = make_project(db, other, name="Elsewhere", project_number="X-1")
    other_strip_row = make_project_block(db, other, other_project, start_date=DAY1, end_date=DAY1, label="Shoot")
    db.commit()
    return {
        "db": db, "company": company, "other": other, "people": people, "stranger": stranger,
        "project": project, "strip": strip, "other_strip": other_strip, "studio": studio, "hotel": hotel,
        "hospital": hospital, "crew": crew, "assignments": assignments, "days": days, "ben_day1": ben_day1,
        "other_project": other_project, "other_strip_row": other_strip_row,
    }


def _h(world, role="producer"):
    return auth_headers(world["people"][role], world["company"])


def _create(client, world, *, role="producer", **body):
    payload = {"block_id": str(world["strip"].id), "language": "en"} | body
    response = client.post(f"/projects/{world['project'].id}/call-sheets", headers=_h(world, role), json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _resolved(client, world, sheet_id, role="producer"):
    response = client.get(f"/call-sheets/{sheet_id}/resolved", headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()


def _crew_rows(resolved, block_id):
    return [
        (group["name"], row["name"], row.get("position"), row.get("call"), row.get("wrap"), row.get("tentative"))
        for group in resolved["data"][block_id]["groups"]
        for row in group["rows"]
    ]


def _preview(client, world, sheet_id, role="producer", **body):
    response = client.post(f"/call-sheets/{sheet_id}/preview", headers=_h(world, role), json=body)
    assert response.status_code == 200, response.text
    return response.json()


def _actions(db, entity_id):
    return sorted(r.action for r in db.query(AuditEvent).filter(AuditEvent.entity_id == entity_id))


# ─── creating, and the resolver ─────────────────────────────────────────────


def test_ticking_another_day_gives_it_a_section_of_its_own(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    response = pg_client.patch(
        f"/call-sheets/{sheet['id']}", headers=_h(world), json={"days": ["2026-07-14", "2026-07-15"]}
    )
    assert response.status_code == 200, response.text
    sections = [b for r in response.json()["rows"] for b in r["blocks"] if b["type"] == "container"]
    assert [b["settings"]["day"] for b in sections] == ["2026-07-14", "2026-07-15"]
    # It shows that day's data: the crew of the 15th, with no warning about a stray block.
    resolved = _resolved(pg_client, world, sheet["id"])
    assert [row[1] for row in _crew_rows(resolved, "crew-2026-07-15")] == ["Ben Huber", "Anna Berger"]
    assert not [w for w in resolved["warnings"] if "not one of this sheet's days" in w["message"]]
    # Taking the day off again keeps the section (the form offers to remove it).
    response = pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"days": ["2026-07-14"]})
    assert len([b for r in response.json()["rows"] for b in r["blocks"] if b["type"] == "container"]) == 2



def test_a_new_sheet_starts_from_the_standard_layout_for_all_working_days(pg_client, pg_db, world):
    sheet = _create(pg_client, world)
    assert sheet["days"] == ["2026-07-14", "2026-07-15", "2026-07-16"]
    assert sheet["name"] == "Shoot call sheet"
    assert sheet["strip_name"] == "Shoot"
    top = [b["type"] for r in sheet["rows"] for b in r["blocks"]]
    assert top == ["header", "free_text", "container", "container", "container", "locations", "hotels", "emergency", "free_text"]
    assert sheet["latest_revision"] is None and sheet["draft_version"] == 1
    row = pg_db.get(CallSheet, uuid.UUID(sheet["id"]))
    assert [e.kind for e in pg_db.query(CallSheetEvent).filter(CallSheetEvent.call_sheet_id == row.id)] == ["created"]
    assert _actions(pg_db, row.id) == ["call_sheet.created"]


def test_the_crew_table_prints_booked_people_grouped_by_category(pg_client, world):
    """Five people on the strip; day 1 prints two: Ben (Kamera, own call
    07:30) and Anna (Produktion, the day's 08:00). Clara is scheduled, Dora
    declined, Emil cancelled, Felix on another strip — none of them."""
    sheet = _create(pg_client, world)
    resolved = _resolved(pg_client, world, sheet["id"])
    assert _crew_rows(resolved, "crew-2026-07-14") == [
        ("Kamera", "Ben Huber", "DoP", "07:30", "19:00", False),
        ("Produktion", "Anna Berger", "Producer", "08:00", "19:00", False),
    ]
    # Day 2: nobody has a call anywhere — None, which prints TBD.
    assert _crew_rows(resolved, "crew-2026-07-15") == [
        ("Kamera", "Ben Huber", "DoP", None, None, False),
        ("Produktion", "Anna Berger", "Producer", None, None, False),
    ]
    assert _crew_rows(resolved, "crew-2026-07-16")[0][3] == "07:00"
    names = json.dumps(resolved)
    for absent in ("Clara Wagner", "Dora Gruber", "Emil Pichler", "Felix Steiner"):
        assert absent not in names.replace("still scheduled, not booked, on this strip (Clara Wagner)", "")
    messages = [w["message"] for w in resolved["warnings"]]
    assert any("still scheduled, not booked, on this strip (Clara Wagner)" in m for m in messages)
    assert "Ben Huber has no call time on Wed 15 Jul; the sheet prints TBD. Set a call time on the strip, the day or the person." in messages


def test_include_scheduled_prints_them_marked_tentative(pg_client, world):
    sheet = _create(pg_client, world, include_scheduled=True)
    rows = _crew_rows(_resolved(pg_client, world, sheet["id"]), "crew-2026-07-14")
    assert ("Crew", "Clara Wagner", "Gaffer", "08:00", "19:00", True) in rows
    assert len(rows) == 3
    html = _preview(pg_client, world, sheet["id"])["html"]
    assert 'Clara Wagner <span class="ct-tentative">tentative</span>' in html
    assert "Dora Gruber" not in html and "Emil Pichler" not in html


def test_a_missing_call_prints_tbd_in_the_html(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-15"])
    html = _preview(pg_client, world, sheet["id"])["html"]
    assert html.count('<td class="ct-time ct-tbd">TBD</td>') == 4  # call and wrap of Ben and Anna


def test_english_and_german_output(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    english = _preview(pg_client, world, sheet["id"])["html"]
    assert "Tuesday 14 July 2026" in english and ">Key times<" in english and ">Phone<" in english
    changed = pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"language": "de"})
    assert changed.status_code == 200, changed.text
    german = _preview(pg_client, world, sheet["id"])["html"]
    assert "Dienstag, 14. Juli 2026" in german and ">Zeiten<" in german and ">Telefon<" in german
    assert "Tuesday" not in german
    assert "1000m · Dispo" in german and "1000m · Call sheet" in english


def test_qr_code_and_map_link_only_with_coordinates(pg_client, pg_db, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    entry = _resolved(pg_client, world, sheet["id"])["data"]["locations"]["entries"][0]
    assert entry["name"] == "Studio Wien" and entry["coordinates"] == "48.2082, 16.3738"
    assert entry["map_link"] == "https://maps.google.com/?q=48.2082,16.3738"
    assert entry["qr"] == callsheet_service.qr_png(entry["map_link"])
    assert [(l["label"], l["url"]) for l in entry["map_links"]] == [
        ("Google Maps", "https://maps.google.com/?q=48.2082,16.3738"),
        ("OpenStreetMap", "https://osm.org/go/0JrJIKEJf-?m"),
    ]
    html = _preview(pg_client, world, sheet["id"])["html"]
    # Both short links, clickable, and readable on paper without the scheme.
    for url in ("maps.google.com/?q=48.2082,16.3738", "osm.org/go/0JrJIKEJf-?m"):
        assert f'<a href="https://{url}" rel="noopener noreferrer">{url}</a>' in html
    assert '<img class="lc-qr" src="data:image/png;base64,' in html
    assert remote_references(html) == []

    world["studio"].latitude = world["studio"].longitude = None
    pg_db.commit()
    resolved = _resolved(pg_client, world, sheet["id"])
    entry = resolved["data"]["locations"]["entries"][0]
    assert entry["coordinates"] is None and entry["map_link"] is None and entry["qr"] is None
    assert any("“Studio Wien” has no position" in w["message"] for w in resolved["warnings"])
    assert '<img class="lc-qr"' not in _preview(pg_client, world, sheet["id"])["html"]


@pytest.mark.parametrize("provider,printed,absent", [
    ("google", "maps.google.com/?q=48.2082,16.3738", "osm.org/"),
    ("osm", "osm.org/go/0JrJIKEJf-?m", "maps.google.com"),
])
def test_a_company_can_print_only_one_map(pg_client, world, provider, printed, absent):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    changed = pg_client.patch("/company", headers=_h(world, "owner"), json={"map_provider": provider})
    assert changed.status_code == 200, changed.text
    data = _resolved(pg_client, world, sheet["id"])["data"]
    entry = data["locations"]["entries"][0]
    assert [l["provider"] for l in entry["map_links"]] == [provider]
    assert entry["qr"] == callsheet_service.qr_png(f"https://{printed}")
    assert [l["provider"] for l in data["hotels"]["entries"][0]["route_links"]] == [provider]
    html = _preview(pg_client, world, sheet["id"])["html"]
    assert printed in html and absent not in html


def test_a_pasted_long_link_is_not_printed(pg_client, pg_db, world):
    world["studio"].source_link = "https://www.google.com/maps/place/Studio+Wien/@48.2082,16.3738,17z/data=!3m1"
    pg_db.commit()
    sheet = _create(pg_client, world, days=["2026-07-14"])
    assert "google.com/maps/place" not in _preview(pg_client, world, sheet["id"])["html"]
    refused = pg_client.patch("/company", headers=_h(world, "owner"), json={"map_provider": "bing"})
    assert refused.status_code == 422, refused.text


def test_an_unverified_hospital_is_marked_and_a_verified_one_says_by_whom(pg_client, pg_db, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    html = _preview(pg_client, world, sheet["id"])["html"]
    assert '<div class="em-unverified">not verified</div>' in html
    world["hospital"].verified_on = date(2026, 7, 1)
    world["hospital"].verified_by = world["people"]["producer"].id
    pg_db.commit()
    resolved = _resolved(pg_client, world, sheet["id"])
    hospital = resolved["data"]["emergency"]["hospitals"][0]
    assert hospital["verified"] is True
    assert hospital["verified_text"].startswith("verified by ") and hospital["verified_text"].endswith(" on 1 July 2026")
    html = _preview(pg_client, world, sheet["id"])["html"]
    assert '<div class="em-unverified">' not in html and "not verified" not in html
    assert '<div class="em-verified">verified by ' in html


def test_emergency_numbers_come_from_the_first_location_and_can_be_typed_over(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    numbers = {n["key"]: n["number"] for n in _resolved(pg_client, world, sheet["id"])["data"]["emergency"]["numbers"]}
    assert numbers == {"police": "133", "fire": "122", "ambulance": "144", "general": "112", "on_site": None}
    typed = pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides", headers=_h(world),
        json={"block_id": "emergency", "key": "numbers", "field": "on_site", "value": "+43 660 9999999"},
    )
    assert typed.status_code == 200, typed.text
    on_site = _resolved(pg_client, world, sheet["id"])["data"]["emergency"]["numbers"][-1]
    assert on_site["number"] == "+43 660 9999999" and on_site["overridden"] == {"number": True}


def test_hotels_list_guests_of_this_strip_with_a_route(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    hotels = _resolved(pg_client, world, sheet["id"])["data"]["hotels"]["entries"]
    assert [(h["name"], [g["name"] for g in h["guests"]]) for h in hotels] == [("Hotel Post", ["Anna Berger"])]
    assert hotels[0]["guests"][0]["check_in"] == "Mon 13 Jul" and hotels[0]["guests"][0]["check_out"] == "Thu 16 Jul"
    assert [l["label"] for l in hotels[0]["route_links"]] == ["Google Maps", "OpenStreetMap"]
    assert hotels[0]["route_links"][0]["url"].startswith("https://maps.google.com/?saddr=")
    assert ">Google Maps</a> · <a " in _preview(pg_client, world, sheet["id"])["html"]


# ─── overrides and hiding ───────────────────────────────────────────────────


def test_an_override_survives_a_data_refresh_and_reset_brings_the_system_value_back(pg_client, pg_db, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    anna = str(world["crew"]["Anna Berger"].id)
    typed = pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides", headers=_h(world),
        json={"block_id": "crew-2026-07-14", "key": anna, "field": "call", "value": "06:45"},
    )
    assert typed.status_code == 200, typed.text
    # The system changes the day's call: the override still wins, marked,
    # and the system's new value travels beside it.
    world["days"][DAY1].call_time = time(9, 15)
    pg_db.commit()
    row = next(r for g in _resolved(pg_client, world, sheet["id"])["data"]["crew-2026-07-14"]["groups"] for r in g["rows"] if r["key"] == anna)
    assert row["call"] == "06:45" and row["overridden"] == {"call": True} and row["bound"] == {"call": "09:15"}

    reset = pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides/reset", headers=_h(world),
        json={"block_id": "crew-2026-07-14", "key": anna, "field": "call"},
    )
    assert reset.status_code == 200 and reset.json()["overrides"] == {}
    row = next(r for g in _resolved(pg_client, world, sheet["id"])["data"]["crew-2026-07-14"]["groups"] for r in g["rows"] if r["key"] == anna)
    assert row["call"] == "09:15" and row["overridden"] == {}
    actions = _actions(pg_db, uuid.UUID(sheet["id"]))
    assert actions.count("call_sheet.override_set") == 1 and actions.count("call_sheet.override_reset") == 1


def test_tbd_is_a_value_an_override_can_set(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    ben = str(world["crew"]["Ben Huber"].id)
    response = pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides", headers=_h(world),
        json={"block_id": "crew-2026-07-14", "key": ben, "field": "call", "value": "TBD"},
    )
    assert response.status_code == 200
    row = _crew_rows(_resolved(pg_client, world, sheet["id"]), "crew-2026-07-14")[0]
    assert row[1] == "Ben Huber" and row[3] is None
    refused = pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides", headers=_h(world),
        json={"block_id": "crew-2026-07-14", "key": ben, "field": "call", "value": "half past seven"},
    )
    assert refused.status_code == 422
    assert refused.json()["detail"] == "“half past seven” is not a time. Enter it like 07:30, or choose TBD."


def test_a_hidden_phone_is_absent_from_the_html_and_the_snapshot(pg_client, pg_db, world, s3, gotenberg_stub):
    """Decision 5, searched in the bytes: Ben's phone is hidden for him, the
    email column is hidden for everybody; neither appears anywhere."""
    sheet = _create(pg_client, world, days=["2026-07-14"])
    ben = str(world["crew"]["Ben Huber"].id)
    hidden = pg_client.post(
        f"/call-sheets/{sheet['id']}/hide", headers=_h(world),
        json={"block_id": "crew-2026-07-14", "key": ben, "what": "phone", "hidden": True},
    )
    assert hidden.status_code == 200, hidden.text
    rows = hidden.json()["rows"]
    for block in (b for r in rows for b in r["blocks"] if b["type"] == "container"):
        for inner in (b for r in block["rows"] for b in r["blocks"] if b["type"] == "crew_table"):
            for column in inner["settings"]["columns"]:
                if column["key"] == "email":
                    column["visible"] = False
    saved = pg_client.put(f"/call-sheets/{sheet['id']}/rows", headers=_h(world), json={"rows": rows})
    assert saved.status_code == 200, saved.text

    resolved = _resolved(pg_client, world, sheet["id"])
    html = _preview(pg_client, world, sheet["id"])["html"]
    assert PHONES["Anna Berger"] in html  # the check can see a phone that is there
    assert PHONES["Ben Huber"] not in html
    assert PHONES["Ben Huber"] not in json.dumps(resolved)
    assert "ben@example.com" not in html and "anna@example.com" not in html
    assert "Via production office" in html

    released = pg_client.post(f"/call-sheets/{sheet['id']}/release", headers=_h(world), json={})
    assert released.status_code == 201, released.text
    revision = pg_db.query(CallSheetRevision).filter(CallSheetRevision.call_sheet_id == uuid.UUID(sheet["id"])).one()
    stored = json.dumps(revision.snapshot).encode()
    assert PHONES["Anna Berger"].encode() in stored
    assert PHONES["Ben Huber"].encode() not in stored
    assert b"ben@example.com" not in stored and b"anna@example.com" not in stored
    # And not in the page that was sent to be printed.
    assert PHONES["Ben Huber"].encode() not in gotenberg_stub["pages"][-1]
    assert _actions(pg_db, uuid.UUID(sheet["id"])).count("call_sheet.contact_hidden") == 1


def test_hiding_a_person_removes_them_and_showing_them_brings_them_back(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    anna = str(world["crew"]["Anna Berger"].id)
    pg_client.post(f"/call-sheets/{sheet['id']}/hide", headers=_h(world), json={"block_id": "crew-2026-07-14", "key": anna, "what": "row", "hidden": True})
    assert [r[1] for r in _crew_rows(_resolved(pg_client, world, sheet["id"]), "crew-2026-07-14")] == ["Ben Huber"]
    pg_client.post(f"/call-sheets/{sheet['id']}/hide", headers=_h(world), json={"block_id": "crew-2026-07-14", "key": anna, "what": "row", "hidden": False})
    assert [r[1] for r in _crew_rows(_resolved(pg_client, world, sheet["id"]), "crew-2026-07-14")] == ["Ben Huber", "Anna Berger"]


def test_a_group_override_moves_a_person(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    anna = str(world["crew"]["Anna Berger"].id)
    pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides", headers=_h(world),
        json={"block_id": "crew-2026-07-14", "key": anna, "field": "group", "value": "Kamera"},
    )
    groups = _resolved(pg_client, world, sheet["id"])["data"]["crew-2026-07-14"]["groups"]
    assert [(g["name"], [r["name"] for r in g["rows"]]) for g in groups] == [("Kamera", ["Ben Huber", "Anna Berger"])]


def test_an_override_on_a_field_the_block_does_not_have_is_refused(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    refused = pg_client.post(
        f"/call-sheets/{sheet['id']}/overrides", headers=_h(world),
        json={"block_id": "hotels", "key": "x", "field": "call", "value": "08:00"},
    )
    assert refused.status_code == 422
    assert refused.json()["detail"] == "This value cannot be edited on the sheet. Change it where it comes from."


def test_header_main_contacts_come_only_from_this_strips_crew(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    rows = sheet["rows"]
    header = rows[0]["blocks"][0]
    header["settings"]["crew_contacts"] = [
        {"party_id": str(world["crew"]["Anna Berger"].id), "hidden": False, "hide_phone": False},
        {"party_id": str(world["crew"]["Ben Huber"].id), "hidden": False, "hide_phone": True},
        {"party_id": str(world["crew"]["Felix Steiner"].id), "hidden": False, "hide_phone": False},
    ]
    saved = pg_client.put(f"/call-sheets/{sheet['id']}/rows", headers=_h(world), json={"rows": rows})
    assert saved.status_code == 200, saved.text
    resolved = _resolved(pg_client, world, sheet["id"])
    contacts = resolved["data"]["header"]["contacts"]
    assert [(c["name"], c["role"], c.get("phone")) for c in contacts] == [
        ("Anna Berger", "Producer", PHONES["Anna Berger"]),
        ("Ben Huber", "DoP", None),
    ]
    assert contacts[1]["phone_hidden"] is True
    assert any("not on this strip's crew" in w["message"] for w in resolved["warnings"])


# ─── preview and PDF ────────────────────────────────────────────────────────


def test_the_preview_is_the_html_the_pdf_route_sends_and_it_says_draft(pg_client, world, gotenberg_stub):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    html = _preview(pg_client, world, sheet["id"])["html"]
    pdf = pg_client.post(f"/call-sheets/{sheet['id']}/preview/pdf", headers=_h(world), json={})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
    assert gotenberg_stub["pages"][-1].decode() == html
    assert b"DRAFT \xc2\xb7 page" in gotenberg_stub["footers"][-1]
    assert '<div class="screen-note">DRAFT</div>' in html
    assert remote_references(html) == []


def test_an_unsaved_layout_previews_without_being_saved(pg_client, pg_db, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    rows = sheet["rows"]
    rows[1]["blocks"][0]["settings"]["html"] = "<p>Bring rain gear.</p>"
    html = _preview(pg_client, world, sheet["id"], rows=rows)["html"]
    assert "Bring rain gear." in html
    assert pg_db.get(CallSheet, uuid.UUID(sheet["id"])).draft_version == 1


def test_a_layout_breaking_r1_is_refused_with_the_engines_sentence(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    rows = sheet["rows"]
    rows[5]["blocks"].append(rows[6]["blocks"][0])  # locations and hotels side by side
    del rows[6]
    refused = pg_client.put(f"/call-sheets/{sheet['id']}/rows", headers=_h(world), json={"rows": rows})
    assert refused.status_code == 422
    assert "grows with its content" in refused.json()["detail"] or "growing" in refused.json()["detail"]


# ─── release, revisions, the log ────────────────────────────────────────────


def _release(client, world, sheet_id, note=None):
    response = client.post(f"/call-sheets/{sheet_id}/release", headers=_h(world), json={"note": note})
    assert response.status_code == 201, response.text
    return response.json()


def test_release_two_revisions_with_change_sentences(pg_client, pg_db, world, s3, gotenberg_stub):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    first = _release(pg_client, world, sheet["id"], note="First version")
    assert first["number"] == 1 and first["changes"] == [] and first["note"] == "First version"
    assert first["pdf_sha256"] == hashlib.sha256(s3.objects[f"callsheets/{world['company'].id}/{sheet['id']}/r1-{first['pdf_sha256'][:16]}.pdf"]).hexdigest()
    footer = gotenberg_stub["footers"][-1].decode()
    assert footer.startswith("<!doctype html>") and "Revision 1 · released " in footer and "DRAFT" not in footer
    assert '<div class="screen-note">' not in gotenberg_stub["pages"][-1].decode()

    # The system changes: Ben's call moves, Clara is booked.
    world["ben_day1"].call_time = time(7, 0)
    world["assignments"]["Clara Wagner"].status = "booked"
    pg_db.commit()
    changes = pg_client.get(f"/call-sheets/{sheet['id']}/changes", headers=_h(world)).json()
    assert changes["base_revision"] == 1
    assert changes["sentences"] == ["Crew (Tue 14 Jul): Clara Wagner added; Ben Huber's call changed 07:30 → 07:00."]
    assert changes["changed_blocks"] == ["crew-2026-07-14"]

    second = _release(pg_client, world, sheet["id"])
    assert second["number"] == 2
    assert second["changes"] == ["Crew (Tue 14 Jul): Clara Wagner added; Ben Huber's call changed 07:30 → 07:00."]
    listed = pg_client.get(f"/call-sheets/{sheet['id']}/revisions", headers=_h(world)).json()["revisions"]
    assert [r["number"] for r in listed] == [2, 1]
    summary = pg_client.get(f"/projects/{world['project'].id}/call-sheets", headers=_h(world)).json()["call_sheets"][0]
    assert summary["latest_revision"]["number"] == 2 and summary["draft_changed"] is False
    assert _actions(pg_db, uuid.UUID(sheet["id"])).count("call_sheet.released") == 2


def test_a_later_change_does_not_alter_revision_1(pg_client, pg_db, world, s3, gotenberg_stub):
    """Revision 1 is what went out: its snapshot and its PDF are the same
    after the strip changes, a second release and a download."""
    sheet = _create(pg_client, world, days=["2026-07-14"])
    first = _release(pg_client, world, sheet["id"])
    snapshot_before = pg_client.get(f"/call-sheets/{sheet['id']}/revisions/1", headers=_h(world)).json()["snapshot"]
    key = next(k for k in s3.objects if "/r1-" in k)
    pdf_before = hashlib.sha256(s3.objects[key]).hexdigest()

    world["ben_day1"].call_time = time(6, 0)
    pg_db.commit()
    _release(pg_client, world, sheet["id"])
    link = pg_client.get(f"/call-sheets/{sheet['id']}/revisions/1/pdf", headers=_h(world))
    assert link.status_code == 200
    url = link.json()["url"]
    # A path on this API, not a MinIO address: the Cloudflare Tunnel's https
    # page cannot reach the LAN's bucket. The link delivers revision 1's bytes.
    assert url.startswith("/files/object/") and key.split("/")[-1] in url and "X-Amz" not in url
    got = pg_client.get(url)
    assert got.status_code == 200 and got.content == s3.objects[key]
    assert "revision 1.pdf" in got.headers["content-disposition"]

    snapshot_after = pg_client.get(f"/call-sheets/{sheet['id']}/revisions/1", headers=_h(world)).json()["snapshot"]
    assert snapshot_after == snapshot_before
    assert _crew_rows({"data": snapshot_after["data"]}, "crew-2026-07-14")[0][3] == "07:30"
    assert hashlib.sha256(s3.objects[key]).hexdigest() == pdf_before == first["pdf_sha256"]
    kinds = [e["kind"] for e in pg_client.get(f"/call-sheets/{sheet['id']}/events", headers=_h(world)).json()["events"]]
    assert kinds.count("downloaded") == 1 and kinds.count("released") == 2


def test_revisions_cannot_be_changed_in_the_database(pg_db, pg_client, world, s3, gotenberg_stub):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    _release(pg_client, world, sheet["id"])
    for statement in (
        "UPDATE call_sheet_revisions SET note = 'edited'",
        "DELETE FROM call_sheet_revisions",
        "UPDATE call_sheet_events SET kind = 'created'",
    ):
        with pytest.raises(DBAPIError) as caught:
            pg_db.execute(text(statement))
            pg_db.flush()
        pg_db.rollback()
        assert "is append-only" in str(caught.value)
    assert pg_db.query(CallSheetRevision).count() == 1


def test_there_is_no_route_to_change_or_delete_a_revision_and_no_http_delete():
    from apps.api.main import app

    routes = [(m, r.path) for r in app.routes for m in getattr(r, "methods", ()) if "call-sheet" in getattr(r, "path", "")]
    assert len(routes) == 30  # every call sheet route is counted, so a new one is a decision (the 24th: discard an unreleased sheet; 25–27: approve preview, approve, stop; 28–29: the crew page's PDF and Got it; 30: refresh the weather)
    assert not [r for r in routes if r[0] == "DELETE"]
    assert not [r for r in routes if "/revisions/{number}" in r[1] and r[0] in ("PUT", "PATCH")]
    revision_writes = sorted(p for m, p in routes if "/revisions" in p and m != "GET")
    # Mark-sent and send-email only append events; neither can change the revision (its PDF and hash stay as released).
    # Approving (CL1) writes a row of its own in another table and stamps nothing on the revision.
    assert revision_writes == [
        "/call-sheets/{sheet_id}/revisions/{number}/approve",
        "/call-sheets/{sheet_id}/revisions/{number}/approve/stop",
        "/call-sheets/{sheet_id}/revisions/{number}/mark-sent",
        "/call-sheets/{sheet_id}/revisions/{number}/send-email",
    ]


def test_mark_sent_is_logged_by_hand(pg_client, pg_db, world, s3, gotenberg_stub):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    _release(pg_client, world, sheet["id"])
    sent = pg_client.post(
        f"/call-sheets/{sheet['id']}/revisions/1/mark-sent", headers=_h(world),
        json={"via": "whatsapp", "recipients": "Crew group", "note": "Sent at 18:00"},
    )
    assert sent.status_code == 201, sent.text
    assert sent.json()["payload"] == {"via": "whatsapp", "recipients": "Crew group", "note": "Sent at 18:00", "number": 1}
    events = pg_client.get(f"/call-sheets/{sheet['id']}/events", headers=_h(world)).json()["events"]
    assert events[0]["kind"] == "marked_sent" and events[0]["revision_number"] == 1
    refused = pg_client.post(
        f"/call-sheets/{sheet['id']}/revisions/1/mark-sent", headers=_h(world), json={"via": "whatsapp", "recipients": "  "}
    )
    assert refused.status_code == 422
    assert refused.json()["detail"] == "Say who the sheet was sent to. Type the names or the group."
    assert _actions(pg_db, uuid.UUID(sheet["id"])).count("call_sheet.marked_sent") == 1


def test_the_first_edit_after_a_release_reopens_the_draft(pg_client, world, s3, gotenberg_stub):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    _release(pg_client, world, sheet["id"])
    pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"name": "Day 1"})
    pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"name": "Day one"})
    kinds = [e["kind"] for e in pg_client.get(f"/call-sheets/{sheet['id']}/events", headers=_h(world)).json()["events"]]
    assert kinds.count("reopened_draft") == 1
    summary = pg_client.get(f"/call-sheets/{sheet['id']}", headers=_h(world)).json()
    assert summary["draft_changed"] is True


def test_a_stale_version_is_refused(pg_client, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"name": "Mine"})
    stale = pg_client.put(f"/call-sheets/{sheet['id']}/rows", headers=_h(world), json={"rows": sheet["rows"], "expected_version": 1})
    assert stale.status_code == 409


def test_duplicate_and_archive(pg_client, pg_db, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    copy = pg_client.post(f"/call-sheets/{sheet['id']}/duplicate", headers=_h(world), json={})
    assert copy.status_code == 201 and copy.json()["name"] == "Shoot call sheet (copy)"
    archived = pg_client.post(f"/call-sheets/{sheet['id']}/archive", headers=_h(world))
    assert archived.json()["is_active"] is False
    listed = pg_client.get(f"/projects/{world['project'].id}/call-sheets", headers=_h(world)).json()["call_sheets"]
    assert [s["name"] for s in listed] == ["Shoot call sheet (copy)"]
    refused = pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world), json={"name": "x"})
    assert refused.status_code == 422
    assert _actions(pg_db, uuid.UUID(copy.json()["id"])) == ["call_sheet.duplicated"]


def test_days_must_be_days_of_the_strip(pg_client, world):
    response = pg_client.post(
        f"/projects/{world['project'].id}/call-sheets", headers=_h(world),
        json={"block_id": str(world["strip"].id), "days": ["2026-08-01"]},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "Saturday 1 August 2026 is not a day of the strip “Shoot”. Choose days of the strip."


def test_a_sheet_starts_from_a_company_layout_and_keeps_its_own_copy(pg_client, pg_db, world):
    from .company_factories import make_document_layout
    from .document_helpers import block

    template = make_document_layout(pg_db, world["company"], name="Our sheet", rows=[{"id": "r1", "blocks": [block("header", "h")]}])
    sheet = _create(pg_client, world, layout_id=str(template.id))
    assert [b["type"] for r in sheet["rows"] for b in r["blocks"]] == ["header"]
    assert sheet["source_layout_id"] == str(template.id)
    template.rows = []
    pg_db.commit()
    assert len(pg_client.get(f"/call-sheets/{sheet['id']}", headers=_h(world)).json()["rows"]) == 1


# ─── permissions and isolation ──────────────────────────────────────────────


@pytest.mark.parametrize("role, can_read, can_write", [
    ("owner", True, True),
    ("admin", True, True),
    ("producer", True, True),
    ("staff", False, False),
    ("accountant", False, False),
    ("tax_advisor", False, False),
])
def test_the_permission_matrix(pg_client, world, role, can_read, can_write):
    """Owner, admin and producer read and write; staff, the accountant and
    the tax advisor get 404 everywhere — a call sheet is crew information."""
    sheet = _create(pg_client, world, days=["2026-07-14"])
    listed = pg_client.get(f"/projects/{world['project'].id}/call-sheets", headers=_h(world, role))
    read = pg_client.get(f"/call-sheets/{sheet['id']}/resolved", headers=_h(world, role))
    write = pg_client.patch(f"/call-sheets/{sheet['id']}", headers=_h(world, role), json={"name": f"by {role}"})
    assert listed.status_code == (200 if can_read else 404)
    assert read.status_code == (200 if can_read else 404)
    assert write.status_code == (200 if can_write else 404)


def test_another_companys_sheet_is_not_found(pg_client, pg_db, world):
    sheet = _create(pg_client, world, days=["2026-07-14"])
    stranger = auth_headers(world["stranger"], world["other"])
    for method, path in (
        ("get", f"/call-sheets/{sheet['id']}"),
        ("get", f"/call-sheets/{sheet['id']}/resolved"),
        ("get", f"/call-sheets/{sheet['id']}/revisions"),
        ("get", f"/call-sheets/{sheet['id']}/events"),
        ("get", f"/call-sheets/{sheet['id']}/changes"),
        ("post", f"/call-sheets/{sheet['id']}/preview"),
        ("post", f"/call-sheets/{sheet['id']}/release"),
        ("patch", f"/call-sheets/{sheet['id']}"),
        ("get", f"/projects/{world['project'].id}/call-sheets"),
    ):
        response = getattr(pg_client, method)(path, headers=stranger, **({"json": {}} if method != "get" else {}))
        assert response.status_code == 404, (method, path, response.text)
    # And the other way: a strip of another company named in a create.
    crossed = pg_client.post(
        f"/projects/{world['project'].id}/call-sheets", headers=_h(world),
        json={"block_id": str(world["other_strip_row"].id)},
    )
    assert crossed.status_code == 404
    crossed = pg_client.post(
        f"/projects/{world['other_project'].id}/call-sheets", headers=_h(world),
        json={"block_id": str(world["other_strip_row"].id)},
    )
    assert crossed.status_code == 404


def test_a_strip_of_another_project_is_not_found(pg_client, pg_db, world):
    second = make_project(pg_db, world["company"], name="Second", project_number="P-2")
    response = pg_client.post(
        f"/projects/{second.id}/call-sheets", headers=_h(world), json={"block_id": str(world["strip"].id)}
    )
    assert response.status_code == 404


def test_another_strips_crew_is_never_printed(pg_client, pg_db, world):
    """Felix is booked on the BTS strip of the same project, on the same
    day, and stays in the same hotel: the sheet for the Shoot strip prints
    him nowhere — not in the crew, not as a hotel guest."""
    sheet = _create(pg_client, world, days=["2026-07-14"])
    resolved = _resolved(pg_client, world, sheet["id"])
    assert "Felix Steiner" not in json.dumps(resolved)
    assert PHONES["Felix Steiner"] not in _preview(pg_client, world, sheet["id"])["html"]


# ─── the real Gotenberg ─────────────────────────────────────────────────────


@pytest.fixture
def gotenberg():
    from apps.api.config import settings

    url = settings.gotenberg_url.rstrip("/")
    try:
        healthy = requests.get(f"{url}/health", timeout=5).status_code == 200
    except requests.RequestException:
        healthy = False
    if not healthy:
        reason = f"no Gotenberg answers at {url}/health."
        if os.environ.get("CI"):
            pytest.fail(f"This test needs a real Gotenberg and {reason} In CI the workflow starts one; a skip is a check nobody ran.")
        pytest.skip(reason)
    return url


def test_the_released_pdf_text_has_no_hidden_phone_and_no_draft_mark(pg_client, pg_db, world, s3, gotenberg):
    from pypdf import PdfReader

    sheet = _create(pg_client, world, days=["2026-07-14"])
    ben = str(world["crew"]["Ben Huber"].id)
    pg_client.post(f"/call-sheets/{sheet['id']}/hide", headers=_h(world), json={"block_id": "crew-2026-07-14", "key": ben, "what": "phone", "hidden": True})
    revision = _release(pg_client, world, sheet["id"])
    pdf = s3.objects[next(k for k in s3.objects if "/r1-" in k)]
    assert hashlib.sha256(pdf).hexdigest() == revision["pdf_sha256"]
    text_ = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages)
    assert "Anna Berger" in text_ and PHONES["Anna Berger"] in text_  # the reader sees phones that are there
    assert PHONES["Ben Huber"] not in text_
    assert "Revision 1" in text_ and "DRAFT" not in text_
    assert "not verified".upper() in text_.upper()


def test_a_sheet_of_a_strip_in_a_stop_carries_the_stop_in_its_title(pg_client, world):
    from .company_factories import make_project_stop

    db = world["db"]
    stop = make_project_stop(db, world["company"], world["project"], name="Stop 3 – Köln")
    world["strip"].stop_id = stop.id
    db.commit()
    sheet = _create(pg_client, world, days=["2026-07-14"])
    html = _preview(pg_client, world, sheet["id"])["html"]
    assert "1000m – Stop 3 – Köln · Call sheet" in html
    # A strip outside any stop keeps the plain title.
    world["strip"].stop_id = None
    db.commit()
    assert "1000m · Call sheet" in _preview(pg_client, world, sheet["id"])["html"]


def test_a_new_sheet_starts_in_the_projects_language(pg_client, world):
    set_language = pg_client.patch(f"/projects/{world['project'].id}", headers=_h(world), json={"language": "de"})
    assert set_language.status_code == 200, set_language.text
    response = pg_client.post(
        f"/projects/{world['project'].id}/call-sheets", headers=_h(world), json={"block_id": str(world["strip"].id)}
    )
    assert response.status_code == 201, response.text
    assert response.json()["language"] == "de"
