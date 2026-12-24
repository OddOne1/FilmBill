"""Purchase orders (PO1). Real PostgreSQL.

What these tests are about:

* **a draft moves no figure** and an issued order moves exactly its total, read
  from `GET /budgets/{id}/tracking`, the figure the screens show;
* **issued and then invoiced does not count twice** (D82);
* **numbering**: a draft has no number, issuing takes the next one, a failed
  issue gives it back (gap-free, rule 5);
* **an issued order is final**, and its commitments cannot be edited or voided
  by hand behind the order's back;
* **cancelling** takes the order off the budget with a reason, and is refused
  once part of it is invoiced;
* **another company gets 404** on every route (rule 6); staff get 404 too.
"""

from __future__ import annotations

import hashlib
import uuid
from decimal import Decimal

import pytest

from apps.api.billing.documents.letter import default_layout
from apps.api.models.audit import AuditEvent
from apps.api.models.mail_log import MailLog
from apps.api.models.party import PartyContactPoint
from apps.api.models.project import BudgetCommitment
from apps.api.models.purchase_order import PurchaseOrder, PurchaseOrderDispatch
from apps.api.services import purchase_order_service

from .test_quote_email import eager_celery, mailserver, queue_only, run_worker  # noqa: F401
from .test_quotes_api import _h, gotenberg_stub, s3, world  # noqa: F401


@pytest.fixture(autouse=True)
def _pdf_service(pg_client, gotenberg_stub, s3):
    """Issuing makes and stores the order's PDF. After `pg_client`, which stubs
    the object store with a mock of its own."""
    return gotenberg_stub


@pytest.fixture
def sheet(pg_client, world):
    """A budget with one section and one line, plus a supplier of this company."""
    budget = pg_client.post(f"/projects/{world['project']['id']}/budgets", headers=_h(world), json={"name": "Estimate"}).json()
    section = pg_client.post(f"/budgets/{budget['id']}/sections", headers=_h(world), json={"name": "Equipment", "code": "2100"}).json()
    line = pg_client.post(
        f"/budgets/{budget['id']}/lines", headers=_h(world),
        json={"section_id": section["id"], "description": "Camera package", "quantity": "1", "period_value": "2",
              "period_unit": "day", "factor": "1", "unit_price": "900.00", "unit_cost": "700.00"},
    ).json()
    return {"budget": budget, "section": section, "line": line}


def _body(world, sheet, *, lines=None, **over):
    body = {
        "budget_id": sheet["budget"]["id"], "party_id": str(world["supplier"].id), "order_date": "2026-06-02",
        "payment_terms": "NET30", "delivery_note": "Pick up at the rental house",
        "lines": lines if lines is not None else [
            {"description": "Camera package, 2 days", "quantity": "2", "unit": "day", "unit_price": "700.00",
             "section_id": sheet["section"]["id"], "line_id": sheet["line"]["id"]},
        ],
        **over,
    }
    return body


def _create(client, world, sheet, expect=201, role="owner", **over):
    response = client.post(f"/projects/{world['project']['id']}/purchase-orders", headers=_h(world, role), json=_body(world, sheet, **over))
    assert response.status_code == expect, response.text
    return response.json()


