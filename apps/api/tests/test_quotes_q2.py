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


# ─── A quote from nothing, and the helpers the later parts use ──────────────


def _free(client, world, *, project=False, expect=201, role="owner", **body):
    """Part 4: a quote without a budget."""
    payload = {"party_id": str(world["orf"].id), **body}
    if project:
        payload["project_id"] = world["project"]["id"]
    response = client.post("/quotes", headers=_h(world, role), json=payload)
    assert response.status_code == expect, response.text
    return response.json()


def _call(client, world, method, path, body=None, expect=200, role="owner"):
    response = client.request(method, path, headers=_h(world, role), json=body if body is not None else {})
    assert response.status_code == expect, response.text
    return response.json()


def _group(client, world, quote_id, title, parent=None, expect=201):
    body = {"title": title}
    if parent:
        body["parent_id"] = parent
    quote = _call(client, world, "POST", f"/quotes/{quote_id}/groups", body, expect=expect)
    if expect != 201:
        return quote
    return quote, next(g for g in quote["groups"] if g["title"] == title)["id"]


def _add(client, world, quote_id, name, group=None, price="100.00", **body):
    payload = {"name": name, "unit_price": price, "period_unit": "flat", **body}
    if group:
        payload["group_id"] = group
    quote = _call(client, world, "POST", f"/quotes/{quote_id}/lines", payload, expect=201)
    return quote, next(l for l in quote["lines"] if l["name"] == name)["id"]


def _names(quote) -> list[str]:
    """The editor's order: the detail's tree, as names."""
    lines = {l["id"]: l["name"] for l in quote["lines"]}
    groups = {g["id"]: g["title"] for g in quote["groups"]}
    return [lines.get(node["id"]) or groups.get(node["id"]) for node in quote["tree"]]


def _move(client, world, quote_id, kind, item_id, group_id, index, expect=200):
    body = {"kind": kind, "id": item_id, "group_id": group_id, "index": index}
    return _call(client, world, "POST", f"/quotes/{quote_id}/move", body, expect=expect)


def _remove_group(client, world, quote_id, group_id, lines=None, expect=200):
    body = {"lines": lines} if lines else {}
    return _call(client, world, "POST", f"/quotes/{quote_id}/groups/{group_id}/remove", body, expect=expect)


def _audit(world, action, entity_id=None):
    query = world["db"].query(AuditEvent).filter(AuditEvent.company_id == world["company"].id, AuditEvent.action == action)
    if entity_id is not None:
        query = query.filter(AuditEvent.entity_id == uuid.UUID(str(entity_id)))
    world["db"].expire_all()
    return query.all()


def _crew_and_camera(client, world, quote_id):
    """Crew (DoP, Gaffer), Camera (Alexa) with sub-group Lenses (Primes)."""
    q, crew = _group(client, world, quote_id, "Crew")
    q, camera = _group(client, world, quote_id, "Camera")
    q, dop = _add(client, world, quote_id, "DoP", crew, "850.00")
    q, gaffer = _add(client, world, quote_id, "Gaffer", crew, "550.00")
    q, alexa = _add(client, world, quote_id, "Alexa", camera, "1200.00")
    q, lenses = _group(client, world, quote_id, "Lenses", parent=camera)
    q, primes = _add(client, world, quote_id, "Primes", lenses, "400.00")
    return q, {"crew": crew, "camera": camera, "lenses": lenses, "dop": dop, "gaffer": gaffer, "alexa": alexa, "primes": primes}


# ─── Part 1: delete ─────────────────────────────────────────────────────────


def test_an_empty_group_is_removed_without_a_question(pg_client, world):
    quote = _free(pg_client, world)
    quote, empty = _group(pg_client, world, quote["id"], "Empty")
    after = _remove_group(pg_client, world, quote["id"], empty)
    assert after["groups"] == []
    row = world["db"].get(DocumentGroup, uuid.UUID(empty))
    world["db"].refresh(row)
    assert row.is_active is False  # soft: the row is still there
    (event,) = _audit(world, "quote.group_removed", empty)
    assert event.changes["mode"][1] == "empty"


def test_a_group_with_lines_asks_and_delete_with_lines_removes_them_all(pg_client, world):
    quote = _free(pg_client, world)
    quote, ids = _crew_and_camera(pg_client, world, quote["id"])
    refused = pg_client.post(f"/quotes/{quote['id']}/groups/{ids['camera']}/remove", headers=_h(world), json={})
    assert refused.status_code == 422
    assert "“Camera” has 2 lines in it. Choose whether to delete the lines too or keep them." == refused.json()["detail"]

    after = _remove_group(pg_client, world, quote["id"], ids["camera"], "with_lines")
    assert _names(after) == ["Crew", "DoP", "Gaffer"]
    assert {g["title"] for g in after["groups"]} == {"Crew"}
    for line_id in (ids["alexa"], ids["primes"]):
        row = world["db"].get(DocumentLine, uuid.UUID(line_id))
        world["db"].refresh(row)
        assert row.is_active is False
    (event,) = _audit(world, "quote.group_removed", ids["camera"])
    assert event.changes["removed_lines"][1] == ["Alexa", "Primes"]


