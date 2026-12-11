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
from .test_quotes_api import _budget, _create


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


def test_a_finalized_invoice_is_never_deleted_it_is_cancelled_with_a_credit_note(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    refused = pg_client.post(f"/invoices/{invoice['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert detail.startswith(f"Invoice {invoice['number']} is finalized") and "credit note" in detail
    assert world["db"].get(Document, uuid.UUID(invoice["id"])).is_active is True

    # The credit note, the way out the message names, is a draft that can itself be deleted…
    note = _credit(pg_client, world, invoice["id"])
    _discard(pg_client, world, f"/credit-notes/{note['id']}/discard")
    assert pg_client.get(f"/credit-notes/{note['id']}", headers=_h(world)).status_code == 404
    # …and the invoice can be credited again afterwards (one draft credit note per invoice).
    note = _credit(pg_client, world, invoice["id"])
    done = _fin(pg_client, world, note["id"], kind="credit-notes")
    refused = pg_client.post(f"/credit-notes/{done['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and f"Credit note {done['number']} is finalized" in refused.json()["detail"]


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
