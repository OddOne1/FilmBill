"""Receipt uploads are virus-scanned (D361), against the same real clamd as the vault's tests."""

from __future__ import annotations

from apps.api.models.audit import AuditEvent
from apps.api.models.receipt import Receipt

from .test_receipts import _upload, s3  # noqa: F401
from .test_quotes_api import world  # noqa: F401
from .test_vault import png
from .test_vault_virus_scan import MARKER, clamd, scan_on, scanner_down  # noqa: F401


def _stored(world, s3):  # noqa: F811
    world["db"].expire_all()
    return world["db"].query(Receipt).count(), [k for k in s3.objects if k.startswith("receipts/")]


def test_a_clean_receipt_is_saved_with_the_scan_on(pg_client, world, s3, scan_on):  # noqa: F811
    _upload(pg_client, world)
    assert _stored(world, s3)[0] == 1


def test_an_infected_receipt_is_refused_stored_nowhere_and_written_down(pg_client, world, s3, scan_on):  # noqa: F811
    refused = _upload(pg_client, world, data=png() + MARKER, expect=422)
    assert "virus scanner found Filmbill.Test.Marker" in refused["detail"] and "Nothing was stored" in refused["detail"]
    assert _stored(world, s3) == (0, [])
    event = world["db"].query(AuditEvent).filter(AuditEvent.action == "receipt.upload_blocked").one()
    assert event.company_id == world["company"].id and "Filmbill.Test.Marker" in str(event.changes)


def test_a_scanner_that_does_not_answer_refuses_the_receipt(pg_client, world, s3, scanner_down):  # noqa: F811
    refused = _upload(pg_client, world, expect=503)
    assert "not answering" in refused["detail"]
    assert _stored(world, s3) == (0, [])
