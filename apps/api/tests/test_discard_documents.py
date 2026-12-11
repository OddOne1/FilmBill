"""Deleting a draft quote, invoice or credit note. Real PostgreSQL.

What is promised, and checked against the database and the routes:

* a draft goes: it leaves every list, its own address answers 404, and the
  audit log keeps what it was;
* a finalized one never goes: an invoice or credit note stays on record (BAO
  §132) and is cancelled with a credit note, a quote is withdrawn; the answer
  names that way out;
* deleting leaves no gap: the next finalized document takes the next number;
* a draft revision (version 2) is really removed, so that Revise can make
  version 2 again, and the finalized quote it came from is the current one;
* another company's document, and a role that may not edit, get a 404.
"""

from __future__ import annotations

import uuid

from apps.api.models.audit import AuditEvent
from apps.api.models.document import Document, DocumentLine

from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    BUILDERS,
    SERVICE_PERIOD,
    _credit,
    _fin,
    _final_invoice,
    _finalized_quote,
    _h,
    _inv_get,
    _invoice,
    _invoice_from,
    _patch,
    gotenberg_stub,
    s3,
    world,
)
from .test_quote_revise import _revise
from .test_quotes_api import _budget, _create, _section


def _actions(db, entity_id):
    return [e.action for e in db.query(AuditEvent).filter(AuditEvent.entity_id == entity_id).order_by(AuditEvent.created_at)]


def _discard(client, world, path, expect=200, role="owner"):
    response = client.post(path, headers=_h(world, role), json={})
    assert response.status_code == expect, response.text
    return response.json()


def test_a_draft_quote_is_deleted_leaves_the_list_and_is_audited(pg_client, world, s3):
    quote = _create(pg_client, world, BUILDERS["factors"](pg_client, world))
    assert quote["status"] == "draft"
    ids = lambda: [q["id"] for q in pg_client.get("/quotes", headers=_h(world)).json()["quotes"]]  # noqa: E731
    assert quote["id"] in ids()

    gone = _discard(pg_client, world, f"/quotes/{quote['id']}/discard")
    assert gone["id"] == quote["id"]
    assert quote["id"] not in ids()
    assert pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).status_code == 404
    assert "quote.discarded" in _actions(world["db"], quote["id"])
    # The second click finds nothing, and says so as a 404 (a deleted draft is not there any more).
    assert pg_client.post(f"/quotes/{quote['id']}/discard", headers=_h(world), json={}).status_code == 404


def test_a_finalized_quote_is_not_deleted_and_the_answer_says_withdraw(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    refused = pg_client.post(f"/quotes/{quote['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409
    assert "Withdraw" in refused.json()["detail"] and "finalized" in refused.json()["detail"]
    assert pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).status_code == 200
    # Withdrawing, the path the message names, works.
    done = pg_client.post(f"/quotes/{quote['id']}/withdraw", headers=_h(world), json={"reason": "Customer went elsewhere"})
    assert done.status_code == 200 and done.json()["withdrawn"] is True


def test_deleting_a_draft_leaves_no_gap_in_the_numbers(pg_client, world, s3, gotenberg_stub):
    first = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    draft = _create(pg_client, world, BUILDERS["example"](pg_client, world))
    _discard(pg_client, world, f"/quotes/{draft['id']}/discard")
    third = _finalized_quote(pg_client, world, BUILDERS["rounding"](pg_client, world))
    n = lambda q: int(q["number"].rsplit("-", 1)[1])  # noqa: E731
    assert n(third) == n(first) + 1


def test_a_draft_invoice_is_deleted_and_its_quote_can_be_invoiced_again(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    draft = _invoice_from(pg_client, world, quote)
    _discard(pg_client, world, f"/invoices/{draft['id']}/discard")
    assert pg_client.get(f"/invoices/{draft['id']}", headers=_h(world)).status_code == 404
    assert "invoice.discarded" in _actions(world["db"], draft["id"])
    # The quote shows no invoice any more, and a new one is made without the "already has one" warning.
    assert pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).json()["invoices"] == []
    again = _invoice_from(pg_client, world, quote)
    assert again["id"] != draft["id"]
    shown = pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).json()["invoices"]
    assert [i["id"] for i in shown] == [again["id"]]


