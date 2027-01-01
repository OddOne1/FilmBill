"""The overtime sheet as a PDF, and with the invoice's mail (DD6d). Real PostgreSQL and SMTP.

What these tests are about: only an **approved** sheet prints; the page states
the days and **the same hours, price and amount as the invoice line**; the
invoice's mail carries the sheet behind the invoice; a sheet that is not on
that invoice is refused; another company gets 404.
"""

from __future__ import annotations

import uuid

from apps.api.models.project import Project

from .test_invoices_api import SERVICE_PERIOD, _fin, _patch
from .test_quote_email import _address, _h, mailserver, queue_only, run_worker  # noqa: F401
from .test_quotes_api import gotenberg_stub, s3, world  # noqa: F401
from .test_time_tracking import (  # noqa: F401 — `crew` is used by name
    _approved_sheet,
    _book_overtime,
    _sunday_and_saturday,
    _act,
    _draft_invoice,
    _make_sheet,
    _sheet_url,
    _to_invoice,
    crew,
)


def _pdf(client, world, crew, sheet, expect=200, role="owner"):
    response = client.get(_sheet_url(crew, sheet["id"], "/pdf"), headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response


def test_only_an_approved_sheet_prints_and_states_the_invoices_figures(pg_client, world, crew, s3, gotenberg_stub):
    _book_overtime(pg_client, world, crew)
    sheet = _make_sheet(pg_client, world, crew)
    assert "approved" in _pdf(pg_client, world, crew, sheet, expect=409).json()["detail"]
    pg_client.post(_sheet_url(crew, sheet["id"], "/discard"), headers=_h(world))

    sheet = _approved_sheet(pg_client, world, crew)
    _pdf(pg_client, world, crew, sheet)
    page = gotenberg_stub["pages"][-1].decode()
    assert "Anna Huber" in page and "2:00 h" in page and "0:30 h" in page and "1:00 h" in page
    assert [(c["unit_price"], c["amount"]) for c in sheet["charges"]] == [("150.00", "450.00"), ("200.00", "100.00")]
    assert "150,00" in page or "150.00" in page
    assert page.count("550,00") + page.count("550.00") == 1  # the total
    assert "{" not in page.split("</style>")[-1]
    _pdf(pg_client, world, crew, sheet, expect=404, role="stranger")


def test_a_weekend_sheet_prints_what_each_surcharge_is(pg_client, pg_db, world, crew, s3, gotenberg_stub):
    sheet = _sunday_and_saturday(pg_client, pg_db, world, crew)
    _act(pg_client, world, crew, sheet, "approve")
    _pdf(pg_client, world, crew, sheet)
    page = gotenberg_stub["pages"][-1].decode()
    body = page.split("</style>")[-1]
    german = "Stunden" in body
    assert ("Samstagszuschlag" if german else "Saturday surcharge") in body
    assert ("Sonn-/Feiertagszuschlag" if german else "Sunday/holiday surcharge") in body
    assert ("1 Tag" if german else "1 day") in body and ("6 h" if german else "6 h") in body
    assert body.count("1.620,00") + body.count("1,620.00") == 1
    assert "{" not in body


def test_the_invoice_mail_can_carry_the_sheet_behind_the_invoice(
    pg_client, world, crew, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    sheet = _approved_sheet(pg_client, world, crew)
    invoice = _draft_invoice(pg_client, world)
    _to_invoice(pg_client, world, crew, sheet, invoice)
    project = world["db"].get(Project, uuid.UUID(crew["project_id"]))
    project.client_party_id = None
    world["db"].commit()
    listed = pg_client.get(f"/invoices/{invoice['id']}/overtime-sheets", headers=_h(world)).json()
    assert [s["id"] for s in listed] == [sheet["id"]]
    other = _draft_invoice(pg_client, world)  # an approved sheet, but not on this one
    assert pg_client.get(f"/invoices/{other['id']}/overtime-sheets", headers=_h(world)).json() == []
    _patch(pg_client, world, invoice["id"], SERVICE_PERIOD)
    number = _fin(pg_client, world, invoice["id"])["number"]
    body = {"to": ["kunde@example.com"], "cc": [], "subject": "s", "body": "b", "copy_to_me": False, "send_again": False}

    refused = pg_client.post(
        f"/invoices/{invoice['id']}/send-email", headers=_h(world), json={**body, "overtime_sheet_ids": [str(uuid.uuid4())]}
    )
    assert refused.status_code == 422 and "not on this invoice" in refused.json()["detail"]
    assert mailserver.messages == []

    response = pg_client.post(
        f"/invoices/{invoice['id']}/send-email", headers=_h(world), json={**body, "overtime_sheet_ids": [sheet["id"]]}
    )
    assert response.status_code == 202, response.text
    first, second = list(mailserver.parsed().iter_attachments())
    assert first.get_filename() == f"{number}.pdf"
    assert second.get_filename().startswith(("Ueberstundennachweis-", "Overtime-sheet-"))
    assert second.get_content().startswith(b"%PDF")
    assert b"Anna Huber" in gotenberg_stub["pages"][-1]
    # Addressed to whoever is billed, though the project itself names no customer.
    assert world["orf"].name in gotenberg_stub["pages"][-1].decode()