def test_delete_group_only_moves_its_lines_up_one_level_in_their_order(pg_client, world):
    quote = _free(pg_client, world)
    quote, ids = _crew_and_camera(pg_client, world, quote["id"])
    quote, tail = _add(pg_client, world, quote["id"], "Insurance")  # at the end of the quote
    after = _remove_group(pg_client, world, quote["id"], ids["camera"], "keep_lines")
    # Camera stood between Crew and Insurance: its line and its sub-group
    # take its place, in their order, one level up.
    assert _names(after) == ["Crew", "DoP", "Gaffer", "Alexa", "Lenses", "Primes", "Insurance"]
    depth = {node["id"]: node["depth"] for node in after["tree"]}
    assert depth[ids["alexa"]] == 0 and depth[ids["lenses"]] == 0 and depth[ids["primes"]] == 1
    assert after["totals"]["net"] == quote["totals"]["net"]


def test_a_finalized_quote_refuses_delete_and_move_and_says_why(pg_client, world, s3, gotenberg_stub):
    quote = _free(pg_client, world)
    quote, ids = _crew_and_camera(pg_client, world, quote["id"])
    _finalize(pg_client, world, quote["id"])
    for path, body in (
        (f"/quotes/{quote['id']}/groups/{ids['crew']}/remove", {"lines": "with_lines"}),
        (f"/quotes/{quote['id']}/lines/{ids['dop']}/remove", {}),
        (f"/quotes/{quote['id']}/move", {"kind": "line", "id": ids["dop"], "group_id": None, "index": 0}),
        (f"/quotes/{quote['id']}/groups", {"title": "Late"}),
    ):
        response = pg_client.post(path, headers=_h(world), json=body)
        assert response.status_code == 409, path
        assert "Revise it to change it, or make a new version." in response.json()["detail"]


# ─── Part 2: one order, adding at the end, moving ───────────────────────────


def test_editor_and_preview_show_the_same_order_from_a_scrambled_insertion_order(pg_client, world):
    """Groups, sub-groups and lines added out of order, then moved about.
    The editor's tree and the preview's page read the same, top to bottom."""
    quote = _free(pg_client, world)
    qid = quote["id"]
    _, zulu = _group(pg_client, world, qid, "Zulu group")
    _, alpha = _group(pg_client, world, qid, "Alpha group")
    _, inner = _group(pg_client, world, qid, "Inner group", parent=zulu)
    _add(pg_client, world, qid, "Line in inner", inner)
    _, first = _add(pg_client, world, qid, "Line in alpha", alpha)
    _add(pg_client, world, qid, "Line in zulu", zulu)
    _add(pg_client, world, qid, "Loose line")
    _add(pg_client, world, qid, "Second in alpha", alpha)
    # Alpha first, and its first line last inside it.
    _move(pg_client, world, qid, "group", alpha, None, 0)
    quote = _move(pg_client, world, qid, "line", first, alpha, 1)
    editor = _names(quote)
    assert editor == [
        "Alpha group", "Second in alpha", "Line in alpha",
        "Zulu group", "Inner group", "Line in inner", "Line in zulu",
        "Loose line",
    ]
    page = htmllib.unescape(_visible(_preview(pg_client, world, qid)))
    places = [page.index(name) for name in editor]
    assert places == sorted(places), f"the preview reads {sorted(editor, key=page.index)}"


def test_a_new_line_goes_under_the_last_child_of_its_group_or_at_the_end_of_the_quote(pg_client, world):
    quote = _free(pg_client, world)
    quote, ids = _crew_and_camera(pg_client, world, quote["id"])
    quote, _ = _add(pg_client, world, quote["id"], "Bottom line")
    assert _names(quote)[-1] == "Bottom line"
    quote, _ = _add(pg_client, world, quote["id"], "Best boy", ids["crew"])
    assert _names(quote)[:4] == ["Crew", "DoP", "Gaffer", "Best boy"]
    quote, _ = _add(pg_client, world, quote["id"], "Matte box", ids["camera"])
    # Under Camera's last child, which is its sub-group Lenses.
    assert _names(quote)[4:] == ["Camera", "Alexa", "Lenses", "Primes", "Matte box", "Bottom line"]


