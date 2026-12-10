"""Billing plans, second slice (P3b). Real PostgreSQL.

Three promises, each asserted on the thing itself:

* **A fixed amount instead of a percentage.** An advance can bill "5 000.00
  net". The invoices of the plan still add up to the quote to the cent, net
  and VAT per tax rate, for every kind of quote the suite builds.
* **Section B, "changes and additions".** The final invoice can carry extra
  lines; the earlier invoices, which bill a share of the baseline, cannot.
  Everything billed — baseline plus additions — is what the final invoice's
  deductions are taken from, so the invoices add up to quote + additions.
* **The first invoice's fixed block.** Editable while the first invoice is a
  draft; finalizing it locks that baseline, and every later invoice is made
  from the first invoice's lines, not the quote's.
"""

from __future__ import annotations

import random
from decimal import Decimal

import pytest

from apps.api.billing.calc import CalcError, TaxRefTotal, VatResult, billed_amount

from .test_billing_plans_api import (  # noqa: F401 — fixtures are used by name
    HALF_AND_FINAL,
    THREE_STEPS,
    _get_plan,
    _issue,
    _make,
    _plan,
    _rows,
    _run_plan,
)
from .test_invoices_api import (  # noqa: F401
    BUILDERS,
    SERVICE_PERIOD,
    _credit,
    _fin,
    _finalized_quote,
    _h,
    _inv_get,
    _patch,
    gotenberg_stub,
    s3,
    world,
)

CENT = Decimal("0.01")


def _part(quote, fraction="0.37") -> str:
    """A fixed net amount that is `fraction` of the quote's net, in cents."""
    return str((Decimal(quote["totals"]["net"]) * Decimal(fraction)).quantize(CENT))


def _amount_plan(amount="1000.00", trigger="on_acceptance"):
    return [
        {"label": "Anzahlung", "kind": "advance", "amount": amount, "trigger": trigger},
        {"label": "Schlussrechnung", "kind": "final", "trigger": "on_delivery"},
    ]


# ─── The engine: a fixed amount spread over the tax categories ──────────────


def _vat(nets: dict[str, str], rates: dict[str, str]) -> tuple[VatResult, dict[str, Decimal]]:
    r = {code: Decimal(rate) for code, rate in rates.items()}
    rows = []
    for code, net in nets.items():
        n = Decimal(net)
        vat = (n * r[code] / 100).quantize(CENT, rounding="ROUND_HALF_UP")
        rows.append(TaxRefTotal(tax_ref=code, net=n, rate=r[code], vat=vat, gross=n + vat))
    return (
        VatResult(
            by_tax_ref=tuple(rows), net=sum((x.net for x in rows), Decimal(0)),
            vat=sum((x.vat for x in rows), Decimal(0)), gross=sum((x.gross for x in rows), Decimal(0)),
        ),
        r,
    )


def test_a_fixed_amount_is_spread_over_the_tax_categories_to_the_cent():
    rng = random.Random(7)
    for _ in range(300):
        count = rng.randint(1, 4)
        codes = [f"C{i}" for i in range(count)]
        nets = {c: str(Decimal(rng.randint(1, 900_000)) / 100) for c in codes}
        rates = {c: str(rng.choice([0, 10, 13, 20])) for c in codes}
        vat, r = _vat(nets, rates)
        amount = (Decimal(rng.randint(1, int(vat.net * 100) - 1)) / 100).quantize(CENT)
        got = billed_amount(vat, amount, r)
        assert got.net == amount
        assert sum((row.net for row in got.by_tax_ref), Decimal(0)) == amount
        for row in got.by_tax_ref:
            assert 0 <= row.net <= Decimal(nets[row.tax_ref]) + CENT
            assert row.gross == row.net + row.vat


def test_a_fixed_amount_that_is_not_below_the_service_is_refused_with_a_sentence():
    vat, r = _vat({"A": "100.00"}, {"A": "20"})
    for bad in ("0", "-5", "100.00", "250.00", "10.005"):
        with pytest.raises(CalcError):
            billed_amount(vat, Decimal(bad), r)


# ─── Amounts in a plan ──────────────────────────────────────────────────────


