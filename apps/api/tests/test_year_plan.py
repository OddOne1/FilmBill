"""The company year plan (YP1).

Dates are worked out from today's, never written down: what is "still to come"
moves with the calendar."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from dateutil.relativedelta import relativedelta

from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyMembership
from apps.api.services import year_plan_service as yp

from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    SERVICE_PERIOD,
    _fin,
    _finalized_quote,
    _inv_get,
    _invoice_from,
    _patch,
    _pay,
)
from .test_quotes_api import (  # noqa: F401
    _budget,
    _h,
    _line,
    _post,
    _section,
    gotenberg_stub,
    s3,
    world,
)

D = Decimal
TODAY = date.today()
YEAR = TODAY.year
NEXT = YEAR + 1


def _plan(client, world, year=NEXT, role="owner", expect=200, **params):
    response = client.get("/year-plan", headers=_h(world, role), params={"year": year, **params})
    assert response.status_code == expect, response.text
    return response.json()


def _entry(client, world, label="Studio rent", amount="1000.00", frequency="monthly", direction="out",
           first=date(NEXT, 1, 1), expect=201, role="owner", **more):
    body = {
        "direction": direction, "label": label, "currency": "EUR", "amount": amount, "frequency": frequency,
        "first_month": first.isoformat(), **more,
    }
    response = client.post("/year-plan/entries", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _settings(client, world, year=NEXT, expect=204, role="owner", **more):
    body = {"year": year, "currency": "EUR", "starting_balance": "0", "include_sent_quotes": False, **more}
    response = client.put("/year-plan/settings", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text


def _cell(client, world, key, month, net, year=NEXT, gross=None, expect=204):
    body = {"year": year, "currency": "EUR", "row_key": key, "month": month, "net": net, "gross": gross}
    response = client.put("/year-plan/cells", headers=_h(world), json=body)
    assert response.status_code == expect, response.text


def _row(plan, kind, label=None):
    found = [r for r in plan["rows"] if r["kind"] == kind and (label is None or r["label"] == label)]
    assert len(found) == 1, f"expected one {kind} {label or ''} row, got {[(r['kind'], r['label']) for r in plan['rows']]}"
    return found[0]


def _months(row, basis="net") -> dict[int, Decimal]:
    return {c["month"]: D(c[basis]) for c in row["cells"] if D(c[basis]) != 0}


# ─── Typed rows and the balance ─────────────────────────────────────────────


def test_typed_rows_stand_in_the_months_they_are_due_and_the_balance_runs(pg_client, world):
    _entry(pg_client, world, "Studio rent", "1000.00", "monthly", tax_rate="20")
    _entry(pg_client, world, "Insurance", "300.00", "quarterly", first=date(NEXT, 2, 1))
    _entry(pg_client, world, "Licence", "500.00", "yearly", first=date(YEAR, 3, 1))
    _entry(pg_client, world, "Salaries", "2000.00", "salary14", extra_month_1=6, extra_month_2=11)
    _entry(pg_client, world, "Grant", "900.00", "once", direction="in", first=date(NEXT, 4, 15))
    _settings(pg_client, world, starting_balance="50000.00")

    plan = _plan(pg_client, world)
    assert _months(_row(plan, "entry", "Studio rent")) == {m: D("1000") for m in range(1, 13)}
    assert _months(_row(plan, "entry", "Studio rent"), "gross") == {m: D("1200") for m in range(1, 13)}
    assert _months(_row(plan, "entry", "Insurance")) == {m: D("300") for m in (2, 5, 8, 11)}
    assert _months(_row(plan, "entry", "Licence")) == {3: D("500")}
    salaries = _months(_row(plan, "entry", "Salaries"))
    assert salaries[6] == salaries[11] == D("4000") and salaries[1] == D("2000")
    assert D(_row(plan, "entry", "Salaries")["total_net"]) == D("28000")  # fourteen payments
    assert _months(_row(plan, "entry", "Grant")) == {4: D("900")}

    # January: rent 1000 and a salary 2000 leave 47000 of 50000.
    assert plan["balance"]["net"][0] == "47000.00"
    assert plan["result"]["net"][3] == "-2100.00"  # April: 900 in, 3000 out
    out = D(plan["total_out"]["total_net"])
    assert out == D("12000") + D("1200") + D("500") + D("28000")
    assert D(plan["balance"]["net"][11]) == D("50000") + D("900") - out
    # The view with taxes: only the rent has any.
    assert D(plan["balance"]["gross"][11]) == D(plan["balance"]["net"][11]) - D("2400")


def test_a_row_ends_with_its_last_month_and_a_removed_row_is_gone(pg_client, world):
    rent = _entry(pg_client, world, last_month=date(NEXT, 3, 1).isoformat())
    assert _months(_row(_plan(pg_client, world), "entry")) == {1: D("1000"), 2: D("1000"), 3: D("1000")}
    # Nothing left of it the year after, but it can still be edited.
    later = _plan(pg_client, world, year=NEXT + 1)
    assert [r for r in later["rows"] if r["kind"] == "entry"] == []
    assert [e["id"] for e in later["entries"]] == [rent["id"]]

    assert pg_client.delete(f"/year-plan/entries/{rent['id']}", headers=_h(world)).status_code == 204
    plan = _plan(pg_client, world)
    assert plan["entries"] == [] and plan["total_out"]["total_net"] == "0.00"
    actions = {a for (a,) in world["db"].query(AuditEvent.action).filter(AuditEvent.action.like("year_plan.%"))}
    assert actions == {"year_plan.entry_added", "year_plan.entry_removed"}


@pytest.mark.parametrize(
    "more,says",
    [
        ({"label": "  "}, "needs a name"),
        ({"amount": "0"}, "more than zero"),
        ({"last_month": date(YEAR, 1, 1).isoformat()}, "before the first"),
        ({"frequency": "salary14"}, "extra salaries"),
        ({"tax_rate": "120"}, "between 0 and 100"),
    ],
)
def test_a_typed_row_that_makes_no_sense_is_refused_in_words(pg_client, world, more, says):
    values = {"label": "Rent", "amount": "10.00", "frequency": "monthly", **more}
    response = _entry(pg_client, world, expect=422, **values)
    assert says in response["detail"]


# ─── Figures typed over ─────────────────────────────────────────────────────


def test_one_month_can_be_typed_over_and_brought_back(pg_client, world):
    rent = _entry(pg_client, world, tax_rate="10")
    key = f"entry:{rent['id']}"
    _cell(pg_client, world, key, 2, "1500.00")
    _cell(pg_client, world, key, 3, "0.00")

    row = _row(_plan(pg_client, world), "entry")
    february, march = row["cells"][1], row["cells"][2]
    assert (february["net"], february["gross"], february["edited"], february["auto_net"]) == (
        "1500.00", "1650.00", True, "1000.00",
    )
    assert march["net"] == "0.00" and march["edited"]
    assert D(row["total_net"]) == D("11500")

    _cell(pg_client, world, key, 2, None)
    february = _row(_plan(pg_client, world), "entry")["cells"][1]
    assert (february["net"], february["edited"]) == ("1000.00", False)

    # An automatic row can be typed over too, with or without a gross figure.
    _cell(pg_client, world, "invoices", 5, "200.00", gross="240.00")
    may = _row(_plan(pg_client, world), "invoices")["cells"][4]
    assert (may["net"], may["gross"], may["edited"]) == ("200.00", "240.00", True)
    _cell(pg_client, world, "nonsense", 5, "1.00", expect=404)


# ─── What fills itself ──────────────────────────────────────────────────────


def test_an_open_invoice_is_expected_and_a_payment_moves_it_to_what_was_paid(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    invoice = _fin(pg_client, world, draft["id"])
    totals = _inv_get(pg_client, world, invoice["id"])["totals"]
    net, gross = D(totals["net"]), D(totals["gross"])
    due = _inv_get(pg_client, world, invoice["id"]).get("due_date")
    # With no term printed, thirty days counts as one month (1 January: 1 February, not the 31st).
    expected = max(date.fromisoformat(due) if due else TODAY + relativedelta(months=1), TODAY)

    row = _row(_plan(pg_client, world, year=expected.year), "invoices")
    assert _months(row) == {expected.month: net}
    assert _months(row, "gross") == {expected.month: gross}
    # Billed in full, so the quote adds nothing beside it.
    assert _row(_plan(pg_client, world, year=expected.year), "accepted_quotes")["total_net"] == "0.00"

    _pay(pg_client, world, invoice["id"], str(gross), paid_on=TODAY)
    paid = _row(_plan(pg_client, world, year=YEAR), "invoices")
    assert _months(paid) == {TODAY.month: net}
    assert _months(paid, "gross") == {TODAY.month: gross}


def test_an_overdue_invoice_is_expected_now_not_in_the_month_it_was_due(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    invoice = _fin(pg_client, world, draft["id"])
    document = _inv_get(pg_client, world, invoice["id"])
    due = date.fromisoformat(document["due_date"]) if document.get("due_date") else TODAY + timedelta(days=30)
    membership = (
        world["db"].query(CompanyMembership)
        .filter(CompanyMembership.company_id == world["company"].id, CompanyMembership.role == "owner")
        .one()
    )

    # Read two months after it fell due: the money is still to come, so it
    # belongs to the month we are in then, and the due month shows nothing.
    later = yp.add_months(due, 2)
    plan = yp.build(world["db"], membership, year=later.year, today=later)
    row = next(r for r in plan.rows if r.key == "invoices")
    assert {m: c.net for m, c in enumerate(row.cells, 1) if c.net} == {later.month: D(document["totals"]["net"])}


def test_an_accepted_quote_counts_and_a_sent_one_only_when_switched_on(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    net = D(quote["net"])
    # The work was in June; the money cannot come before today.
    pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json=SERVICE_PERIOD)
    plan = _plan(pg_client, world, year=YEAR)
    assert _row(plan, "accepted_quotes")["total_net"] == "0.00"  # only finalized: not counted

    _post(pg_client, world, f"/quotes/{quote['id']}/mark-sent", expect=200)
    off = _plan(pg_client, world, year=YEAR)
    assert [r for r in off["rows"] if r["kind"] == "sent_quotes"] == []
    sent_year = YEAR if D(off["sent_net"]) else NEXT
    assert D(_plan(pg_client, world, year=sent_year)["sent_net"]) == net
    _settings(pg_client, world, year=sent_year, include_sent_quotes=True)
    assert D(_row(_plan(pg_client, world, year=sent_year), "sent_quotes")["total_net"]) == net

    _post(pg_client, world, f"/quotes/{quote['id']}/accept", {}, expect=200)
    accepted = _plan(pg_client, world, year=sent_year)
    assert D(_row(accepted, "accepted_quotes")["total_net"]) == net
    assert accepted["sent_net"] == "0.00"


def test_the_parts_of_a_billing_plan_add_up_to_the_quote_and_are_not_counted_twice(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    response = pg_client.put(
        f"/quotes/{quote['id']}/billing-plan", headers=_h(world),
        json={"items": [
            {"label": "Advance", "kind": "advance", "percent": "50", "trigger": "date", "due_on": f"{NEXT}-02-01"},
            {"label": "Final", "kind": "final", "percent": None, "trigger": "date", "due_on": f"{NEXT}-04-01"},
        ]},
    )
    assert response.status_code == 200, response.text
    _post(pg_client, world, f"/quotes/{quote['id']}/accept", {}, expect=200)
    plan = _plan(pg_client, world)
    parts = _months(_row(plan, "billing"))
    assert len(parts) == 2 and sum(parts.values()) == D(quote["net"])
    assert _row(plan, "accepted_quotes")["total_net"] == "0.00"


def test_a_repeat_invoice_stands_in_every_month_it_will_be_made(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    invoice = _fin(pg_client, world, draft["id"])
    net = D(_inv_get(pg_client, world, invoice["id"])["totals"]["net"])
    response = pg_client.post(
        f"/invoices/{invoice['id']}/recurring", headers=_h(world),
        json={"every_months": 1, "first_run": f"{NEXT}-01-01"},
    )
    assert response.status_code == 201, response.text
    plan = _plan(pg_client, world)
    # Money comes a month after each run: January stays empty and December's
    # run is paid in the year after.
    assert _months(_row(plan, "billing")) == {month: net for month in range(2, 13)}


def test_project_costs_are_what_was_paid_plus_what_the_budget_still_has_to_spend(pg_client, world):
    budget = _budget(pg_client, world)
    section = _section(pg_client, world, budget["id"], "Crew")
    line = _line(
        pg_client, world, budget["id"], section["id"], "Crew", quantity="1", period_value="1", period_unit="flat",
        unit_price="2000.00", unit_cost="1200.00",
    )
    _post(pg_client, world, f"/budgets/{budget['id']}/actuals",
          {"section_id": section["id"], "line_id": line["id"], "amount": "300.00", "incurred_on": TODAY.isoformat()})
    # Nothing is sold yet, so only what was spent counts.
    assert _months(_row(_plan(pg_client, world, year=YEAR), "project_costs")) == {TODAY.month: D("300")}

    _post(pg_client, world, f"/budgets/{budget['id']}/lock", expect=200)
    row = _row(_plan(pg_client, world, year=YEAR), "project_costs")
    # The project started long ago and has no end: the other 900 fall now.
    assert _months(row) == {TODAY.month: D("1200")}
    assert _months(row, "gross") == {TODAY.month: D("1200")}
    _settings(pg_client, world, year=YEAR, project_tax_rate="20")
    assert _months(_row(_plan(pg_client, world, year=YEAR), "project_costs"), "gross") == {TODAY.month: D("1440")}


def test_the_remaining_costs_are_spread_over_the_projects_months_to_the_cent():
    parts = yp._spread(D("100.00"), [date(NEXT, m, 1) for m in (1, 2, 3)])
    assert [v for _, v in parts] == [D("33.33"), D("33.33"), D("33.34")]


def test_the_current_month_says_where_today_is(pg_client, world):
    assert _plan(pg_client, world, year=YEAR)["current_month"] == TODAY.month
    assert _plan(pg_client, world, year=NEXT)["current_month"] == 0
    assert _plan(pg_client, world, year=YEAR - 1)["current_month"] == 13
    _plan(pg_client, world, year=1900, expect=422)


# ─── Who sees it ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("role", ["owner", "admin", "accountant"])
def test_owner_admin_and_accountant_may_read_and_change_the_plan(pg_client, world, role):
    _entry(pg_client, world, role=role)
    _plan(pg_client, world, role=role)


@pytest.mark.parametrize("role", ["producer", "staff", "tax_advisor"])
def test_nobody_else_gets_in(pg_client, world, role):
    world["company"].tax_advisor_reports = True
    world["db"].commit()
    _plan(pg_client, world, role=role, expect=404)
    _entry(pg_client, world, role=role, expect=404)
    _settings(pg_client, world, role=role, expect=404)


def test_another_company_sees_none_of_it_and_cannot_touch_our_rows(pg_client, world):
    rent = _entry(pg_client, world)
    _settings(pg_client, world, starting_balance="999.00")
    theirs = _plan(pg_client, world, role="stranger")
    assert theirs["entries"] == [] and theirs["starting_balance"] == "0.00" and theirs["total_out"]["total_net"] == "0.00"
    body = {
        "direction": "out", "label": "x", "currency": "EUR", "amount": "1.00", "frequency": "monthly",
        "first_month": f"{NEXT}-01-01",
    }
    path = f"/year-plan/entries/{rent['id']}"
    assert pg_client.put(path, headers=_h(world, "stranger"), json=body).status_code == 404
    assert pg_client.delete(path, headers=_h(world, "stranger")).status_code == 404
    cell = {"year": NEXT, "currency": "EUR", "row_key": f"entry:{rent['id']}", "month": 1, "net": "5.00"}
    assert pg_client.put("/year-plan/cells", headers=_h(world, "stranger"), json=cell).status_code == 404
    assert _plan(pg_client, world)["total_out"]["total_net"] == "12000.00"