def test_moving_up_down_into_another_group_and_to_the_top(pg_client, world):
    quote = _free(pg_client, world)
    qid = quote["id"]
    quote, ids = _crew_and_camera(pg_client, world, qid)
    net = quote["totals"]["net"]
    # Down inside its group.
    quote = _move(pg_client, world, qid, "line", ids["dop"], ids["crew"], 1)
    assert _names(quote)[:3] == ["Crew", "Gaffer", "DoP"]
    # Up again.
    quote = _move(pg_client, world, qid, "line", ids["dop"], ids["crew"], 0)
    assert _names(quote)[:3] == ["Crew", "DoP", "Gaffer"]
    # Into another group, at its end.
    quote = _move(pg_client, world, qid, "line", ids["gaffer"], ids["camera"], 2)
    assert _names(quote) == ["Crew", "DoP", "Camera", "Alexa", "Lenses", "Primes", "Gaffer"]
    # A group moves with everything in it: Camera above Crew.
    quote = _move(pg_client, world, qid, "group", ids["camera"], None, 0)
    assert _names(quote) == ["Camera", "Alexa", "Lenses", "Primes", "Gaffer", "Crew", "DoP"]
    # A sub-group out to the top level, and a line out of every group.
    quote = _move(pg_client, world, qid, "group", ids["lenses"], None, 2)
    quote = _move(pg_client, world, qid, "line", ids["alexa"], None, 0)
    assert _names(quote) == ["Alexa", "Camera", "Gaffer", "Crew", "DoP", "Lenses", "Primes"]
    # A top-level group without sub-groups into another group.
    quote = _move(pg_client, world, qid, "group", ids["lenses"], ids["camera"], 0)
    assert _names(quote) == ["Alexa", "Camera", "Lenses", "Primes", "Gaffer", "Crew", "DoP"]
    # Positions are plain integers, renumbered by the server.
    db = world["db"]
    db.expire_all()
    camera_children = sorted(
        [r.position for r in db.query(DocumentLine).filter(DocumentLine.group_id == uuid.UUID(ids["camera"]), DocumentLine.is_active.is_(True))]
        + [r.position for r in db.query(DocumentGroup).filter(DocumentGroup.parent_id == uuid.UUID(ids["camera"]), DocumentGroup.is_active.is_(True))]
    )
    assert camera_children == [10, 20]
    assert quote["totals"]["net"] == net  # moving changes no price
    assert len(_audit(world, "quote.moved")) == 7  # one entry per move


@pytest.mark.parametrize(
    "case",
    ["into itself", "into its own sub-group", "a group with sub-groups into a group", "into a sub-group"],
)
def test_a_group_move_that_would_break_the_tree_is_refused_with_a_sentence(pg_client, world, case):
    quote = _free(pg_client, world)
    qid = quote["id"]
    quote, ids = _crew_and_camera(pg_client, world, qid)
    kind, item, target, words = {
        "into itself": ("group", ids["camera"], ids["camera"], "cannot go inside itself"),
        "into its own sub-group": ("group", ids["camera"], ids["lenses"], "cannot go inside itself"),
        "a group with sub-groups into a group": ("group", ids["camera"], ids["crew"], "has groups inside it"),
        "into a sub-group": ("group", ids["crew"], ids["lenses"], "is already inside a group"),
    }[case]
    response = pg_client.post(
        f"/quotes/{qid}/move", headers=_h(world), json={"kind": kind, "id": item, "group_id": target, "index": 0}
    )
    assert response.status_code == 422, response.text
    assert words in response.json()["detail"]
    assert _names(_get(pg_client, world, qid)) == _names(quote)


def test_moving_and_removing_name_only_this_quotes_rows(pg_client, world):
    """A's quote with B's or another quote's group or line in the body: 404,
    and nothing moved."""
    mine = _free(pg_client, world)
    other = _free(pg_client, world)
    _, theirs = _group(pg_client, world, other["id"], "Not mine")
    _, mine_group = _group(pg_client, world, mine["id"], "Mine")
    _, mine_line = _add(pg_client, world, mine["id"], "Mine line")
    for body in (
        {"kind": "line", "id": mine_line, "group_id": theirs, "index": 0},
        {"kind": "group", "id": theirs, "group_id": None, "index": 0},
    ):
        response = pg_client.post(f"/quotes/{mine['id']}/move", headers=_h(world), json=body)
        assert response.status_code == 404, response.text
    response = pg_client.post(f"/quotes/{mine['id']}/groups/{theirs}/remove", headers=_h(world), json={})
    assert response.status_code == 404
    # Another company: its owner cannot reach A's quote at all.
    for path, body in (
        (f"/quotes/{mine['id']}/move", {"kind": "line", "id": mine_line, "group_id": None, "index": 0}),
        (f"/quotes/{mine['id']}/groups/{mine_group}/remove", {}),
        (f"/quotes/{mine['id']}/groups", {"title": "x"}),
        (f"/quotes/{mine['id']}/lines/pick", {"picks": [{"source": "item", "id": str(uuid.uuid4())}]}),
        (f"/quotes/{mine['id']}/create-budget", {}),
    ):
        assert pg_client.post(path, headers=_h(world, "stranger"), json=body).status_code == 404, path
    assert pg_client.get(f"/quotes/{mine['id']}/pick-options", headers=_h(world, "stranger")).status_code == 404