def _post(client, world, path, body=None, expect=200, role="owner"):
    response = client.post(path, headers=_h(world, role), json=body) if body is not None else client.post(path, headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _tracking_line(client, world, sheet):
    response = client.get(f"/budgets/{sheet['budget']['id']}/tracking", headers=_h(world))
    assert response.status_code == 200, response.text
    return response.json()["lines"][sheet["line"]["id"]]


# ─── Money ──────────────────────────────────────────────────────────────────


def test_a_draft_moves_no_figure_and_issuing_sets_its_total_aside(pg_client, world, sheet):
    before = _tracking_line(pg_client, world, sheet)
    order = _create(pg_client, world, sheet)
    assert order["status"] == "draft" and order["number"] is None
    assert order["total"] == "1400.00" and order["lines"][0]["amount"] == "1400.00"
    assert order["lines"][0]["commitment_id"] is None
    assert _tracking_line(pg_client, world, sheet) == before, "a draft order changed a budget figure"

    issued = _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    assert issued["status"] == "issued" and issued["number"].startswith("BE-") and issued["number"].endswith("-0001")
    after = _tracking_line(pg_client, world, sheet)
    assert Decimal(after["committed_open"]) - Decimal(before["committed_open"]) == Decimal("1400.00")
    assert Decimal(after["exposure"]) - Decimal(before["exposure"]) == Decimal("1400.00")
    commitment = world["db"].get(BudgetCommitment, uuid.UUID(issued["lines"][0]["commitment_id"]))
    assert commitment.reference == issued["number"] and commitment.amount == Decimal("1400.00") and commitment.party_id == world["supplier"].id


def test_an_issued_order_that_is_invoiced_in_full_does_not_count_twice(pg_client, world, sheet):
    order = _post(pg_client, world, f"/purchase-orders/{_create(pg_client, world, sheet)['id']}/issue")
    commitment_id = order["lines"][0]["commitment_id"]
    actual = pg_client.post(
        f"/budgets/{sheet['budget']['id']}/actuals", headers=_h(world),
        json={"section_id": sheet["section"]["id"], "line_id": sheet["line"]["id"], "commitment_id": commitment_id,
              "amount": "1400.00", "incurred_on": "2026-06-10", "reference": "RE-77", "party_id": str(world["supplier"].id)},
    )
    assert actual.status_code == 201, actual.text
    line = _tracking_line(pg_client, world, sheet)
    assert Decimal(line["exposure"]) == Decimal("1400.00"), "order plus its own invoice was counted twice"
    assert Decimal(line["committed_open"]) == Decimal("0.00")
    shown = pg_client.get(f"/purchase-orders/{order['id']}", headers=_h(world)).json()
    assert shown["status"] == "closed", "an order whose every line is invoiced should read as closed"


def test_the_line_amount_is_rounded_once_from_quantity_times_price(pg_client, world, sheet):
    order = _create(pg_client, world, sheet, lines=[
        {"description": "Gaffer tape", "quantity": "3", "unit_price": "3.3333", "section_id": sheet["section"]["id"]},
    ])
    assert order["lines"][0]["amount"] == "10.00" and order["total"] == "10.00"
    assert order["lines"][0]["line_id"] is None


# ─── Numbering ──────────────────────────────────────────────────────────────


def test_numbers_are_taken_at_issue_in_order_and_a_failed_issue_gives_the_number_back(pg_client, world, sheet, monkeypatch):
    first, second, third = (_create(pg_client, world, sheet) for _ in range(3))
    assert first["number"] is None and third["number"] is None
    a = _post(pg_client, world, f"/purchase-orders/{first['id']}/issue")

    real = purchase_order_service.tracking.create_commitment

    def boom(*args, **kwargs):
        raise purchase_order_service.tracking.TrackingError("The budget place was removed.")

    monkeypatch.setattr(purchase_order_service.tracking, "create_commitment", boom)
    failed = pg_client.post(f"/purchase-orders/{second['id']}/issue", headers=_h(world))
    assert failed.status_code == 409 and "budget place" in failed.json()["detail"]
    monkeypatch.setattr(purchase_order_service.tracking, "create_commitment", real)

    b = _post(pg_client, world, f"/purchase-orders/{second['id']}/issue")
    c = _post(pg_client, world, f"/purchase-orders/{third['id']}/issue")
    seq = [int(x["number"].rsplit("-", 1)[1]) for x in (a, b, c)]
    assert seq == [1, 2, 3], f"the order numbers have a gap or a repeat: {seq}"
    world["db"].expire_all()
    assert world["db"].query(PurchaseOrder).filter(PurchaseOrder.id == uuid.UUID(second["id"])).one().status == "issued"


def test_an_order_without_lines_cannot_be_issued_and_says_why(pg_client, world, sheet):
    empty = _create(pg_client, world, sheet, lines=[])
    response = pg_client.post(f"/purchase-orders/{empty['id']}/issue", headers=_h(world))
    assert response.status_code == 422 and "no lines" in response.json()["detail"]


# ─── Finality ───────────────────────────────────────────────────────────────


def test_an_issued_order_cannot_be_changed_or_issued_twice(pg_client, world, sheet):
    order = _post(pg_client, world, f"/purchase-orders/{_create(pg_client, world, sheet)['id']}/issue")
    put = pg_client.put(
        f"/purchase-orders/{order['id']}", headers=_h(world),
        json={"party_id": str(world["supplier"].id), "order_date": "2026-06-03", "lines": []},
    )
    assert put.status_code == 409 and order["number"] in put.json()["detail"]
    again = pg_client.post(f"/purchase-orders/{order['id']}/issue", headers=_h(world))
    assert again.status_code == 409 and "already been issued" in again.json()["detail"]


def test_a_draft_can_be_changed_and_its_lines_are_replaced(pg_client, world, sheet):
    order = _create(pg_client, world, sheet)
    changed = pg_client.put(
        f"/purchase-orders/{order['id']}", headers=_h(world),
        json={"party_id": str(world["supplier"].id), "order_date": "2026-06-05", "payment_terms": "14 days",
              "lines": [{"description": "Lens set", "quantity": "1", "unit_price": "250.00", "section_id": sheet["section"]["id"]}]},
    )
    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert body["order_date"] == "2026-06-05" and body["payment_terms"] == "14 days"
    assert [l["description"] for l in body["lines"]] == ["Lens set"] and body["total"] == "250.00"


def test_the_commitments_of_an_order_cannot_be_edited_or_voided_by_hand(pg_client, world, sheet):
    order = _post(pg_client, world, f"/purchase-orders/{_create(pg_client, world, sheet)['id']}/issue")
    cid = order["lines"][0]["commitment_id"]
    edit = pg_client.patch(f"/budgets/{sheet['budget']['id']}/commitments/{cid}", headers=_h(world), json={"amount": "1.00"})
    assert edit.status_code == 409 and order["number"] in edit.json()["detail"]
    void = pg_client.post(f"/budgets/{sheet['budget']['id']}/commitments/{cid}/void", headers=_h(world), json={"reason": "oops"})
    assert void.status_code == 409 and "Cancel the purchase order" in void.json()["detail"]
    assert Decimal(_tracking_line(pg_client, world, sheet)["committed_open"]) == Decimal("1400.00")


# ─── Cancelling ─────────────────────────────────────────────────────────────


def test_cancelling_takes_the_order_off_the_budget_and_keeps_the_reason(pg_client, world, sheet):
    before = _tracking_line(pg_client, world, sheet)
    order = _post(pg_client, world, f"/purchase-orders/{_create(pg_client, world, sheet)['id']}/issue")
    assert pg_client.post(f"/purchase-orders/{order['id']}/cancel", headers=_h(world), json={"reason": "  "}).status_code == 422
    done = _post(pg_client, world, f"/purchase-orders/{order['id']}/cancel", {"reason": "Rental house is booked out"})
    assert done["status"] == "cancelled" and done["cancel_reason"] == "Rental house is booked out"
    assert _tracking_line(pg_client, world, sheet) == before, "a cancelled order still moves the budget"
    assert pg_client.post(f"/purchase-orders/{order['id']}/cancel", headers=_h(world), json={"reason": "again"}).status_code == 409
    world["db"].expire_all()
    actions = [e.action for e in world["db"].query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(order["id"])).order_by(AuditEvent.created_at)]
    assert actions == ["purchase_order.created", "purchase_order.issued", "purchase_order.cancelled"]


