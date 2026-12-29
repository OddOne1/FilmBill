"""Receipts (RC1). Real PostgreSQL, the bucket replaced by a fake that records what it holds.

What is asserted is what a person gets: who sees which receipt, what the file
link really serves, and that booking a receipt makes exactly one cost entry in
the budget, with the net amount that was typed and not the receipt's total.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from apps.api.models.project import BudgetActual
from apps.api.models.receipt import Receipt

from .company_factories import make_project
from .test_quotes_api import _budget, _h, _post, _section, world  # noqa: F401
from .test_vault import PDF, FakeS3, png, real_store  # noqa: F401


@pytest.fixture
def s3(world, monkeypatch):  # noqa: F811 - after `world`, so it replaces pg_client's MagicMock
    fake = FakeS3()
    monkeypatch.setattr("apps.api.services.s3_service.get_s3_client", lambda *a, **k: fake)
    monkeypatch.setattr("apps.api.routers.files.get_s3_client", lambda *a, **k: fake)
    return fake


def _upload(client, world, role="staff", *, data=None, filename="receipt.png", amount="24.90", project=True, expect=201, **form):
    # `paid_by=None` leaves the field out of the form.
    body = {"amount": amount, "paid_by": "company_card", **form}
    body = {k: v for k, v in body.items() if v is not None}
    if project:
        body["project_id"] = world["project"]["id"] if project is True else str(project)
    response = client.post(
        "/receipts", headers=_h(world, role), files={"file": (filename, data if data is not None else png())}, data=body
    )
    assert response.status_code == expect, response.text
    return response.json()


def _list(client, world, role, **query):
    response = client.get("/receipts", headers=_h(world, role), params=query)
    assert response.status_code == 200, response.text
    return response.json()


def _act(client, world, receipt_id, verb, role="producer", body=None, expect=200):
    response = client.post(f"/receipts/{receipt_id}/{verb}", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _a_budget(client, world):
    budget = _budget(client, world)
    section = _section(client, world, budget["id"], "Equipment")
    return budget, section


def _book_body(budget, section, amount="20.75", **extra):
    return {"budget_id": budget["id"], "section_id": section["id"], "amount": amount, "incurred_on": "2026-06-02",
            "payee_text": "Tankstelle", **extra}


def _actuals(world):
    return world["db"].query(BudgetActual).filter(BudgetActual.voided_at.is_(None)).all()


# ─── Uploading and seeing ───────────────────────────────────────────────────


def test_crew_uploads_a_receipt_and_the_stored_file_is_the_one_sent(pg_client, world, s3):
    sent = png((10, 200, 10))
    row = _upload(pg_client, world, data=sent, amount="24.90", note="Fuel", paid_by="own_pocket")
    assert (row["amount"], row["currency"], row["paid_by"], row["status"]) == ("24.90", "EUR", "own_pocket", "open")
    assert row["project_name"] == "Spot Sommer 2026" and row["is_own"] and row["can_change"]
    link = pg_client.get(f"/receipts/{row['id']}/link", headers=_h(world, "staff")).json()
    assert link["inline"] is True
    served = pg_client.get(link["url"])
    assert served.status_code == 200 and served.content == sent
    assert row["thumb_url"] and pg_client.get(row["thumb_url"]).status_code == 200


def test_a_receipt_without_a_project_is_possible(pg_client, world, s3):
    row = _upload(pg_client, world, project=False, data=PDF, filename="paper.pdf")
    assert row["project_id"] is None and row["project_name"] is None
    assert [r["id"] for r in _list(pg_client, world, "producer", no_project=True)["items"]] == [row["id"]]
    assert _list(pg_client, world, "producer", project_id=world["project"]["id"])["total"] == 0


def test_crew_see_only_their_own_and_people_with_budget_rights_see_all(pg_client, world, s3):
    mine = _upload(pg_client, world, "staff", data=png((1, 1, 1)))
    theirs = _upload(pg_client, world, "producer", data=png((2, 2, 2)))

    crew = _list(pg_client, world, "staff")
    assert [r["id"] for r in crew["items"]] == [mine["id"]] and not crew["sees_all"] and not crew["can_book"]
    for path in (f"/receipts/{theirs['id']}", f"/receipts/{theirs['id']}/link"):
        assert pg_client.get(path, headers=_h(world, "staff")).status_code == 404
    assert pg_client.patch(f"/receipts/{theirs['id']}", headers=_h(world, "staff"), json={"note": "x"}).status_code == 404
    assert pg_client.delete(f"/receipts/{theirs['id']}", headers=_h(world, "staff")).status_code == 404

    for role in ("owner", "admin", "producer", "accountant"):
        assert {r["id"] for r in _list(pg_client, world, role)["items"]} == {mine["id"], theirs["id"]}, role
    assert _list(pg_client, world, "accountant")["can_book"] is False
    _upload(pg_client, world, "tax_advisor", expect=404)
    assert _list(pg_client, world, "stranger")["total"] == 0


def test_what_is_not_a_receipt_is_refused_and_stores_nothing(pg_client, world, s3):
    for amount in ("0", "-5", "abc", "1.234"):
        _upload(pg_client, world, amount=amount, expect=422)
    _upload(pg_client, world, data=b"<html><script>x</script></html>", filename="x.png", expect=422)
    _upload(pg_client, world, data=b"a;b;c\n1;2;3\n", filename="x.csv", expect=422)
    _upload(pg_client, world, paid_by="somebody", expect=422)
    _upload(pg_client, world, project=uuid.uuid4(), expect=404)
    assert _list(pg_client, world, "owner")["total"] == 0
    assert not [k for k in s3.objects if k.startswith("receipts/")]


def test_another_companys_project_budget_and_cost_are_not_found(pg_client, world, s3):
    budget, section = _a_budget(pg_client, world)
    body = {"amount": "3.00", "project_id": world["project"]["id"], "paid_by": "cash"}
    refused = pg_client.post("/receipts", headers=_h(world, "stranger"), files={"file": ("r.png", png())}, data=body)
    assert refused.status_code == 404, refused.text
    theirs = pg_client.post("/receipts", headers=_h(world, "stranger"), files={"file": ("r.png", png())}, data={"amount": "3.00", "paid_by": "cash"})
    assert theirs.status_code == 201, theirs.text
    for verb, payload in (("book", _book_body(budget, section)), ("attach", {"budget_id": budget["id"], "actual_id": str(uuid.uuid4())})):
        answer = pg_client.post(f"/receipts/{theirs.json()['id']}/{verb}", headers=_h(world, "stranger"), json=payload)
        assert answer.status_code == 404, answer.text
    assert _actuals(world) == []


def test_the_same_file_twice_is_refused_for_one_person_and_flagged_across_people(pg_client, world, s3):
    _upload(pg_client, world, "staff")
    again = _upload(pg_client, world, "staff", expect=409)
    assert "already uploaded" in again["detail"]
    # Somebody else's copy is not refused (that would tell crew what others uploaded) but the books see the pair.
    second = _upload(pg_client, world, "producer")
    assert second["same_file_count"] == 2
    assert [r["same_file_count"] for r in _list(pg_client, world, "staff")["items"]] == [1]


def test_an_open_receipt_can_be_changed_and_deleted_by_its_uploader(pg_client, world, s3):
    row = _upload(pg_client, world, "staff")
    changed = pg_client.patch(f"/receipts/{row['id']}", headers=_h(world, "staff"), json={"amount": "30.00", "project_id": None, "note": "Taxi"})
    assert changed.status_code == 200, changed.text
    assert (changed.json()["amount"], changed.json()["project_id"], changed.json()["note"]) == ("30.00", None, "Taxi")
    assert pg_client.delete(f"/receipts/{row['id']}", headers=_h(world, "staff")).status_code == 204
    assert _list(pg_client, world, "owner")["total"] == 0
    # Hidden, not destroyed: the row and the bytes stay.
    kept = world["db"].get(Receipt, uuid.UUID(row["id"]))
    assert kept.deleted_at is not None and kept.s3_key in s3.objects
    # And the same file may be uploaded again after a delete.
    _upload(pg_client, world, "staff")


# ─── Booking ────────────────────────────────────────────────────────────────


def test_booking_makes_one_cost_entry_with_the_net_amount_typed(pg_client, world, s3):
    budget, section = _a_budget(pg_client, world)
    row = _upload(pg_client, world, "staff", amount="24.90", note="Fuel", paid_by="own_pocket")
    _act(pg_client, world, row["id"], "book", role="staff", body=_book_body(budget, section), expect=404)
    _act(pg_client, world, row["id"], "book", role="accountant", body=_book_body(budget, section), expect=404)
    booked = _act(pg_client, world, row["id"], "book", body=_book_body(budget, section, amount="20.75"))

    [actual] = _actuals(world)
    assert actual.amount == Decimal("20.75") and actual.description == "Fuel" and actual.payee_text == "Tankstelle"
    assert booked["status"] == "filed" and booked["cost"]["amount"] == "20.75" and booked["cost"]["budget_id"] == budget["id"]
    assert booked["amount"] == "24.90"
    tracking = pg_client.get(f"/budgets/{budget['id']}/tracking", headers=_h(world)).json()
    assert tracking["budget"]["actual"] == "20.75"
    # Once only, and the crew member can no longer change it.
    _act(pg_client, world, row["id"], "book", body=_book_body(budget, section), expect=409)
    assert len(_actuals(world)) == 1
    assert pg_client.delete(f"/receipts/{row['id']}", headers=_h(world, "staff")).status_code == 409
    assert pg_client.patch(f"/receipts/{row['id']}", headers=_h(world, "staff"), json={"amount": "1.00"}).status_code == 409
    mine = _list(pg_client, world, "staff")["items"][0]
    assert mine["status"] == "filed" and mine["cost"] is None, "crew must not see the budget entry"
    # Who paid can still be put right by whoever books.
    fixed = pg_client.patch(f"/receipts/{row['id']}", headers=_h(world, "producer"), json={"paid_by": "cash"})
    assert fixed.status_code == 200 and fixed.json()["paid_by"] == "cash"


def test_a_receipt_of_no_project_takes_the_project_of_the_budget_it_is_booked_on(pg_client, world, s3):
    budget, section = _a_budget(pg_client, world)
    row = _upload(pg_client, world, project=False)
    booked = _act(pg_client, world, row["id"], "book", body=_book_body(budget, section))
    assert booked["project_id"] == world["project"]["id"]


def test_booking_is_refused_for_a_closed_budget_and_for_another_projects_budget(pg_client, world, s3):
    budget, section = _a_budget(pg_client, world)
    other = make_project(world["db"], world["company"], name="Other", project_number="PRJ-2026-099")
    world["db"].commit()
    elsewhere = _upload(pg_client, world, data=png((5, 5, 5)), project=other.id)
    refused = _act(pg_client, world, elsewhere["id"], "book", body=_book_body(budget, section), expect=409)
    assert "another project" in refused["detail"]
    row = _upload(pg_client, world)
    _post(pg_client, world, f"/budgets/{budget['id']}/lock", expect=200)
    _post(pg_client, world, f"/budgets/{budget['id']}/close", {}, expect=200)
    refused = _act(pg_client, world, row["id"], "book", body=_book_body(budget, section), expect=409)
    assert "closed" in refused["detail"]
    assert _actuals(world) == []


def test_attaching_to_a_cost_already_entered_books_nothing_new(pg_client, world, s3):
    budget, section = _a_budget(pg_client, world)
    made = _post(pg_client, world, f"/budgets/{budget['id']}/actuals", {"section_id": section["id"], "amount": "50.00", "incurred_on": "2026-06-02"})
    actual_id = made["actual"]["id"]
    row = _upload(pg_client, world)
    attached = _act(pg_client, world, row["id"], "attach", body={"budget_id": budget["id"], "actual_id": actual_id})
    assert attached["cost"]["actual_id"] == actual_id and attached["status"] == "filed"
    assert len(_actuals(world)) == 1
    pg_client.post(f"/budgets/{budget['id']}/actuals/{actual_id}/void", headers=_h(world), json={"reason": "wrong"})
    assert _list(pg_client, world, "owner")["items"][0]["cost"]["voided"] is True
    _act(pg_client, world, row["id"], "reopen")
    _act(pg_client, world, row["id"], "attach", body={"budget_id": budget["id"], "actual_id": actual_id}, expect=409)


def test_done_without_a_cost_and_back_again(pg_client, world, s3):
    budget, section = _a_budget(pg_client, world)
    row = _upload(pg_client, world, project=False)
    _act(pg_client, world, row["id"], "done", role="staff", expect=404)
    assert _act(pg_client, world, row["id"], "done")["status"] == "done"
    assert _list(pg_client, world, "owner", status="open")["total"] == 0
    assert _list(pg_client, world, "owner", status="closed")["total"] == 1
    assert _act(pg_client, world, row["id"], "reopen")["status"] == "open"
    _act(pg_client, world, row["id"], "book", body=_book_body(budget, section))
    _act(pg_client, world, row["id"], "reopen")
    assert len(_actuals(world)) == 1, "moving a receipt back does not take the cost out of the budget"


def test_a_project_with_a_receipt_is_not_deleted(pg_client, world, s3):
    other = make_project(world["db"], world["company"], name="Short", project_number="PRJ-2026-098")
    world["db"].commit()
    row = _upload(pg_client, world, project=other.id)
    check = pg_client.get(f"/projects/{other.id}/delete-check", headers=_h(world)).json()
    assert check["can_delete"] is False and any("receipts (1)" in b for b in check["blockers"])
    assert pg_client.delete(f"/receipts/{row['id']}", headers=_h(world, "staff")).status_code == 204
    assert pg_client.get(f"/projects/{other.id}/delete-check", headers=_h(world)).json()["can_delete"] is True
    assert pg_client.post(f"/projects/{other.id}/discard", headers=_h(world)).status_code == 200


# ─── Who paid, paid back, the VAT split, the tax advisor ────────────────────


def test_who_paid_must_be_filled_in(pg_client, world, s3):
    refused = _upload(pg_client, world, paid_by=None, expect=422)
    assert "who paid" in refused["detail"]
    assert not [k for k in s3.objects if k.startswith("receipts/")]
    row = _upload(pg_client, world)
    cleared = pg_client.patch(f"/receipts/{row['id']}", headers=_h(world, "staff"), json={"paid_by": None})
    assert cleared.status_code == 422, cleared.text


def test_a_receipt_from_before_is_closed_only_after_saying_who_paid(pg_client, world, s3):
    row = _upload(pg_client, world)
    world["db"].get(Receipt, uuid.UUID(row["id"])).paid_by = None
    world["db"].commit()
    refused = _act(pg_client, world, row["id"], "done", expect=409)
    assert "who paid" in refused["detail"]
    assert pg_client.patch(f"/receipts/{row['id']}", headers=_h(world, "staff"), json={"paid_by": "cash"}).status_code == 200
    assert _act(pg_client, world, row["id"], "done")["status"] == "done"


def test_own_money_is_ticked_as_paid_back_by_somebody_who_books(pg_client, world, s3):
    company = _upload(pg_client, world, data=png((3, 3, 3)))
    _act(pg_client, world, company["id"], "paid-back", body={"paid_back": True}, expect=409)
    row = _upload(pg_client, world, paid_by="own_pocket")
    assert row["paid_back"] is False and row["can_mark_paid_back"] is False, "crew cannot tick their own"
    for role in ("staff", "accountant", "tax_advisor"):
        _act(pg_client, world, row["id"], "paid-back", role=role, body={"paid_back": True}, expect=404)

    ticked = _act(pg_client, world, row["id"], "paid-back", body={"paid_back": True})
    assert ticked["paid_back"] is True and ticked["paid_back_at"] and ticked["status"] == "open"
    mine = pg_client.get(f"/receipts/{row['id']}", headers=_h(world, "staff")).json()
    assert mine["paid_back"] is True and mine["can_change"] is False and mine["can_delete"] is False
    # The money left the company for this amount: it can be neither changed nor removed while the tick is on.
    assert pg_client.delete(f"/receipts/{row['id']}", headers=_h(world, "staff")).status_code == 409
    for change in ({"amount": "1.00"}, {"paid_by": "cash"}):
        refused = pg_client.patch(f"/receipts/{row['id']}", headers=_h(world, "producer"), json=change)
        assert refused.status_code == 409 and "paid back" in refused.json()["detail"]
    # A closed receipt can be ticked and unticked too.
    _act(pg_client, world, row["id"], "done")
    assert _act(pg_client, world, row["id"], "paid-back", body={"paid_back": False})["paid_back"] is False
    assert _act(pg_client, world, row["id"], "paid-back", body={"paid_back": True})["paid_back"] is True


def test_still_to_pay_back_lists_own_money_that_is_not_ticked_open_or_closed(pg_client, world, s3):
    _upload(pg_client, world, data=png((11, 1, 1)))  # company card: nobody is owed anything
    open_one = _upload(pg_client, world, data=png((12, 1, 1)), paid_by="own_pocket")
    closed = _upload(pg_client, world, data=png((13, 1, 1)), paid_by="own_pocket")
    paid = _upload(pg_client, world, data=png((14, 1, 1)), paid_by="own_pocket")
    theirs = _upload(pg_client, world, "producer", data=png((15, 1, 1)), paid_by="own_pocket")
    _act(pg_client, world, closed["id"], "done")
    _act(pg_client, world, paid["id"], "paid-back", body={"paid_back": True})

    owed = _list(pg_client, world, "owner", unpaid=True)
    assert {r["id"] for r in owed["items"]} == {open_one["id"], closed["id"], theirs["id"]} and owed["total"] == 3
    # Crew see what they are still owed, and nobody else's.
    assert {r["id"] for r in _list(pg_client, world, "staff", unpaid=True)["items"]} == {open_one["id"], closed["id"]}


def test_the_net_is_worked_out_from_the_companys_vat_rates(pg_client, world, s3):
    row = _upload(pg_client, world, amount="24.90")
    answer = pg_client.get(f"/receipts/{row['id']}/vat", headers=_h(world, "producer"))
    assert answer.status_code == 200, answer.text
    by_rate = {Decimal(o["rate"]): (o["net"], o["vat"]) for o in answer.json()["options"]}
    assert by_rate[Decimal("20")] == ("20.75", "4.15")
    assert by_rate[Decimal("10")] == ("22.64", "2.26")
    assert by_rate[Decimal("0")] == ("24.90", "0.00")
    assert all(Decimal(net) + Decimal(vat) == Decimal("24.90") for net, vat in by_rate.values())
    for role in ("staff", "accountant", "tax_advisor"):
        assert pg_client.get(f"/receipts/{row['id']}/vat", headers=_h(world, role)).status_code == 404


def test_the_tax_advisor_sees_every_receipt_and_changes_nothing(pg_client, world, s3):
    budget, section = _a_budget(pg_client, world)
    row = _upload(pg_client, world, paid_by="own_pocket")
    _act(pg_client, world, row["id"], "book", body=_book_body(budget, section))
    advisor = _h(world, "tax_advisor")

    listed = _list(pg_client, world, "tax_advisor")
    assert [r["id"] for r in listed["items"]] == [row["id"]] and listed["sees_all"] and not listed["can_book"]
    seen = pg_client.get(f"/receipts/{row['id']}", headers=advisor).json()
    assert seen["amount"] == "24.90" and seen["paid_by"] == "own_pocket"
    assert seen["cost"] is None, "the budget entry is budget data"
    assert not (seen["can_change"] or seen["can_delete"] or seen["can_mark_paid_back"])
    link = pg_client.get(f"/receipts/{row['id']}/link", headers=advisor)
    assert link.status_code == 200 and pg_client.get(link.json()["url"]).status_code == 200

    assert pg_client.patch(f"/receipts/{row['id']}", headers=advisor, json={"note": "x"}).status_code == 404
    assert pg_client.delete(f"/receipts/{row['id']}", headers=advisor).status_code == 404
    for verb, body in (("done", None), ("reopen", None), ("paid-back", {"paid_back": True})):
        _act(pg_client, world, row["id"], verb, role="tax_advisor", body=body, expect=404)


def test_a_receipt_reaches_the_real_object_store(pg_client, world, real_store):
    sent = png((99, 1, 99))
    row = _upload(pg_client, world, data=sent)
    link = pg_client.get(f"/receipts/{row['id']}/link", headers=_h(world, "staff")).json()
    assert pg_client.get(link["url"]).content == sent