def test_a_sent_invoice_is_never_deleted_it_is_cancelled_with_a_credit_note(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    assert pg_client.post(f"/invoices/{invoice['id']}/mark-sent", headers=_h(world), json={"note": "Posted"}).status_code == 200
    refused = pg_client.post(f"/invoices/{invoice['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert f"Invoice {invoice['number']} was sent" in detail and "credit note" in detail
    assert world["db"].get(Document, uuid.UUID(invoice["id"])).is_active is True
    shown = _inv_get(pg_client, world, invoice["id"])
    assert shown["can_discard"] is False and shown["discard_refusal"] == detail

    # The credit note, the way out the message names, is a draft that can itself be deleted…
    note = _credit(pg_client, world, invoice["id"])
    _discard(pg_client, world, f"/credit-notes/{note['id']}/discard")
    assert pg_client.get(f"/credit-notes/{note['id']}", headers=_h(world)).status_code == 404
    # …and the invoice can be credited again afterwards (one draft credit note per invoice).
    note = _credit(pg_client, world, invoice["id"])
    done = _fin(pg_client, world, note["id"], kind="credit-notes")
    refused = pg_client.post(f"/credit-notes/{done['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and f"Credit note {done['number']}" in refused.json()["detail"]
    after = _inv_get(pg_client, world, done["id"], kind="credit-notes")
    assert after["can_discard"] is False


# ─── D286: an owner or admin deletes what was never a record ────────────────


def test_an_owner_deletes_a_finalized_invoice_that_was_never_sent(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    shown = _inv_get(pg_client, world, invoice["id"])
    assert shown["can_discard"] is True and shown["discard_finalized"] is True and shown["discard_refusal"] is None

    gone = _discard(pg_client, world, f"/invoices/{invoice['id']}/discard", role="admin")
    assert gone["id"] == invoice["id"]
    assert pg_client.get(f"/invoices/{invoice['id']}", headers=_h(world)).status_code == 404
    listed = pg_client.get("/invoices", headers=_h(world)).json()
    assert invoice["id"] not in str(listed)
    event = (
        world["db"].query(AuditEvent)
        .filter(AuditEvent.entity_id == invoice["id"], AuditEvent.action == "invoice.deleted_after_finalize").one()
    )
    assert invoice["number"] in (event.reason or "")


def test_only_owner_and_admin_delete_a_numbered_document(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    for role in ("accountant", "producer", "staff"):
        shown = pg_client.get(f"/invoices/{invoice['id']}", headers=_h(world, role))
        if shown.status_code == 200:
            assert shown.json()["can_discard"] is False
        response = pg_client.post(f"/invoices/{invoice['id']}/discard", headers=_h(world, role), json={})
        assert response.status_code in (404, 409), (role, response.text)
        assert world["db"].get(Document, uuid.UUID(invoice["id"])).is_active is True
    _discard(pg_client, world, f"/invoices/{invoice['id']}/discard", role="owner")


def test_an_invoice_that_was_emailed_paid_or_credited_is_not_deleted(pg_client, world, s3, gotenberg_stub):
    from apps.api.models.document import DocumentDispatch

    emailed = _final_invoice(pg_client, world)
    world["db"].add(DocumentDispatch(
        company_id=world["company"].id, document_id=emailed["id"], version=1, method="emailed", note="to the customer",
    ))
    world["db"].commit()
    refused = pg_client.post(f"/invoices/{emailed['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and "was sent" in refused.json()["detail"]

    paid = _final_invoice(pg_client, world)
    from .test_invoices_api import _pay

    _pay(pg_client, world, paid["id"], "10.00")
    refused = pg_client.post(f"/invoices/{paid['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and "payment" in refused.json()["detail"]

    credited = _final_invoice(pg_client, world)
    _credit(pg_client, world, credited["id"])
    refused = pg_client.post(f"/invoices/{credited['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and "Delete that one first" in refused.json()["detail"]
    for row in (emailed, paid, credited):
        assert world["db"].get(Document, uuid.UUID(row["id"])).is_active is True


def test_an_owner_deletes_a_withdrawn_quote_and_not_one_that_is_only_sent(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    shown = pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).json()
    assert shown["can_discard"] is False
    refused = pg_client.post(f"/quotes/{quote['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and "Withdraw it first" in refused.json()["detail"]

    assert pg_client.post(f"/quotes/{quote['id']}/withdraw", headers=_h(world), json={"reason": "Training"}).status_code == 200
    shown = pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).json()
    assert shown["can_discard"] is True and shown["discard_finalized"] is True
    # A producer can edit quotes but not delete a numbered one.
    assert pg_client.post(f"/quotes/{quote['id']}/discard", headers=_h(world, "producer"), json={}).status_code == 409

    _discard(pg_client, world, f"/quotes/{quote['id']}/discard")
    assert pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).status_code == 404
    assert quote["id"] not in [q["id"] for q in pg_client.get("/quotes", headers=_h(world)).json()["quotes"]]
    assert "quote.deleted_after_finalize" in _actions(world["db"], quote["id"])


def test_a_withdrawn_quote_with_an_invoice_made_from_it_is_not_deleted(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    draft = _invoice_from(pg_client, world, quote)
    assert pg_client.post(f"/quotes/{quote['id']}/withdraw", headers=_h(world), json={"reason": "Training"}).status_code == 200
    refused = pg_client.post(f"/quotes/{quote['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and "Delete that one first" in refused.json()["detail"]
    _discard(pg_client, world, f"/invoices/{draft['id']}/discard")
    _discard(pg_client, world, f"/quotes/{quote['id']}/discard")


def test_deleting_a_draft_revision_lets_the_quote_be_revised_again(pg_client, world, s3, gotenberg_stub):
    r1 = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    r2 = _revise(pg_client, world, r1)
    line_ids = [line["id"] for line in r2["lines"]]
    assert line_ids

    _discard(pg_client, world, f"/quotes/{r2['id']}/discard")
    db = world["db"]
    db.expire_all()
    # Really removed — lines too — not just switched off.
    assert db.query(Document).filter(Document.id == r2["id"]).count() == 0
    assert db.query(DocumentLine).filter(DocumentLine.document_id == r2["id"]).count() == 0
    assert "quote.discarded" in _actions(db, r2["id"])
    # Version 1 is the current quote again and can be revised, as version 2 once more.
    current = pg_client.get(f"/quotes/{r1['id']}", headers=_h(world)).json()
    assert current["status"] == "finalized" and current["revise_refusal"] is None
    again = _revise(pg_client, world, r1)
    assert again["version"] == 2 and again["number"] == r1["number"]


def test_another_company_and_a_role_without_edit_get_a_404(pg_client, world, s3):
    quote = _create(pg_client, world, BUILDERS["factors"](pg_client, world))
    assert pg_client.post(f"/quotes/{quote['id']}/discard", headers=_h(world, "stranger"), json={}).status_code == 404
    assert pg_client.post(f"/quotes/{quote['id']}/discard", headers=_h(world, "staff"), json={}).status_code == 404
    assert pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).status_code == 200


# ─── A project with budgets and documents ───────────────────────────────────


def _project_world(client, world):
    return world["project"]["id"]


def _delete_check(client, world, project_id=None):
    response = client.get(f"/projects/{project_id or world['project']['id']}/delete-check", headers=_h(world))
    assert response.status_code == 200, response.text
    return response.json()


def test_a_project_with_budgets_and_draft_documents_is_deleted_with_all_of_them(pg_client, world, s3):
    from sqlalchemy import text

    from apps.api.database import Base
    from apps.api.services import project_service

    quote = _create(pg_client, world, BUILDERS["factors"](pg_client, world))
    invoice = pg_client.post(
        "/invoices", headers=_h(world),
        json={"party_id": str(world["orf"].id), "project_id": world["project"]["id"]},
    )
    assert invoice.status_code == 201, invoice.text
    db = world["db"]
    counts = lambda: {t.name: db.execute(text(f'select count(*) from "{t.name}"')).scalar() for t in Base.metadata.sorted_tables}  # noqa: E731
    before = counts()
    assert before["budgets"] >= 1 and before["document_lines"] >= 1 and before["documents"] == 2

    check = _delete_check(pg_client, world)
    assert check["can_delete"] is True and "2 draft documents" in check["removes"] and "1 budget" in check["removes"]
    _discard(pg_client, world, f"/projects/{world['project']['id']}/discard")

    db.expire_all()
    after = counts()
    for table in ("projects", "documents", "document_lines", "document_groups", "budgets", "budget_sections", "budget_lines"):
        assert after[table] == 0, table
    assert {t for t in before if before[t] != after[t]} - {"audit_events"} <= set(project_service.KNOWN_PROJECT_TABLES)
    # What belongs to the company and not to the project stays: the customer, the number series, the company.
    for table in ("parties", "companies", "number_series"):
        assert after[table] == before[table], table
    assert pg_client.get(f"/quotes/{quote['id']}", headers=_h(world)).status_code == 404
    assert pg_client.get(f"/invoices/{invoice.json()['id']}", headers=_h(world)).status_code == 404


def test_a_finalized_quote_stops_the_delete_and_the_answer_says_archive(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    check = _delete_check(pg_client, world)
    assert check["can_delete"] is False
    assert any(f"Quote {quote['number']}" in b and "finalized" in b for b in check["blockers"])
    refused = pg_client.post(f"/projects/{world['project']['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and "Archive it instead" in refused.json()["detail"]
    # Nothing was touched, and archive — the way out the message names — works.
    assert pg_client.get(f"/projects/{world['project']['id']}", headers=_h(world)).status_code == 200
    assert world["db"].query(Document).filter(Document.project_id == uuid.UUID(world["project"]["id"])).count() >= 1
    archived = pg_client.post(f"/projects/{world['project']['id']}/status", headers=_h(world), json={"status": "archived"})
    assert archived.status_code == 200


def test_a_finalized_invoice_stops_the_delete_too(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    check = _delete_check(pg_client, world)
    assert check["can_delete"] is False
    assert any("finalized documents" in b and invoice["number"] in b for b in check["blockers"])


def test_a_booked_cost_stops_the_delete(pg_client, world, s3):
    budget = _budget(pg_client, world, "Costs")
    section = _section(pg_client, world, budget["id"], "Crew")
    response = pg_client.post(
        f"/budgets/{budget['id']}/actuals", headers=_h(world),
        json={"section_id": section["id"], "incurred_on": "2026-06-02", "amount": "100.00", "description": "Gaffer tape", "party_id": str(world["supplier"].id)},
    )
    assert response.status_code == 201, response.text
    check = _delete_check(pg_client, world)
    assert check["can_delete"] is False and any("cost" in b and "booked" in b for b in check["blockers"])


def test_a_draft_of_another_project_built_on_this_projects_budget_stops_the_delete(pg_client, world, s3):
    quote = _create(pg_client, world, BUILDERS["factors"](pg_client, world))
    # A quote with no project of its own, standing on this project's budget (a rough quote made first).
    world["db"].query(Document).filter(Document.id == uuid.UUID(quote["id"])).update({"project_id": None})
    world["db"].commit()
    check = _delete_check(pg_client, world)
    assert check["can_delete"] is False and any("built on this project's budget" in b for b in check["blockers"])
    assert pg_client.post(f"/projects/{world['project']['id']}/discard", headers=_h(world), json={}).status_code == 409
    assert world["db"].query(Document).filter(Document.id == uuid.UUID(quote["id"])).count() == 1