# ─── Part 3: add from the catalog, the crew roles and the locations ─────────


def _catalog(world):
    from .company_factories import make_item, make_location, make_rental_factor_group

    db, company = world["db"], world["company"]
    factors = make_rental_factor_group(db, company)  # 1→1.0, 2→1.5, 3→2.0, 5→2.8, 7→3.5
    return {
        "alexa": make_item(db, company, sku="Q2-CAM", name_de="Alexa Kamera Paket", name_en="Alexa camera package",
                           bill_rate_day="1200.00", rental_factor_group=factors),
        "gaffer": make_item(db, company, sku="Q2-GAF", name_de="Oberbeleuchter", name_en="Gaffer", kind="labor",
                            bill_rate_day="550.00"),
        "english_only": make_item(db, company, sku="Q2-ENG", name_de=None, name_en="Dolly track", bill_rate_day="80.00"),
        "studio": make_location(db, company, name="Studio Q2 Hall", uses=["shoot"]),
    }


def _pick(client, world, quote_id, picks, group=None, days=None, expect=201):
    body = {"picks": [{"source": source, "id": str(row.id)} for source, row in picks]}
    if group:
        body["group_id"] = group
    if days:
        body["days"] = days
    return _call(client, world, "POST", f"/quotes/{quote_id}/lines/pick", body, expect=expect)


def test_the_picker_offers_items_crew_roles_and_locations_named_in_the_quotes_language(pg_client, world):
    rows = _catalog(world)
    german = _free(pg_client, world, language="de")
    english = _free(pg_client, world, language="en")

    def options(quote, q):
        response = pg_client.get(f"/quotes/{quote['id']}/pick-options", headers=_h(world), params={"q": q})
        assert response.status_code == 200, response.text
        return {o["id"]: o for o in response.json()["options"]}

    found = options(german, "Q2")
    assert found[str(rows["alexa"].id)]["name"] == "Alexa Kamera Paket"
    assert found[str(rows["alexa"].id)]["unit_price"] == "1200.00" and found[str(rows["alexa"].id)]["has_factor"]
    assert found[str(rows["gaffer"].id)]["name"] == "Oberbeleuchter" and found[str(rows["gaffer"].id)]["kind"] == "labor"
    assert found[str(rows["english_only"].id)]["name"] == "Dolly track"  # no German name: the English one
    assert options(english, "Q2")[str(rows["alexa"].id)]["name"] == "Alexa camera package"
    # A German word finds the item on an English quote too.
    assert str(rows["gaffer"].id) in options(english, "Oberbeleuchter")
    studio = options(german, "Studio Q2")[str(rows["studio"].id)]
    assert studio["source"] == "location" and studio["unit_price"] is None
    assert studio["note"] == "Locations have no price in FilmBill. Type it on the quote."


def test_picking_copies_and_a_later_catalog_change_moves_nothing(pg_client, world):
    """Name in the quote's language, unit, price and VAT class are copied at
    the moment of picking; the line only remembers which item it came from."""
    rows = _catalog(world)
    quote = _free(pg_client, world, language="de")
    quote, crew = _group(pg_client, world, quote["id"], "Crew")
    quote, _ = _add(pg_client, world, quote["id"], "Already here", crew)
    quote = _pick(pg_client, world, quote["id"], [("item", rows["gaffer"]), ("item", rows["english_only"]), ("location", rows["studio"])],
                  group=crew, days="3")
    # Several picks land at the end of the group, in the order picked.
    assert _names(quote) == ["Crew", "Already here", "Oberbeleuchter", "Dolly track", "Studio Q2 Hall"]
    gaffer = next(l for l in quote["lines"] if l["name"] == "Oberbeleuchter")
    assert (gaffer["quantity"], gaffer["period_value"], gaffer["period_unit"], gaffer["unit_price"]) == (
        "1.0000", "3.0000", "day", "550.0000",
    )
    assert gaffer["net"] == "1650.00" and gaffer["tax_code"]
    studio = next(l for l in quote["lines"] if l["name"] == "Studio Q2 Hall")
    assert studio["unit_price"] == "0.0000" and studio["net"] == "0.00"

    # The catalog changes: a new name and a new price.
    db = world["db"]
    from apps.api.models.catalog import ItemRate

    item = db.get(type(rows["gaffer"]), rows["gaffer"].id)
    item.name_de = "Chef-Beleuchter"
    for rate in db.query(ItemRate).filter(ItemRate.item_id == item.id):
        rate.amount = Decimal("999.00")
    db.commit()
    after = _get(pg_client, world, quote["id"])
    line = next(l for l in after["lines"] if l["id"] == gaffer["id"])
    assert (line["name"], line["unit_price"], line["net"]) == ("Oberbeleuchter", "550.0000", "1650.00")
    assert db.get(DocumentLine, uuid.UUID(gaffer["id"])).item_id == rows["gaffer"].id
    assert db.get(DocumentLine, uuid.UUID(studio["id"])).item_id is None  # a location is not a catalog item