def test_a_part_invoiced_order_cannot_be_cancelled(pg_client, world, sheet):
    order = _post(pg_client, world, f"/purchase-orders/{_create(pg_client, world, sheet)['id']}/issue")
    pg_client.post(
        f"/budgets/{sheet['budget']['id']}/actuals", headers=_h(world),
        json={"section_id": sheet["section"]["id"], "commitment_id": order["lines"][0]["commitment_id"], "amount": "500.00", "incurred_on": "2026-06-10"},
    )
    refused = pg_client.post(f"/purchase-orders/{order['id']}/cancel", headers=_h(world), json={"reason": "changed my mind"})
    assert refused.status_code == 409 and "already invoiced" in refused.json()["detail"]
    assert pg_client.get(f"/purchase-orders/{order['id']}", headers=_h(world)).json()["status"] == "issued"


def test_a_cancelled_draft_is_possible_and_never_numbered(pg_client, world, sheet):
    order = _create(pg_client, world, sheet)
    done = _post(pg_client, world, f"/purchase-orders/{order['id']}/cancel", {"reason": "Not needed"})
    assert done["status"] == "cancelled" and done["number"] is None


# ─── Project delete ─────────────────────────────────────────────────────────


def test_a_project_with_an_issued_order_cannot_be_deleted_but_one_with_only_a_draft_can(pg_client, world, sheet):
    _create(pg_client, world, sheet)
    ok = pg_client.get(f"/projects/{world['project']['id']}/delete-check", headers=_h(world))
    assert ok.status_code == 200, ok.text
    assert not ok.json()["blockers"], ok.json()
    order = _create(pg_client, world, sheet)
    _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    blocked = pg_client.get(f"/projects/{world['project']['id']}/delete-check", headers=_h(world)).json()
    assert any("issued purchase orders" in b for b in blocked["blockers"]), blocked


