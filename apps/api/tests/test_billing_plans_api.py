"""Billing plans: advance, partial and final invoices (P3). Real PostgreSQL.

The world, the budgets and the helpers are Q1's and I1's. What is asserted
here is the thing a billing plan promises and a tax office checks:

* every invoice of a plan prints the quote's lines, and bills a **share** of
  the service (advance, partial) or **the balance after the earlier invoices**
  (final) — so that **the invoices add up to the quote to the cent, net and
  VAT, per tax rate**, for every kind of quote the suite builds (flat, factors,
  amount discounts, rounding traps);
* the chain: a milestone is made only after the earlier ones are finalized, a
  later invoice makes the earlier ones uncreditable until it is cancelled, and a
  draft can be discarded to free its milestone;
* the lines of a plan invoice are the quote's and fixed;
* the final invoice's PDF shows the deductions, with number and date.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from apps.api.models.audit import AuditEvent

from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    BUILDERS,
    SERVICE_PERIOD,
    _credit,
    _fin,
    _finalized_quote,
    _h,
    _inv_get,
    _patch,
    _pay,
    gotenberg_stub,
    s3,
    world,
)

HALF_AND_FINAL = [
    {"label": "Anzahlung 50 %", "kind": "advance", "percent": "50", "trigger": "on_acceptance"},
    {"label": "Schlussrechnung", "kind": "final", "percent": None, "trigger": "on_delivery"},
]
THREE_STEPS = [
    {"label": "Anzahlung 30 %", "kind": "advance", "percent": "30", "trigger": "on_acceptance"},
    {"label": "Teilrechnung 40 %", "kind": "partial", "percent": "40", "trigger": "manual"},
    {"label": "Schlussrechnung", "kind": "final", "percent": None, "trigger": "on_delivery"},
]


def _plan(client, world, quote, items=HALF_AND_FINAL, expect=200, role="owner"):
    response = client.put(f"/quotes/{quote['id']}/billing-plan", headers=_h(world, role), json={"items": items})
    assert response.status_code == expect, response.text
    return response.json()


def _get_plan(client, world, quote, expect=200, role="owner"):
    response = client.get(f"/quotes/{quote['id']}/billing-plan", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _make(client, world, quote, item, expect=201, role="owner"):
    response = client.post(
        f"/quotes/{quote['id']}/billing-plan/items/{item['id']}/invoice", headers=_h(world, role), json={}
    )
    assert response.status_code == expect, response.text
    return response.json()


def _issue(client, world, invoice):
    _patch(client, world, invoice["id"], SERVICE_PERIOD)
    return _fin(client, world, invoice["id"])


def _rows(totals):
    return {row["code"]: (Decimal(row["net"]), Decimal(row["vat"])) for row in totals["vat"]}


def _run_plan(client, world, quote, items):
    """Make and finalize every invoice of a plan, in order. Returns the invoices."""
    plan = _plan(client, world, quote, items)
    out = []
    for item in plan["items"]:
        out.append(_issue(client, world, _make(client, world, quote, item)))
    return out


@pytest.mark.parametrize("builder", list(BUILDERS))
@pytest.mark.parametrize("items", [HALF_AND_FINAL, THREE_STEPS], ids=["fifty-fifty", "three-steps"])
def test_the_invoices_of_a_plan_add_up_to_the_quote_to_the_cent_per_rate(pg_client, world, s3, gotenberg_stub, builder, items):
    quote = _finalized_quote(pg_client, world, BUILDERS[builder](pg_client, world))
    invoices = _run_plan(pg_client, world, quote, items)
    assert len(invoices) == len(items)
    whole = _rows(quote["totals"])
    summed: dict[str, list[Decimal]] = {}
    for invoice in invoices:
        for code, (net, vat) in _rows(invoice["totals"]).items():
            old = summed.setdefault(code, [Decimal("0"), Decimal("0")])
            old[0] += net
            old[1] += vat
    assert {code: tuple(v) for code, v in summed.items()} == whole
    assert sum(Decimal(i["totals"]["gross"]) for i in invoices) == Decimal(quote["totals"]["gross"])
    assert sum(Decimal(i["totals"]["net"]) for i in invoices) == Decimal(quote["totals"]["net"])
    # Every invoice prints the quote's lines at 100 %.
    for invoice in invoices:
        assert len(invoice["lines"]) == len(quote["lines"])
        assert invoice["totals"]["service_total"]["net"] == quote["totals"]["net"]
        assert invoice["totals"]["service_total"]["gross"] == quote["totals"]["gross"]
        assert invoice["source"]["number"] == quote["number"]


def test_an_advance_bills_its_share_and_the_final_deducts_it_with_number_and_date(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    advance, final = _run_plan(pg_client, world, quote, HALF_AND_FINAL)
    quote_net = Decimal(quote["totals"]["net"])
    assert Decimal(advance["totals"]["net"]) == (quote_net / 2).quantize(Decimal("0.01")) or abs(
        Decimal(advance["totals"]["net"]) - quote_net / 2
    ) <= Decimal("0.02")
    assert advance["totals"]["billing"]["kind"] == "advance" and advance["totals"]["billing"]["share"] == "50"
    block = final["totals"]["billing"]
    assert block["kind"] == "final"
    (deduction,) = block["deductions"]
    assert deduction["number"] == advance["number"] and deduction["date"] == advance["document_date"]
    assert sum(Decimal(r["net"]) for r in deduction["rows"]) == Decimal(advance["totals"]["net"])
    assert deduction["gross"] == advance["totals"]["gross"]
    assert advance["number"] != final["number"]
    # Both have their own numbers from the one invoice series, with no gap.
    assert int(final["number"].rsplit("-", 1)[1]) == int(advance["number"].rsplit("-", 1)[1]) + 1
    # What the customer owes is what the invoice bills; payments work against it.
    assert final["open"] == final["totals"]["gross"]
    paid = _pay(pg_client, world, final["id"], final["totals"]["gross"])
    assert paid["display_status"] == "paid"


def test_the_pdf_shows_the_whole_service_the_share_and_the_deductions(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    advance, final = _run_plan(pg_client, world, quote, HALF_AND_FINAL)
    for invoice, expected in ((advance, "Anzahlungsrechnung"), (final, "Schlussrechnung")):
        response = pg_client.get(f"/invoices/{invoice['id']}/preview", headers=_h(world))
        assert response.status_code == 200, response.text
        html = response.json()["html"]
        assert expected in html
        assert "Gesamtleistung" in html
        assert quote["number"] in html
    html = pg_client.get(f"/invoices/{final['id']}/preview", headers=_h(world)).json()["html"]
    assert "Abzüglich bisheriger Rechnungen" in html and advance["number"] in html and "Restbetrag" in html
    first = pg_client.get(f"/invoices/{advance['id']}/preview", headers=_h(world)).json()["html"]
    assert "Diese Rechnung (50 %)" in first and "Abzüglich" not in first


def test_a_draft_shows_the_share_and_the_lines_cannot_be_changed(pg_client, world, s3, gotenberg_stub):
    # The FIRST invoice of a plan is editable while it is a draft (P3b); the
    # lines of every later one are the baseline's and fixed.
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote, THREE_STEPS)
    _issue(pg_client, world, _make(pg_client, world, quote, plan["items"][0]))
    draft = _make(pg_client, world, quote, plan["items"][1])
    assert draft["status"] == "draft" and draft["plan_kind"] == "partial" and draft["can_discard"] is True
    assert draft["totals"]["billing"]["share"] == "40"
    assert draft["title"].endswith("Teilrechnung 40 %")
    assert draft["lines_locked_reason"] and draft["additions_open"] is False
    line = draft["lines"][0]
    for call in (
        lambda: pg_client.patch(f"/invoices/{draft['id']}/lines/{line['id']}", headers=_h(world), json={"quantity": "9"}),
        lambda: pg_client.post(f"/invoices/{draft['id']}/lines", headers=_h(world), json={"name": "Extra", "unit_price": "10"}),
        lambda: pg_client.post(f"/invoices/{draft['id']}/lines/{line['id']}/remove", headers=_h(world), json={}),
        lambda: pg_client.post(
            f"/invoices/{draft['id']}/adjustments", headers=_h(world),
            json={"label": "x", "type": "discount", "mode": "percent", "value": "5"},
        ),
        lambda: pg_client.post(f"/invoices/{draft['id']}/groups", headers=_h(world), json={"title": "x"}),
    ):
        response = call()
        assert response.status_code == 409, response.text
        assert "billing plan" in response.json()["detail"]
    # The header is still editable.
    assert _patch(pg_client, world, draft["id"], {"reference": "PO-77"})["reference"] == "PO-77"


def test_the_chain_comes_in_order_and_a_draft_can_be_discarded(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote, THREE_STEPS)
    first, second, last = plan["items"]
    assert first["blocked_reason"] is None
    assert "first" in _make(pg_client, world, quote, last, expect=409)["detail"]
    assert "first" in _make(pg_client, world, quote, second, expect=409)["detail"]
    draft = _make(pg_client, world, quote, first)
    assert "Already made" in _make(pg_client, world, quote, first, expect=409)["detail"]
    # The next one waits for the first to be finalized.
    assert "Finalize" in _make(pg_client, world, quote, second, expect=409)["detail"]
    shown = _get_plan(pg_client, world, quote)
    assert shown["items"][0]["invoice"]["id"] == draft["id"] and shown["replaceable"] is False
    # Discarding frees the milestone; the draft is gone from the lists.
    discarded = pg_client.post(f"/invoices/{draft['id']}/discard", headers=_h(world), json={})
    assert discarded.status_code == 200, discarded.text
    assert pg_client.get(f"/invoices/{draft['id']}", headers=_h(world)).status_code == 404
    assert _get_plan(pg_client, world, quote)["replaceable"] is True
    again = _make(pg_client, world, quote, first)
    assert again["id"] != draft["id"]
    # A finalized invoice that was sent is never discarded (one that never left is the owner's to delete, D292).
    done = _issue(pg_client, world, again)
    assert pg_client.post(f"/invoices/{done['id']}/mark-sent", headers=_h(world), json={"note": "Posted"}).status_code == 200
    assert pg_client.post(f"/invoices/{done['id']}/discard", headers=_h(world), json={}).status_code == 409
    assert pg_client.post(f"/invoices/{done['id']}/discard", headers=_h(world), json={}).json()["detail"].startswith("Invoice ")


def test_a_credit_note_waits_for_the_later_invoices_and_mirrors_the_share(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    advance, final = _run_plan(pg_client, world, quote, HALF_AND_FINAL)
    # The final invoice builds on the advance: the advance cannot be credited first.
    refused = pg_client.post(f"/invoices/{advance['id']}/credit-note", headers=_h(world), json={"reason": "Cancelled"})
    assert refused.status_code == 409, refused.text
    assert final["number"] in refused.json()["detail"] and "credit" in refused.json()["detail"].lower()
    assert _inv_get(pg_client, world, advance["id"])["credit_refusal"] == refused.json()["detail"]
    # Cancel the final first, then the advance can be credited, and its credit note is the advance's mirror.
    final_credit = _fin(pg_client, world, _credit(pg_client, world, final["id"], reason="Cancelled")["id"], kind="credit-notes")
    assert Decimal(final_credit["totals"]["gross"]) == -Decimal(final["totals"]["gross"])
    note = _credit(pg_client, world, advance["id"], reason="Cancelled")
    assert note["totals"]["billing"]["kind"] == "credit" and note["totals"]["billing"]["label"] == advance["number"]
    assert note["totals"]["net"] == str(-Decimal(advance["totals"]["net"]))
    assert note["totals"]["gross"] == str(-Decimal(advance["totals"]["gross"]))
    done = _fin(pg_client, world, note["id"], kind="credit-notes")
    assert _inv_get(pg_client, world, advance["id"])["display_status"] == "cancelled"
    assert done["number"].startswith("KR-")


def test_a_draft_invoice_of_a_later_milestone_also_holds_the_earlier_ones(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote)
    advance = _issue(pg_client, world, _make(pg_client, world, quote, plan["items"][0]))
    draft_final = _make(pg_client, world, quote, plan["items"][1])
    refused = pg_client.post(f"/invoices/{advance['id']}/credit-note", headers=_h(world), json={"reason": "x"})
    assert refused.status_code == 409 and "Discard that draft" in refused.json()["detail"]
    pg_client.post(f"/invoices/{draft_final['id']}/discard", headers=_h(world), json={})
    assert pg_client.post(f"/invoices/{advance['id']}/credit-note", headers=_h(world), json={"reason": "x"}).status_code == 201


def test_a_credited_advance_is_not_deducted(pg_client, world, s3, gotenberg_stub):
    """Cancel the advance (no later invoice yet), then make the final: it bills
    the whole service, because the advance no longer stands."""
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote)
    advance = _issue(pg_client, world, _make(pg_client, world, quote, plan["items"][0]))
    _fin(pg_client, world, _credit(pg_client, world, advance["id"], reason="Cancelled")["id"], kind="credit-notes")
    final = _make(pg_client, world, quote, plan["items"][1])
    assert final["totals"]["net"] == quote["totals"]["net"] and final["totals"]["gross"] == quote["totals"]["gross"]
    (deduction,) = final["totals"]["billing"]["deductions"]
    assert all(Decimal(r["net"]) == 0 and Decimal(r["vat"]) == 0 for r in deduction["rows"])


def test_plan_rules_each_name_what_to_change(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    bad = [
        ([], "at least two invoices"),
        ([HALF_AND_FINAL[1]], "at least two invoices"),
        ([HALF_AND_FINAL[0], {**HALF_AND_FINAL[0], "percent": "20"}], "must be the final"),
        ([{**HALF_AND_FINAL[0], "percent": "100"}, HALF_AND_FINAL[1]], "below 100"),
        ([{**HALF_AND_FINAL[0], "percent": "0"}, HALF_AND_FINAL[1]], "above 0"),
        ([{**HALF_AND_FINAL[0], "percent": "abc"}, HALF_AND_FINAL[1]], "not a number"),
        ([{**HALF_AND_FINAL[0], "percent": "60"}, {**HALF_AND_FINAL[0], "percent": "40"}, HALF_AND_FINAL[1]], "less than 100"),
        ([HALF_AND_FINAL[0], {**HALF_AND_FINAL[1], "kind": "advance", "percent": "10"}], "must be the final"),
        ([HALF_AND_FINAL[0], HALF_AND_FINAL[1], HALF_AND_FINAL[1]], "only the last one"),
        ([{**HALF_AND_FINAL[0], "label": " "}, HALF_AND_FINAL[1]], "needs a name"),
        ([{**HALF_AND_FINAL[0], "trigger": "date"}, HALF_AND_FINAL[1]], "no date is set"),
        ([{**HALF_AND_FINAL[0], "percent": "12.34567"}, HALF_AND_FINAL[1]], "more than four decimals"),
    ]
    for items, fragment in bad:
        response = pg_client.put(f"/quotes/{quote['id']}/billing-plan", headers=_h(world), json={"items": items})
        assert response.status_code in (400, 409, 422), (items, response.text)
        assert fragment in response.text, (items, response.text)
    assert _get_plan(pg_client, world, quote)["exists"] is False


def test_a_draft_quote_has_no_plan_and_a_quote_billed_in_one_invoice_cannot_get_one(pg_client, world, s3, gotenberg_stub):
    from .test_quotes_api import _create

    draft = _create(pg_client, world, BUILDERS["factors"](pg_client, world))
    response = pg_client.put(f"/quotes/{draft['id']}/billing-plan", headers=_h(world), json={"items": HALF_AND_FINAL})
    assert response.status_code == 409 and "still a draft" in response.json()["detail"]
    assert _get_plan(pg_client, world, draft)["refusal"]

    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    single = pg_client.post(f"/quotes/{quote['id']}/invoice", headers=_h(world), json={}).json()
    single = _issue(pg_client, world, single)
    response = pg_client.put(f"/quotes/{quote['id']}/billing-plan", headers=_h(world), json={"items": HALF_AND_FINAL})
    assert response.status_code == 409 and single["number"] in response.json()["detail"] and "twice" in response.json()["detail"]


def test_a_quote_with_a_plan_cannot_also_be_billed_in_one_invoice(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    _plan(pg_client, world, quote)
    response = pg_client.post(f"/quotes/{quote['id']}/invoice", headers=_h(world), json={})
    assert response.status_code == 409 and "billing plan" in response.json()["detail"]


def test_the_plan_is_replaced_only_while_no_invoice_exists_and_milestones_change_one_by_one(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote)
    again = _plan(pg_client, world, quote, THREE_STEPS)
    assert [i["label"] for i in again["items"]] == [i["label"] for i in THREE_STEPS] and again["id"] == plan["id"]
    first, second, last = again["items"]
    changed = pg_client.patch(
        f"/quotes/{quote['id']}/billing-plan/items/{second['id']}", headers=_h(world),
        json={"label": "Teilrechnung 50 %", "percent": "50"},
    )
    assert changed.status_code == 200 and changed.json()["items"][1]["percent"] == "50"
    over = pg_client.patch(f"/quotes/{quote['id']}/billing-plan/items/{second['id']}", headers=_h(world), json={"percent": "80"})
    assert over.status_code in (400, 409, 422) and "less than 100" in over.text
    no_share = pg_client.patch(f"/quotes/{quote['id']}/billing-plan/items/{last['id']}", headers=_h(world), json={"percent": "5"})
    assert no_share.status_code in (400, 409, 422) and "no share" in no_share.text
    _make(pg_client, world, quote, first)
    replaced = pg_client.put(f"/quotes/{quote['id']}/billing-plan", headers=_h(world), json={"items": HALF_AND_FINAL})
    assert replaced.status_code == 409 and "already exists" in replaced.json()["detail"]
    started = pg_client.patch(f"/quotes/{quote['id']}/billing-plan/items/{first['id']}", headers=_h(world), json={"label": "x"})
    assert started.status_code == 409 and "already has an invoice" in started.json()["detail"]
    # A later one can still change.
    assert pg_client.patch(
        f"/quotes/{quote['id']}/billing-plan/items/{last['id']}", headers=_h(world), json={"label": "Rest"}
    ).status_code == 200


def test_removing_a_plan_discards_drafts_and_is_refused_once_something_is_issued(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote)
    draft = _make(pg_client, world, quote, plan["items"][0])
    removed = pg_client.post(f"/quotes/{quote['id']}/billing-plan/remove", headers=_h(world), json={})
    assert removed.status_code == 200 and removed.json()["exists"] is False
    assert pg_client.get(f"/invoices/{draft['id']}", headers=_h(world)).status_code == 404

    plan = _plan(pg_client, world, quote)
    issued = _issue(pg_client, world, _make(pg_client, world, quote, plan["items"][0]))
    refused = pg_client.post(f"/quotes/{quote['id']}/billing-plan/remove", headers=_h(world), json={})
    assert refused.status_code == 409 and issued["number"] in refused.json()["detail"]


def test_the_plan_screen_shows_what_each_milestone_bills_before_it_exists(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    plan = _plan(pg_client, world, quote, THREE_STEPS)
    shown = [(i["net"], i["gross"]) for i in plan["items"]]
    assert all(n and g for n, g in shown)
    assert sum(Decimal(n) for n, _ in shown) == Decimal(quote["totals"]["net"])
    assert sum(Decimal(g) for _, g in shown) == Decimal(quote["totals"]["gross"])
    # The forecast is what the invoices then bill.
    made = [_issue(pg_client, world, _make(pg_client, world, quote, item)) for item in plan["items"]]
    assert [(m["totals"]["net"], m["totals"]["gross"]) for m in made] == shown


def test_a_milestone_with_a_date_gives_the_invoice_that_due_date(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    items = [{**HALF_AND_FINAL[0], "trigger": "date", "due_on": "2099-01-31"}, HALF_AND_FINAL[1]]
    plan = _plan(pg_client, world, quote, items)
    draft = _make(pg_client, world, quote, plan["items"][0])
    assert draft["due_date"] == "2099-01-31"


def test_audit_events_name_the_plan_the_invoice_and_the_discard(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote)
    draft = _make(pg_client, world, quote, plan["items"][0])
    pg_client.post(f"/invoices/{draft['id']}/discard", headers=_h(world), json={})
    world["db"].expire_all()
    actions = {a for (a,) in world["db"].query(AuditEvent.action).filter(
        AuditEvent.entity_id.in_([uuid.UUID(quote["id"]), uuid.UUID(draft["id"])])
    )}
    assert {"quote.billing_plan_saved", "invoice.created", "invoice.discarded"} <= actions


def test_another_company_and_a_reader_get_404_on_every_plan_route(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote)
    item = plan["items"][0]
    draft = _make(pg_client, world, quote, item)
    for role in ("stranger", "accountant"):
        calls = [
            pg_client.put(f"/quotes/{quote['id']}/billing-plan", headers=_h(world, role), json={"items": HALF_AND_FINAL}),
            pg_client.patch(f"/quotes/{quote['id']}/billing-plan/items/{plan['items'][1]['id']}", headers=_h(world, role), json={"label": "x"}),
            pg_client.post(f"/quotes/{quote['id']}/billing-plan/remove", headers=_h(world, role), json={}),
            pg_client.post(f"/quotes/{quote['id']}/billing-plan/items/{item['id']}/invoice", headers=_h(world, role), json={}),
            pg_client.post(f"/invoices/{draft['id']}/discard", headers=_h(world, role), json={}),
        ]
        assert [c.status_code for c in calls] == [404] * len(calls), (role, [c.text for c in calls])
    assert pg_client.get(f"/quotes/{quote['id']}/billing-plan", headers=_h(world, "stranger")).status_code == 404
    # Nothing was changed by any of it.
    assert _get_plan(pg_client, world, quote)["items"][0]["invoice"]["id"] == draft["id"]