def test_a_picked_multi_day_table_becomes_a_discount_the_engine_prices(pg_client, world):
    """Five days of an item whose table says 5 → 2.8 billed days (SCOPE §4.3):
    the line carries no factor, it carries the same thing as a visible
    Discount % — 44 % off five days — looked up the way the budget looks up
    its table (D71), and the engine prices it like any discounted line."""
    rows = _catalog(world)
    quote = _free(pg_client, world)
    quote = _pick(pg_client, world, quote["id"], [("item", rows["alexa"])], days="5")
    (line,) = quote["lines"]
    assert line["factor"] == "1.0000"
    assert (line["discount_mode"], line["discount_value"]) == ("percent", "44.0000")
    assert line["net"] == "3360.00"  # 5 days × 1,200 less 44 % = 2.8 billed days
    # Six days take the five-day row (D71's next-lower rule): 2.8 of 6 days billed.
    quote = _pick(pg_client, world, quote["id"], [("item", rows["alexa"])], days="6")
    last = quote["lines"][-1]
    assert (last["factor"], last["discount_mode"], last["discount_value"]) == ("1.0000", "percent", "53.3333")
    assert last["net"] == "3360.00"
    # A day count below the table's first row bills in full: no discount at all.
    quote = _pick(pg_client, world, quote["id"], [("item", rows["alexa"])], days="1")
    assert (quote["lines"][-1]["discount_mode"], quote["lines"][-1]["discount_value"]) == (None, None)


def test_the_list_shows_a_drafts_net_and_gross_as_its_own_page_does(pg_client, world):
    """A draft stores no totals, so the list used to show "—" for Net and Gross
    on a draft that has lines. It prices the draft the way the page does, and
    follows a change to the quote."""
    empty = _free(pg_client, world)
    quote = _free(pg_client, world)
    quote, _ = _add(pg_client, world, quote["id"], "Director", None, "1250.00", quantity="2", period_value="1")
    rows = {r["id"]: r for r in _call(pg_client, world, "GET", "/quotes")["quotes"]}
    assert rows[quote["id"]]["net"] == quote["net"] == "2500.00"
    assert rows[quote["id"]]["gross"] == quote["gross"] and rows[quote["id"]]["gross"] is not None
    # A draft with no lines is a real zero, not a missing value.
    assert rows[empty["id"]]["net"] is not None and Decimal(rows[empty["id"]]["net"]) == 0
    # Edit the quote: the list follows.
    quote, _ = _add(pg_client, world, quote["id"], "Gaffer", None, "500.00")
    again = {r["id"]: r for r in _call(pg_client, world, "GET", "/quotes")["quotes"]}
    assert again[quote["id"]]["net"] == "3000.00"


def test_picking_another_companys_item_is_404_and_adds_nothing(pg_client, world):
    from .company_factories import make_item

    theirs = make_item(world["db"], world["other"], sku="THEIRS", name_de="Fremde Kamera")
    quote = _free(pg_client, world)
    response = pg_client.post(
        f"/quotes/{quote['id']}/lines/pick", headers=_h(world),
        json={"picks": [{"source": "item", "id": str(theirs.id)}]},
    )
    assert response.status_code == 404
    assert _get(pg_client, world, quote["id"])["lines"] == []
    found = pg_client.get(f"/quotes/{quote['id']}/pick-options", headers=_h(world), params={"q": "THEIRS"}).json()
    assert found["options"] == []


# ─── Part 4: a quote from nothing ───────────────────────────────────────────