# ─── Who may see and change them ────────────────────────────────────────────


def test_another_company_and_staff_get_404_on_every_route(pg_client, world, sheet):
    order = _post(pg_client, world, f"/purchase-orders/{_create(pg_client, world, sheet)['id']}/issue")
    pid, oid = world["project"]["id"], order["id"]
    for who in ("stranger", "staff"):
        h = _h(world, who)
        assert pg_client.get(f"/projects/{pid}/purchase-orders", headers=h).status_code == 404
        assert pg_client.get(f"/purchase-orders/{oid}", headers=h).status_code == 404
        assert pg_client.post(f"/projects/{pid}/purchase-orders", headers=h, json=_body(world, sheet)).status_code == 404
        assert pg_client.put(f"/purchase-orders/{oid}", headers=h, json={"party_id": str(world["supplier"].id), "order_date": "2026-06-03", "lines": []}).status_code == 404
        assert pg_client.post(f"/purchase-orders/{oid}/issue", headers=h).status_code == 404
        assert pg_client.post(f"/purchase-orders/{oid}/cancel", headers=h, json={"reason": "x"}).status_code == 404


def test_a_supplier_or_budget_of_another_company_is_not_found(pg_client, world, sheet):
    stranger = _create(pg_client, world, sheet, expect=404, party_id=str(world["other_customer"].id))
    assert stranger  # a 404 body, the status was asserted in _create
    nowhere = _create(pg_client, world, sheet, expect=404, budget_id=str(uuid.uuid4()))
    assert nowhere


def test_a_line_on_a_section_of_another_budget_is_not_found(pg_client, world, sheet):
    other = pg_client.post(f"/projects/{world['project']['id']}/budgets", headers=_h(world), json={"name": "Variant"}).json()
    section = pg_client.post(f"/budgets/{other['id']}/sections", headers=_h(world), json={"name": "Studio", "code": "3100"}).json()
    _create(pg_client, world, sheet, expect=404, lines=[{"description": "Studio", "quantity": "1", "unit_price": "10", "section_id": section["id"]}])


def test_producers_can_write_and_accountants_can_only_read(pg_client, world, sheet):
    _create(pg_client, world, sheet, role="producer")
    _create(pg_client, world, sheet, role="accountant", expect=404)
    listed = pg_client.get(f"/projects/{world['project']['id']}/purchase-orders", headers=_h(world, "accountant"))
    assert listed.status_code == 200 and len(listed.json()["orders"]) == 1


def test_the_openapi_document_has_no_delete_route_for_orders(pg_client):
    paths = pg_client.get("/openapi.json").json()["paths"]
    for path, ops in paths.items():
        if "purchase-orders" in path:
            assert "delete" not in ops, f"{path} offers DELETE"


# ─── Net and gross (PO1b) ───────────────────────────────────────────────────


def _codes(world):
    from apps.api.models.tax import TaxCode

    rows = world["db"].query(TaxCode).filter(TaxCode.company_id == world["company"].id, TaxCode.is_active.is_(True)).order_by(TaxCode.rate.desc()).all()
    assert len(rows) >= 2, "the seeded Austrian pack should give at least two active codes"
    return rows


def _taxed(world, sheet, code, price="100.00"):
    return {"description": "Item", "quantity": "1", "unit_price": price, "section_id": sheet["section"]["id"], "tax_code_id": str(code.id)}


def test_an_order_whose_lines_all_name_a_tax_code_shows_net_vat_and_gross_from_the_engine(pg_client, world, sheet):
    high, low = _codes(world)[0], _codes(world)[-1]
    order = _create(pg_client, world, sheet, lines=[_taxed(world, sheet, high, "100.00"), _taxed(world, sheet, low, "50.00")])
    expected_vat = (Decimal("100.00") * high.rate / 100) + (Decimal("50.00") * low.rate / 100)
    assert order["total"] == "150.00"
    assert Decimal(order["vat"]) == expected_vat.quantize(Decimal("0.01"))
    assert Decimal(order["gross"]) == Decimal("150.00") + Decimal(order["vat"])
    assert order["lines"][0]["tax_code"] == high.code
    # The budget still sets aside the NET amount (D84).
    issued = _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    commitments = [world["db"].get(BudgetCommitment, uuid.UUID(l["commitment_id"])) for l in issued["lines"]]
    assert sum(c.amount for c in commitments) == Decimal("150.00"), "the budget must be charged net, never gross"
    assert issued["gross"] == order["gross"]


