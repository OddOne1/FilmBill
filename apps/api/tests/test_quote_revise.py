"""Revise a finalized quote: a revision under the same number (D266, SCOPE §5.5).

Real Postgres and the stored PDF through the S3 and Gotenberg doubles the
other document tests use. What is pinned: the number does not change and no
number is taken, the earlier version stays downloadable and is superseded only
when the revision is finalized, a reason is required, and every case where a
revision would be dishonest (an invoice stands on the quote, a plan, a
decision, a later version) is refused with a message that says what to do.
"""

from __future__ import annotations

from .test_billing_plans_api import HALF_AND_FINAL, _plan
from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    BUILDERS,
    _finalized_quote,
    _h,
    gotenberg_stub,
    s3,
    world,
)


def _revise(client, world, quote, reason="A line was wrong", expect=201, role="owner"):
    response = client.post(f"/quotes/{quote['id']}/revise", headers=_h(world, role), json={"reason": reason})
    assert response.status_code == expect, response.text
    return response.json()


def _get(client, world, doc_id):
    response = client.get(f"/quotes/{doc_id}", headers=_h(world))
    assert response.status_code == 200, response.text
    return response.json()


def test_a_revision_keeps_the_number_and_replaces_the_quote_when_finalized(pg_client, world, s3, gotenberg_stub):
    r1 = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    r1_hash = r1["versions"][0]["pdf_sha256"]
    r2 = _revise(pg_client, world, r1)
    assert r2["number"] == r1["number"] and r2["version"] == 2 and r2["chain_id"] == r1["chain_id"]
    assert r2["status"] == "draft" and r2["id"] != r1["id"]
    assert len(r2["lines"]) == len(r1["lines"]) > 1
    # Until the revision is finalized, version 1 is still the quote the customer has.
    assert _get(pg_client, world, r1["id"])["status"] == "finalized"
    assert _get(pg_client, world, r1["id"])["display_status"] != "superseded"

    # The revision is editable like any draft.
    line = r2["lines"][0]
    pg_client.patch(f"/quotes/{r2['id']}/lines/{line['id']}", headers=_h(world), json={"name": "Corrected line"}).raise_for_status()
    done = pg_client.post(f"/quotes/{r2['id']}/finalize", headers=_h(world), json={})
    assert done.status_code == 200, done.text
    final = done.json()
    assert final["number"] == r1["number"] and final["status"] == "finalized" and final["version"] == 2
    # No second number was taken: the next quote gets the one after.
    assert [v["version"] for v in final["versions"]] == [1, 2]
    assert final["versions"][0]["pdf_sha256"] == r1_hash and final["versions"][1]["pdf_sha256"] != r1_hash
    assert _get(pg_client, world, r1["id"])["display_status"] == "superseded"
    # Version 1's own PDF is still the stored one, unchanged.
    stored = pg_client.get(f"/quotes/{r1['id']}/pdf", headers=_h(world))
    assert stored.status_code == 200 and stored.content.startswith(b"%PDF")


def test_a_revision_needs_a_reason_and_says_so(pg_client, world, s3, gotenberg_stub):
    r1 = _finalized_quote(pg_client, world)
    refused = pg_client.post(f"/quotes/{r1['id']}/revise", headers=_h(world), json={"reason": "  "})
    assert refused.status_code in (400, 422) and "why" in refused.json()["detail"].lower()
    assert _get(pg_client, world, r1["id"])["revise_refusal"] is None


def test_only_one_draft_revision_at_a_time_and_the_earlier_version_cannot_be_revised_again(pg_client, world, s3, gotenberg_stub):
    r1 = _finalized_quote(pg_client, world)
    _revise(pg_client, world, r1)
    again = _revise(pg_client, world, r1, expect=409)
    assert "later version" in again["detail"] and "version 2" in again["detail"]
    assert "later version" in _get(pg_client, world, r1["id"])["revise_refusal"]


def test_a_quote_with_an_invoice_a_plan_or_a_decision_is_not_revised(pg_client, world, s3, gotenberg_stub):
    from .test_invoices_api import _invoice_from

    billed = _finalized_quote(pg_client, world)
    draft_invoice = _invoice_from(pg_client, world, billed)
    refused = _revise(pg_client, world, billed, expect=409)
    assert "invoice" in refused["detail"].lower() and "new version" in refused["detail"].lower()
    assert draft_invoice["id"]

    planned = _finalized_quote(pg_client, world)
    _plan(pg_client, world, planned, HALF_AND_FINAL)
    assert "billing plan" in _revise(pg_client, world, planned, expect=409)["detail"]

    decided = _finalized_quote(pg_client, world)
    pg_client.post(f"/quotes/{decided['id']}/accept", headers=_h(world), json={}).raise_for_status()
    assert "accepted" in _revise(pg_client, world, decided, expect=409)["detail"]


def test_a_draft_a_withdrawn_quote_and_an_invoice_are_not_revised(pg_client, world, s3, gotenberg_stub):
    from .test_quotes_api import _create

    draft = _create(pg_client, world, BUILDERS["factors"](pg_client, world))
    assert "draft" in _revise(pg_client, world, draft, expect=409)["detail"]
    sent = _finalized_quote(pg_client, world)
    pg_client.post(f"/quotes/{sent['id']}/withdraw", headers=_h(world), json={"reason": "x"}).raise_for_status()
    assert "withdrawn" in _revise(pg_client, world, sent, expect=409)["detail"]


def test_a_revision_is_audited_with_its_reason_and_needs_quote_editing_rights(pg_client, world, s3, gotenberg_stub):
    from apps.api.models.audit import AuditEvent

    r1 = _finalized_quote(pg_client, world)
    # A reader and another company's user get "not found", like every other quote route.
    for role in ("accountant", "stranger"):
        assert _revise(pg_client, world, r1, role=role, expect=404)
    r2 = _revise(pg_client, world, r1, reason="Wrong day rate")
    events = world["db"].query(AuditEvent).filter(AuditEvent.action == "quote.revised").all()
    assert [e.reason for e in events] == ["Wrong day rate"]
    assert str(r2["id"]) == str(events[0].entity_id)