def test_a_quote_without_a_budget_end_to_end(pg_client, world, s3, gotenberg_stub):
    rows = _catalog(world)
    quote = _free(pg_client, world, title="Rough quote: winter spot", language="en")
    assert quote["budget_id"] is None and quote["project_id"] is None and quote["lines"] == []
    assert quote["title"] == "Rough quote: winter spot"
    assert "Rough quote: winter spot" in quote["intro_text"]  # the subject stands in for a project name
    qid = quote["id"]
    quote, crew = _group(pg_client, world, qid, "Crew")
    _add(pg_client, world, qid, "Director", crew, "1250.00", quantity="1", period_value="2", period_unit="day")
    _pick(pg_client, world, qid, [("item", rows["alexa"])], days="3")
    _call(pg_client, world, "POST", f"/quotes/{qid}/adjustments",
          {"label": "Production fee", "type": "surcharge", "mode": "percent", "value": "8"}, expect=201)
    quote = _call(pg_client, world, "POST", f"/quotes/{qid}/adjustments",
                  {"label": "Crew discount", "type": "discount", "mode": "percent", "value": "10", "group_id": crew}, expect=201)
    # 2500 − 10 % = 2250; three days of the Alexa bill as 2.0 days = 2400
    # (shown as 33.3333 % off 3 × 1200); 4650 + 8 % = 5022.00
    assert quote["totals"]["net"] == "5022.00"

    done = _finalize(pg_client, world, qid)
    assert done["number"].startswith("AN-") and done["status"] == "finalized"
    assert done["versions"][-1]["pdf_sha256"]
    # A quote made from a budget sits in the same list; the filter leaves it out.
    budget = _budget(pg_client, world)
    _line(pg_client, world, budget["id"], _section(pg_client, world, budget["id"], "Crew")["id"], "Gaffer")
    from_budget = _create(pg_client, world, budget)
    everything = pg_client.get("/quotes", headers=_h(world)).json()["quotes"]
    assert sorted(q["id"] for q in everything) == sorted([qid, from_budget["id"]])
    listed = pg_client.get("/quotes", headers=_h(world), params={"without_budget": True}).json()["quotes"]
    assert [q["id"] for q in listed] == [qid]
    assert listed[0]["budget_name"] is None and listed[0]["project_name"] is None
    assert pg_client.get("/quotes", headers=_h(world), params={"q": "winter"}).json()["quotes"][0]["id"] == qid

    _call(pg_client, world, "POST", f"/quotes/{qid}/mark-sent", {"note": "by mail"})
    accepted = _call(pg_client, world, "POST", f"/quotes/{qid}/accept", {"lock_budget": True})
    assert accepted["quote"]["status"] == "accepted" and accepted["locked_budget"] is None
    second = _call(pg_client, world, "POST", f"/quotes/{qid}/new-version", expect=201)
    assert second["number"] is None and second["version"] == 1 and second["budget_id"] is None and second["title"].endswith(" V2")
    withdrawn = _call(pg_client, world, "POST", f"/quotes/{qid}/withdraw", {"reason": "Customer went elsewhere"})
    assert withdrawn["withdrawn"] is True


def test_a_quote_without_a_budget_may_have_a_project_and_names_only_this_companys(pg_client, world):
    quote = _free(pg_client, world, project=True)
    assert quote["project_id"] == world["project"]["id"] and quote["budget_id"] is None
    from .company_factories import make_project

    theirs = make_project(world["db"], world["other"], name="Their project")
    response = pg_client.post(
        "/quotes", headers=_h(world), json={"party_id": str(world["orf"].id), "project_id": str(theirs.id)}
    )
    assert response.status_code == 404
    response = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"project_id": str(theirs.id)})
    assert response.status_code == 404
    # A quote made from a budget stays in the budget's project.
    from_budget = _create(pg_client, world, _plain_budget(pg_client, world))
    response = pg_client.patch(f"/quotes/{from_budget['id']}", headers=_h(world), json={"project_id": None})
    assert response.status_code == 422
    assert response.json()["detail"] == "This quote was made from a budget, so it stays in the budget's project."


# ─── Part 5: a budget from a quote ──────────────────────────────────────────


def _rich_free_quote(client, world):
    """A quote without a budget, with a project, a line discount, a group
    discount, a fee, a sub-group and an ungrouped line."""
    quote = _free(client, world, project=True)
    qid = quote["id"]
    _, crew = _group(client, world, qid, "Crew")
    _, camera = _group(client, world, qid, "Camera")
    _, lenses = _group(client, world, qid, "Lenses", parent=camera)
    _add(client, world, qid, "Director", crew, "1250.00", quantity="1", period_value="4", period_unit="day")
    _add(client, world, qid, "Runner", crew, "180.00", quantity="2", period_value="3", period_unit="day",
         discount_mode="percent", discount_value="7.5")
    _add(client, world, qid, "Alexa 35", camera, "890.00", quantity="1", period_value="5", factor="3.5", period_unit="day",
         kind="equipment_rental")
    _add(client, world, qid, "Primes", lenses, "420.00", quantity="1", period_value="5", factor="3.5", period_unit="day",
         kind="equipment_rental", discount_mode="amount", discount_value="55.55")
    _add(client, world, qid, "Insurance", None, "350.00")
    _call(client, world, "POST", f"/quotes/{qid}/adjustments",
          {"label": "Crew discount", "type": "discount", "mode": "percent", "value": "12.5", "group_id": crew}, expect=201)
    return _call(client, world, "POST", f"/quotes/{qid}/adjustments",
                 {"label": "Production fee", "type": "surcharge", "mode": "percent", "value": "8"}, expect=201)