def test_vat_is_unknown_not_zero_while_any_line_names_no_tax_code(pg_client, world, sheet):
    code = _codes(world)[0]
    order = _create(pg_client, world, sheet, lines=[_taxed(world, sheet, code), {"description": "Tape", "quantity": "1", "unit_price": "5", "section_id": sheet["section"]["id"]}])
    assert order["vat"] is None and order["gross"] is None and order["total"] == "105.00"


def test_an_issued_orders_vat_does_not_follow_a_rate_edited_later(pg_client, world, sheet):
    code = _codes(world)[0]
    order = _create(pg_client, world, sheet, lines=[_taxed(world, sheet, code, "100.00")])
    issued = _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    before = issued["vat"]
    code.rate = Decimal("5.0000")
    world["db"].commit()
    after = pg_client.get(f"/purchase-orders/{order['id']}", headers=_h(world)).json()
    assert after["vat"] == before, "a later rate change rewrote an issued order"


def test_a_tax_code_of_another_company_is_not_found_and_a_switched_off_one_is_refused(pg_client, world, sheet):
    from apps.api.models.tax import TaxCode

    other = world["db"].query(TaxCode).filter(TaxCode.company_id == world["other"].id).first()
    if other is not None:
        _create(pg_client, world, sheet, expect=404, lines=[{"description": "x", "quantity": "1", "unit_price": "1", "section_id": sheet["section"]["id"], "tax_code_id": str(other.id)}])
    off = _codes(world)[-1]
    off.is_active = False
    world["db"].commit()
    refused = pg_client.post(
        f"/projects/{world['project']['id']}/purchase-orders", headers=_h(world),
        json=_body(world, sheet, lines=[_taxed(world, sheet, off)]),
    )
    assert refused.status_code == 409 and off.code in refused.json()["detail"]


def test_the_list_offers_the_active_tax_codes_for_the_form(pg_client, world, sheet):
    listed = pg_client.get(f"/projects/{world['project']['id']}/purchase-orders", headers=_h(world, "producer")).json()
    assert {c["code"] for c in listed["tax_codes"]} == {c.code for c in _codes(world)}


# ─── the order as a document (DD5a) ─────────────────────────────────────────


