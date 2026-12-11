"""Resetting the numbering of quotes and invoices after test documents were
deleted (D286). Real PostgreSQL.

What is promised, and checked against the database and the routes:

* a deleted invoice leaves its number used until the series is reset, and the
  reset releases exactly the numbers whose every document is deleted;
* after the reset the next finalized invoice takes the released number, with no
  gap and no duplicate;
* a number a kept document carries is never released, and a counter at or
  below it is refused with that number named;
* the preview writes nothing, the real call needs a confirmation, and only an
  owner or admin may call it; another company's series is a 404.
"""

from __future__ import annotations

from apps.api.models.number_series import NumberAllocation, NumberSeries

from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    SERVICE_PERIOD,
    _final_invoice,
    _h,
    gotenberg_stub,
    s3,
    world,
)
from .test_quotes_api import _post


def _series(world, kind="invoice"):
    db = world["db"]
    db.expire_all()
    return db.query(NumberSeries).filter(NumberSeries.company_id == world["company"].id, NumberSeries.document_type == kind).one()


def _reset(client, world, series, role="owner", expect=200, **body):
    response = client.post(f"/company/number-series/{series.id}/reset", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _delete(client, world, invoice):
    response = client.post(f"/invoices/{invoice['id']}/discard", headers=_h(world), json={})
    assert response.status_code == 200, response.text


def _allocated(world, series):
    world["db"].expire_all()
    return sorted(a.number for a in world["db"].query(NumberAllocation).filter(NumberAllocation.series_id == series.id))


def test_a_deleted_invoice_keeps_its_number_until_the_series_is_reset(pg_client, world, s3, gotenberg_stub):
    first = _final_invoice(pg_client, world)
    _delete(pg_client, world, first)
    series = _series(world)
    assert first["number"] in _allocated(world, series)

    second = _final_invoice(pg_client, world)
    assert second["number"] != first["number"]  # the gap the reset closes

    _delete(pg_client, world, second)
    seen = _reset(pg_client, world, series, dry_run=True)
    assert sorted(seen["released"]) == sorted([first["number"], second["number"]]) and seen["done"] is False
    assert seen["next_number"] == first["number"] and seen["next_value"] == 1
    assert len(_allocated(world, series)) == 2  # the preview wrote nothing

    done = _reset(pg_client, world, series, confirm=True)
    assert done["done"] is True and done["released_count"] == 2
    assert _allocated(world, series) == []
    assert _series(world).next_value == 1
    third = _final_invoice(pg_client, world)
    assert third["number"] == first["number"]


def test_a_kept_invoice_is_never_released_and_the_counter_stays_above_it(pg_client, world, s3, gotenberg_stub):
    kept = _final_invoice(pg_client, world)
    gone = _final_invoice(pg_client, world)
    _delete(pg_client, world, gone)
    series = _series(world)

    refused = _reset(pg_client, world, series, expect=409, next_value=1, dry_run=True)
    assert kept["number"] in refused["detail"] and "lowest possible" in refused["detail"]

    done = _reset(pg_client, world, series, confirm=True)
    assert done["released"] == [gone["number"]] and done["next_value"] == 2
    assert kept["number"] in _allocated(world, series)
    again = _final_invoice(pg_client, world)
    assert again["number"] == gone["number"] and again["number"] != kept["number"]


def test_the_real_reset_needs_confirmation_and_an_owner_or_admin(pg_client, world, s3, gotenberg_stub):
    _delete(pg_client, world, _final_invoice(pg_client, world))
    series = _series(world)
    unconfirmed = _reset(pg_client, world, series, expect=422)
    assert "Confirm" in unconfirmed["detail"]
    for role in ("accountant", "producer", "staff"):
        assert pg_client.post(f"/company/number-series/{series.id}/reset", headers=_h(world, role), json={"confirm": True}).status_code == 404
    assert len(_allocated(world, series)) == 1
    _reset(pg_client, world, series, role="admin", confirm=True)
    assert _allocated(world, series) == []


def test_only_quote_and_invoice_series_reset_and_another_company_gets_a_404(pg_client, world, s3):
    credit = _series(world, "credit_note")
    assert "quote and invoice" in _reset(pg_client, world, credit, expect=409, dry_run=True)["detail"]
    invoice = _series(world)
    assert pg_client.post(f"/company/number-series/{invoice.id}/reset", headers=_h(world, "stranger"), json={"dry_run": True}).status_code == 404
    audit = _reset(pg_client, world, invoice, confirm=True)
    assert audit["done"] is True
    from apps.api.models.audit import AuditEvent

    assert world["db"].query(AuditEvent).filter(AuditEvent.entity_id == invoice.id, AuditEvent.action == "number_series.reset").count() == 1
