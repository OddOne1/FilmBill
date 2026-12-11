"""The to-dos on the dashboard (DASH2). Real PostgreSQL.

The rules are asserted against real rows the way they are stored: an invoice
that is past its due date and unpaid, a quote that expires in two days, a
booking nobody confirmed. Nothing here replaces the rule under test. What
is asserted:

* each kind appears when its rule says so, with the facts the sentence needs,
  and stops appearing when the cause is gone (a payment, a decision);
* a person sees only what their role may see (a producer sees no invoice, a
  crew member sees nothing), and never another company's;
* one project, or the whole company; a project of another company is a 404;
* hiding an item lasts a week, is the person's own, and comes back by itself
  or on request.
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from apps.api.models.company import CompanyRole
from apps.api.models.dashboard import DashboardSnooze
from apps.api.models.document import Document, DocumentPayment
from apps.api.models.site_settings import SiteSettings
from apps.api.services import dashboard_todos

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

TODAY = date.today()


def _day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    other = make_company(pg_db, "Other Films GmbH", address_country="AT")
    owner = make_user(pg_db, "todo-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    grant(pg_db, other, owner, CompanyRole.owner)
    customer = make_party(pg_db, company, name="Kunde GmbH", is_customer=True)
    project = make_project(pg_db, company, name="Spot Sommer")
    pg_db.commit()
    return {"db": pg_db, "company": company, "other": other, "owner": owner, "customer": customer, "project": project}


def _member(world, role):
    user = make_user(world["db"], f"todo-{role.value}@example.com")
    grant(world["db"], world["company"], user, role)
    world["db"].commit()
    return user


def _doc(world, type="invoice", status="finalized", number=None, gross="100.00", project=True, company=None, **fields):
    company = company or world["company"]
    chain = uuid.uuid4()
    party = world["customer"] if company is world["company"] else make_party(world["db"], company, name="Fremd AG", is_customer=True)
    row = Document(
        id=chain,
        chain_id=chain,
        company_id=company.id,
        type=type,
        status=status,
        number=None if status == "draft" else (number or f"X-{str(chain)[:6]}"),
        language="de",
        currency="EUR",
        party_id=party.id,
        recipient={"name": party.name},
        totals={"gross": gross},
        project_id=world["project"].id if project and company is world["company"] else None,
        **fields,
    )
    world["db"].add(row)
    world["db"].commit()
    return row


def _get(client, world, user=None, company="company", **params):
    response = client.get("/dashboard/todos", headers=auth_headers(user or world["owner"], world[company]), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _kinds(body):
    return sorted(item["kind"] for item in body["items"])


# ─── Invoices ───────────────────────────────────────────────────────────────


def test_an_unpaid_invoice_past_its_due_date_is_overdue_with_the_days(pg_client, world):
    doc = _doc(world, number="AR-1", due_date=_day(-5))
    item = _get(pg_client, world)["items"][0]
    assert item == {
        "key": f"invoice_overdue:{doc.id}",
        "kind": "invoice_overdue",
        "link": f"/invoices/{doc.id}",
        "subject": "AR-1",
        "detail": "Kunde GmbH",
        "days": 5,
        "project_id": str(world["project"].id),
        "project_name": "Spot Sommer",
        "doc_type": None,
    }


def test_a_payment_in_full_takes_the_invoice_off_the_list(pg_client, world):
    doc = _doc(world, due_date=_day(-5), gross="100.00")
    assert _kinds(_get(pg_client, world)) == ["invoice_overdue"]
    world["db"].add(
        DocumentPayment(company_id=world["company"].id, document_id=doc.id, amount=Decimal("100.00"), paid_on=_day(-1), method="bank_transfer")
    )
    world["db"].commit()
    assert _get(pg_client, world)["items"] == []


def test_an_invoice_due_within_a_week_is_due_soon_and_one_due_later_is_not(pg_client, world):
    _doc(world, number="SOON", due_date=_day(3))
    _doc(world, number="LATER", due_date=_day(20))
    _doc(world, number="NODUE")  # no due date: nothing to count against
    items = _get(pg_client, world)["items"]
    assert [(i["kind"], i["subject"], i["days"]) for i in items] == [("invoice_due_soon", "SOON", 3)]


def test_overdue_comes_before_due_soon_and_the_older_one_first(pg_client, world):
    _doc(world, number="SOON", due_date=_day(1))
    _doc(world, number="OLD", due_date=_day(-30))
    _doc(world, number="NEW", due_date=_day(-2))
    assert [i["subject"] for i in _get(pg_client, world)["items"]] == ["OLD", "NEW", "SOON"]


# ─── Quotes ─────────────────────────────────────────────────────────────────


def test_a_quote_that_expires_within_three_days_is_listed_and_a_decided_one_is_not(pg_client, world):
    _doc(world, type="quote", status="sent", number="AN-1", valid_until=_day(2), sent_at=datetime.now(timezone.utc))
    _doc(world, type="quote", status="accepted", number="AN-2", valid_until=_day(2))
    items = _get(pg_client, world)["items"]
    assert [(i["kind"], i["subject"], i["days"]) for i in items] == [("quote_expiring", "AN-1", 2)]


def test_a_quote_sent_a_week_ago_without_an_answer_is_unanswered(pg_client, world):
    _doc(world, type="quote", status="sent", number="AN-3", sent_at=datetime.now(timezone.utc) - timedelta(days=9))
    _doc(world, type="quote", status="sent", number="AN-4", sent_at=datetime.now(timezone.utc) - timedelta(days=2))
    items = _get(pg_client, world)["items"]
    assert [(i["kind"], i["subject"], i["days"]) for i in items] == [("quote_unanswered", "AN-3", 9)]


def test_a_withdrawn_or_superseded_quote_is_not_a_to_do(pg_client, world):
    sent = datetime.now(timezone.utc) - timedelta(days=9)
    _doc(world, type="quote", status="sent", number="AN-5", sent_at=sent, withdrawn_at=datetime.now(timezone.utc))
    _doc(world, type="quote", status="sent", number="AN-6", sent_at=sent, superseded_at=datetime.now(timezone.utc))
    assert _get(pg_client, world)["items"] == []


# ─── Drafts ─────────────────────────────────────────────────────────────────


def test_a_draft_untouched_for_a_week_is_listed_with_its_type(pg_client, world):
    old = _doc(world, type="quote", status="draft", title="Rohangebot")
    fresh = _doc(world, type="invoice", status="draft", title="Neu")
    world["db"].query(Document).filter(Document.id == old.id).update({"updated_at": datetime.now(timezone.utc) - timedelta(days=10)})
    world["db"].commit()
    items = _get(pg_client, world)["items"]
    assert [(i["kind"], i["doc_type"], i["subject"], i["days"]) for i in items] == [("draft_stale", "quote", "Rohangebot", 10)]
    assert items[0]["link"] == f"/quotes/{old.id}"
    assert fresh.id not in {uuid.UUID(i["key"].split(":")[1]) for i in items}


# ─── Crew ───────────────────────────────────────────────────────────────────


def _crew(world, status, first_in, name="Mia Berger"):
    block = make_project_block(world["db"], world["company"], world["project"], start_date=_day(first_in), end_date=_day(first_in + 2))
    person = make_party(world["db"], world["company"], type="person", name=name, is_crew=True)
    return make_crew_assignment(
        world["db"], world["company"], world["project"], block, person, status=status,
        dates=[_day(first_in), _day(first_in + 1)],
    )


def test_unconfirmed_and_declined_crew_are_listed_by_how_soon_the_shoot_is(pg_client, world):
    _crew(world, "scheduled", 5, "Mia Berger")
    _crew(world, "scheduled", 40, "Far Away")  # too far ahead to matter
    _crew(world, "booked", 3, "Booked Bob")  # confirmed: nothing to do
    _crew(world, "declined", 10, "Dana Declined")
    items = _get(pg_client, world)["items"]
    assert [(i["kind"], i["subject"], i["detail"], i["days"]) for i in items] == [
        ("crew_declined", "Dana Declined", "Spot Sommer", 10),
        ("crew_unconfirmed", "Mia Berger", "Spot Sommer", 5),
    ]


def test_a_shoot_that_has_started_is_no_longer_a_to_do(pg_client, world):
    _crew(world, "scheduled", -1)
    assert _get(pg_client, world)["items"] == []


# ─── Who sees what ──────────────────────────────────────────────────────────


def test_a_person_sees_only_the_kinds_their_role_may_open(pg_client, world):
    _doc(world, number="AR-9", due_date=_day(-5))
    _doc(world, type="quote", status="sent", number="AN-9", sent_at=datetime.now(timezone.utc) - timedelta(days=9))
    _crew(world, "scheduled", 5)

    assert _kinds(_get(pg_client, world)) == ["crew_unconfirmed", "invoice_overdue", "quote_unanswered"]
    # The accountant reads documents but does not plan crew.
    assert _kinds(_get(pg_client, world, user=_member(world, CompanyRole.accountant))) == ["invoice_overdue", "quote_unanswered"]
    assert _kinds(_get(pg_client, world, user=_member(world, CompanyRole.staff))) == []
    assert _kinds(_get(pg_client, world, user=_member(world, CompanyRole.tax_advisor))) == []


def test_another_companys_documents_never_show(pg_client, world):
    _doc(world, number="FREMD", due_date=_day(-5), company=world["other"])
    assert _get(pg_client, world)["items"] == []
    assert [i["subject"] for i in _get(pg_client, world, company="other")["items"]] == ["FREMD"]


def test_a_person_outside_the_company_gets_404(pg_client, world):
    stranger = make_user(world["db"], "todo-stranger@example.com")
    world["db"].commit()
    headers = auth_headers(stranger, world["company"])
    assert pg_client.get("/dashboard/todos", headers=headers).status_code == 404
    assert pg_client.post("/dashboard/todos/hide", headers=headers, json={"key": "invoice_overdue:x"}).status_code == 404
    assert pg_client.post("/dashboard/todos/show-hidden", headers=headers).status_code == 404


# ─── One project or the whole company ───────────────────────────────────────


def test_one_project_limits_the_list_to_that_project(pg_client, world):
    second = make_project(world["db"], world["company"], name="Zweites", project_number="PRJ-2026-002")
    world["db"].commit()
    _doc(world, number="IN-A", due_date=_day(-5))
    row = _doc(world, number="IN-B", due_date=_day(-5))
    world["db"].query(Document).filter(Document.id == row.id).update({"project_id": second.id})
    world["db"].commit()
    _doc(world, number="IN-C", due_date=_day(-5), project=False)

    assert sorted(i["subject"] for i in _get(pg_client, world)["items"]) == ["IN-A", "IN-B", "IN-C"]
    assert [i["subject"] for i in _get(pg_client, world, project_id=str(second.id))["items"]] == ["IN-B"]
    assert [i["subject"] for i in _get(pg_client, world, project_id=str(world["project"].id))["items"]] == ["IN-A"]


def test_a_project_of_another_company_or_one_that_does_not_exist_is_404(pg_client, world):
    foreign = make_project(world["db"], world["other"], name="Fremdes", project_number="PRJ-9")
    world["db"].commit()
    headers = auth_headers(world["owner"], world["company"])
    assert pg_client.get("/dashboard/todos", headers=headers, params={"project_id": str(foreign.id)}).status_code == 404
    assert pg_client.get("/dashboard/todos", headers=headers, params={"project_id": str(uuid.uuid4())}).status_code == 404


def test_a_project_setting_on_the_widget_is_checked_when_the_layout_is_saved(pg_client, world):
    headers = auth_headers(world["owner"], world["company"])
    foreign = make_project(world["db"], world["other"], name="Fremdes", project_number="PRJ-9")
    world["db"].commit()

    def save(project):
        return pg_client.put(
            "/dashboard", headers=headers,
            json={"widgets": [{"id": "a", "type": "todos", "size": "M", "settings": {"rows": 5, "project": project}}]},
        )

    assert save(str(world["project"].id)).status_code == 200
    assert save("all").status_code == 200
    refused = save(str(foreign.id))
    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("One widget points at a project you cannot see.")
    assert save("not-a-project").status_code == 422


# ─── Hide for a week ────────────────────────────────────────────────────────


def _hide(client, world, key, user=None):
    response = client.post("/dashboard/todos/hide", headers=auth_headers(user or world["owner"], world["company"]), json={"key": key})
    assert response.status_code == 204, response.text


def test_a_hidden_item_stays_away_for_a_week_then_returns(pg_client, world):
    doc = _doc(world, number="AR-H", due_date=_day(-5))
    key = _get(pg_client, world)["items"][0]["key"]
    _hide(pg_client, world, key)

    body = _get(pg_client, world)
    assert body["items"] == [] and body["hidden"] == 1
    row = world["db"].query(DashboardSnooze).one()
    assert row.until == _day(7) and row.item_key == key

    # A week later it is back, by itself.
    later = dashboard_todos.todos(world["db"], _membership(world), today=_day(8))
    assert [i.entity_id for i in later.items] == [doc.id] and later.hidden == 0


def _membership(world):
    from apps.api.middleware.company import Membership
    from apps.api.services.permissions import active_membership_in

    record = active_membership_in(world["db"], world["owner"], world["company"].id)
    return Membership(user=world["owner"], company=world["company"], record=record)


def test_hiding_is_the_persons_own(pg_client, world):
    _doc(world, number="AR-O", due_date=_day(-5))
    colleague = _member(world, CompanyRole.admin)
    key = _get(pg_client, world)["items"][0]["key"]
    _hide(pg_client, world, key)
    assert _get(pg_client, world)["items"] == []
    assert len(_get(pg_client, world, user=colleague)["items"]) == 1


def test_show_hidden_again_brings_everything_back_at_once(pg_client, world):
    _doc(world, number="AR-1", due_date=_day(-5))
    _doc(world, number="AR-2", due_date=_day(-6))
    for item in _get(pg_client, world)["items"]:
        _hide(pg_client, world, item["key"])
    assert _get(pg_client, world)["hidden"] == 2
    response = pg_client.post("/dashboard/todos/show-hidden", headers=auth_headers(world["owner"], world["company"]))
    assert response.status_code == 204
    body = _get(pg_client, world)
    assert len(body["items"]) == 2 and body["hidden"] == 0


def test_hiding_twice_keeps_one_row_and_renews_the_week(pg_client, world):
    _doc(world, number="AR-R", due_date=_day(-5))
    key = _get(pg_client, world)["items"][0]["key"]
    _hide(pg_client, world, key)
    world["db"].query(DashboardSnooze).update({"until": _day(1)})
    world["db"].commit()
    _hide(pg_client, world, key)
    row = world["db"].query(DashboardSnooze).one()
    assert row.until == _day(7)


def test_a_hidden_item_that_changes_kind_shows_again(pg_client, world):
    """Overdue and due soon are different items: hiding one does not hide the next."""
    doc = _doc(world, number="AR-K", due_date=_day(3))
    key = _get(pg_client, world)["items"][0]["key"]
    assert key == f"invoice_due_soon:{doc.id}"
    _hide(pg_client, world, key)
    world["db"].query(Document).filter(Document.id == doc.id).update({"due_date": _day(-1)})
    world["db"].commit()
    assert [i["kind"] for i in _get(pg_client, world)["items"]] == ["invoice_overdue"]