@pytest.mark.parametrize("builder", list(BUILDERS))
def test_an_advance_of_a_fixed_amount_and_the_final_add_up_to_the_quote_to_the_cent(pg_client, world, s3, gotenberg_stub, builder):
    quote = _finalized_quote(pg_client, world, BUILDERS[builder](pg_client, world))
    amount = _part(quote, "0.3719")
    advance, final = _run_plan(pg_client, world, quote, _amount_plan(amount))
    assert advance["totals"]["net"] == amount
    assert advance["totals"]["billing"]["amount"] == amount and advance["totals"]["billing"]["share"] is None
    whole = _rows(quote["totals"])
    summed: dict[str, list[Decimal]] = {}
    for invoice in (advance, final):
        for code, (net, vat) in _rows(invoice["totals"]).items():
            old = summed.setdefault(code, [Decimal(0), Decimal(0)])
            old[0] += net
            old[1] += vat
    assert {code: tuple(v) for code, v in summed.items()} == whole
    assert Decimal(advance["totals"]["gross"]) + Decimal(final["totals"]["gross"]) == Decimal(quote["totals"]["gross"])


def test_amounts_and_percentages_can_share_a_plan(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    items = [
        {"label": "Anzahlung", "kind": "advance", "amount": _part(quote, "0.2"), "trigger": "manual"},
        {"label": "Teilrechnung 25 %", "kind": "partial", "percent": "25", "trigger": "manual"},
        {"label": "Schlussrechnung", "kind": "final", "trigger": "manual"},
    ]
    invoices = _run_plan(pg_client, world, quote, items)
    assert invoices[0]["totals"]["net"] == _part(quote, "0.2")
    assert invoices[1]["totals"]["billing"]["share"] == "25" and invoices[1]["totals"]["billing"]["amount"] is None
    assert sum(Decimal(i["totals"]["net"]) for i in invoices) == Decimal(quote["totals"]["net"])
    assert sum(Decimal(i["totals"]["gross"]) for i in invoices) == Decimal(quote["totals"]["gross"])


def test_a_plan_item_has_a_percentage_or_an_amount_never_both_and_never_too_much(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    net = Decimal(quote["totals"]["net"])
    both = [{"label": "A", "kind": "advance", "percent": "10", "amount": "100"}, {"label": "F", "kind": "final"}]
    assert "both a percentage and an amount" in _plan(pg_client, world, quote, both, expect=422)["detail"]
    final_amount = [{"label": "A", "kind": "advance", "percent": "10"}, {"label": "F", "kind": "final", "amount": "5"}]
    assert "final invoice" in _plan(pg_client, world, quote, final_amount, expect=422)["detail"]
    too_much = _amount_plan(str(net))
    assert "less than the service" in _plan(pg_client, world, quote, too_much, expect=422)["detail"]
    mixed = [
        {"label": "A", "kind": "advance", "percent": "60"},
        {"label": "B", "kind": "partial", "amount": str((net * Decimal("0.4")).quantize(CENT))},
        {"label": "F", "kind": "final"},
    ]
    assert "less than the service" in _plan(pg_client, world, quote, mixed, expect=422)["detail"]
    for bad, words in (("abc", "not a number"), ("0", "more than 0"), ("-3", "more than 0"), ("10.123", "two decimals")):
        detail = _plan(pg_client, world, quote, _amount_plan(bad), expect=422)["detail"]
        assert words in detail, detail


def test_changing_the_amount_of_an_item_replaces_its_percentage(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    plan = _plan(pg_client, world, quote)
    first = plan["items"][0]
    assert first["percent"] == "50" and first["amount"] is None
    changed = pg_client.patch(
        f"/quotes/{quote['id']}/billing-plan/items/{first['id']}", headers=_h(world), json={"amount": "500"}
    )
    assert changed.status_code == 200, changed.text
    item = changed.json()["items"][0]
    assert item["amount"] == "500.00" and item["percent"] is None and item["net"] == "500.00"
    back = pg_client.patch(
        f"/quotes/{quote['id']}/billing-plan/items/{first['id']}", headers=_h(world), json={"percent": "20"}
    )
    item = back.json()["items"][0]
    assert item["percent"] == "20" and item["amount"] is None


def test_the_pdf_of_a_fixed_amount_invoice_names_the_amount_and_not_a_percentage(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    advance, final = _run_plan(pg_client, world, quote, _amount_plan("1500.00"))
    html = pg_client.get(f"/invoices/{advance['id']}/preview", headers=_h(world)).json()["html"]
    assert "Diese Rechnung (€ 1.500,00 netto)" in html
    assert "Anzahlung: Teilbetrag € 1.500,00 netto der Gesamtleistung laut Angebot" in html
    # The final invoice deducts it, as for any advance.
    final_html = pg_client.get(f"/invoices/{final['id']}/preview", headers=_h(world)).json()["html"]
    assert "Abzüglich bisheriger Rechnungen" in final_html and advance["number"] in final_html


def test_a_credit_note_of_a_fixed_amount_advance_cancels_it_to_the_cent(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["rounding"](pg_client, world))
    amount = _part(quote, "0.4123")
    plan = _plan(pg_client, world, quote, _amount_plan(amount))
    advance = _issue(pg_client, world, _make(pg_client, world, quote, plan["items"][0]))
    note = _credit(pg_client, world, advance["id"])
    assert Decimal(note["totals"]["net"]) == -Decimal(amount)
    assert Decimal(note["totals"]["gross"]) == -Decimal(advance["totals"]["gross"])


# ─── Section B: changes and additions on the final invoice ──────────────────


def _final_draft(client, world, quote, items=HALF_AND_FINAL):
    plan = _plan(client, world, quote, items)
    drafts = []
    for item in plan["items"][:-1]:
        drafts.append(_issue(client, world, _make(client, world, quote, item)))
    return plan, drafts, _make(client, world, quote, plan["items"][-1])


def _start_additions(client, world, invoice, expect=200):
    response = client.post(f"/invoices/{invoice['id']}/additions", headers=_h(world), json={})
    assert response.status_code == expect, response.text
    return response.json()


def _add(client, world, invoice, group_id, name, quantity="1", price="100", expect=201, **more):
    """Add a line through the ordinary line route; returns the new line (or, for a
    refusal, the error body). The route answers with the whole document."""
    response = client.post(
        f"/invoices/{invoice['id']}/lines", headers=_h(world),
        json={"name": name, "quantity": quantity, "unit_price": price, "period_unit": "flat", "group_id": group_id, **more},
    )
    assert response.status_code == expect, response.text
    if expect != 201:
        return response.json()
    return next(l for l in response.json()["lines"] if l["name"] == name)


def _oracle_delta(client, world, builder, **line):
    """What one more line adds to the NET of a quote's service, found the
    ordinary way: an ordinary (no plan) invoice from an equal quote, the line
    added at the top level. The document-level discounts and surcharges of the
    quote apply to it, so this is not just quantity x price."""
    quote = _finalized_quote(client, world, BUILDERS[builder](client, world))
    draft = client.post(f"/quotes/{quote['id']}/invoice", headers=_h(world), json={}).json()
    before = Decimal(_inv_get(client, world, draft["id"])["totals"]["net"])
    _add(client, world, draft, None, line.pop("name"), **line)
    return Decimal(_inv_get(client, world, draft["id"])["totals"]["net"]) - before


@pytest.mark.parametrize("builder", list(BUILDERS))
def test_additions_on_the_final_invoice_are_billed_in_full_on_top_of_the_deducted_advance(pg_client, world, s3, gotenberg_stub, builder):
    quote = _finalized_quote(pg_client, world, BUILDERS[builder](pg_client, world))
    plan, (advance,), final = _final_draft(pg_client, world, quote)
    assert final["additions_open"] is True and final["additions_group_id"] is None
    started = _start_additions(pg_client, world, final)
    group = started["additions_group_id"]
    assert group and any(g["id"] == group and g["title"] == "Änderungen und Ergänzungen" for g in started["groups"])
    # Idempotent: a second call finds the same group.
    assert _start_additions(pg_client, world, final)["additions_group_id"] == group
    _add(pg_client, world, final, group, "Overtime day 3", quantity="2", price="150.50")
    after = _inv_get(pg_client, world, final["id"])
    # What the addition adds is what the ordinary path says it adds (document-level
    # discounts and surcharges of the quote apply to it as to any line).
    extra = _oracle_delta(pg_client, world, builder, name="Overtime day 3", quantity="2", price="150.50")
    assert extra > 0
    assert Decimal(after["totals"]["service_total"]["net"]) == Decimal(quote["totals"]["net"]) + extra
    done = _issue(pg_client, world, after)
    # Advance + final add up to the quote PLUS the addition, per rate to the cent.
    total_net = Decimal(advance["totals"]["net"]) + Decimal(done["totals"]["net"])
    assert total_net == Decimal(quote["totals"]["net"]) + extra
    assert Decimal(done["totals"]["billing"]["deductions"][0]["gross"]) == Decimal(advance["totals"]["gross"])
    # The quote itself is untouched.
    assert _inv_get(pg_client, world, quote["id"], kind="quotes")["totals"]["net"] == quote["totals"]["net"]


def test_a_negative_correction_in_section_b_lowers_the_balance(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    _, (advance,), final = _final_draft(pg_client, world, quote)
    group = _start_additions(pg_client, world, final)["additions_group_id"]
    line = _add(pg_client, world, final, group, "Day dropped", quantity="-1", price="400")
    after = _inv_get(pg_client, world, final["id"])
    # The quote's own discounts are percentages, so a dropped day is exactly the mirror of an added one.
    dropped = -_oracle_delta(pg_client, world, "example", name="Day dropped", quantity="1", price="400")
    assert dropped < 0
    assert Decimal(after["totals"]["service_total"]["net"]) == Decimal(quote["totals"]["net"]) + dropped
    # Own discount on an addition line.
    changed = pg_client.patch(
        f"/invoices/{final['id']}/lines/{line['id']}", headers=_h(world),
        json={"quantity": "3", "unit_price": "400", "discount_mode": "percent", "discount_value": "10"},
    )
    assert changed.status_code == 200, changed.text
    after = _inv_get(pg_client, world, final["id"])
    plus = _oracle_delta(pg_client, world, "example", name="Extra", quantity="3", price="400", discount_mode="percent", discount_value="10")
    assert Decimal(after["totals"]["service_total"]["net"]) == Decimal(quote["totals"]["net"]) + plus


def test_the_baseline_lines_of_the_final_invoice_stay_fixed_and_so_does_the_addition_group(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    _, _, final = _final_draft(pg_client, world, quote)
    group = _start_additions(pg_client, world, final)["additions_group_id"]
    added = _add(pg_client, world, final, group, "Extra")
    baseline = next(l for l in final["lines"] if l["id"] != added["id"])
    for call in (
        lambda: pg_client.patch(f"/invoices/{final['id']}/lines/{baseline['id']}", headers=_h(world), json={"quantity": "9"}),
        lambda: pg_client.post(f"/invoices/{final['id']}/lines/{baseline['id']}/remove", headers=_h(world), json={}),
        lambda: _add(pg_client, world, final, None, "Loose extra", expect=409),
        # Moving a baseline line into Section B, or an addition out of it, would change what is fixed.
        lambda: pg_client.patch(f"/invoices/{final['id']}/lines/{baseline['id']}", headers=_h(world), json={"group_id": group}),
        lambda: pg_client.patch(f"/invoices/{final['id']}/lines/{added['id']}", headers=_h(world), json={"group_id": None}),
        lambda: pg_client.post(f"/invoices/{final['id']}/groups", headers=_h(world), json={"title": "x"}),
        lambda: pg_client.post(
            f"/invoices/{final['id']}/adjustments", headers=_h(world), json={"label": "x", "type": "discount", "mode": "percent", "value": "5"}
        ),
    ):
        response = call()
        if hasattr(response, "status_code"):
            assert response.status_code == 409, response.text
            assert "final invoice" in response.json()["detail"]
    # An addition can be changed and removed.
    gone = pg_client.post(f"/invoices/{final['id']}/lines/{added['id']}/remove", headers=_h(world), json={})
    assert gone.status_code == 200, gone.text


def test_an_adjustment_inside_section_b_applies_to_the_additions_only(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    _, _, final = _final_draft(pg_client, world, quote)
    group = _start_additions(pg_client, world, final)["additions_group_id"]
    _add(pg_client, world, final, group, "Extra day", price="1000")
    before = Decimal(_inv_get(pg_client, world, final["id"])["totals"]["service_total"]["net"])
    response = pg_client.post(
        f"/invoices/{final['id']}/adjustments", headers=_h(world),
        json={"label": "Goodwill", "type": "discount", "mode": "percent", "value": "10", "group_id": group},
    )
    assert response.status_code == 201, response.text
    after = Decimal(_inv_get(pg_client, world, final["id"])["totals"]["service_total"]["net"])
    # 10 % off the addition group's own subtotal, and nothing else moves: the
    # quote's crew discount and production fee are not recomputed on it.
    group_subtotal = Decimal(next(g for g in _inv_get(pg_client, world, final["id"])["groups"] if g["id"] == group)["subtotal"])
    assert group_subtotal == Decimal("1000.00") * Decimal("0.9")
    assert after < before


def test_only_the_final_invoice_has_section_b(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote, THREE_STEPS)
    first = _make(pg_client, world, quote, plan["items"][0])
    assert first["additions_open"] is False
    assert "final invoice" in _start_additions(pg_client, world, first, expect=409)["detail"]
    first = _issue(pg_client, world, first)
    second = _make(pg_client, world, quote, plan["items"][1])
    assert "final invoice" in _start_additions(pg_client, world, second, expect=409)["detail"]
    # Not on a finalized invoice, and not on an ordinary invoice either.
    assert _start_additions(pg_client, world, first, expect=409)["detail"]
    ordinary = pg_client.post(f"/quotes/{_finalized_quote(pg_client, world, BUILDERS['example'](pg_client, world))['id']}/invoice", headers=_h(world), json={}).json()
    assert "billing plan" in _start_additions(pg_client, world, ordinary, expect=409)["detail"]


def test_an_empty_section_b_is_not_printed_and_a_used_one_is(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    _, _, final = _final_draft(pg_client, world, quote)
    started = _start_additions(pg_client, world, final)
    done = _issue(pg_client, world, _inv_get(pg_client, world, final["id"]))
    assert all(g["title"] != "Änderungen und Ergänzungen" for g in done["groups"])

    quote2 = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    _, _, final2 = _final_draft(pg_client, world, quote2)
    group = _start_additions(pg_client, world, final2)["additions_group_id"]
    _add(pg_client, world, final2, group, "Reshoot of scene 12")
    html = pg_client.get(f"/invoices/{final2['id']}/preview", headers=_h(world)).json()["html"]
    assert "Änderungen und Ergänzungen" in html and "Reshoot of scene 12" in html


def test_a_credit_note_of_a_final_invoice_with_additions_cancels_it_to_the_cent(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    _, _, final = _final_draft(pg_client, world, quote)
    group = _start_additions(pg_client, world, final)["additions_group_id"]
    _add(pg_client, world, final, group, "Extra", price="333.33")
    issued = _issue(pg_client, world, _inv_get(pg_client, world, final["id"]))
    note = _credit(pg_client, world, issued["id"])
    assert Decimal(note["totals"]["gross"]) == -Decimal(issued["totals"]["gross"])
    assert Decimal(note["totals"]["net"]) == -Decimal(issued["totals"]["net"])
    # Its lines stay locked, additions included.
    line = note["lines"][0]
    response = pg_client.patch(f"/credit-notes/{note['id']}/lines/{line['id']}", headers=_h(world), json={"quantity": "-1"})
    assert response.status_code == 409


# ─── The first invoice's fixed block ────────────────────────────────────────


def test_the_first_invoice_can_change_the_fixed_block_while_it_is_a_draft(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote, THREE_STEPS)
    first = _make(pg_client, world, quote, plan["items"][0])
    assert first["lines_locked_reason"] is None and first["plan_baseline_changed"] is False
    assert first["plan_position"] == 1 and first["plan_count"] == 3
    victim = first["lines"][0]
    removed = pg_client.post(f"/invoices/{first['id']}/lines/{victim['id']}/remove", headers=_h(world), json={})
    assert removed.status_code == 200, removed.text
    _add(pg_client, world, first, None, "Added for the first invoice", price="50")
    changed = _inv_get(pg_client, world, first["id"])
    assert changed["plan_baseline_changed"] is True and changed["plan_quote_net"] == quote["totals"]["net"]
    assert len(changed["lines"]) == len(quote["lines"])  # one out, one in
    # The plan screen shows the new baseline, not the quote.
    shown = _get_plan(pg_client, world, quote)
    assert shown["items"][0]["net"] == changed["totals"]["net"]
    # No Section B on the first invoice.
    assert _start_additions(pg_client, world, changed, expect=409)["detail"]


def test_finalizing_the_first_invoice_locks_the_baseline_and_later_invoices_are_made_from_it(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote, THREE_STEPS)
    first = _make(pg_client, world, quote, plan["items"][0])
    victim = first["lines"][0]
    pg_client.post(f"/invoices/{first['id']}/lines/{victim['id']}/remove", headers=_h(world), json={})
    _add(pg_client, world, first, None, "Added for the first invoice", price="50")
    first = _issue(pg_client, world, _inv_get(pg_client, world, first["id"]))
    service = first["totals"]["service_total"]
    assert service["net"] != quote["totals"]["net"]
    # Locked from now on, with the sentence that says why.
    locked = pg_client.patch(f"/invoices/{first['id']}/lines/{first['lines'][0]['id']}", headers=_h(world), json={"quantity": "9"})
    assert locked.status_code == 409
    second = _issue(pg_client, world, _make(pg_client, world, quote, plan["items"][1]))
    assert sorted(l["name"] for l in second["lines"]) == sorted(l["name"] for l in first["lines"])
    assert "Added for the first invoice" in [l["name"] for l in second["lines"]]
    assert victim["name"] not in [l["name"] for l in second["lines"]] or sum(1 for l in quote["lines"] if l["name"] == victim["name"]) > 1
    final = _issue(pg_client, world, _make(pg_client, world, quote, plan["items"][2]))
    # Together they bill the baseline, which is no longer the quote.
    assert sum(Decimal(i["totals"]["net"]) for i in (first, second, final)) == Decimal(service["net"])
    assert sum(Decimal(i["totals"]["gross"]) for i in (first, second, final)) == Decimal(service["gross"])
    # The quote is the same quote.
    assert _inv_get(pg_client, world, quote["id"], kind="quotes")["totals"]["net"] == quote["totals"]["net"]


def test_a_fixed_amount_advance_cannot_outgrow_a_service_the_first_invoice_cut(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["example"](pg_client, world))
    net = Decimal(quote["totals"]["net"])
    plan = _plan(pg_client, world, quote, _amount_plan(str((net - 10).quantize(CENT))))
    first = _make(pg_client, world, quote, plan["items"][0])
    victim = first["lines"][0]
    response = pg_client.post(f"/invoices/{first['id']}/lines/{victim['id']}/remove", headers=_h(world), json={})
    assert response.status_code == 200, response.text
    # The draft says what is wrong, in one sentence, and cannot be finalized.
    problems = response.json()["problems"]
    assert problems and "not less than the service" in problems[0] and "Anzahlung" in problems[0]
    _patch(pg_client, world, first["id"], SERVICE_PERIOD)
    refused = pg_client.post(f"/invoices/{first['id']}/finalize", headers=_h(world), json={})
    assert refused.status_code in (409, 422), refused.text


def test_finalizing_a_changed_first_invoice_warns_that_the_plan_builds_on_it(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    plan = _plan(pg_client, world, quote)
    first = _make(pg_client, world, quote, plan["items"][0])
    _patch(pg_client, world, first["id"], SERVICE_PERIOD)
    clean = pg_client.get(f"/invoices/{first['id']}/finalize-check", headers=_h(world)).json()
    assert "plan_baseline_changed" not in [c["code"] for c in clean["checks"]]
    _add(pg_client, world, first, None, "Extra", price="10")
    checked = pg_client.get(f"/invoices/{first['id']}/finalize-check", headers=_h(world)).json()
    warn = next(c for c in checked["checks"] if c["code"] == "plan_baseline_changed")
    assert warn["blocking"] is False and "later invoices" in warn["message"]
