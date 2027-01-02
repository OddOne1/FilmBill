"""The dashboard calendar (DASH3). Real PostgreSQL.

Asserted against real rows: project days from strips, booked crew days, an
invoice with a due date, a quote with an expiry date. What matters:

* people who plan see every project's days; everybody else sees only their
  own booked days, never somebody else's;
* the due layer shows only what the person may open, and drops an invoice
  once it is paid;
* each layer can be switched off, one project can be chosen, and the period is
  limited;
* another company's days, and another company's project, never show.
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from apps.api.models.company import CompanyRole
from apps.api.models.document import Document, DocumentPayment
from apps.api.models.project import ProjectDay
from apps.api.models.site_settings import SiteSettings

from .company_factories import (
    auth_headers,
    grant,
    make_company,
    make_crew_assignment,
    make_party,
    make_project,
    make_project_block,
    make_superadmin,
    make_user,
)

START = date(2026, 6, 1)
END = date(2026, 6, 30)

#: The web app's routes are its folders: `app/**/page.tsx`.
WEB_APP = Path(__file__).resolve().parents[2] / "web" / "app"


def opens_a_page(link: str) -> bool:
    """Whether the web app has a page at this address. A calendar linked to
    `/projects/{id}/calendar`, which is only an address of the API."""
    wanted = urlsplit(link).path.strip("/").split("/")
    for page in WEB_APP.rglob("page.tsx"):
        route = [part for part in page.parent.relative_to(WEB_APP).parts if not part.startswith("(")]
        if len(route) == len(wanted) and all(r.startswith("[") or r == w for r, w in zip(route, wanted)):
            return True
    return False


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    other = make_company(pg_db, "Other Films GmbH", address_country="AT")
    owner = make_user(pg_db, "cal-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    grant(pg_db, other, owner, CompanyRole.owner)
    customer = make_party(pg_db, company, name="Kunde GmbH", is_customer=True)
    project = make_project(pg_db, company, name="Spot Sommer")
    pg_db.commit()
    return {"db": pg_db, "company": company, "other": other, "owner": owner, "customer": customer, "project": project}


def _member(world, role, email=None):
    user = make_user(world["db"], email or f"cal-{role.value}@example.com")
    grant(world["db"], world["company"], user, role)
    world["db"].commit()
    return user


def _get(client, world, user=None, company="company", expect=200, **params):
    params.setdefault("start", START.isoformat())
    params.setdefault("end", END.isoformat())
    response = client.get("/dashboard/calendar", headers=auth_headers(user or world["owner"], world[company]), params=params)
    assert response.status_code == expect, response.text
    return response.json()


def _facts(body):
    return [(e["date"], e["kind"], e["label"], e["day_type"]) for e in body["events"]]


def _strip(world, first, last, project=None, type="shoot"):
    return make_project_block(
        world["db"], world["company"], project or world["project"],
        start_date=date(2026, 6, first), end_date=date(2026, 6, last), type=type,
    )


def _doc(world, type, status, number, company=None, **fields):
    company = company or world["company"]
    chain = uuid.uuid4()
    party = world["customer"] if company is world["company"] else make_party(world["db"], company, name="Fremd AG", is_customer=True)
    row = Document(
        id=chain, chain_id=chain, company_id=company.id, type=type, status=status, number=number, language="de",
        currency="EUR", party_id=party.id, recipient={"name": party.name}, totals={"gross": "100.00"}, **fields,
    )
    world["db"].add(row)
    world["db"].commit()
    return row


# ─── Project days ───────────────────────────────────────────────────────────


def test_a_planner_sees_the_days_of_every_project_in_the_period(pg_client, world):
    block = _strip(world, 3, 4)
    second = make_project(world["db"], world["company"], name="Zweites", project_number="PRJ-2")
    _strip(world, 10, 10, project=second, type="prep")
    make_project_block(world["db"], world["company"], world["project"], start_date=date(2026, 8, 1), end_date=date(2026, 8, 1))  # outside
    body = _get(pg_client, world)
    assert _facts(body) == [
        ("2026-06-03", "day", "Spot Sommer", "shoot"),
        ("2026-06-04", "day", "Spot Sommer", "shoot"),
        ("2026-06-10", "day", "Zweites", "prep"),
    ]
    assert body["events"][0]["link"] == f"/projects/{world['project'].id}?tab=calendar&month=2026-06&strip={block.id}"
    assert body["events"][0]["project_id"] == str(world["project"].id)


def test_off_days_archived_projects_and_retired_days_are_left_out(pg_client, world):
    block = _strip(world, 3, 5)
    world["db"].query(ProjectDay).filter(ProjectDay.block_id == block.id, ProjectDay.date == date(2026, 6, 4)).update({"type": "off"})
    world["db"].query(ProjectDay).filter(ProjectDay.block_id == block.id, ProjectDay.date == date(2026, 6, 5)).update({"is_active": False})
    archived = make_project(world["db"], world["company"], name="Alt", project_number="PRJ-3", status="archived")
    _strip(world, 7, 7, project=archived)
    world["db"].commit()
    assert _facts(_get(pg_client, world)) == [("2026-06-03", "day", "Spot Sommer", "shoot")]


def test_one_project_can_be_chosen(pg_client, world):
    _strip(world, 3, 3)
    second = make_project(world["db"], world["company"], name="Zweites", project_number="PRJ-2")
    _strip(world, 4, 4, project=second)
    only = _get(pg_client, world, project_id=str(second.id))
    assert _facts(only) == [("2026-06-04", "day", "Zweites", "shoot")]


# ─── Crew see only their own days ───────────────────────────────────────────


def test_crew_see_only_their_own_booked_days_and_never_a_colleagues(pg_client, world):
    block = _strip(world, 3, 6)
    mia_user = _member(world, CompanyRole.staff, "cal-mia@example.com")
    bob_user = _member(world, CompanyRole.staff, "cal-bob@example.com")
    mia = make_party(world["db"], world["company"], type="person", name="Mia", is_crew=True)
    bob = make_party(world["db"], world["company"], type="person", name="Bob", is_crew=True)
    mia.user_id, bob.user_id = mia_user.id, bob_user.id
    world["db"].commit()
    make_crew_assignment(world["db"], world["company"], world["project"], block, mia, status="booked", dates=[date(2026, 6, 3), date(2026, 6, 4)])
    make_crew_assignment(world["db"], world["company"], world["project"], block, bob, status="booked", dates=[date(2026, 6, 6)])

    assert _facts(_get(pg_client, world, user=mia_user)) == [
        ("2026-06-03", "my_day", "Spot Sommer", "shoot"),
        ("2026-06-04", "my_day", "Spot Sommer", "shoot"),
    ]
    assert _facts(_get(pg_client, world, user=bob_user)) == [("2026-06-06", "my_day", "Spot Sommer", "shoot")]
    # Staff who are not linked to a crew contact see no days at all.
    assert _get(pg_client, world, user=_member(world, CompanyRole.staff, "cal-nobody@example.com"))["events"] == []


def test_a_planner_does_not_see_their_own_days_twice(pg_client, world):
    block = _strip(world, 3, 3)
    me = make_party(world["db"], world["company"], type="person", name="Boss", is_crew=True)
    me.user_id = world["owner"].id
    world["db"].commit()
    make_crew_assignment(world["db"], world["company"], world["project"], block, me, status="booked", dates=[date(2026, 6, 3)])
    assert _facts(_get(pg_client, world)) == [("2026-06-03", "day", "Spot Sommer", "shoot")]


# ─── Due dates ──────────────────────────────────────────────────────────────


def test_open_invoices_and_quotes_show_on_their_due_and_expiry_dates(pg_client, world):
    open_invoice = _doc(world, "invoice", "finalized", "AR-1", due_date=date(2026, 6, 15))
    paid = _doc(world, "invoice", "finalized", "AR-2", due_date=date(2026, 6, 16))
    world["db"].add(DocumentPayment(company_id=world["company"].id, document_id=paid.id, amount=Decimal("100.00"), paid_on=date(2026, 6, 1), method="bank_transfer"))
    _doc(world, "invoice", "draft", None, due_date=date(2026, 6, 17))
    _doc(world, "quote", "sent", "AN-1", valid_until=date(2026, 6, 20), sent_at=datetime.now(timezone.utc))
    _doc(world, "quote", "accepted", "AN-2", valid_until=date(2026, 6, 21))
    world["db"].commit()
    body = _get(pg_client, world)
    assert _facts(body) == [("2026-06-15", "invoice_due", "AR-1", None), ("2026-06-20", "quote_expires", "AN-1", None)]
    assert body["events"][0]["detail"] == "Kunde GmbH"
    assert body["events"][0]["link"] == f"/invoices/{open_invoice.id}"


def test_each_layer_can_be_switched_off(pg_client, world):
    _strip(world, 3, 3)
    _doc(world, "invoice", "finalized", "AR-1", due_date=date(2026, 6, 15))
    assert [e["kind"] for e in _get(pg_client, world)["events"]] == ["day", "invoice_due"]
    assert [e["kind"] for e in _get(pg_client, world, days="false")["events"]] == ["invoice_due"]
    assert [e["kind"] for e in _get(pg_client, world, due="false")["events"]] == ["day"]
    assert _get(pg_client, world, days="false", due="false")["events"] == []


def test_a_role_sees_only_the_due_dates_it_may_open(pg_client, world):
    _strip(world, 3, 3)
    _doc(world, "invoice", "finalized", "AR-1", due_date=date(2026, 6, 15))
    # The accountant reads documents but does not plan: dates yes, project days no.
    assert _facts(_get(pg_client, world, user=_member(world, CompanyRole.accountant))) == [("2026-06-15", "invoice_due", "AR-1", None)]
    assert _get(pg_client, world, user=_member(world, CompanyRole.tax_advisor))["events"] == []


# ─── Limits and scoping ─────────────────────────────────────────────────────


@pytest.mark.parametrize("start,end", [("2026-06-01", "2026-09-01"), ("2026-06-10", "2026-06-01")])
def test_a_period_that_is_too_long_or_backwards_is_refused_with_a_sentence(pg_client, world, start, end):
    body = _get(pg_client, world, expect=422, start=start, end=end)
    assert body["detail"] == "The calendar shows at most two months at a time. Choose a shorter period."


def test_another_companys_days_and_documents_never_show(pg_client, world):
    foreign_project = make_project(world["db"], world["other"], name="Fremdes", project_number="PRJ-9")
    make_project_block(world["db"], world["other"], foreign_project, start_date=date(2026, 6, 3), end_date=date(2026, 6, 3))
    _doc(world, "invoice", "finalized", "FREMD", company=world["other"], due_date=date(2026, 6, 15))
    assert _get(pg_client, world)["events"] == []
    assert _facts(_get(pg_client, world, company="other")) == [
        ("2026-06-03", "day", "Fremdes", "shoot"),
        ("2026-06-15", "invoice_due", "FREMD", None),
    ]
    foreign = _get(pg_client, world, expect=404, project_id=str(foreign_project.id))
    assert foreign == {"detail": "Not found"}


def test_a_person_outside_the_company_gets_404(pg_client, world):
    stranger = make_user(world["db"], "cal-stranger@example.com")
    world["db"].commit()
    _get(pg_client, world, user=stranger, expect=404)


# ─── The calendars (COMP1): company, people, equipment, mine ───────────────


def _role(world, name="Kameramann"):
    from .company_factories import make_item

    return make_item(world["db"], world["company"], sku="LAB-1", name_de=name, name_en=name, kind="labor")


def _crew(world, block, name, status="booked", dates=(date(2026, 6, 3),), role=None, company=None):
    company = company or world["company"]
    party = make_party(world["db"], company, type="person", name=name, is_crew=True)
    make_crew_assignment(world["db"], company, world["project"] if company is world["company"] else block.project, block, party, status=status, dates=dates, role=role)
    return party


def _gear(world, block, name="Alexa 35", quantity=2, status="booked", dates=(date(2026, 6, 3),)):
    from .company_factories import make_device, make_gear_booking

    device = make_device(world["db"], world["company"], name=name)
    return make_gear_booking(world["db"], world["company"], world["project"], block, device, quantity=quantity, status=status, dates=dates)


def _kinds(body):
    return sorted({e["kind"] for e in body["events"]})


def test_the_company_calendar_shows_days_crew_and_equipment_together(pg_client, world):
    block = _strip(world, 3, 4)
    _crew(world, block, "Mia", role=_role(world))
    _gear(world, block)
    body = _get(pg_client, world, calendar="company")
    assert _kinds(body) == ["crew_day", "day", "gear_day"]
    crew = next(e for e in body["events"] if e["kind"] == "crew_day")
    assert (crew["date"], crew["label"], crew["person"], crew["detail"], crew["status"]) == (
        "2026-06-03", "Spot Sommer", "Mia", "Kameramann", "booked",
    )
    gear = next(e for e in body["events"] if e["kind"] == "gear_day")
    assert (gear["date"], gear["label"], gear["detail"], gear["quantity"], gear["status"]) == (
        "2026-06-03", "Alexa 35", "Spot Sommer", 2, "booked",
    )


def test_the_people_calendar_shows_only_crew_and_the_equipment_calendar_only_gear(pg_client, world):
    block = _strip(world, 3, 3)
    _crew(world, block, "Mia")
    _gear(world, block)
    assert _kinds(_get(pg_client, world, calendar="people")) == ["crew_day"]
    assert _kinds(_get(pg_client, world, calendar="equipment")) == ["gear_day"]


def test_the_default_calendar_is_still_projects_and_due_dates(pg_client, world):
    block = _strip(world, 3, 3)
    _crew(world, block, "Mia")
    _gear(world, block)
    assert _kinds(_get(pg_client, world)) == ["day"]


def test_titles_hide_the_names_but_keep_the_roles(pg_client, world):
    block = _strip(world, 3, 3)
    _crew(world, block, "Mia", role=_role(world))
    event = _get(pg_client, world, calendar="people", names="false")["events"][0]
    assert event["person"] is None
    assert event["detail"] == "Kameramann"


def test_declined_and_cancelled_bookings_and_retired_days_are_left_out(pg_client, world):
    from apps.api.models.crew import CrewAssignmentDay
    from apps.api.models.gear import GearBookingDay

    block = _strip(world, 3, 3)
    _crew(world, block, "Absage", status="declined")
    _crew(world, block, "Storno", status="cancelled")
    kept = _crew(world, block, "Dabei", status="scheduled")
    retired = _gear(world, block, name="Retired day")
    cancelled = _gear(world, block, name="Cancelled", status="cancelled")
    world["db"].query(GearBookingDay).filter(GearBookingDay.booking_id == retired.id).update({"is_active": False})
    world["db"].commit()
    people = _get(pg_client, world, calendar="people")
    assert [(e["person"], e["status"]) for e in people["events"]] == [("Dabei", "scheduled")]
    assert kept is not None and cancelled is not None
    assert _get(pg_client, world, calendar="equipment")["events"] == []


def test_a_person_without_the_crew_list_gets_a_404_for_the_people_calendar(pg_client, world):
    block = _strip(world, 3, 3)
    _crew(world, block, "Mia")
    staff = _member(world, CompanyRole.staff, "cal-staff-people@example.com")
    _get(pg_client, world, user=staff, calendar="people", expect=404)
    tax_advisor = _member(world, CompanyRole.tax_advisor, "cal-tax-equipment@example.com")
    _get(pg_client, world, user=tax_advisor, calendar="equipment", expect=404)


def test_staff_see_no_colleague_on_the_company_calendar_but_do_see_equipment(pg_client, world):
    block = _strip(world, 3, 3)
    _crew(world, block, "Mia")
    _gear(world, block)
    staff = _member(world, CompanyRole.staff, "cal-staff-company@example.com")
    body = _get(pg_client, world, user=staff, calendar="company")
    assert _kinds(body) == ["gear_day"]
    assert "Mia" not in str(body)


def test_mine_shows_a_planners_own_booked_days_and_nothing_else(pg_client, world):
    block = _strip(world, 3, 4)
    me = make_party(world["db"], world["company"], type="person", name="Boss", is_crew=True)
    me.user_id = world["owner"].id
    world["db"].commit()
    make_crew_assignment(world["db"], world["company"], world["project"], block, me, status="booked", dates=[date(2026, 6, 4)])
    _crew(world, block, "Mia")
    _gear(world, block)
    assert _facts(_get(pg_client, world, calendar="mine")) == [("2026-06-04", "my_day", "Spot Sommer", "shoot")]


def test_another_companys_bookings_never_show_on_any_calendar(pg_client, world):
    from apps.api.tests.company_factories import make_device, make_gear_booking

    foreign_project = make_project(world["db"], world["other"], name="Fremdprojekt", project_number="PRJ-9")
    foreign_block = make_project_block(world["db"], world["other"], foreign_project, start_date=date(2026, 6, 3), end_date=date(2026, 6, 3))
    party = make_party(world["db"], world["other"], type="person", name="Fremd", is_crew=True)
    make_crew_assignment(world["db"], world["other"], foreign_project, foreign_block, party, status="booked", dates=[date(2026, 6, 3)])
    device = make_device(world["db"], world["other"], name="Fremdkamera")
    make_gear_booking(world["db"], world["other"], foreign_project, foreign_block, device, status="booked", dates=[date(2026, 6, 3)])
    for calendar in ("company", "people", "equipment", "projects", "mine"):
        assert _get(pg_client, world, calendar=calendar)["events"] == [], calendar
    # …and it shows, for the same person, on the calendar of the company it belongs to.
    assert _kinds(_get(pg_client, world, company="other", calendar="company")) == ["crew_day", "day", "gear_day"]


def test_one_project_limits_crew_and_equipment_too(pg_client, world):
    block = _strip(world, 3, 3)
    _crew(world, block, "Mia")
    second = make_project(world["db"], world["company"], name="Zweites", project_number="PRJ-2")
    assert _get(pg_client, world, calendar="company", project_id=str(second.id))["events"] == []


# ─── Where an entry leads ───────────────────────────────────────────────────


def test_every_entry_of_every_calendar_opens_a_page_that_exists(pg_client, world):
    block = _strip(world, 3, 4)
    me = make_party(world["db"], world["company"], type="person", name="Boss", is_crew=True)
    me.user_id = world["owner"].id
    world["db"].commit()
    make_crew_assignment(world["db"], world["company"], world["project"], block, me, status="booked", dates=[date(2026, 6, 4)])
    _gear(world, block)
    _doc(world, "invoice", "finalized", "RE-1", due_date=date(2026, 6, 10))
    _doc(world, "quote", "sent", "AN-1", valid_until=date(2026, 6, 11))

    seen = set()
    for calendar in ("company", "projects", "people", "equipment", "mine"):
        for event in _get(pg_client, world, calendar=calendar)["events"]:
            assert opens_a_page(event["link"]), (calendar, event["kind"], event["link"])
            seen.add(event["kind"])
            if event["kind"] in ("day", "crew_day", "gear_day"):
                month = event["date"][:7]
                assert event["link"] == f"/projects/{world['project'].id}?tab=calendar&month={month}&strip={block.id}"
    assert seen == {"day", "my_day", "crew_day", "gear_day", "invoice_due", "quote_expires"}
