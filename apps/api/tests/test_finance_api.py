"""The finance overview (FIN1). Real PostgreSQL.

What this file pins:

* **Revenue is paid invoices, net.** Open, partly paid and unpaid invoices are
  not revenue; a credit note against a paid invoice reduces it; the period
  filters on the date of the last payment.
* **The tabs agree.** Whatever is counted shows up as the same number on the
  Categories, Items, Customers and Projects tabs, and the item rows plus the
  "Adjustments and fees" row add up to the invoice's net to the cent.
* **Cost is cost entries.** Voided entries and commitments are not cost; an
  entry on no line, and a payee that is only a typed name, still appear.
* **Quotes are asked for.** Left out by default, a column of their own when
  on, never part of revenue, and only what is not yet invoiced.
* **Who sees it.** `reports.view` (owner, admin, accountant; the tax advisor
  only when the company switched advisor reports on) sees every project. A
  producer sees only the projects shared with that producer, one by one;
  staff and another company get 404 on every route, and a producer cannot
  read or change who a project is shared with.
* **Partly paid is flagged, not counted.** An invoice paid in full counts; one
  paid in part is counted nowhere and shown as partly paid.
* **Planned crew cost** is booked and scheduled days at the day rate, beside
  the cost entries and never added to them.

The invoices are made the way the invoice tests make them (budget → quote →
invoice → finalize → payment), so the numbers come from the real engine.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.api.models.company import CompanyRole
from apps.api.services import finance_service

from .company_factories import (
    make_crew_assignment,
    make_item,
    make_item_category,
    make_project_block,
)
from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    SERVICE_PERIOD,
    _credit,
    _fin,
    _finalized_quote,
    _inv_get,
    _invoice_from,
    _patch,
    _pay,
)
from .test_quotes_api import (  # noqa: F401
    _budget,
    _finalize,
    _h,
    _line,
    _post,
    _section,
    gotenberg_stub,
    s3,
    world,
)

from .test_quotes_q2 import _free, _pick

D = Decimal


@pytest.fixture
def catalogue(world):
    """Crew > Camera crew, and Equipment; items in each; one item with no category."""
    db, company = world["db"], world["company"]
    crew = make_item_category(db, company, name="Crew", kind="labor", position=10)
    camera_crew = make_item_category(db, company, name="Camera crew", kind="labor", parent=crew, position=10)
    gear = make_item_category(db, company, name="Equipment", kind="equipment_rental", position=20)
    return {
        "crew": crew,
        "camera_crew": camera_crew,
        "gear": gear,
        "dop": make_item(db, company, sku="DOP", name_en="DoP", name_de="DoP", kind="labor", category=camera_crew),
        "runner": make_item(db, company, sku="RUN", name_en="Runner", name_de="Runner", kind="labor", category=crew),
        "alexa": make_item(db, company, sku="ALX", name_en="Alexa 35", name_de="Alexa 35", kind="equipment_rental", category=gear),
        "loose": make_item(db, company, sku="LSE", name_en="Odd job", name_de="Odd job", kind="other", category=None),
    }


def _priced_budget(client, world, catalogue, name="Fin"):
    """DoP 1000, Runner 200, Alexa 600 (by item), one typed line 50, and a
    10 % surcharge on the whole budget so there is something that is not a line."""
    budget = _budget(client, world, name)
    section = _section(client, world, budget["id"], "Crew and gear")
    lines = {}
    for item, price in (("dop", "1000.00"), ("runner", "200.00"), ("alexa", "600.00")):
        lines[item] = _line(
            client, world, budget["id"], section["id"], item, item_id=str(catalogue[item].id),
            quantity="1", period_value="1", period_unit="flat", unit_price=price,
        )
    _line(
        client, world, budget["id"], section["id"], "Typed extra", kind="other",
        quantity="1", period_value="1", period_unit="flat", unit_price="50.00",
    )
    _post(
        client, world, f"/budgets/{budget['id']}/adjustments",
        {"label": "Rush surcharge", "type": "surcharge", "mode": "percent", "value": "10"},
    )
    budget["lines"] = lines
    return budget, section


def _paid_invoice(client, world, budget, *, paid_on="2026-06-20", party=None, pay=True):
    quote = _finalized_quote(client, world, budget, party=party)
    draft = _invoice_from(client, world, quote)
    _patch(client, world, draft["id"], SERVICE_PERIOD)
    invoice = _fin(client, world, draft["id"])
    gross = D(_inv_get(client, world, invoice["id"])["totals"]["gross"])
    if pay:
        _pay(client, world, invoice["id"], str(gross), paid_on=_day(paid_on))
    return quote, invoice


def _day(text):
    from datetime import date

    return date.fromisoformat(text)


def _finance(client, world, role="owner", expect=200, path="/finance", **params):
    params = {k.rstrip("_"): v for k, v in params.items()}
    response = client.get(path, headers=_h(world, role), params=params)
    assert response.status_code == expect, response.text
    return response.json()


def _row(body, label):
    found = [r for r in body["rows"] if r["label"] == label]
    assert len(found) == 1, f"expected one row {label!r}, got {[r['label'] for r in body['rows']]}"
    return found[0]


def _net(client, world, invoice):
    return D(_inv_get(client, world, invoice["id"])["totals"]["net"])


# ─── Revenue ────────────────────────────────────────────────────────────────


def test_a_paid_invoice_is_revenue_per_item_and_the_surcharge_is_its_own_row(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _, invoice = _paid_invoice(pg_client, world, budget)
    net = _net(pg_client, world, invoice)
    assert net == D("2035.00")  # 1850 of lines + a 10 % surcharge of 185

    body = _finance(pg_client, world, tab="items")
    assert D(body["revenue"]) == net
    assert D(_row(body, "DoP")["revenue"]) == D("1000.00")
    assert D(_row(body, "Runner")["revenue"]) == D("200.00")
    assert D(_row(body, "Alexa 35")["revenue"]) == D("600.00")
    assert D(_row(body, "Typed lines · other")["revenue"]) == D("50.00")
    assert D(_row(body, "Adjustments and fees")["revenue"]) == D("185.00")
    assert sum(D(r["revenue"]) for r in body["rows"]) == net


def test_every_tab_adds_up_to_the_same_revenue(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _, invoice = _paid_invoice(pg_client, world, budget)
    net = _net(pg_client, world, invoice)

    categories = _finance(pg_client, world, tab="categories")
    roots = [r for r in categories["rows"] if r["parent_key"] is None]
    assert sum(D(r["revenue"]) for r in roots) == net
    for tab in ("items", "customers", "projects"):
        body = _finance(pg_client, world, tab=tab)
        assert sum(D(r["revenue"]) for r in body["rows"]) == net, tab
        assert D(body["revenue"]) == net
    assert _row(_finance(pg_client, world, tab="customers"), "ORF Enterprise")["revenue"] == f"{net}"
    assert _row(_finance(pg_client, world, tab="projects"), "Spot Sommer 2026")["revenue"] == f"{net}"


def test_categories_come_parent_first_then_all_its_children_and_a_parent_holds_its_children(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget)
    body = _finance(pg_client, world, tab="categories")
    labels = [r["label"] for r in body["rows"]]
    # The seeded default categories are in the list too; what matters is that
    # a child follows its parent directly and the next parent comes after it.
    at = labels.index("Crew")
    assert labels[at + 1] == "Camera crew" and labels.index("Equipment") > at + 1
    assert [body["rows"][at]["depth"], body["rows"][at + 1]["depth"]] == [0, 1]
    # Crew = Runner (directly on it) + DoP (on its child).
    assert D(_row(body, "Crew")["revenue"]) == D("1200.00")
    assert D(_row(body, "Camera crew")["revenue"]) == D("1000.00")
    assert D(_row(body, "Equipment")["revenue"]) == D("600.00")
    assert D(_row(body, "No category")["revenue"]) == D("50.00")
    assert D(_row(body, "Adjustments and fees")["revenue"]) == D("185.00")


def test_a_line_picked_from_the_catalog_is_revenue_of_its_category(pg_client, world, catalogue, s3, gotenberg_stub):
    """Not only lines that came through a budget: the picker on the quote too."""
    quote = _free(pg_client, world, project=True)
    _pick(pg_client, world, quote["id"], [("item", catalogue["alexa"])])
    _finalize(pg_client, world, quote["id"])
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    invoice = _fin(pg_client, world, draft["id"])
    gross = _inv_get(pg_client, world, invoice["id"])["totals"]["gross"]
    _pay(pg_client, world, invoice["id"], gross, paid_on=_day("2026-06-20"))

    body = _finance(pg_client, world, tab="categories")
    assert D(_row(body, "Equipment")["revenue"]) == D("1200.00")
    assert D(_row(_finance(pg_client, world, tab="items"), "Alexa 35")["revenue"]) == D("1200.00")


def test_an_invoice_that_is_not_fully_paid_is_not_revenue(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget, pay=False)
    assert _finance(pg_client, world)["revenue"] == "0.00"

    budget2, _ = _priced_budget(pg_client, world, catalogue, name="Partly")
    _, partly = _paid_invoice(pg_client, world, budget2, pay=False)
    _pay(pg_client, world, partly["id"], "100.00")
    assert _finance(pg_client, world)["revenue"] == "0.00"

    _pay(pg_client, world, partly["id"], str(D(_inv_get(pg_client, world, partly["id"])["totals"]["gross"]) - D("100.00")))
    assert D(_finance(pg_client, world)["revenue"]) == _net(pg_client, world, partly)


def test_the_period_is_the_date_of_the_last_payment(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget, paid_on="2026-06-20")
    assert D(_finance(pg_client, world, from_="2026-06-01", to="2026-06-30")["revenue"]) == D("2035.00")
    assert _finance(pg_client, world, from_="2026-07-01", to="2026-07-31")["revenue"] == "0.00"
    assert _finance(pg_client, world, from_="2026-01-01", to="2026-06-19")["revenue"] == "0.00"
    assert D(_finance(pg_client, world, from_="2026-06-20", to="2026-06-20")["revenue"]) == D("2035.00")


def test_a_credit_note_reduces_the_revenue_of_a_paid_invoice(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _, invoice = _paid_invoice(pg_client, world, budget)
    credit = _credit(pg_client, world, invoice["id"])
    _fin(pg_client, world, credit["id"], kind="credit-notes")
    # Credited in full: the invoice is cancelled, so it is no revenue at all.
    assert _finance(pg_client, world)["revenue"] == "0.00"


# ─── Cost ───────────────────────────────────────────────────────────────────


def _cost(client, world, budget, section, amount, *, line=None, party=None, payee=None, day="2026-06-02"):
    body = {"section_id": section["id"], "amount": amount, "incurred_on": day}
    if line is not None:
        body["line_id"] = line["id"]
    if party is not None:
        body["party_id"] = str(party.id)
    if payee is not None:
        body["payee_text"] = payee
    response = client.post(f"/budgets/{budget['id']}/actuals", headers=_h(world), json=body)
    assert response.status_code == 201, response.text
    return response.json()["actual"]


def test_cost_entries_are_cost_by_item_category_and_payee(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, section = _priced_budget(pg_client, world, catalogue)
    dop = budget["lines"]["dop"]
    _cost(pg_client, world, budget, section, "400.00", line=dop, party=world["supplier"])
    _cost(pg_client, world, budget, section, "75.00", payee="Taxi Huber")
    voided = _cost(pg_client, world, budget, section, "999.00", line=dop, party=world["supplier"])
    assert pg_client.post(
        f"/budgets/{budget['id']}/actuals/{voided['id']}/void", headers=_h(world), json={"reason": "Entered twice"}
    ).status_code in (200, 201)

    body = _finance(pg_client, world, tab="items")
    assert D(body["cost"]) == D("475.00")
    assert D(_row(body, "DoP")["cost"]) == D("400.00")
    assert D(_row(body, "Cost not on a budget line")["cost"]) == D("75.00")
    assert D(_row(_finance(pg_client, world, tab="categories"), "Camera crew")["cost"]) == D("400.00")
    assert D(_row(_finance(pg_client, world, tab="categories"), "Crew")["cost"]) == D("400.00")

    people = _finance(pg_client, world, tab="people")
    assert D(_row(people, "Kamera Verleih")["cost"]) == D("400.00")
    taxi = _row(people, "Taxi Huber")
    assert D(taxi["cost"]) == D("75.00") and taxi["not_a_contact"] is True
    # A person has no revenue and so no margin percentage.
    assert _row(people, "Kamera Verleih")["margin_percent"] is None


def test_margin_is_revenue_minus_cost_and_a_cost_period_uses_the_day_it_arose(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, section = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget)
    _cost(pg_client, world, budget, section, "500.00", day="2026-06-05")
    _cost(pg_client, world, budget, section, "300.00", day="2026-08-05")
    june = _finance(pg_client, world, from_="2026-06-01", to="2026-06-30")
    assert D(june["revenue"]) == D("2035.00") and D(june["cost"]) == D("500.00")
    assert D(june["margin"]) == D("1535.00")
    assert D(june["margin_percent"]) == D("75.4")
    projects = _row(_finance(pg_client, world, tab="projects", from_="2026-06-01", to="2026-06-30"), "Spot Sommer 2026")
    assert D(projects["margin"]) == D("1535.00")


# ─── Quotes ─────────────────────────────────────────────────────────────────


def test_quotes_are_left_out_unless_asked_for_and_never_become_revenue(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _finalized_quote(pg_client, world, budget)

    plain = _finance(pg_client, world, tab="items")
    assert plain["quoted"] is None and all(r["quoted"] is None for r in plain["rows"])

    with_quotes = _finance(pg_client, world, tab="items", quotes="true")
    assert D(with_quotes["quoted"]) == D("2035.00")
    assert D(with_quotes["revenue"]) == D("0.00")
    assert D(_row(with_quotes, "DoP")["quoted"]) == D("1000.00")
    assert sum(D(r["quoted"]) for r in with_quotes["rows"]) == D("2035.00")


def test_a_quote_counts_only_what_is_not_invoiced_yet(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget)
    body = _finance(pg_client, world, tab="items", quotes="true")
    assert D(body["revenue"]) == D("2035.00")
    assert D(body["quoted"]) == D("0.00")


# ─── Who sees it ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("role", ["owner", "admin", "accountant"])
def test_owner_admin_and_accountant_may_read_finance(pg_client, world, role):
    _finance(pg_client, world, role=role)
    _finance(pg_client, world, role=role, path="/finance/detail", key="x", expect=404)


@pytest.mark.parametrize("role", ["staff", "tax_advisor"])
def test_staff_and_the_tax_advisor_get_404(pg_client, world, role):
    _finance(pg_client, world, role=role, expect=404)
    _finance(pg_client, world, role=role, path="/finance/detail", key="x", expect=404)


def _share(client, world, user_ids, expect=200, role="owner"):
    response = client.put(
        f"/projects/{world['project']['id']}/finance-access", headers=_h(world, role), json={"user_ids": [str(u) for u in user_ids]}
    )
    assert response.status_code == expect, response.text
    return response.json()


def test_a_producer_sees_nothing_until_the_project_is_shared_with_that_producer(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, section = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget)
    _cost(pg_client, world, budget, section, "75.00", payee="Taxi Huber")
    producer = world["people"]["producer"]

    before = _finance(pg_client, world, role="producer", tab="projects")
    assert before["limited"] is True
    assert before["revenue"] == "0.00" and before["cost"] == "0.00" and before["rows"] == []
    _finance(pg_client, world, role="producer", expect=404, project_id=world["project"]["id"])
    _finance(pg_client, world, role="producer", path="/finance/detail", expect=404, tab="projects", key=world["project"]["id"])

    shared = _share(pg_client, world, [producer.id])
    assert [(p["email"], p["shared"]) for p in shared["producers"]] == [(producer.email, True)]
    after = _finance(pg_client, world, role="producer", tab="projects")
    assert after["limited"] is True and D(after["revenue"]) == D("2035.00") and D(after["cost"]) == D("75.00")
    assert D(_row(after, "Spot Sommer 2026")["revenue"]) == D("2035.00")
    assert _finance(pg_client, world, role="producer", project_id=world["project"]["id"])["limited"] is True
    # The owner is not limited.
    assert _finance(pg_client, world)["limited"] is False

    _share(pg_client, world, [])
    assert _finance(pg_client, world, role="producer", tab="projects")["rows"] == []


def test_a_grant_is_for_one_producer_only(pg_client, world, catalogue, s3, gotenberg_stub):
    from apps.api.models.company import CompanyRole

    from .company_factories import grant, make_user

    db = world["db"]
    other = make_user(db, "second-producer@example.com")
    grant(db, world["company"], other, CompanyRole.producer)
    db.commit()
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget)
    _share(pg_client, world, [world["people"]["producer"].id])

    from .company_factories import auth_headers

    mine = pg_client.get("/finance", headers=_h(world, "producer"), params={"tab": "projects"}).json()
    theirs = pg_client.get("/finance", headers=auth_headers(other, world["company"]), params={"tab": "projects"}).json()
    assert D(mine["revenue"]) == D("2035.00")
    assert theirs["revenue"] == "0.00" and theirs["rows"] == []


def test_only_people_who_see_all_finances_can_read_or_change_who_may_see_a_project(pg_client, world):
    path = f"/projects/{world['project']['id']}/finance-access"
    for role in ("producer", "staff", "tax_advisor"):
        assert pg_client.get(path, headers=_h(world, role)).status_code == 404
        _share(pg_client, world, [world["people"]["producer"].id], expect=404, role=role)
    for role in ("owner", "admin", "accountant"):
        assert pg_client.get(path, headers=_h(world, role)).status_code == 200
    # Another company cannot name this project.
    assert pg_client.get(path, headers=_h(world, "stranger")).status_code == 404
    _share(pg_client, world, [world["people"]["producer"].id], expect=404, role="stranger")


def test_only_producers_of_the_company_can_be_given_a_project_and_it_is_audited(pg_client, world):
    from apps.api.models.audit import AuditEvent

    detail = _share(pg_client, world, [world["people"]["staff"].id], expect=422)["detail"]
    assert "producers" in detail
    assert _share(pg_client, world, [world["stranger"].id], expect=422)
    _share(pg_client, world, [world["people"]["producer"].id])
    _share(pg_client, world, [world["people"]["producer"].id])  # the same list again changes nothing
    world["db"].expire_all()
    events = world["db"].query(AuditEvent).filter(AuditEvent.action == "project.finance_access_changed").all()
    assert len(events) == 1


# ─── Partly paid, planned crew cost ─────────────────────────────────────────


def test_an_invoice_paid_in_part_is_flagged_and_not_counted_until_it_is_paid_in_full(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _, invoice = _paid_invoice(pg_client, world, budget, pay=False)
    gross = D(_inv_get(pg_client, world, invoice["id"])["totals"]["gross"])
    _pay(pg_client, world, invoice["id"], "100.00", paid_on=_day("2026-06-20"))

    body = _finance(pg_client, world)
    assert body["revenue"] == "0.00"
    assert body["partly_paid"] == {"count": 1, "received": "100.00", "open": f"{gross - D('100.00')}"}

    _pay(pg_client, world, invoice["id"], str(gross - D("100.00")), paid_on=_day("2026-06-25"))
    body = _finance(pg_client, world)
    assert D(body["revenue"]) == D("2035.00") and body["partly_paid"] is None
    # An invoice nobody paid anything on is neither revenue nor "partly paid".
    budget2, _ = _priced_budget(pg_client, world, catalogue, name="Unpaid")
    _paid_invoice(pg_client, world, budget2, pay=False)
    assert _finance(pg_client, world)["partly_paid"] is None


def test_crew_still_to_be_paid_is_planned_from_days_and_day_rate_beside_the_cost_entries(pg_client, world, catalogue):
    from datetime import date

    db, company = world["db"], world["company"]
    from apps.api.models.project import Project

    project = db.get(Project, world["project"]["id"])
    block = make_project_block(db, company, project, start_date=date(2026, 7, 6), end_date=date(2026, 7, 10))
    booked = make_crew_assignment(
        db, company, project, block, world["supplier"], status="booked",
        dates=[date(2026, 7, 6), date(2026, 7, 7), date(2026, 7, 8)], role=catalogue["dop"],
    )
    booked.day_rate = D("500.00")
    declined = make_crew_assignment(db, company, project, block, world["orf"], status="declined", dates=[date(2026, 7, 6)], role=catalogue["dop"])
    declined.day_rate = D("900.00")
    no_rate = make_crew_assignment(db, company, project, block, world["berlin"], status="booked", dates=[date(2026, 7, 6)])
    db.commit()

    items = _finance(pg_client, world, tab="items")
    assert D(items["planned"]) == D("1500.00")
    assert D(_row(items, "DoP")["planned"]) == D("1500.00")
    assert items["cost"] == "0.00"  # planned is never cost
    assert D(_row(_finance(pg_client, world, tab="categories"), "Camera crew")["planned"]) == D("1500.00")
    people = _finance(pg_client, world, tab="people")
    assert D(_row(people, "Kamera Verleih")["planned"]) == D("1500.00")
    # Only the days inside the period count.
    two_days = _finance(pg_client, world, tab="items", from_="2026-07-07", to="2026-07-31")
    assert D(two_days["planned"]) == D("1000.00")
    assert _finance(pg_client, world, tab="items", from_="2026-08-01", to="2026-08-31")["planned"] is None
    detail = _finance(pg_client, world, path="/finance/detail", tab="people", key=str(world["supplier"].id))
    assert [(r["source"], r["amount"]) for r in detail["rows"]] == [("planned", "1500.00")]
    assert no_rate.id and declined.id


def test_the_tax_advisor_reads_finance_only_when_the_company_allows_reports(pg_client, world):
    world["company"].tax_advisor_reports = True
    world["db"].commit()
    _finance(pg_client, world, role="tax_advisor")


def test_another_company_sees_none_of_it_and_cannot_name_our_project(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget)
    for tab in ("categories", "items", "people", "customers", "projects"):
        body = _finance(pg_client, world, role="stranger", tab=tab)
        assert body["revenue"] == "0.00" and body["cost"] == "0.00"
        assert body["rows"] == [] or all(D(r["revenue"]) == 0 and D(r["cost"]) == 0 for r in body["rows"])
    _finance(pg_client, world, role="stranger", expect=404, project_id=world["project"]["id"])
    _finance(pg_client, world, role="stranger", path="/finance/detail", expect=404, key=str(catalogue["dop"].id), tab="items")


# ─── The rest of the request ────────────────────────────────────────────────


def test_a_period_that_ends_before_it_starts_is_refused_in_words(pg_client, world):
    body = _finance(pg_client, world, from_="2026-07-01", to="2026-06-01", expect=422)
    assert "period" in body["detail"].lower()


def test_one_currency_at_a_time(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, _ = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget)
    body = _finance(pg_client, world)
    assert body["currency"] == "EUR" and body["currencies"] == ["EUR"]
    chf = _finance(pg_client, world, currency="CHF")
    assert chf["currency"] == "CHF" and chf["revenue"] == "0.00"


def test_the_detail_lists_what_is_behind_a_row(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, section = _priced_budget(pg_client, world, catalogue)
    _, invoice = _paid_invoice(pg_client, world, budget)
    _cost(pg_client, world, budget, section, "75.00", payee="Taxi Huber")
    number = _inv_get(pg_client, world, invoice["id"])["number"]

    detail = _finance(pg_client, world, path="/finance/detail", tab="items", key=str(catalogue["dop"].id))
    assert detail["label"] == "DoP"
    assert [(r["source"], r["amount"], r["number"]) for r in detail["rows"]] == [("invoice", "1000.00", number)]

    crew = _finance(pg_client, world, path="/finance/detail", tab="categories", key=str(catalogue["crew"].id))
    assert sorted(r["label"] for r in crew["rows"]) == ["dop", "runner"]

    people = _finance(pg_client, world, tab="people")
    taxi = _row(people, "Taxi Huber")
    detail = _finance(pg_client, world, path="/finance/detail", tab="people", key=taxi["key"])
    assert [(r["source"], r["amount"]) for r in detail["rows"]] == [("cost", "75.00")]
    _finance(pg_client, world, path="/finance/detail", tab="items", key="nothing-here", expect=404)


def test_part_invoices_of_a_plan_add_up_to_the_quote_on_every_tab(pg_client, world, catalogue, s3, gotenberg_stub):
    """Two paid invoices of a 50/50 plan: each line is scaled by the share its
    invoice bills, the adjustments row takes the rest, and nothing is lost to
    rounding."""
    from .test_billing_plans_api import HALF_AND_FINAL, _issue, _make, _plan

    budget, _ = _priced_budget(pg_client, world, catalogue)
    quote = _finalized_quote(pg_client, world, budget)
    plan = _plan(pg_client, world, quote, HALF_AND_FINAL)
    invoices = [_issue(pg_client, world, _make(pg_client, world, quote, item)) for item in plan["items"]]
    _pay(pg_client, world, invoices[0]["id"], invoices[0]["totals"]["gross"], paid_on=_day("2026-06-20"))
    _pay(pg_client, world, invoices[1]["id"], invoices[1]["totals"]["gross"], paid_on=_day("2026-07-10"))
    assert D(invoices[0]["totals"]["net"]) + D(invoices[1]["totals"]["net"]) == D("2035.00")

    items = _finance(pg_client, world, tab="items")
    assert D(items["revenue"]) == D("2035.00")
    assert sum(D(r["revenue"]) for r in items["rows"]) == D("2035.00")
    assert D(_row(items, "DoP")["revenue"]) == D("1000.00")
    assert D(_row(items, "Adjustments and fees")["revenue"]) == D("185.00")
    assert sum(D(r["revenue"]) for r in _finance(pg_client, world, tab="projects")["rows"]) == D("2035.00")

    # Paid in June: only the first invoice, which bills half the service, so
    # every line is halved and the adjustments row is half of its 185 too.
    june = _finance(pg_client, world, tab="items", from_="2026-06-01", to="2026-06-30")
    half = D(invoices[0]["totals"]["net"])
    assert D(june["revenue"]) == half
    assert sum(D(r["revenue"]) for r in june["rows"]) == half
    assert D(_row(june, "DoP")["revenue"]) == (D("1000.00") * half / D("2035.00")).quantize(D("0.01"))


# ─── Money flow ─────────────────────────────────────────────────────────────


def _parts(body, side):
    return {(p["kind"], p["label"]): D(p["amount"]) for p in body["flow"][side]}


def test_the_money_flow_has_two_sides_that_add_up_to_the_same_total(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, section = _priced_budget(pg_client, world, catalogue)
    _paid_invoice(pg_client, world, budget)  # 2035 net: 1850 of lines, 185 surcharge
    _cost(pg_client, world, budget, section, "400.00", line=budget["lines"]["dop"])
    _cost(pg_client, world, budget, section, "75.00", payee="Taxi Huber")

    body = _finance(pg_client, world, tab="people")  # the flow is the same on every tab
    assert body["flow"] == _finance(pg_client, world, tab="categories")["flow"]
    sources, uses = _parts(body, "sources"), _parts(body, "uses")
    # Top-level categories only: "Camera crew" is inside "Crew".
    assert ("revenue", "Crew") in sources and ("revenue", "Camera crew") not in sources
    assert sources[("revenue", "Adjustments and fees")] == D("185.00")
    assert uses[("cost", "Crew")] == D("400.00")
    assert uses[("cost", "No category")] == D("75.00")
    assert uses[("profit", "")] == D("1560.00")
    assert sum(sources.values()) == sum(uses.values()) == D(body["flow"]["total"]) == D("2035.00")
    assert abs(sum(D(p["share"]) for p in body["flow"]["uses"]) - D("100")) <= D("0.05")


def test_a_loss_stands_on_the_source_side(pg_client, world, catalogue, s3, gotenberg_stub):
    budget, section = _priced_budget(pg_client, world, catalogue)
    _cost(pg_client, world, budget, section, "300.00", line=budget["lines"]["dop"])
    body = _finance(pg_client, world)
    assert _parts(body, "sources") == {("loss", ""): D("300.00")}
    assert _parts(body, "uses") == {("cost", "Crew"): D("300.00")}


def test_there_is_no_money_flow_without_money(pg_client, world):
    assert _finance(pg_client, world)["flow"] is None


def test_the_smallest_parts_of_a_crowded_side_become_one():
    parts = [finance_service.FlowPart("cost", str(i), f"C{i}", D(i)) for i in range(1, 13)]
    shown = finance_service._largest(parts)
    assert len(shown) == finance_service.FLOW_PARTS
    assert [p.amount for p in shown[:2]] == [D(12), D(11)]
    assert shown[-1].kind == "other" and shown[-1].amount == D(sum(range(1, 6)))
    assert sum(p.amount for p in shown) == sum(p.amount for p in parts)
