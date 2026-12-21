"""Sold, billed, margin and status per stop (budget vs actual, B1). Real PostgreSQL.

The point of this file, and what it does not replace:

  * **every new figure is read back from the API against numbers the test
    works out from the documents it made** (a finalized quote's net, a
    payment, an actual booked on the budget), not against another call of the
    same function.
  * **"verkauft" is the quote first; a locked budget no quote was made from
    counts at its price; a budget a quote was made from is not counted twice.**
  * **a margin is only ever built from parts the role may see.** A role
    without budget rights gets no margin, no cost and no "to bill" (the extras
    would be missing); the test reads what the wire carries, not what the
    screen hides.
  * **a stop with nothing sold has no margin, never a margin of 0 or a
    negative cost.**
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.api.models.project import BudgetSection

from .test_invoices_api import _credit, _fin, _final_invoice, _finalized_quote, _pay  # noqa: F401
from .test_project_stops_api import _dec, _figures, _move, _project, _stop  # noqa: F401
from .test_quotes_api import _factors_budget, _h, gotenberg_stub, s3, world  # noqa: F401


def _lock(client, world, budget_id):
    response = client.post(f"/budgets/{budget_id}/lock", headers=_h(world), json={})
    assert response.status_code == 200, response.text


def _extra(client, world, budget_id, price="500.00", cost="300.00", accept=True):
    response = client.post(
        f"/budgets/{budget_id}/extras",
        headers=_h(world),
        json={"description": "Second drone day", "unit_price": price, "unit_cost": cost, "note": "By phone."},
    )
    assert response.status_code == 201, response.text
    extra = response.json()
    if accept:
        done = client.post(f"/budgets/{budget_id}/extras/{extra['id']}/accept", headers=_h(world), json={})
        assert done.status_code == 200, done.text
    return extra


def _spend(client, world, pg_db, budget_id, amount):
    pg_db.expire_all()
    section = (
        pg_db.query(BudgetSection)
        .filter(BudgetSection.budget_id == budget_id, BudgetSection.is_extras.is_(False))
        .order_by(BudgetSection.created_at)
        .first()
    )
    response = client.post(
        f"/budgets/{budget_id}/actuals",
        headers=_h(world),
        json={"section_id": str(section.id), "amount": amount, "incurred_on": "2026-06-05"},
    )
    assert response.status_code == 201, response.text


def _spend_share_of_every_line(client, world, pg_db, budget_id, share):
    """Book `share` of each line's own cost estimate on that line. Booked on
    the line, the budget's own rule leaves forecast = max(estimate, spent),
    so spending 92 % everywhere is "watch" and not yet "over"."""
    from apps.api.models.project import BudgetLine

    lines = client.get(f"/budgets/{budget_id}/tracking", headers=_h(world)).json()["lines"]
    pg_db.expire_all()
    section_ids = [row.id for row in pg_db.query(BudgetSection).filter(BudgetSection.budget_id == budget_id).all()]
    for line in pg_db.query(BudgetLine).filter(BudgetLine.section_id.in_(section_ids)).all():
        estimate = _dec(lines.get(str(line.id), {}).get("estimate_cost", "0"))
        if estimate == 0:
            continue
        amount = (estimate * share).quantize(Decimal("0.01"))
        response = client.post(
            f"/budgets/{budget_id}/actuals",
            headers=_h(world),
            json={"section_id": str(line.section_id), "line_id": str(line.id), "amount": str(amount), "incurred_on": "2026-06-05"},
        )
        assert response.status_code == 201, response.text


def _tracked(client, world, budget_id):
    response = client.get(f"/budgets/{budget_id}/tracking", headers=_h(world))
    assert response.status_code == 200, response.text
    return response.json()["budget"]


def _stop_with_quote_and_budget(client, world):
    stop = _stop(client, world, "Stop 1")
    budget = _factors_budget(client, world)
    quote = _finalized_quote(client, world, budget)
    _move(client, world, "budget", [budget["id"]], to=stop["id"])
    _move(client, world, "document", [quote["id"]], to=stop["id"])
    return stop, budget, quote


def test_a_stop_with_nothing_sold_has_no_sold_figure_and_no_margin(pg_client, world):
    _stop(pg_client, world, "Stop 1")
    stop = _figures(pg_client, world)["stops"][0]
    assert stop["sold"]["source"] == "none"
    assert stop["sold"]["total_net"] is None
    assert stop["billed"]["to_bill_net"] is None
    assert stop["margin"] is None
    assert stop["status"]["level"] == "none"


def test_sold_is_the_stops_quote_and_the_margin_is_quote_minus_forecast_cost(pg_client, pg_db, world, s3, gotenberg_stub):
    stop, budget, quote = _stop_with_quote_and_budget(pg_client, world)
    mine = _figures(pg_client, world)["stops"][0]
    tracked = _tracked(pg_client, world, budget["id"])

    net = _dec(quote["totals"]["net"])
    assert mine["sold"]["source"] == "quotes"
    assert _dec(mine["sold"]["quoted_net"]) == net
    assert _dec(mine["sold"]["total_net"]) == net
    # Nothing invoiced: all of it is still to bill.
    assert _dec(mine["billed"]["to_bill_net"]) == net
    assert mine["billed"]["billed_above_sold"] is False
    forecast = net - _dec(tracked["efc"])
    assert _dec(mine["margin"]["forecast_net"]) == forecast
    assert _dec(mine["margin"]["forecast_percent"]) == (forecast / net * 100).quantize(Decimal("0.01"))


def test_accepted_extras_are_sold_on_top_of_the_quote_and_proposed_ones_are_not(pg_client, pg_db, world, s3, gotenberg_stub):
    stop, budget, quote = _stop_with_quote_and_budget(pg_client, world)
    _extra(pg_client, world, budget["id"], price="500.00", accept=False)
    before = _figures(pg_client, world)["stops"][0]["sold"]
    assert _dec(before["extras_agreed_net"]) == 0
    _extra(pg_client, world, budget["id"], price="700.00", cost="400.00", accept=True)
    after = _figures(pg_client, world)["stops"][0]
    assert _dec(after["sold"]["extras_agreed_net"]) == _dec(after["budget"]["extras_accepted"]) > 0
    assert _dec(after["sold"]["total_net"]) == _dec(quote["totals"]["net"]) + _dec(after["sold"]["extras_agreed_net"])
    assert _dec(after["billed"]["to_bill_net"]) == _dec(after["sold"]["total_net"])


def test_a_locked_budget_nobody_made_a_quote_from_is_sold_at_its_price_once(pg_client, pg_db, world, s3, gotenberg_stub):
    stop = _stop(pg_client, world, "Stop 1")
    budget = _factors_budget(pg_client, world)
    _move(pg_client, world, "budget", [budget["id"]], to=stop["id"])

    unlocked = _figures(pg_client, world)["stops"][0]
    assert unlocked["sold"]["source"] == "none"

    _lock(pg_client, world, budget["id"])
    locked = _figures(pg_client, world)["stops"][0]
    assert locked["sold"]["source"] == "budget"
    assert _dec(locked["sold"]["from_budget_net"]) == _dec(locked["budget"]["baseline_net"]) > 0
    assert _dec(locked["sold"]["total_net"]) == _dec(locked["budget"]["baseline_net"])

    # A quote made from the same budget takes over: the price is counted once.
    quote = _finalized_quote(pg_client, world, budget)
    _move(pg_client, world, "document", [quote["id"]], to=stop["id"])
    both = _figures(pg_client, world)["stops"][0]
    assert both["sold"]["source"] == "quotes"
    assert _dec(both["sold"]["from_budget_net"]) == 0
    assert _dec(both["sold"]["total_net"]) == _dec(quote["totals"]["net"])


def test_billed_is_net_of_credit_notes_and_the_rest_is_still_to_bill(pg_client, pg_db, world, s3, gotenberg_stub):
    stop = _stop(pg_client, world, "Stop 1")
    quote = _finalized_quote(pg_client, world)
    invoice = _final_invoice(pg_client, world)
    for doc in (quote, invoice):
        _move(pg_client, world, "document", [doc["id"]], to=stop["id"])

    mine = _figures(pg_client, world)["stops"][0]
    sold = _dec(mine["sold"]["total_net"])
    invoiced = _dec(invoice["totals"]["net"])
    assert _dec(mine["billed"]["billed_net"]) == invoiced
    assert _dec(mine["billed"]["to_bill_net"]) == max(sold - invoiced, 0)

    draft = _credit(pg_client, world, invoice["id"])
    credit = _fin(pg_client, world, draft["id"], kind="credit-notes")
    after = _figures(pg_client, world)["stops"][0]
    assert _dec(after["billed"]["credited_net"]) == -_dec(credit["totals"]["net"]) != 0
    # A full credit note brings billed back to nothing and the whole quote back to "to bill".
    assert _dec(after["billed"]["billed_net"]) == 0
    assert _dec(after["billed"]["to_bill_net"]) == sold


def test_billed_above_the_quote_is_said_not_shown_as_a_negative(pg_client, pg_db, world, s3, gotenberg_stub):
    stop = _stop(pg_client, world, "Stop 1")
    invoice = _final_invoice(pg_client, world)
    quote = _finalized_quote(pg_client, world)
    _move(pg_client, world, "document", [invoice["id"], quote["id"]], to=stop["id"])
    mine = _figures(pg_client, world)["stops"][0]
    # Two builds of the same budget make the invoice as large as the quote; add a second
    # invoice to push billed past sold.
    second = _final_invoice(pg_client, world)
    _move(pg_client, world, "document", [second["id"]], to=stop["id"])
    mine = _figures(pg_client, world)["stops"][0]
    assert _dec(mine["billed"]["billed_net"]) > _dec(mine["sold"]["total_net"])
    assert mine["billed"]["billed_above_sold"] is True
    assert _dec(mine["billed"]["to_bill_net"]) == 0


def test_the_margin_so_far_is_billed_minus_spent(pg_client, pg_db, world, s3, gotenberg_stub):
    stop, budget, quote = _stop_with_quote_and_budget(pg_client, world)
    invoice = _final_invoice(pg_client, world)
    _move(pg_client, world, "document", [invoice["id"]], to=stop["id"])
    _spend(pg_client, world, pg_db, budget["id"], "1000.00")
    mine = _figures(pg_client, world)["stops"][0]
    billed = _dec(invoice["totals"]["net"])
    assert _dec(mine["margin"]["so_far_net"]) == billed - Decimal("1000.00")
    assert _dec(mine["budget"]["actual"]) == Decimal("1000.00")


def test_status_is_watch_at_ninety_percent_of_the_estimate_and_over_when_the_forecast_exceeds_it(
    pg_client, pg_db, world, s3, gotenberg_stub
):
    stop, budget, quote = _stop_with_quote_and_budget(pg_client, world)
    estimate = _dec(_tracked(pg_client, world, budget["id"])["estimate_cost"])
    assert _figures(pg_client, world)["stops"][0]["status"]["level"] == "ok"

    _spend_share_of_every_line(pg_client, world, pg_db, budget["id"], Decimal("0.92"))
    watch = _figures(pg_client, world)["stops"][0]["status"]
    assert watch["level"] == "watch"
    assert _dec(watch["spent_percent"]) >= 90

    _spend_share_of_every_line(pg_client, world, pg_db, budget["id"], Decimal("0.30"))
    over = _figures(pg_client, world)["stops"][0]["status"]
    assert over["level"] == "over"
    tracked = _tracked(pg_client, world, budget["id"])
    assert _dec(over["over_by"]) == _dec(tracked["efc"]) - estimate > 0


def test_the_project_total_adds_up_the_stops_and_the_project_level(pg_client, pg_db, world, s3, gotenberg_stub):
    stop, budget, quote = _stop_with_quote_and_budget(pg_client, world)
    outside = _finalized_quote(pg_client, world)
    figures = _figures(pg_client, world)
    total = figures["total"]["sold"]
    assert _dec(total["total_net"]) == _dec(quote["totals"]["net"]) + _dec(outside["totals"]["net"])
    assert _dec(figures["total"]["billed"]["to_bill_net"]) == _dec(total["total_net"])


@pytest.mark.parametrize("role", ["owner", "accountant"])
def test_a_role_with_every_right_gets_every_part(pg_client, pg_db, world, s3, gotenberg_stub, role):
    _stop_with_quote_and_budget(pg_client, world)
    mine = _figures(pg_client, world, role=role)["stops"][0]
    assert mine["sold"] is not None and mine["billed"] is not None and mine["margin"] is not None


def test_a_role_without_budget_rights_gets_no_cost_no_margin_and_no_to_bill(pg_client, pg_db, world, s3, gotenberg_stub, monkeypatch):
    """The extras are in the budget, so without it "to bill" would be wrong
    and the forecast margin has no cost to subtract. No stock role holds
    quotes without budgets, so the one permission is taken away at the lookup
    the service calls; the route, the service and the schema are all real."""
    from apps.api.middleware.company import Membership

    _stop_with_quote_and_budget(pg_client, world)
    real = Membership.can
    monkeypatch.setattr(Membership, "can", lambda self, permission: False if permission == "budgets.view" else real(self, permission))
    mine = _figures(pg_client, world)["stops"][0]
    assert mine["budget"] is None
    assert mine["margin"] is None
    assert mine["status"]["level"] == "none"
    assert mine["sold"]["extras_agreed_net"] is None
    assert mine["billed"]["to_bill_net"] is None
    # What the role may still see is there.
    assert mine["quotes"]["count"] == 1
    assert mine["sold"]["total_net"] is not None