def test_a_budget_from_a_quote_totals_the_quote_to_the_cent_and_plans_no_cost(pg_client, world, s3, gotenberg_stub):
    quote = _rich_free_quote(pg_client, world)
    assert quote["budget_from_quote_reason"] is None
    done = _finalize(pg_client, world, quote["id"])
    sha = done["versions"][-1]["pdf_sha256"]
    linked = _call(pg_client, world, "POST", f"/quotes/{quote['id']}/create-budget", expect=201)
    budget = linked["linked_budget"]
    assert budget and budget["note"] is None
    # The round trip: the budget's price side equals the quote's net.
    assert _baseline_net(pg_client, world, budget["id"]) == done["totals"]["net"] == budget["net"]
    print(f"Q2-ROUNDTRIP quote net {done['totals']['net']} = budget baseline {budget['net']}")
    sheet = client_sheet(pg_client, world, budget["id"])
    budgets = pg_client.get(f"/projects/{world['project']['id']}/budgets", headers=_h(world)).json()
    assert [(b["id"], b["is_primary"]) for b in budgets] == [(budget["id"], True)]
    for line in sheet["lines"]:
        assert line["unit_cost"] == "0.00"
        assert line["notes"].startswith("Cost not planned yet.")
    # The quote keeps its number and its stored PDF.
    again = _get(pg_client, world, quote["id"])
    assert again["number"] == done["number"] and again["versions"][-1]["pdf_sha256"] == sha
    assert again["budget_from_quote_reason"] == "A budget was already made from this quote."

    # The budget changes; the quote does not, and says so in a sentence.
    section = next(s for s in sheet["sections"] if s["name"] == "Crew")
    _line(pg_client, world, budget["id"], section["id"], "Extra runner", quantity="1", period_value="1", unit_price="200.00")
    after = _get(pg_client, world, quote["id"])
    assert after["totals"] == again["totals"] and after["versions"][-1]["pdf_sha256"] == sha
    assert after["linked_budget"]["net"] != done["totals"]["net"]
    assert after["linked_budget"]["note"].startswith("The budget now totals €")
    assert "this quote says €" in after["linked_budget"]["note"]


def test_a_budget_from_a_quote_is_refused_with_its_reason(pg_client, world):
    quote = _rich_free_quote(pg_client, world)
    _budget(pg_client, world, "Already there")
    detail = _get(pg_client, world, quote["id"])
    assert detail["budget_from_quote_reason"] == "This project already has a budget."
    response = pg_client.post(f"/quotes/{quote['id']}/create-budget", headers=_h(world), json={})
    assert response.status_code == 409 and response.json()["detail"] == "This project already has a budget."

    no_project = _free(pg_client, world)
    assert _get(pg_client, world, no_project["id"])["budget_from_quote_reason"].startswith("This quote has no project.")
    from_budget = _create(pg_client, world, _plain_budget(pg_client, world))
    assert _get(pg_client, world, from_budget["id"])["budget_from_quote_reason"] is None  # the control is not offered


def test_a_budget_from_a_quote_needs_budget_editing_too(pg_client, world, monkeypatch):
    """quotes.edit without budgets.edit: the route is a 404, no budget is
    made, and the detail says why the control is off."""
    from apps.api.models.company import CompanyRole
    from apps.api.services import permissions

    quote = _rich_free_quote(pg_client, world)
    monkeypatch.setitem(
        permissions.PERMISSIONS, "budgets.edit", permissions.PERMISSIONS["budgets.edit"] - {CompanyRole.producer}
    )
    response = pg_client.post(f"/quotes/{quote['id']}/create-budget", headers=_h(world, "producer"), json={})
    assert response.status_code == 404
    detail = _get(pg_client, world, quote["id"], role="producer")
    assert detail["linked_budget"] is None
    assert detail["budget_from_quote_reason"] == (
        "Making a budget needs the budget editing permission. Ask an owner or admin."
    )


# ─── Part 6: what the PDF leaves out and spells out ─────────────────────────


def test_an_empty_group_is_in_the_editor_and_not_in_the_pdf(pg_client, world):
    quote = _free(pg_client, world)
    _group(pg_client, world, quote["id"], "Nothing in here yet")
    quote, _ = _add(pg_client, world, quote["id"], "Something")
    assert "Nothing in here yet" in _names(quote)
    page = htmllib.unescape(_visible(_preview(pg_client, world, quote["id"])))
    assert "Something" in page and "Nothing in here yet" not in page
    _call(pg_client, world, "PATCH", f"/quotes/{quote['id']}", {"view_mode": "groups"})
    page = htmllib.unescape(_visible(_preview(pg_client, world, quote["id"])))
    assert "Nothing in here yet" not in page