def _pdf(client, world, order_id, expect=200, role="owner"):
    response = client.get(f"/purchase-orders/{order_id}/pdf", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response


def _page(stub) -> str:
    return stub["pages"][-1].decode()


def test_issuing_stores_a_pdf_of_the_order_and_the_download_is_that_file(pg_client, world, sheet, _pdf_service):
    high = _codes(world)[0]
    order = _create(pg_client, world, sheet, lines=[_taxed(world, sheet, high, "200.00")], notes_to_supplier="Bring the case")
    issued = _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")

    page = _page(_pdf_service)
    assert f"Bestellung {issued['number']}" in page or f"Purchase order {issued['number']}" in page
    assert world["supplier"].name in page and "Item" in page
    assert "Pick up at the rental house" in page and "NET30" in page and "Bring the case" in page
    for amount in (issued["total"], issued["vat"], issued["gross"]):
        whole, cents = amount.split(".")
        assert f"{whole}.{cents}" in page or f"{whole},{cents}" in page, amount
    assert "watermark\"" not in page

    renders = len(_pdf_service["pages"])
    first = _pdf(pg_client, world, order["id"])
    assert first.headers["content-type"] == "application/pdf" and issued["number"] in first.headers["content-disposition"]
    row = world["db"].get(PurchaseOrder, uuid.UUID(order["id"]))
    world["db"].refresh(row)
    assert hashlib.sha256(first.content).hexdigest() == row.pdf_sha256 and row.layout_snapshot
    # Renaming the supplier changes nothing that was ordered.
    world["supplier"].name = "Somebody else"
    world["db"].commit()
    assert _pdf(pg_client, world, order["id"]).content == first.content
    assert len(_pdf_service["pages"]) == renders, "the stored PDF was rendered again"


def test_a_draft_prints_watermarked_without_a_number_and_stores_nothing(pg_client, world, sheet, _pdf_service):
    order = _create(pg_client, world, sheet)
    _pdf(pg_client, world, order["id"])
    page = _page(_pdf_service)
    assert 'class="watermark"' in page and "BE-" not in page
    row = world["db"].get(PurchaseOrder, uuid.UUID(order["id"]))
    assert row.pdf_key is None


def test_an_order_without_tax_codes_states_the_net_only_and_says_so(pg_client, world, sheet, _pdf_service):
    order = _create(pg_client, world, sheet)
    _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    page = _page(_pdf_service)
    assert "1.400,00" in page or "1,400.00" in page
    assert 'class="gross"' not in page and 'class="vat"' not in page
    assert "netto" in page or "net of VAT" in page


def test_a_pdf_service_that_does_not_answer_refuses_the_issue_and_keeps_the_number(pg_client, world, sheet, _pdf_service):
    order = _create(pg_client, world, sheet)
    _pdf_service["fail"] = True
    _post(pg_client, world, f"/purchase-orders/{order['id']}/issue", expect=502)
    row = world["db"].get(PurchaseOrder, uuid.UUID(order["id"]))
    world["db"].refresh(row)
    assert (row.status, row.number) == ("draft", None)
    _pdf_service["fail"] = False
    assert _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")["number"].endswith("-0001")


def test_an_order_issued_before_there_was_a_pdf_gets_one_on_first_download(pg_client, world, sheet, _pdf_service):
    order = _create(pg_client, world, sheet)
    _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    row = world["db"].get(PurchaseOrder, uuid.UUID(order["id"]))
    world["db"].refresh(row)
    row.pdf_key = row.pdf_sha256 = None
    before = world["supplier"].name
    world["supplier"].name = "Renamed since"
    world["db"].commit()
    body = _pdf(pg_client, world, order["id"]).content
    world["db"].refresh(row)
    assert hashlib.sha256(body).hexdigest() == row.pdf_sha256
    # The supplier as frozen at issue, not as the contact reads today.
    assert before in _page(_pdf_service) and "Renamed since" not in _page(_pdf_service)


def test_a_layout_chosen_for_purchase_orders_is_the_one_printed(pg_client, world, sheet, _pdf_service):
    blocks = [{"id": b["id"], "type": b["type"]} for b in default_layout("purchase_order")["blocks"] if b["type"] != "closing_text"]
    layout = pg_client.post("/documents/letter/layouts", headers=_h(world), json={"name": "Short order", "blocks": blocks}).json()
    used = pg_client.post(
        f"/documents/letter/layouts/{layout['id']}/use", headers=_h(world), json={"doc_type": "purchase_order", "language": None}
    )
    assert used.status_code == 200, used.text
    order = _create(pg_client, world, sheet)
    _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    page = _page(_pdf_service)
    assert "best\u00e4tigen Sie" not in page and "Please confirm this order" not in page
    assert "wir bestellen" in page or "we would like to order" in page


def test_the_designer_previews_a_purchase_order_with_a_supplier_and_its_terms(pg_client, world):
    response = pg_client.post(
        "/documents/letter/preview", headers=_h(world), json={"doc_type": "purchase_order", "language": "de"}
    )
    assert response.status_code == 200, response.text
    html = response.json()["html"]
    assert "Bestellung BE-2026-0007" in html and "Muster Verleih GmbH" in html and "Zahlbar innerhalb" in html
    assert "3 Tage" in html and "wir bestellen wie folgt" in html
    assert "UID-Nr. Lieferant" in html and "UID-Nr. Kunde" not in html


# ─── Sending to the supplier (DD5b) ──────────────────────────────────────────

SUPPLIER_MAIL = "bestellung@verleih.example"


def _supplier_address(world, value=SUPPLIER_MAIL):
    world["db"].add(PartyContactPoint(
        company_id=world["company"].id, party_id=world["supplier"].id, kind="email", value=value,
        is_primary=True, purpose="general",
    ))
    world["db"].commit()


def _issued_order(pg_client, world, sheet, **over):
    return _post(pg_client, world, f"/purchase-orders/{_create(pg_client, world, sheet, **over)['id']}/issue")


def _draft(pg_client, world, order, expect=200, role="owner"):
    response = pg_client.get(f"/purchase-orders/{order['id']}/email-draft", headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _send(pg_client, world, order, expect=202, **over):
    body = {"to": [SUPPLIER_MAIL], "cc": [], "subject": "Bestellung {number}", "body": "Guten Tag an {supplier_name}.",
            "copy_to_me": False, "send_again": False, **over}
    return _post(pg_client, world, f"/purchase-orders/{order['id']}/send-email", body, expect=expect)


def _mail_rows(world, order):
    world["db"].expire_all()
    return world["db"].query(MailLog).filter(MailLog.purchase_order_id == uuid.UUID(order["id"])).all()


def _sends(world, order):
    world["db"].expire_all()
    return world["db"].query(PurchaseOrderDispatch).filter(
        PurchaseOrderDispatch.purchase_order_id == uuid.UUID(order["id"])
    ).all()


def test_the_send_window_starts_with_the_suppliers_address_and_the_wording(pg_client, world, sheet):
    _supplier_address(world)
    order = _issued_order(pg_client, world, sheet)
    draft = _draft(pg_client, world, order)
    assert draft["to"] == [SUPPLIER_MAIL] and draft["earlier"] == [] and draft["warnings"] == []
    assert draft["subject"].startswith(f"Bestellung {order['number']}")
    assert "unsere Bestellung" in draft["body"] and "{" not in draft["body"]
    assert draft["attachment_name"] == f"{order['number']}.pdf" and draft["attachment_bytes"] > 0


def test_the_companys_own_wording_reaches_the_window_and_the_page(pg_client, world, sheet, gotenberg_stub):
    for kind, body in (("email_body", "Hallo {supplier_name}, Nummer {number}."), ("intro", "Eigene Einleitung {number}")):
        saved = pg_client.put(f"/company/document-texts/purchase_order/de/{kind}", headers=_h(world), json={"body": body})
        assert saved.status_code == 200, saved.text
    order = _issued_order(pg_client, world, sheet)
    assert f"Eigene Einleitung {order['number']}" in _page(gotenberg_stub)
    assert _draft(pg_client, world, order)["body"] == f"Hallo {world['supplier'].name}, Nummer {order['number']}."


def test_sending_attaches_the_stored_pdf_and_records_it(pg_client, world, sheet, s3, mailserver, run_worker):
    _supplier_address(world)
    order = _issued_order(pg_client, world, sheet)
    stored = _pdf(pg_client, world, order["id"]).content
    _send(pg_client, world, order)

    message = mailserver.parsed()
    assert message["To"] == SUPPLIER_MAIL and message["Subject"] == f"Bestellung {order['number']}"
    assert world["supplier"].name in message.get_body(("plain",)).get_content()
    (attached,) = message.iter_attachments()
    assert attached.get_filename() == f"{order['number']}.pdf" and attached.get_content() == stored

    (row,) = _mail_rows(world, order)
    assert row.status == "sent" and row.kind == "document" and row.subject == f"Purchase order {order['number']}"
    (dispatch,) = _sends(world, order)
    assert dispatch.recipients["to"] == [SUPPLIER_MAIL] and dispatch.pdf_sha256 == hashlib.sha256(stored).hexdigest()
    shown = pg_client.get(f"/purchase-orders/{order['id']}", headers=_h(world)).json()
    assert shown["emails"][0]["status"] == "sent" and shown["email_pending"] is False
    assert world["db"].query(AuditEvent).filter(
        AuditEvent.entity_id == uuid.UUID(order["id"]), AuditEvent.action == "purchase_order.emailed"
    ).count() == 1

    # Once more needs a tick.
    refused = _send(pg_client, world, order, expect=409)
    assert "already emailed" in refused["detail"]
    assert _draft(pg_client, world, order)["earlier"][0]["to"] == [SUPPLIER_MAIL]


def test_a_draft_or_cancelled_order_cannot_be_sent(pg_client, world, sheet, queue_only):
    order = _create(pg_client, world, sheet)
    assert "Issue it first" in _draft(pg_client, world, order, expect=409)["detail"]
    assert "Issue it first" in _send(pg_client, world, order, expect=409)["detail"]
    _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    _post(pg_client, world, f"/purchase-orders/{order['id']}/cancel", {"reason": "Not needed"})
    assert "cancelled" in _send(pg_client, world, order, expect=409)["detail"]
    assert queue_only == []


def test_an_order_cancelled_while_its_mail_waited_is_not_sent(pg_client, world, sheet, s3, mailserver, queue_only):
    order = _issued_order(pg_client, world, sheet)
    _send(pg_client, world, order)
    ((task, args, kwargs),) = queue_only
    _post(pg_client, world, f"/purchase-orders/{order['id']}/cancel", {"reason": "Not needed"})
    with eager_celery():
        task.apply(args=args, kwargs=kwargs).get()
    assert mailserver.messages == [] and _sends(world, order) == []


def test_a_server_that_refuses_is_recorded_as_not_sent(pg_client, world, sheet, s3, mailserver, run_worker):
    order = _issued_order(pg_client, world, sheet)
    mailserver.refuse_rcpt = True
    _send(pg_client, world, order)
    (row,) = _mail_rows(world, order)
    assert row.status == "failed" and _sends(world, order) == []
    shown = pg_client.get(f"/purchase-orders/{order['id']}", headers=_h(world)).json()
    assert shown["emails"][0]["status"] == "failed" and "Mailbox unavailable" in shown["emails"][0]["detail"]


def test_the_orders_email_can_have_its_own_layout(pg_client, world, sheet, s3, mailserver, run_worker):
    made = pg_client.post("/documents/mail/layouts", headers=_h(world), json={"name": "Orders"})
    assert made.status_code == 201, made.text
    used = pg_client.post(
        f"/documents/mail/layouts/{made.json()['id']}/use", headers=_h(world),
        json={"doc_type": "purchase_order", "language": None},
    )
    assert used.status_code == 200, used.text
    order = _issued_order(pg_client, world, sheet)
    _send(pg_client, world, order)
    html = mailserver.parsed().get_body(("html",)).get_content()
    assert f"Bestellung {order['number']}" in html and "Bestellsumme netto" in html
    assert "IBAN" not in html


def test_an_order_issued_before_it_had_a_pdf_can_still_be_sent(pg_client, world, sheet, s3):
    order = _issued_order(pg_client, world, sheet)
    row = world["db"].get(PurchaseOrder, uuid.UUID(order["id"]))
    row.pdf_key = row.pdf_sha256 = row.pdf_bytes = None
    world["db"].commit()
    assert _draft(pg_client, world, order)["attachment_bytes"] > 0


def test_the_email_designer_previews_an_order_mail(pg_client, world):
    response = pg_client.post(
        "/documents/mail/preview", headers=_h(world), json={"doc_type": "purchase_order", "language": "de"}
    )
    assert response.status_code == 200, response.text
    shown = response.json()
    assert shown["subject"].startswith("Bestellung ") and "{" not in shown["subject"]
    assert "Bestellsumme brutto" in shown["html"]


# ─── An order's own intro and closing (DD5c) ─────────────────────────────────


def _texts(pg_client, world, role="owner"):
    response = pg_client.get(
        f"/projects/{world['project']['id']}/purchase-order-texts", headers=_h(world, role),
        params={"party_id": str(world["supplier"].id)},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_the_form_is_offered_the_companys_texts_already_filled_in(pg_client, world, sheet):
    added = pg_client.post(
        "/company/document-texts", headers=_h(world),
        json={"document_type": "purchase_order", "language": "de", "kind": "intro", "name": "Kurz",
              "body": "An {supplier_name}: {number}"},
    )
    assert added.status_code == 201, added.text
    options = [o for o in _texts(pg_client, world)["options"] if o["kind"] == "intro"]
    assert [(o["name"], o["is_main"]) for o in options] == [(None, True), ("Kurz", False)]
    # The supplier is known; the number is not yet, so it waits in braces.
    assert options[1]["body"] == f"An {world['supplier'].name}: {{number}}"


def test_an_orders_own_text_is_printed_and_an_empty_one_prints_nothing(pg_client, world, sheet, gotenberg_stub):
    order = _issued_order(pg_client, world, sheet, intro_text="Nur für diese Bestellung {number}", closing_text="")
    page = _page(gotenberg_stub)
    assert f"Nur für diese Bestellung {order['number']}" in page
    assert "Bitte bestätigen Sie die Bestellung kurz." not in page
    assert order["intro_text"] == "Nur für diese Bestellung {number}" and order["closing_text"] == ""


def test_without_its_own_text_an_order_follows_the_companys_preset_at_issue(pg_client, world, sheet, gotenberg_stub):
    order = _create(pg_client, world, sheet)
    assert order["intro_text"] is None
    saved = pg_client.put(
        "/company/document-texts/purchase_order/de/intro", headers=_h(world), json={"body": "Neu seit dem Entwurf"}
    )
    assert saved.status_code == 200, saved.text
    _post(pg_client, world, f"/purchase-orders/{order['id']}/issue")
    assert "Neu seit dem Entwurf" in _page(gotenberg_stub)


def test_changing_a_draft_keeps_or_drops_its_own_text_as_sent(pg_client, world, sheet):
    order = _create(pg_client, world, sheet, intro_text="Eigener Anfang")
    body = _body(world, sheet, intro_text="Anderer Anfang")
    del body["budget_id"]
    changed = pg_client.put(f"/purchase-orders/{order['id']}", headers=_h(world), json=body)
    assert changed.status_code == 200, changed.text
    assert changed.json()["intro_text"] == "Anderer Anfang"
    del body["intro_text"]
    reverted = pg_client.put(f"/purchase-orders/{order['id']}", headers=_h(world), json=body)
    assert reverted.json()["intro_text"] is None
