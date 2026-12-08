"""Q2: the quote editor you can work in. Real PostgreSQL.

The world, the budgets and the helpers are Q1's (`test_quotes_api.py`): the
same company, customers and project, budgets built through the budget API.

Part 0 — the totals. Mathias's test quote "1000m" showed "Alexa 35: amount
10, 3 days, price 1,200 = 360,000.00" with "factor 10" printed in the PDF's
description column. These tests pin the engine's line rule
(amount × days × factor × price, SCOPE §5.3) on the budget, the quote, the
preview and the PDF, and that a quote made from a budget totals exactly what
the budget's quote total says.
"""

from __future__ import annotations

import html as htmllib
import io
import uuid
from decimal import ROUND_HALF_UP, Decimal

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.document import Document, DocumentGroup, DocumentLine

from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    SECRET_COST,
    _baseline_net,
    _budget,
    _create,
    _finalize,
    _get,
    _h,
    _line,
    _post,
    _preview,
    _section,
    _visible,
    gotenberg,
    gotenberg_stub,
    s3,
    world,
)

CENT = Decimal("0.01")


def _money_de(value: str) -> str:
    """"360000.00" → "360.000,00" — the German format the PDF prints."""
    return "{:,.2f}".format(Decimal(value)).replace(",", "X").replace(".", ",").replace("X", ".")


def _budget_lines(client, world, budget_id) -> dict[str, str]:
    """The budget sheet's own line nets, by description, from the engine."""
    response = client.get(f"/budgets/{budget_id}/calculated", headers=_h(world))
    assert response.status_code == 200, response.text
    sheet = client.get(f"/budgets/{budget_id}", headers=_h(world)).json()
    names = {line["id"]: line["description"] for line in sheet["lines"]}
    nets: dict[str, str] = {}

    def walk(children):
        for child in children:
            if child["type"] == "line":
                nets[names[child["id"]]] = child["net"]
            else:
                walk(child["children"])

    walk(response.json()["result"]["children"])
    return nets


def _thousand_m(client, world):
    """The shape of the "1000m" test quote: an equipment line with a factor
    of 10, a space and a taxi with the same factor, and a crew line without."""
    budget = _budget(client, world, "1000m")
    camera = _section(client, world, budget["id"], "Camera")
    stage = _section(client, world, budget["id"], "Studio")
    crew = _section(client, world, budget["id"], "Crew")
    _line(client, world, budget["id"], camera["id"], "Alexa 35", kind="equipment_rental",
          quantity="10", period_value="3", factor="10", unit_price="1200.00")
    _line(client, world, budget["id"], stage["id"], "Studio A", kind="space_rental",
          quantity="10", period_value="7", factor="10", unit_price="1400.00")
    _line(client, world, budget["id"], stage["id"], "Taxi", kind="travel",
          quantity="10", period_value="1", factor="10", unit_price="120.00")
    _line(client, world, budget["id"], crew["id"], "DoP", quantity="1", period_value="3", unit_price="850.00")
    return budget


def _rule(quantity: str, days: str, factor: str, price: str) -> str:
    """SCOPE §5.3, written out by hand: the expected figure of a line with
    no discount. The engine is not asked — this is what it is checked against."""
    product = Decimal(quantity) * Decimal(days) * Decimal(factor) * Decimal(price)
    return str(product.quantize(CENT, rounding=ROUND_HALF_UP))


# ─── Part 0: the totals ─────────────────────────────────────────────────────


def test_a_factor_line_is_amount_times_days_times_factor_times_price_on_budget_and_quote(pg_client, world):
    """The diagnosis, as a test. The budget sheet prices "Alexa 35, 10 × 3
    days × factor 10 × 1,200" at 360,000.00, and so does the quote copied
    from it: the quote is a faithful copy and the editor does not compute.
    The ×10 is the factor stored on the budget line, applied once."""
    budget = _thousand_m(pg_client, world)
    expected = {
        "Alexa 35": _rule("10", "3", "10", "1200"),  # 360000.00
        "Studio A": _rule("10", "7", "10", "1400"),  # 980000.00
        "Taxi": _rule("10", "1", "10", "120"),  # 12000.00
        "DoP": _rule("1", "3", "1", "850"),  # 2550.00
    }
    assert expected["Alexa 35"] == "360000.00" and expected["DoP"] == "2550.00"
    assert _budget_lines(pg_client, world, budget["id"]) == expected

    quote = _create(pg_client, world, budget)
    by_name = {line["name"]: line for line in quote["lines"]}
    assert {name: line["net"] for name, line in by_name.items()} == expected
    # The amount column is the amount and the factor is the factor: neither
    # was copied into the other.
    assert by_name["Alexa 35"]["quantity"] == "10.0000"
    assert by_name["Alexa 35"]["factor"] == "10.0000"
    assert by_name["DoP"]["factor"] == "1.0000"
    assert quote["totals"]["net"] == _baseline_net(pg_client, world, budget["id"])