def test_two_adjustments_with_one_name_print_their_percentages(pg_client, world):
    quote = _free(pg_client, world, language="de")
    _add(pg_client, world, quote["id"], "Something", price="1000.00")
    for value in ("8", "10"):
        _call(pg_client, world, "POST", f"/quotes/{quote['id']}/adjustments",
              {"label": "Production fee", "type": "surcharge", "mode": "percent", "value": value}, expect=201)
    _call(pg_client, world, "POST", f"/quotes/{quote['id']}/adjustments",
          {"label": "Rabatt", "type": "discount", "mode": "percent", "value": "5"}, expect=201)
    page = htmllib.unescape(_visible(_preview(pg_client, world, quote["id"])))
    assert "Production fee 8 %" in page and "Production fee 10 %" in page
    assert "Rabatt 5" not in page and "Rabatt" in page  # a name used once prints as typed


# ─── Part 7: payment terms ──────────────────────────────────────────────────


@pytest.mark.parametrize("language", ["de", "en"])
@pytest.mark.parametrize("choice", ["net14", "net30", "blank"])
def test_payment_terms_print_the_chosen_wording_then_the_free_text(pg_client, world, language, choice):
    from apps.api.services.quote_service import PAYMENT_TERMS_WORDING

    quote = _free(pg_client, world, language=language)
    _add(pg_client, world, quote["id"], "Something")
    saved = _call(pg_client, world, "PATCH", f"/quotes/{quote['id']}",
                  {"payment_terms_choice": choice, "payment_terms_text": "2 % Skonto innerhalb von 7 Tagen."})
    assert saved["payment_terms_choice"] == choice
    assert saved["payment_terms_text"] == "2 % Skonto innerhalb von 7 Tagen."
    page = _preview(pg_client, world, quote["id"])
    text_ = htmllib.unescape(_visible(page))
    wording = PAYMENT_TERMS_WORDING.get((language, choice))
    if wording:
        assert wording in text_
        # The wording first, the free text on the next line.
        assert htmllib.unescape(page).index(wording) < htmllib.unescape(page).index("2 % Skonto")
        assert f"{wording}<br>2 % Skonto" in htmllib.unescape(page) or f"{wording}<br/>2 % Skonto" in htmllib.unescape(page)
    else:
        assert not any(w in text_ for w in PAYMENT_TERMS_WORDING.values())
    assert "2 % Skonto innerhalb von 7 Tagen." in text_


def test_blank_terms_with_no_text_print_nothing_and_the_checklist_warns(pg_client, world):
    quote = _free(pg_client, world, language="de")
    _add(pg_client, world, quote["id"], "Something")
    _call(pg_client, world, "PATCH", f"/quotes/{quote['id']}", {"payment_terms_choice": "blank", "payment_terms_text": None})
    text_ = htmllib.unescape(_visible(_preview(pg_client, world, quote["id"])))
    assert "Zahlungsbedingungen" not in text_
    check = pg_client.get(f"/quotes/{quote['id']}/finalize-check", headers=_h(world)).json()
    warnings = [c for c in check["checks"] if c["code"] == "no_payment_terms"]
    assert warnings == [{"code": "no_payment_terms", "message": "No payment terms on this quote.", "blocking": False}]


def test_a_customers_own_terms_still_start_a_new_quote(pg_client, world):
    party = world["orf"]
    party.payment_terms_days = 30
    world["db"].commit()
    quote = _free(pg_client, world)
    assert (quote["payment_terms_choice"], quote["payment_terms_text"]) == ("net30", None)
    party.payment_terms_days = 21
    world["db"].commit()
    quote = _free(pg_client, world, language="en")
    assert quote["payment_terms_choice"] == "blank"
    assert quote["payment_terms_text"] == "Payable within 21 days of the invoice date without deduction."
    party.payment_terms_days = None
    world["db"].commit()
    assert _free(pg_client, world)["payment_terms_choice"] == "blank"


def test_a_finalized_quotes_terms_do_not_change_when_the_wording_does(pg_client, world, s3, gotenberg_stub, monkeypatch):
    from apps.api.services import quote_service

    quote = _free(pg_client, world, language="de")
    _add(pg_client, world, quote["id"], "Something")
    _call(pg_client, world, "PATCH", f"/quotes/{quote['id']}", {"payment_terms_choice": "net14"})
    done = _finalize(pg_client, world, quote["id"])
    old = quote_service.PAYMENT_TERMS_WORDING[("de", "net14")]
    monkeypatch.setitem(quote_service.PAYMENT_TERMS_WORDING, ("de", "net14"), "Sofort zahlbar.")
    text_ = htmllib.unescape(_visible(_preview(pg_client, world, done["id"])))
    assert old in text_ and "Sofort zahlbar." not in text_
