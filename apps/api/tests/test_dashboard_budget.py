"""The dashboard's budget overview (DASH4). Real PostgreSQL.

What this file pins:

* **One engine.** The overview's figures for a budget are compared with what
  `GET /budgets/{id}/tracking` returns for the same budget, not with numbers
  copied from a calculation: the two views must not disagree by a cent.
* **Which budgets.** The whole company shows open budgets of planning and
  active projects; one project shows all its active budgets; archived
  projects, closed and deactivated budgets stay out of the company view.
* **Per currency.** Totals are never added across currencies.
* **Who sees it.** People who may open budgets; staff and the tax advisor are
  refused, another company's project is a 404, and company isolation holds.
"""

from decimal import Decimal

import pytest

from apps.api.models.company import CompanyRole
from apps.api.models.project import Budget
from apps.api.models.site_settings import SiteSettings
from apps.api.services import catalog_service, number_series, tax_service

from .company_factories import (
    auth_headers,
    grant,
    make_company,
    make_project,
    make_superadmin,
    make_user,
)


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    other = make_company(pg_db, "Other Films GmbH", address_country="AT")
    owner = make_user(pg_db, "bo-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    grant(pg_db, other, owner, CompanyRole.owner)
    for each in (company, other):
        tax_service.seed_tax_configuration(pg_db, company=each)
        catalog_service.seed_catalog(pg_db, company=each)
        number_series.seed_number_series(pg_db, company_id=each.id)
    pg_db.commit()
    return {"db": pg_db, "company": company, "other": other, "owner": owner}


def _headers(world, user=None, company="company"):
    return auth_headers(user or world["owner"], world[company])


def _member(world, role):
    user = make_user(world["db"], f"bo-{role.value}@example.com")
    grant(world["db"], world["company"], user, role)
    world["db"].commit()
    return user


def _budget(client, world, project, *, name="Estimate", cost="1000.00", company="company"):
    """A budget with one line whose cost is exactly `cost`, made through the
    endpoints so the engine prices it the way it does everywhere else."""
    headers = _headers(world, company=company)
    budget = client.post(f"/projects/{project.id}/budgets", headers=headers, json={"name": name})
    assert budget.status_code == 201, budget.text
    budget = budget.json()
    section = client.post(f"/budgets/{budget['id']}/sections", headers=headers, json={"name": "Crew", "code": "1100"}).json()
    line = client.post(
        f"/budgets/{budget['id']}/lines",
        headers=headers,
        json={
            "section_id": section["id"],
            "description": "DoP",
            "quantity": "1",
            "period_value": "1",
            "period_unit": "flat",
            "factor": "1",
            "unit_price": "1500.00",
            "unit_cost": cost,
        },
    )
    assert line.status_code == 201, line.text
    return {"budget": budget, "section": section, "line": line.json()}


def _spend(client, world, made, amount, *, company="company"):
    response = client.post(
        f"/budgets/{made['budget']['id']}/actuals",
        headers=_headers(world, company=company),
        json={
            "section_id": made["section"]["id"],
            "line_id": made["line"]["id"],
            "amount": amount,
            "incurred_on": "2026-06-02",
        },
    )
    assert response.status_code == 201, response.text


def _overview(client, world, user=None, company="company", expect=200, **params):
    response = client.get("/dashboard/budget-overview", headers=_headers(world, user, company), params=params)
    assert response.status_code == expect, response.text
    return response.json()


def _tracking(client, world, budget_id):
    response = client.get(f"/budgets/{budget_id}/tracking", headers=_headers(world))
    assert response.status_code == 200, response.text
    return response.json()["budget"]


def _row(body, budget_id):
    found = [r for r in body["rows"] if r["budget_id"] == budget_id]
    assert len(found) == 1, f"expected one row for {budget_id}, got {found}"
    return found[0]


def test_a_budgets_figures_are_the_cost_views_own(pg_client, world):
    project = make_project(world["db"], world["company"], name="Spot Sommer")
    made = _budget(pg_client, world, project, cost="1000.00")
    _spend(pg_client, world, made, "400.00")

    row = _row(_overview(pg_client, world), made["budget"]["id"])
    tracked = _tracking(pg_client, world, made["budget"]["id"])

    for key in ("estimate_cost", "actual", "exposure", "efc", "variance", "price", "forecast_margin", "forecast_margin_percent"):
        if tracked[key] is None:
            assert row[key] is None, key
        else:
            assert Decimal(row[key]) == Decimal(tracked[key]), key
    assert row["over_budget"] is tracked["over_budget"]
    assert Decimal(row["actual"]) == Decimal("400.00")
    assert Decimal(row["actual_percent"]) == Decimal("40.00")
    assert row["project_name"] == "Spot Sommer"


def test_a_budget_over_its_estimate_is_listed_first(pg_client, world):
    project = make_project(world["db"], world["company"], name="Spot Sommer")
    fine = _budget(pg_client, world, project, name="Fine", cost="1000.00")
    over = _budget(pg_client, world, project, name="Over", cost="1000.00")
    _spend(pg_client, world, over, "1300.00")

    body = _overview(pg_client, world)

    assert [r["budget_id"] for r in body["rows"]] == [over["budget"]["id"], fine["budget"]["id"]]
    assert body["rows"][0]["over_budget"] is True
    assert body["rows"][1]["over_budget"] is False
    assert body["totals"][0]["over_budget"] == 1


def test_the_total_adds_the_budgets_of_one_currency(pg_client, world):
    project = make_project(world["db"], world["company"])
    a = _budget(pg_client, world, project, name="A", cost="1000.00")
    b = _budget(pg_client, world, project, name="B", cost="500.00")
    _spend(pg_client, world, a, "100.00")
    _spend(pg_client, world, b, "50.00")

    body = _overview(pg_client, world)

    assert len(body["totals"]) == 1
    total = body["totals"][0]
    assert total["budgets"] == 2
    assert Decimal(total["estimate_cost"]) == Decimal("1500.00")
    assert Decimal(total["actual"]) == Decimal("150.00")
    assert Decimal(total["actual_percent"]) == Decimal("10.00")


def test_totals_are_never_added_across_currencies(pg_client, world):
    project = make_project(world["db"], world["company"])
    euro = _budget(pg_client, world, project, name="Euro", cost="1000.00")
    swiss = _budget(pg_client, world, project, name="Swiss", cost="1000.00")
    row = world["db"].get(Budget, swiss["budget"]["id"])
    row.currency = "CHF"
    world["db"].commit()

    body = _overview(pg_client, world)

    currencies = sorted(t["currency"] for t in body["totals"])
    assert currencies == ["CHF", "EUR"]
    # Two budgets of 1 000 each, and no total of 2 000 anywhere.
    assert {Decimal(t["estimate_cost"]) for t in body["totals"]} == {Decimal("1000.00")}
    assert {r["budget_id"] for r in body["rows"]} == {euro["budget"]["id"], swiss["budget"]["id"]}


def test_the_company_view_shows_open_budgets_of_running_projects(pg_client, world):
    db = world["db"]
    active = make_project(db, world["company"], name="Active", project_number="P-1", status="active")
    planning = make_project(db, world["company"], name="Planning", project_number="P-2", status="planning")
    archived = make_project(db, world["company"], name="Archived", project_number="P-3", status="archived")
    shown = [_budget(pg_client, world, p, name=p.name) for p in (active, planning)]
    hidden_project = _budget(pg_client, world, archived, name="Archived")
    deactivated = _budget(pg_client, world, active, name="Deactivated")
    db.get(Budget, deactivated["budget"]["id"]).is_active = False
    closed = _budget(pg_client, world, active, name="Closed")
    from datetime import datetime, timezone

    db.get(Budget, closed["budget"]["id"]).closed_at = datetime.now(timezone.utc)
    db.commit()

    body = _overview(pg_client, world)

    assert {r["budget_id"] for r in body["rows"]} == {m["budget"]["id"] for m in shown}
    assert hidden_project["budget"]["id"] not in {r["budget_id"] for r in body["rows"]}


def test_one_project_shows_all_its_active_budgets_closed_ones_marked(pg_client, world):
    db = world["db"]
    project = make_project(db, world["company"], name="Spot", status="archived")
    other = make_project(db, world["company"], name="Elsewhere", project_number="P-2")
    open_one = _budget(pg_client, world, project, name="Open")
    closed = _budget(pg_client, world, project, name="Closed")
    _budget(pg_client, world, other, name="Not this project")
    from datetime import datetime, timezone

    db.get(Budget, closed["budget"]["id"]).closed_at = datetime.now(timezone.utc)
    db.commit()

    body = _overview(pg_client, world, project_id=str(project.id))

    assert {r["budget_id"] for r in body["rows"]} == {open_one["budget"]["id"], closed["budget"]["id"]}
    assert _row(body, closed["budget"]["id"])["closed"] is True
    assert _row(body, open_one["budget"]["id"])["closed"] is False


def test_staff_and_the_tax_advisor_get_not_found(pg_client, world):
    for role in (CompanyRole.staff, CompanyRole.tax_advisor):
        _overview(pg_client, world, user=_member(world, role), expect=404)


@pytest.mark.parametrize("role", [CompanyRole.admin, CompanyRole.accountant, CompanyRole.producer])
def test_people_who_may_open_budgets_see_the_overview(pg_client, world, role):
    project = make_project(world["db"], world["company"])
    made = _budget(pg_client, world, project)

    body = _overview(pg_client, world, user=_member(world, role))

    assert [r["budget_id"] for r in body["rows"]] == [made["budget"]["id"]]


def test_another_companys_project_is_a_404_and_its_budgets_never_show(pg_client, world):
    mine = make_project(world["db"], world["company"], name="Mine")
    theirs = make_project(world["db"], world["other"], name="Theirs", project_number="P-9")
    own = _budget(pg_client, world, mine)
    foreign = _budget(pg_client, world, theirs, company="other")

    body = _overview(pg_client, world)
    assert [r["budget_id"] for r in body["rows"]] == [own["budget"]["id"]]
    assert foreign["budget"]["id"] not in str(body)

    _overview(pg_client, world, project_id=str(theirs.id), expect=404)


def test_a_company_without_budgets_gets_an_empty_overview(pg_client, world):
    body = _overview(pg_client, world)

    assert body == {"totals": [], "rows": [], "truncated": False, "unavailable": 0}