def _plain_budget(client, world):
    budget = _budget(client, world, "Plain")
    crew = _section(client, world, budget["id"], "Crew")
    _line(client, world, budget["id"], crew["id"], "Director", quantity="1", period_value="4", unit_price="1250.00")
    _line(client, world, budget["id"], crew["id"], "Runner", quantity="2", period_value="3", unit_price="180.00")
    return budget


def _factor_budget(client, world):
    budget = _plain_budget(client, world)
    camera = _section(client, world, budget["id"], "Camera")
    _line(client, world, budget["id"], camera["id"], "Alexa 35", kind="equipment_rental",
          quantity="1", period_value="5", factor="3.5", unit_price="890.00")
    return budget


def _adjusted_budget(client, world):
    budget = _factor_budget(client, world)
    _post(client, world, f"/budgets/{budget['id']}/adjustments",
          {"label": "Production fee", "type": "surcharge", "mode": "percent", "value": "8"})
    return budget


def _group_discount_budget(client, world):
    budget = _adjusted_budget(client, world)
    sections = {s["name"]: s for s in client_sheet(client, world, budget["id"])["sections"]}
    _post(client, world, f"/budgets/{budget['id']}/adjustments",
          {"label": "Crew discount", "type": "discount", "mode": "percent", "value": "12.5",
           "section_id": sections["Crew"]["id"]})
    return budget


def client_sheet(client, world, budget_id):
    response = client.get(f"/budgets/{budget_id}", headers=_h(world))
    assert response.status_code == 200, response.text
    return response.json()


TOTAL_CASES = {
    "without a factor": _plain_budget,
    "with a factor": _factor_budget,
    "with an adjustment": _adjusted_budget,
    "with a discount on a group": _group_discount_budget,
}


@pytest.mark.parametrize("case", list(TOTAL_CASES))
def test_the_quote_total_equals_the_budget_quote_total_to_the_cent(pg_client, world, case):
    budget = TOTAL_CASES[case](pg_client, world)
    expected = _baseline_net(pg_client, world, budget["id"])
    quote = _create(pg_client, world, budget)
    assert quote["totals"]["net"] == expected, f"{case}: quote {quote['totals']['net']} ≠ budget {expected}"
    lines = _budget_lines(pg_client, world, budget["id"])
    assert {l["name"]: l["net"] for l in quote["lines"]} == lines
    print(f"Q2-TOTALS {case}: budget {expected} = quote {quote['totals']['net']}")


def test_editor_preview_and_pdf_show_the_same_sum_for_the_same_line(pg_client, world, s3, gotenberg):
    """One stored quote, three renderings: the editor's data (the detail the
    screen shows), the preview (rendered from the stored snapshot) and the
    stored PDF's text. Every line sum, every group sum and the total net
    must be the same number in all three."""
    quote = _create(pg_client, world, _thousand_m(pg_client, world))
    done = _finalize(pg_client, world, quote["id"])
    detail = _get(pg_client, world, done["id"])
    preview = htmllib.unescape(_visible(_preview(pg_client, world, done["id"])))
    from pypdf import PdfReader

    pdf = pg_client.get(f"/quotes/{done['id']}/pdf", headers=_h(world)).content
    pdf_text = " ".join(" ".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages).split())

    figures = [line["net"] for line in detail["lines"]] + [g["subtotal"] for g in detail["groups"]]
    figures.append(detail["totals"]["net"])
    assert "360000.00" in figures and "980000.00" in figures
    for figure in figures:
        printed = _money_de(figure)
        assert printed in preview, f"{figure} is on the editor but not in the preview"
        assert printed in pdf_text, f"{figure} is on the editor but not in the PDF"
