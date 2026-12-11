"""Invoices and credit notes through the API (I1). Real PostgreSQL.

The world, the budgets and the helpers are Q1's (`test_quotes_api.py`): the
same company, customers and project, quotes built from budgets through the
budget API. What is new here is what an invoice and a credit note do:

* an invoice from a finalized quote **equals the quote to the cent**, and a
  credit note of an invoice is its **exact negation** — net, VAT per
  category, gross, every line — including amount discounts and amount
  adjustments, the two places a naive negation is wrong;
* numbers come from their own series, gap-free, one transaction with the PDF;
* a finalized invoice is never changed and its download is the stored file;
* payments by hand, and the states derived from them (paid, partially paid,
  overdue, cancelled) — never stored, so they cannot disagree;
* a credit note cannot credit more than is left, checked under the invoice's
  row lock;
* every route says 404 to another company and to the people who may not see
  invoices.

The bucket is the in-memory `FakeS3`; Gotenberg is stubbed at
`pdf_service.requests.post` wherever a test is about what is SENT and STORED
(the stub's PDF embeds a hash of the HTML), and real where a test reads a
PDF's text — skipped locally without one, FAILED in CI without one.
"""

from __future__ import annotations

import hashlib
import html as htmllib
import json
import threading
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import sessionmaker

from apps.api.middleware.company import Membership
from apps.api.models.audit import AuditEvent
from apps.api.models.company import Company, CompanyMembership
from apps.api.models.document import Document, DocumentDispatch, DocumentPayment, DocumentVersion
from apps.api.models.user import User
from apps.api.services import audit, invoice_service, quote_service

from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    SECRET_COST,
    SECRET_COST_DE,
    SECRET_COST_EN,
    TODAY,
    YEAR,
    _baseline_net,
    _budget,
    _create,
    _example,
    _factors_budget,
    _fee_locked_budget,
    _finalize,
    _get,
    _h,
    _line,
    _pdf_pages,
    _post,
    _preview,
    _rounding_budget,
    _section,
    _visible,
    gotenberg,
    gotenberg_stub,
    s3,
    world,
)

BUILDERS = {
    "example": _example,
    "factors": _factors_budget,
    "fee_locked": _fee_locked_budget,
    "rounding": _rounding_budget,
}
SERVICE_PERIOD = {"service_period_start": "2026-06-01", "service_period_end": "2026-06-30"}


# ─── Helpers ────────────────────────────────────────────────────────────────


def _finalized_quote(client, world, budget=None, party=None, **body):
    quote = _create(client, world, budget or _factors_budget(client, world), party=party, **body)
    return _finalize(client, world, quote["id"])


def _invoice_from(client, world, quote, expect=201, role="owner", **body):
    response = client.post(f"/quotes/{quote['id']}/invoice", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _invoice(client, world, builder="factors", party=None, **body):
    """A draft invoice made from a finalized quote built from `builder`."""
    quote = _finalized_quote(client, world, BUILDERS[builder](client, world), party=party)
    return _invoice_from(client, world, quote, **body)


def _inv_get(client, world, doc_id, kind="invoices", role="owner"):
    response = client.get(f"/{kind}/{doc_id}", headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()


def _patch(client, world, doc_id, body, kind="invoices", expect=200, role="owner"):
    response = client.patch(f"/{kind}/{doc_id}", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _fin(client, world, doc_id, kind="invoices", expect=200, role="owner", **body):
    response = client.post(f"/{kind}/{doc_id}/finalize", headers=_h(world, role), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _final_invoice(client, world, builder="factors", party=None, **finalize_body):
    draft = _invoice(client, world, builder, party=party)
    _patch(client, world, draft["id"], SERVICE_PERIOD)
    return _fin(client, world, draft["id"], **finalize_body)


def _pay(client, world, invoice_id, amount, expect=201, role="owner", paid_on=None, method="bank_transfer", note=None, **extra):
    response = client.post(
        f"/invoices/{invoice_id}/payments", headers=_h(world, role),
        json={"paid_on": (paid_on or TODAY).isoformat(), "amount": amount, "method": method, "note": note, **extra},
    )
    assert response.status_code == expect, response.text
    return response.json()


def _credit(client, world, invoice_id, reason="Customer cancelled the shoot", expect=201, role="owner"):
    response = client.post(f"/invoices/{invoice_id}/credit-note", headers=_h(world, role), json={"reason": reason})
    assert response.status_code == expect, response.text
    return response.json()


def _numbers(world, doc_type):
    db = world["db"]
    db.expire_all()
    return sorted(d.number for d in db.query(Document).filter(Document.type == doc_type, Document.number.isnot(None)))


def _vat_rows(totals):
    return [(row["code"], row["rate"], row["net"], row["vat"], row["gross"]) for row in totals["vat"]]


def _ordered(detail):
    """The lines in the order the document prints them (the `tree` order):
    the flat `lines` list is not that order — positions restart in each group."""
    by_id = {l["id"]: l for l in detail["lines"]}
    return [by_id[n["id"]] for n in detail["tree"] if n["kind"] == "line"]


def _negated(value):
    return str(-Decimal(value)) if Decimal(value) != 0 else "0.00"


# ─── An invoice from a quote equals the quote ───────────────────────────────


@pytest.mark.parametrize("builder", list(BUILDERS))
def test_an_invoice_from_a_quote_equals_the_quote_to_the_cent(pg_client, world, s3, gotenberg_stub, builder):
    quote = _finalized_quote(pg_client, world, BUILDERS[builder](pg_client, world))
    invoice = _invoice_from(pg_client, world, quote)
    assert invoice["type"] == "invoice" and invoice["status"] == "draft" and invoice["number"] is None
    assert invoice["source"]["number"] == quote["number"] and invoice["source"]["type"] == "quote"
    assert invoice["totals"]["net"] == quote["totals"]["net"]
    assert invoice["totals"]["gross"] == quote["totals"]["gross"]
    assert invoice["totals"]["vat_total"] == quote["totals"]["vat_total"]
    assert _vat_rows(invoice["totals"]) == _vat_rows(quote["totals"])
    assert [(l["name"], l["net"], l["quantity"], l["unit_price"]) for l in _ordered(invoice)] == [
        (l["name"], l["net"], l["quantity"], l["unit_price"]) for l in _ordered(quote)
    ]
    assert len(invoice["groups"]) == len(quote["groups"])
    print(f"I1-TOTALS {builder}: quote net {quote['totals']['net']} gross {quote['totals']['gross']} = invoice net {invoice['totals']['net']} gross {invoice['totals']['gross']}")


def test_an_invoice_to_a_reverse_charge_customer_keeps_zero_vat_and_prints_the_note(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world, party=world["berlin"], language="de")
    invoice = _invoice_from(pg_client, world, quote)
    assert invoice["totals"]["vat_total"] == "0.00" and invoice["totals"]["gross"] == quote["totals"]["gross"]
    (code,) = {l["tax_code"] for l in invoice["lines"]}
    from .test_quotes_api import _code_row

    note = _code_row(world, code).legal_notes["de"]
    page = htmllib.unescape(_visible(pg_client.get(f"/invoices/{invoice['id']}/preview", headers=_h(world)).json()["html"]))
    assert note in page and "DE123456789" in page


def test_making_an_invoice_does_not_change_the_quote_and_the_quote_lists_it(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    before = _get(pg_client, world, quote["id"])
    assert before["invoices"] == [] and before["invoice_refusal"] is None
    invoice = _invoice_from(pg_client, world, quote)
    after = _get(pg_client, world, quote["id"])
    for key in ("status", "number", "version", "totals", "document_date", "versions"):
        assert after[key] == before[key], key
    assert [i["id"] for i in after["invoices"]] == [invoice["id"]]
    assert after["invoices"][0]["display_status"] == "draft"


def _mark_superseded(world, quote_id):
    from datetime import datetime, timezone

    row = world["db"].get(Document, uuid.UUID(quote_id))
    row.superseded_at = datetime.now(timezone.utc)
    world["db"].commit()
    world["db"].expire_all()


@pytest.mark.parametrize("state", ["draft", "declined", "withdrawn", "superseded"])
def test_an_invoice_cannot_be_made_from_a_quote_that_is_not_ready(pg_client, world, s3, gotenberg_stub, state):
    budget = _factors_budget(pg_client, world)
    quote = _create(pg_client, world, budget)
    if state != "draft":
        quote = _finalize(pg_client, world, quote["id"])
        _post(pg_client, world, f"/quotes/{quote['id']}/mark-sent", {"note": "mail"}, expect=200)
    if state == "declined":
        _post(pg_client, world, f"/quotes/{quote['id']}/decline", {}, expect=200)
    if state == "withdrawn":
        _post(pg_client, world, f"/quotes/{quote['id']}/withdraw", {"reason": "Customer went elsewhere"}, expect=200)
    if state == "superseded":
        # New versions are separate quotes now, so only a quote that was
        # superseded before that change can be in this state: mark one.
        _mark_superseded(world, quote["id"])
    detail = _get(pg_client, world, quote["id"])
    refused = pg_client.post(f"/quotes/{quote['id']}/invoice", headers=_h(world), json={})
    assert refused.status_code == 409, refused.text
    assert detail["invoice_refusal"] == refused.json()["detail"] and detail["invoice_refusal"]
    assert pg_client.get("/invoices", headers=_h(world)).json()["documents"] == []


def test_an_accepted_or_sent_quote_can_be_invoiced_and_a_second_invoice_only_warns(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    _post(pg_client, world, f"/quotes/{quote['id']}/mark-sent", {"note": "mail"}, expect=200)
    _post(pg_client, world, f"/quotes/{quote['id']}/accept", {}, expect=200)
    first = _invoice_from(pg_client, world, _get(pg_client, world, quote["id"]))
    _patch(pg_client, world, first["id"], SERVICE_PERIOD)
    done = _fin(pg_client, world, first["id"])
    second = _invoice_from(pg_client, world, quote)
    assert any(done["number"] in w and "already made from the same quote" in w for w in second["warnings"])
    _patch(pg_client, world, second["id"], SERVICE_PERIOD)
    check = pg_client.get(f"/invoices/{second['id']}/finalize-check", headers=_h(world)).json()
    flagged = [c for c in check["checks"] if c["code"] == "quote_already_invoiced"]
    assert flagged and not flagged[0]["blocking"]
    assert _fin(pg_client, world, second["id"])["number"] == f"AR-{YEAR}-0002"


def test_a_free_invoice_needs_only_a_customer_and_cannot_be_finalized_empty(pg_client, world, s3, gotenberg_stub):
    response = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id), "language": "en"})
    assert response.status_code == 201, response.text
    invoice = response.json()
    assert invoice["lines"] == [] and invoice["source"] is None and invoice["language"] == "en"
    assert invoice["intro_text"].startswith("Dear Sir or Madam") and "invoice you" in invoice["intro_text"]
    refused = pg_client.post(f"/invoices/{invoice['id']}/finalize", headers=_h(world), json={})
    assert refused.status_code == 422 and "no lines" in refused.json()["detail"]
    _post(pg_client, world, f"/invoices/{invoice['id']}/lines", {"name": "Edit day", "quantity": "1", "period_value": "2", "unit_price": "900.00"})
    _patch(pg_client, world, invoice["id"], {"service_period_start": "2026-07-01"})
    done = _fin(pg_client, world, invoice["id"])
    assert done["totals"]["net"] == "1800.00" and done["totals"]["gross"] == "2160.00"


# ─── Finalize ───────────────────────────────────────────────────────────────


def _day_of(check):
    """The date the server would stamp today (the company's timezone)."""
    return check["document_date"]


def _block(client, world, start, end):
    response = client.post(f"/projects/{world['project']['id']}/blocks", headers=_h(world), json={"type": "shoot", "start_date": start, "end_date": end})
    assert response.status_code == 201, response.text


def test_an_invoice_without_a_service_date_gets_todays_and_must_be_confirmed(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)  # the quote has no service period
    check = pg_client.get(f"/invoices/{draft['id']}/finalize-check", headers=_h(world)).json()
    assert [c for c in check["checks"] if c["blocking"]] == []
    today = _day_of(check)
    assert draft["service_period_start"] == today and draft["service_period_end"] is None and draft["service_date_assumed"] is True
    assumed = check["service_date_assumed"]
    assert assumed["day"] == today and "today" in assumed["message"] and "FilmBill used" in assumed["message"]
    # Not confirmed: refused, nothing numbered, and the message says what to do.
    refused = pg_client.post(f"/invoices/{draft['id']}/finalize", headers=_h(world), json={})
    assert refused.status_code == 409 and "Confirm this date" in refused.json()["detail"], refused.text
    world["db"].expire_all()
    assert _numbers(world, "invoice") == []
    done = _fin(pg_client, world, draft["id"], confirm_service_date=True)
    assert done["status"] == "finalized" and done["number"] == f"AR-{YEAR}-0001" and done["service_period_start"] == today
    world["db"].expire_all()
    event = world["db"].query(AuditEvent).filter(AuditEvent.company_id == world["company"].id, AuditEvent.action == "invoice.service_date_confirmed").one()
    assert event.changes["service_date"] == [None, today]  # audit.record keeps changes as [before, after]


def test_a_service_date_typed_by_the_user_needs_no_confirmation(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)
    typed = _patch(pg_client, world, draft["id"], {"service_period_start": "2026-06-15"})
    assert typed["service_date_assumed"] is False
    check = pg_client.get(f"/invoices/{draft['id']}/finalize-check", headers=_h(world)).json()
    assert check["service_date_assumed"] is None
    done = _fin(pg_client, world, draft["id"])  # no confirmation sent
    assert done["status"] == "finalized" and done["service_period_start"] == "2026-06-15"
    world["db"].expire_all()
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "invoice.service_date_confirmed").count() == 0


def test_typing_the_same_day_back_counts_as_choosing_it(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)
    assert draft["service_date_assumed"] is True
    again = _patch(pg_client, world, draft["id"], {"service_period_start": draft["service_period_start"]})
    assert again["service_date_assumed"] is False
    _fin(pg_client, world, draft["id"])


def test_a_service_date_that_is_emptied_still_blocks_and_says_so(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)
    _patch(pg_client, world, draft["id"], {"service_period_start": None, "service_period_end": None})
    check = pg_client.get(f"/invoices/{draft['id']}/finalize-check", headers=_h(world)).json()
    assert [c["code"] for c in check["checks"] if c["blocking"]] == ["no_service_date"]
    refused = pg_client.post(f"/invoices/{draft['id']}/finalize", headers=_h(world), json={"confirm_service_date": True})
    assert refused.status_code == 422 and "service date or period" in refused.json()["detail"]


def test_an_invoice_from_a_quote_in_a_project_takes_the_projects_calendar_window(pg_client, world, s3, gotenberg_stub):
    _block(pg_client, world, "2027-04-12", "2027-04-14")
    quote = _finalized_quote(pg_client, world)  # in the world's project, with no service period of its own
    assert quote["project_id"] == world["project"]["id"] and quote["service_period_start"] is None
    draft = _invoice_from(pg_client, world, quote)
    assert (draft["service_period_start"], draft["service_period_end"], draft["service_date_assumed"]) == ("2027-04-12", "2027-04-14", False)
    assert pg_client.get(f"/invoices/{draft['id']}/finalize-check", headers=_h(world)).json()["service_date_assumed"] is None


def test_an_invoice_from_a_quote_in_a_project_without_days_gets_todays_date(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    assert draft["service_date_assumed"] is True


def test_an_invoice_from_a_quote_with_a_service_period_keeps_it(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json=SERVICE_PERIOD).raise_for_status()
    quote = _finalize(pg_client, world, quote["id"])
    draft = _invoice_from(pg_client, world, quote)
    assert (draft["service_period_start"], draft["service_period_end"], draft["service_date_assumed"]) == ("2026-06-01", "2026-06-30", False)
    assert _fin(pg_client, world, draft["id"])["status"] == "finalized"


def test_the_quotes_period_wins_when_the_quote_came_before_the_projects_days(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json=SERVICE_PERIOD).raise_for_status()
    quote = _finalize(pg_client, world, quote["id"])
    _block(pg_client, world, "2027-04-12", "2027-04-14")  # the calendar is filled in afterwards
    draft = _invoice_from(pg_client, world, quote)
    assert (draft["service_period_start"], draft["service_period_end"]) == ("2026-06-01", "2026-06-30")


def test_the_projects_days_win_when_they_came_before_the_quote(pg_client, world, s3, gotenberg_stub):
    _block(pg_client, world, "2027-04-12", "2027-04-14")
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json=SERVICE_PERIOD).raise_for_status()
    quote = _finalize(pg_client, world, quote["id"])
    draft = _invoice_from(pg_client, world, quote)
    assert (draft["service_period_start"], draft["service_period_end"], draft["service_date_assumed"]) == ("2027-04-12", "2027-04-14", False)


def test_a_free_invoice_takes_its_projects_calendar_window(pg_client, world, s3, gotenberg_stub):
    _block(pg_client, world, "2027-03-10", "2027-03-11")
    _block(pg_client, world, "2027-03-02", "2027-03-04")
    response = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id), "project_id": world["project"]["id"]})
    assert response.status_code == 201, response.text
    invoice = response.json()
    assert (invoice["service_period_start"], invoice["service_period_end"]) == ("2027-03-02", "2027-03-11")
    assert invoice["service_date_assumed"] is False
    check = pg_client.get(f"/invoices/{invoice['id']}/finalize-check", headers=_h(world)).json()
    assert check["service_date_assumed"] is None


def test_a_project_with_one_day_gives_that_one_date(pg_client, world, s3, gotenberg_stub):
    _block(pg_client, world, "2027-05-20", "2027-05-20")
    invoice = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id), "project_id": world["project"]["id"]}).json()
    assert invoice["service_period_start"] == "2027-05-20" and invoice["service_period_end"] in (None, "2027-05-20")
    assert invoice["service_date_assumed"] is False


def test_a_project_without_calendar_days_falls_back_to_today(pg_client, world, s3, gotenberg_stub):
    invoice = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id), "project_id": world["project"]["id"]}).json()
    check = pg_client.get(f"/invoices/{invoice['id']}/finalize-check", headers=_h(world)).json()
    assert invoice["service_period_start"] == _day_of(check) and invoice["service_date_assumed"] is True
    assert check["service_date_assumed"]["day"] == _day_of(check)


def test_a_free_invoice_without_a_project_gets_todays_date_to_confirm(pg_client, world, s3, gotenberg_stub):
    invoice = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id)}).json()
    assert invoice["service_date_assumed"] is True and invoice["service_period_start"] is not None


def test_a_calendar_day_that_was_removed_is_not_part_of_the_window(pg_client, world, s3, gotenberg_stub):
    from apps.api.models.project import ProjectDay

    _block(pg_client, world, "2027-06-01", "2027-06-03")
    db = world["db"]
    for day in db.query(ProjectDay).filter(ProjectDay.project_id == uuid.UUID(world["project"]["id"])):
        if day.date == date(2027, 6, 3):
            day.is_active = False
    db.commit()
    invoice = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id), "project_id": world["project"]["id"]}).json()
    assert (invoice["service_period_start"], invoice["service_period_end"]) == ("2027-06-01", "2027-06-02")


def test_a_credit_note_of_an_invoice_with_a_confirmed_date_needs_no_confirmation(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)
    invoice = _fin(pg_client, world, draft["id"], confirm_service_date=True)
    note = _credit(pg_client, world, invoice["id"])
    assert note["service_date_assumed"] is False
    check = pg_client.get(f"/credit-notes/{note['id']}/finalize-check", headers=_h(world)).json()
    assert check["service_date_assumed"] is None
    assert _fin(pg_client, world, note["id"], kind="credit-notes")["status"] == "finalized"


def test_the_due_date_comes_from_the_payment_terms_unless_one_is_typed(pg_client, world, s3, gotenberg_stub):
    when = TODAY.isoformat()
    net14 = _invoice(pg_client, world)
    _patch(pg_client, world, net14["id"], {**SERVICE_PERIOD, "payment_terms_choice": "net14"})
    assert _fin(pg_client, world, net14["id"], document_date=when)["due_date"] == (TODAY + timedelta(days=14)).isoformat()

    net30 = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id)}).json()
    _post(pg_client, world, f"/invoices/{net30['id']}/lines", {"name": "Day", "unit_price": "100.00"})
    _patch(pg_client, world, net30["id"], {**SERVICE_PERIOD, "payment_terms_choice": "net30"})
    check = pg_client.get(f"/invoices/{net30['id']}/finalize-check", headers=_h(world)).json()
    # The server's "today" at this call, not the date the test module was imported on:
    # a run that crosses midnight made this fail once (2026-12-10).
    assert check["due_date"] == (date.today() + timedelta(days=30)).isoformat()

    typed = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id)}).json()
    _post(pg_client, world, f"/invoices/{typed['id']}/lines", {"name": "Day", "unit_price": "100.00"})
    _patch(pg_client, world, typed["id"], {**SERVICE_PERIOD, "payment_terms_choice": "net30", "due_date": (TODAY + timedelta(days=5)).isoformat()})
    assert _fin(pg_client, world, typed["id"])["due_date"] == (TODAY + timedelta(days=5)).isoformat()

    blank = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id)}).json()
    _post(pg_client, world, f"/invoices/{blank['id']}/lines", {"name": "Day", "unit_price": "100.00"})
    _patch(pg_client, world, blank["id"], {**SERVICE_PERIOD, "payment_terms_choice": "blank", "payment_terms_text": None})
    assert _fin(pg_client, world, blank["id"])["due_date"] is None


def test_a_due_date_before_the_invoice_date_is_refused(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)
    _patch(pg_client, world, draft["id"], {**SERVICE_PERIOD, "due_date": (TODAY - timedelta(days=3)).isoformat()})
    response = pg_client.post(f"/invoices/{draft['id']}/finalize", headers=_h(world), json={})
    assert response.status_code == 422 and "due date is before the invoice date" in response.json()["detail"]
    assert _numbers(world, "invoice") == []


def test_invoices_and_credit_notes_are_numbered_in_their_own_series_without_gaps(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    a = _final_invoice(pg_client, world)
    b = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, b["id"], SERVICE_PERIOD)
    b = _fin(pg_client, world, b["id"])
    assert (quote["number"], a["number"], b["number"]) == (f"AN-{YEAR}-0001", f"AR-{YEAR}-0001", f"AR-{YEAR}-0002")
    note = _credit(pg_client, world, a["id"])
    assert note["number"] is None and note["type"] == "credit_note" and note["status"] == "draft"
    done = _fin(pg_client, world, note["id"], kind="credit-notes")
    assert done["number"] == f"KR-{YEAR}-0001"
    assert _numbers(world, "quote") == [f"AN-{YEAR}-0001", f"AN-{YEAR}-0002"]  # the invoices' quotes only


def test_a_failed_pdf_gives_the_invoice_number_back(pg_client, world, s3, gotenberg_stub):
    first = _invoice(pg_client, world)
    _patch(pg_client, world, first["id"], SERVICE_PERIOD)
    gotenberg_stub["fail"] = True
    response = pg_client.post(f"/invoices/{first['id']}/finalize", headers=_h(world), json={})
    assert response.status_code == 502 and "PDF service" in response.json()["detail"]
    after = _inv_get(pg_client, world, first["id"])
    assert after["status"] == "draft" and after["number"] is None
    world["db"].expire_all()
    assert _numbers(world, "invoice") == []
    assert world["db"].query(DocumentVersion).filter(DocumentVersion.number.like("AR-%")).count() == 0
    gotenberg_stub["fail"] = False
    assert _fin(pg_client, world, first["id"])["number"] == f"AR-{YEAR}-0001"


def test_concurrent_invoice_finalizes_take_distinct_gap_free_numbers(pg_engine, pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    drafts = [_invoice_from(pg_client, world, quote) for _ in range(6)]
    for d in drafts:
        _patch(pg_client, world, d["id"], SERVICE_PERIOD)
    world["db"].commit()
    Session = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    ready = threading.Barrier(len(drafts))
    taken, errors = [], []
    lock = threading.Lock()
    owner_id, company_id = world["people"]["owner"].id, world["company"].id

    def worker(doc_id):
        session = Session()
        try:
            user = session.get(User, owner_id)
            company = session.get(Company, company_id)
            record = session.query(CompanyMembership).filter_by(user_id=owner_id, company_id=company_id).one()
            membership = Membership(user=user, company=company, record=record)
            doc = invoice_service.get(session, membership, uuid.UUID(doc_id), "invoice")
            ready.wait(timeout=60)
            done = invoice_service.finalize(
                session, membership, doc, document_date=None, due_date=None, confirm_out_of_order=False,
                actor=audit.actor_from(membership=membership),
            )
            number = done.number
            session.commit()
            with lock:
                taken.append(number)
        except BaseException as exc:  # noqa: BLE001 - reported below
            session.rollback()
            with lock:
                errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(d["id"],), daemon=True) for d in drafts]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=180)
    assert not errors, errors[:3]
    assert sorted(taken) == [f"AR-{YEAR}-{n:04d}" for n in range(1, 7)]


def test_a_backdated_invoice_needs_a_confirmation_that_is_audited(pg_client, world, s3, gotenberg_stub):
    later, earlier = TODAY, TODAY - timedelta(days=1)
    if earlier.year != later.year:
        later, earlier = TODAY + timedelta(days=1), TODAY
    quote = _finalized_quote(pg_client, world)
    first, second = _invoice_from(pg_client, world, quote), _invoice_from(pg_client, world, quote)
    for d in (first, second):
        _patch(pg_client, world, d["id"], SERVICE_PERIOD)
    _fin(pg_client, world, first["id"], document_date=later.isoformat())
    refused = pg_client.post(f"/invoices/{second['id']}/finalize", headers=_h(world), json={"document_date": earlier.isoformat()})
    assert refused.status_code == 409 and "invoice is meant to be dated earlier" in refused.json()["detail"]
    done = _fin(pg_client, world, second["id"], document_date=earlier.isoformat(), confirm_out_of_order=True)
    assert done["number"] == f"AR-{later.year}-0002"
    world["db"].expire_all()
    event = world["db"].query(AuditEvent).filter(
        AuditEvent.entity_id == uuid.UUID(second["id"]), AuditEvent.action == "invoice.backdated_confirmed"
    ).one()
    assert event.reason


def test_a_company_without_a_vat_id_is_warned_not_blocked(pg_client, world, s3, gotenberg_stub):
    world["company"].vat_id = None
    world["db"].commit()
    draft = _invoice(pg_client, world)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    check = pg_client.get(f"/invoices/{draft['id']}/finalize-check", headers=_h(world)).json()
    row = next(c for c in check["checks"] if c["code"] == "company_vat_id_missing")
    assert not row["blocking"]
    assert _fin(pg_client, world, draft["id"])["status"] == "finalized"


def test_an_invoice_totalling_zero_is_warned_never_blocked(pg_client, world, s3, gotenberg_stub):
    normal = _invoice(pg_client, world)
    _patch(pg_client, world, normal["id"], SERVICE_PERIOD)
    codes = [c["code"] for c in pg_client.get(f"/invoices/{normal['id']}/finalize-check", headers=_h(world)).json()["checks"]]
    assert "zero_total" not in codes

    free = _invoice(pg_client, world)
    _patch(pg_client, world, free["id"], SERVICE_PERIOD)
    for line in free["lines"]:
        response = pg_client.patch(f"/invoices/{free['id']}/lines/{line['id']}", headers=_h(world), json={"unit_price": "0", "discount_mode": None, "discount_value": None})
        assert response.status_code == 200, response.text
    check = pg_client.get(f"/invoices/{free['id']}/finalize-check", headers=_h(world)).json()
    row = next(c for c in check["checks"] if c["code"] == "zero_total")
    assert not row["blocking"] and "totals 0" in row["message"]
    done = _fin(pg_client, world, free["id"])
    assert done["status"] == "finalized" and Decimal(done["totals"]["gross"]) == 0


# ─── Immutability and the stored file ───────────────────────────────────────


def test_a_finalized_invoice_cannot_be_changed(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    line, group = done["lines"][0], done["groups"][0]
    for method, path, body in (
        ("patch", f"/invoices/{done['id']}", {"title": "Changed"}),
        ("post", f"/invoices/{done['id']}/lines", {"name": "Extra line"}),
        ("patch", f"/invoices/{done['id']}/lines/{line['id']}", {"unit_price": "1.00"}),
        ("post", f"/invoices/{done['id']}/lines/{line['id']}/remove", None),
        ("post", f"/invoices/{done['id']}/groups", {"title": "G"}),
        ("patch", f"/invoices/{done['id']}/groups/{group['id']}", {"title": "Renamed"}),
        ("post", f"/invoices/{done['id']}/adjustments", {"label": "Rabatt", "type": "discount", "mode": "percent", "value": "5"}),
        ("post", f"/invoices/{done['id']}/move", {"kind": "line", "id": line["id"], "group_id": None, "index": 0}),
        ("post", f"/invoices/{done['id']}/finalize", {}),
    ):
        response = getattr(pg_client, method)(path, headers=_h(world), json=body)
        assert response.status_code == 409, (path, response.text)
        assert "invoice" in response.json()["detail"]
    after = _inv_get(pg_client, world, done["id"])
    assert after["lines"][0]["unit_price"] == line["unit_price"] and after["totals"] == done["totals"]


def test_the_invoice_download_is_the_stored_pdf_never_a_new_render(pg_client, pg_db, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    stored = done["versions"][-1]["pdf_sha256"]
    renders = len(gotenberg_stub["pages"])
    world["company"].legal_name = "Renamed Studio GmbH"
    pg_db.commit()
    first = pg_client.get(f"/invoices/{done['id']}/pdf", headers=_h(world))
    second = pg_client.get(f"/invoices/{done['id']}/pdf", headers=_h(world))
    assert first.status_code == 200 and first.content == second.content
    assert hashlib.sha256(first.content).hexdigest() == stored
    assert len(gotenberg_stub["pages"]) == renders, "a download rendered the invoice again"
    assert first.headers["content-disposition"].endswith(f'{done["number"]}.pdf"')
    world["db"].expire_all()
    methods = [d.method for d in world["db"].query(DocumentDispatch).filter_by(document_id=uuid.UUID(done["id"]))]
    assert methods == ["downloaded", "downloaded"]


def test_looking_at_the_stored_invoice_pdf_in_the_review_window_is_not_a_download(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    looked = pg_client.get(f"/invoices/{done['id']}/pdf", headers=_h(world), params={"log_download": "false"})
    assert looked.status_code == 200 and hashlib.sha256(looked.content).hexdigest() == done["versions"][-1]["pdf_sha256"]
    world["db"].expire_all()
    assert world["db"].query(DocumentDispatch).filter_by(document_id=uuid.UUID(done["id"])).count() == 0
    pg_client.get(f"/invoices/{done['id']}/pdf", headers=_h(world))
    world["db"].expire_all()
    assert world["db"].query(DocumentDispatch).filter_by(document_id=uuid.UUID(done["id"])).count() == 1


def test_a_stored_invoice_pdf_that_changed_is_refused(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    key = next(k for k in s3.objects if "/invoices/" in k)
    s3.objects[key] = b"%PDF-1.4 tampered"
    response = pg_client.get(f"/invoices/{done['id']}/pdf", headers=_h(world))
    assert response.status_code == 500 and "no longer matches" in response.json()["detail"]


def test_marking_an_invoice_sent_is_logged_and_keeps_it_unchanged(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    sent = _post(pg_client, world, f"/invoices/{done['id']}/mark-sent", {"note": "Posted"}, expect=200)
    assert sent["status"] == "sent" and sent["totals"] == done["totals"]
    assert [(d["method"], d["note"]) for d in sent["dispatches"]] == [("marked_sent", "Posted")]
    draft = _invoice(pg_client, world)
    refused = pg_client.post(f"/invoices/{draft['id']}/mark-sent", headers=_h(world), json={})
    assert refused.status_code == 409 and "invoice is a draft" in refused.json()["detail"]


# ─── The page itself ────────────────────────────────────────────────────────


def test_the_invoice_page_speaks_invoice_in_german_and_in_english(pg_client, world, s3, gotenberg_stub):
    de = _final_invoice(pg_client, world, document_date=TODAY.isoformat())
    quote = _finalized_quote(pg_client, world)
    en_draft = _invoice_from(pg_client, world, quote, language="en")
    _patch(pg_client, world, en_draft["id"], {**SERVICE_PERIOD, "payment_terms_choice": "net14"})
    en = _fin(pg_client, world, en_draft["id"], document_date=TODAY.isoformat())

    german = htmllib.unescape(_visible(pg_client.get(f"/invoices/{de['id']}/preview", headers=_h(world)).json()["html"]))
    assert f"Rechnung {de['number']}" in german and "Rechnungsnummer" in german and "Leistungszeitraum" in german
    assert "Bezug Angebot" in german and de["source"]["number"] in german
    assert "Bitte überweisen Sie den Betrag" in german and f"Rechnungsnummer {de['number']}" in german
    assert "Gültig bis" not in german and "gültig bis" not in german and "Angebotsnummer" not in german
    assert "ENTWURF" not in german

    english = htmllib.unescape(_visible(pg_client.get(f"/invoices/{en['id']}/preview", headers=_h(world)).json()["html"]))
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    due = date.fromisoformat(en["due_date"])
    assert f"Invoice {en['number']}" in english and "Invoice number" in english and "Due date" in english
    assert f"{due.day} {months[due.month - 1]} {due.year}" in english
    assert f"Please transfer the amount by {due.day} {months[due.month - 1]} {due.year}, quoting invoice number {en['number']}" in english
    for german_word in ("Rechnungsnummer", "Fällig am", "Bitte überweisen", "Leistungszeitraum", "Summe netto"):
        assert german_word not in english, german_word
    assert "Valid until" not in english and "Quote number" not in english


def test_the_draft_invoice_is_watermarked_and_has_no_number(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)
    response = pg_client.get(f"/invoices/{draft['id']}/draft.pdf", headers=_h(world))
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    page = gotenberg_stub["pages"][-1].decode()
    assert "ENTWURF / DRAFT" in page and f"AR-{YEAR}" not in page
    world["db"].expire_all()
    assert world["db"].query(DocumentDispatch).filter_by(document_id=uuid.UUID(draft["id"])).count() == 0
    done = _final_invoice(pg_client, world)
    refused = pg_client.get(f"/invoices/{done['id']}/draft.pdf", headers=_h(world))
    assert refused.status_code == 409 and "invoice is finalized" in refused.json()["detail"]


def test_no_cost_ever_reaches_an_invoice_or_a_credit_note(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    note = _fin(pg_client, world, _credit(pg_client, world, done["id"])["id"], kind="credit-notes")
    versions = world["db"].query(DocumentVersion).filter(DocumentVersion.document_id.in_([uuid.UUID(done["id"]), uuid.UUID(note["id"])])).all()
    assert len(versions) == 2
    blobs = [json.dumps(v.snapshot) for v in versions] + [json.dumps(done), json.dumps(note)]
    blobs += [pg_client.get(f"/{kind}/{d['id']}/preview", headers=_h(world)).json()["html"] for kind, d in (("invoices", done), ("credit-notes", note))]
    for blob in blobs:
        for secret in (SECRET_COST, SECRET_COST_DE, SECRET_COST_EN):
            assert secret not in blob, secret
        assert "margin" not in blob.lower().replace("margin:", "").replace("margin-", "")


# ─── Payments ───────────────────────────────────────────────────────────────


def test_payments_derive_the_state_and_never_exceed_what_is_open(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world, builder="rounding")
    gross = Decimal(done["totals"]["gross"])  # 271.75
    assert done["open"] == "271.75" and done["paid"] == "0" and done["display_status"] == "finalized"

    part = _pay(pg_client, world, done["id"], "100.00", note="First half")
    assert part["paid"] == "100.00" and part["open"] == "171.75" and part["display_status"] == "partially_paid"
    assert [p["note"] for p in part["payments"]] == ["First half"]

    over = _pay(pg_client, world, done["id"], "171.76", expect=422)
    assert "only" in over["detail"] and "171.75" in over["detail"] and "Reason for paying more" in over["detail"]
    assert _pay(pg_client, world, done["id"], "0", expect=422)["detail"]
    assert "future" in _pay(pg_client, world, done["id"], "10.00", expect=422, paid_on=TODAY + timedelta(days=2))["detail"]

    full = _pay(pg_client, world, done["id"], "171.75", method="cash")
    assert full["open"] == "0.00" and full["display_status"] == "paid" and gross == Decimal("271.75")
    nothing = _pay(pg_client, world, done["id"], "0.01", expect=409)
    assert "nothing open" in nothing["detail"]
    listed = pg_client.get("/invoices", headers=_h(world), params={"status": "paid"}).json()["documents"]
    assert [d["id"] for d in listed] == [done["id"]] and listed[0]["open"] == "0.00"

    payment_id = full["payments"][-1]["id"]
    no_reason = pg_client.post(f"/invoices/{done['id']}/payments/{payment_id}/void", headers=_h(world), json={})
    assert no_reason.status_code == 422
    voided = _post(pg_client, world, f"/invoices/{done['id']}/payments/{payment_id}/void", {"reason": "Booked on the wrong invoice"}, expect=200)
    assert voided["open"] == "171.75" and voided["display_status"] == "partially_paid"
    assert [p["voided"] for p in voided["payments"]] == [False, True]
    again = pg_client.post(f"/invoices/{done['id']}/payments/{payment_id}/void", headers=_h(world), json={"reason": "again"})
    assert again.status_code == 409
    world["db"].expire_all()
    assert world["db"].query(DocumentPayment).filter_by(document_id=uuid.UUID(done["id"])).count() == 2  # voided, never deleted
    actions = {e.action for e in world["db"].query(AuditEvent).filter(AuditEvent.company_id == world["company"].id)}
    assert {"invoice.payment_recorded", "invoice.payment_voided"} <= actions


def test_a_payment_above_what_is_open_is_recorded_only_with_a_reason(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world, builder="rounding")  # 271.75 open
    blank = _pay(pg_client, world, done["id"], "271.80", expect=422, overpayment_reason="   ")
    assert "Reason for paying more" in blank["detail"]
    paid = _pay(pg_client, world, done["id"], "271.80", note="Ref 4711", overpayment_reason="Rounded up in EUR to CHF conversion")
    assert paid["paid"] == "271.80" and paid["open"] == "-0.05" and paid["display_status"] == "paid"
    assert paid["payments"][-1]["note"] == "Ref 4711 · Overpaid by €0.05: Rounded up in EUR to CHF conversion"
    world["db"].expire_all()
    event = (
        world["db"].query(AuditEvent)
        .filter(AuditEvent.company_id == world["company"].id, AuditEvent.action == "invoice.payment_recorded")
        .one()
    )
    assert "Overpaid by" in (event.reason or "") and "0.05" in str(event.changes)
    # once it is paid in full, even a reasoned payment is refused: nothing is open
    again = _pay(pg_client, world, done["id"], "1.00", expect=409, overpayment_reason="More")
    assert "nothing open" in again["detail"]
    # an exact payment never carries an overpayment line, reason or not
    other = _final_invoice(pg_client, world, builder="rounding")
    exact = _pay(pg_client, world, other["id"], "271.75", overpayment_reason="Not needed")
    assert exact["payments"][-1]["note"] is None


def test_an_invoice_past_its_due_date_is_overdue_until_it_is_paid(pg_client, world, s3, gotenberg_stub):
    long_ago = TODAY - timedelta(days=60)
    draft = _invoice(pg_client, world)
    _patch(pg_client, world, draft["id"], {**SERVICE_PERIOD, "payment_terms_choice": "net14"})
    done = _fin(pg_client, world, draft["id"], document_date=long_ago.isoformat())
    assert done["due_date"] == (long_ago + timedelta(days=14)).isoformat() and done["display_status"] == "overdue"
    assert [d["display_status"] for d in pg_client.get("/invoices", headers=_h(world), params={"status": "overdue"}).json()["documents"]] == ["overdue"]
    still = _pay(pg_client, world, done["id"], "10.00", paid_on=long_ago)
    assert still["display_status"] == "overdue"
    paid = _pay(pg_client, world, done["id"], str(Decimal(done["totals"]["gross"]) - Decimal("10.00")))
    assert paid["display_status"] == "paid"


def test_payments_need_a_finalized_invoice_and_a_credit_note_takes_none(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)
    assert "draft" in _pay(pg_client, world, draft["id"], "1.00", expect=409)["detail"]
    done = _final_invoice(pg_client, world)
    note = _fin(pg_client, world, _credit(pg_client, world, done["id"])["id"], kind="credit-notes")
    response = pg_client.post(f"/credit-notes/{note['id']}/payments", headers=_h(world), json={"paid_on": TODAY.isoformat(), "amount": "1.00"})
    assert response.status_code in (404, 405)
    assert pg_client.post(f"/invoices/{note['id']}/payments", headers=_h(world), json={"paid_on": TODAY.isoformat(), "amount": "1.00"}).status_code == 404


# ─── Credit notes ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("builder", list(BUILDERS))
def test_a_credit_note_is_the_exact_negation_of_its_invoice(pg_client, world, s3, gotenberg_stub, builder):
    invoice = _final_invoice(pg_client, world, builder=builder)
    note = _fin(pg_client, world, _credit(pg_client, world, invoice["id"])["id"], kind="credit-notes")
    assert note["type"] == "credit_note" and note["source"]["number"] == invoice["number"]
    assert note["totals"]["net"] == _negated(invoice["totals"]["net"])
    assert note["totals"]["vat_total"] == _negated(invoice["totals"]["vat_total"])
    assert note["totals"]["gross"] == _negated(invoice["totals"]["gross"])
    assert _vat_rows(note["totals"]) == [
        (c, r, _negated(n), _negated(v), _negated(g)) for c, r, n, v, g in _vat_rows(invoice["totals"])
    ]
    assert [l["net"] for l in _ordered(note)] == [_negated(l["net"]) for l in _ordered(invoice)]
    assert [l["tax_code"] for l in _ordered(note)] == [l["tax_code"] for l in _ordered(invoice)]
    print(f"I1-CREDIT {builder}: invoice gross {invoice['totals']['gross']} / credit note gross {note['totals']['gross']}")


def test_a_credit_note_mirrors_amount_discounts_and_amount_adjustments(pg_client, world, s3, gotenberg_stub):
    """The two places a naive sign change is wrong: a flat amount discount on
    a line and a flat amount discount on the document."""
    invoice = pg_client.post("/invoices", headers=_h(world), json={"party_id": str(world["orf"].id)}).json()
    _post(pg_client, world, f"/invoices/{invoice['id']}/lines", {
        "name": "Camera, 3 days", "quantity": "1", "period_value": "3", "unit_price": "100.00",
        "discount_mode": "amount", "discount_value": "50.00",
    })
    _post(pg_client, world, f"/invoices/{invoice['id']}/lines", {
        "name": "Lens, 1.05", "quantity": "1", "period_value": "1", "period_unit": "flat", "unit_price": "1.05",
        "discount_mode": "percent", "discount_value": "50",
    })
    _post(pg_client, world, f"/invoices/{invoice['id']}/adjustments", {
        "label": "Goodwill", "type": "discount", "mode": "amount", "value": "20.00",
    })
    _post(pg_client, world, f"/invoices/{invoice['id']}/adjustments", {
        "label": "Rush", "type": "surcharge", "mode": "percent", "value": "10",
    })
    _patch(pg_client, world, invoice["id"], SERVICE_PERIOD)
    done = _fin(pg_client, world, invoice["id"])
    # 250.00 + 0.53 = 250.53, less 20.00 = 230.53, plus 10 % (23.05) = 253.58 net.
    assert [l["net"] for l in _ordered(done)] == ["250.00", "0.53"]
    note = _fin(pg_client, world, _credit(pg_client, world, done["id"])["id"], kind="credit-notes")
    assert [l["net"] for l in _ordered(note)] == ["-250.00", "-0.53"]
    assert note["totals"]["net"] == _negated(done["totals"]["net"])
    assert note["totals"]["gross"] == _negated(done["totals"]["gross"])
    assert note["totals"]["vat_total"] == _negated(done["totals"]["vat_total"])
    kinds = {a["label"]: (a["type"], a["mode"]) for a in note["adjustments"]}
    assert kinds == {"Goodwill": ("surcharge", "amount"), "Rush": ("surcharge", "percent")}


def test_the_credit_note_page_names_the_invoice_the_reason_and_prints_minus(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world, document_date=TODAY.isoformat())
    draft = _credit(pg_client, world, invoice["id"], reason="Shoot cancelled by the client")
    note = _fin(pg_client, world, draft["id"], kind="credit-notes", document_date=TODAY.isoformat())
    page = htmllib.unescape(_visible(pg_client.get(f"/credit-notes/{note['id']}/preview", headers=_h(world)).json()["html"]))
    d = TODAY
    assert f"Rechnungskorrektur {note['number']}" in page and "Korrekturnummer" in page
    assert f"Korrektur zu Rechnung {invoice['number']} vom {d.day:02d}.{d.month:02d}.{d.year}" in page
    assert "Grund: Shoot cancelled by the client" in page
    gross = Decimal(note["totals"]["gross"])
    assert gross < 0 and f"−€ {abs(gross):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") in page
    assert "Rechnungsnummer" not in page.replace("Korrektur zu Rechnung", "")


def test_a_credit_note_in_english_says_so(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote, language="en")
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    invoice = _fin(pg_client, world, draft["id"])
    note = _fin(pg_client, world, _credit(pg_client, world, invoice["id"], reason="Duplicate")["id"], kind="credit-notes")
    page = htmllib.unescape(_visible(pg_client.get(f"/credit-notes/{note['id']}/preview", headers=_h(world)).json()["html"]))
    assert f"Credit note {note['number']}" in page and "Credit note number" in page
    assert f"Correction of invoice {invoice['number']} dated" in page and "Reason: Duplicate" in page
    for word in ("Rechnungskorrektur", "Korrektur zu", "Grund:", "Summe netto"):
        assert word not in page, word
    assert note["intro_text"].startswith("Dear Sir or Madam") and "correction" in note["intro_text"]


def test_a_credit_note_needs_a_reason_a_finalized_invoice_and_is_one_draft_at_a_time(pg_client, world, s3, gotenberg_stub):
    draft = _invoice(pg_client, world)
    assert "still a draft" in _credit(pg_client, world, draft["id"], expect=409)["detail"]
    invoice = _final_invoice(pg_client, world)
    none = pg_client.post(f"/invoices/{invoice['id']}/credit-note", headers=_h(world), json={})
    assert none.status_code == 422 and "Say why" in none.json()["detail"]
    blank = _credit(pg_client, world, invoice["id"], reason="   ", expect=422)
    assert "Say why" in blank["detail"]
    first = _credit(pg_client, world, invoice["id"])
    assert "draft credit note" in _credit(pg_client, world, invoice["id"], expect=409)["detail"]
    detail = _inv_get(pg_client, world, invoice["id"])
    assert [c["id"] for c in detail["credit_notes"]] == [first["id"]] and detail["credit_refusal"]
    world["db"].expire_all()
    event = world["db"].query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(first["id"]), AuditEvent.action == "credit_note.created").one()
    assert event.reason == "Customer cancelled the shoot"


def test_a_full_credit_note_cancels_the_invoice_and_nothing_more_can_be_credited_or_paid(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    note = _fin(pg_client, world, _credit(pg_client, world, invoice["id"])["id"], kind="credit-notes")
    after = _inv_get(pg_client, world, invoice["id"])
    assert after["display_status"] == "cancelled" and after["credited"] == invoice["totals"]["gross"]
    assert after["open"] == "0.00" and after["creditable"] == "0.00"
    assert [c["number"] for c in after["credit_notes"]] == [note["number"]]
    assert "already credited in full" in _credit(pg_client, world, invoice["id"], expect=409)["detail"]
    assert "nothing open" in _pay(pg_client, world, invoice["id"], "1.00", expect=409)["detail"]
    cancelled = pg_client.get("/invoices", headers=_h(world), params={"status": "cancelled"}).json()["documents"]
    assert [d["id"] for d in cancelled] == [invoice["id"]]


def test_a_partial_credit_note_and_the_limit_on_what_is_left(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world, builder="rounding")  # 100.02 + 126.43 + 0.01 = 226.46 net, 271.75 gross
    gross = Decimal(invoice["totals"]["gross"])
    first = _credit(pg_client, world, invoice["id"])
    # Keep only "Fuel": every other line is removed, so the credit is partial.
    for line in first["lines"]:
        if line["name"] != "Fuel":
            _post(pg_client, world, f"/credit-notes/{first['id']}/lines/{line['id']}/remove", expect=200)
    kept = _inv_get(pg_client, world, first["id"], kind="credit-notes")
    assert [l["name"] for l in kept["lines"]] == ["Fuel"] and kept["totals"]["gross"] == "-120.02"
    done = _fin(pg_client, world, first["id"], kind="credit-notes")
    credited = -Decimal(done["totals"]["gross"])
    mid = _inv_get(pg_client, world, invoice["id"])
    assert mid["credited"] == str(credited) and mid["display_status"] != "cancelled"
    assert Decimal(mid["creditable"]) == gross - credited

    # A second, full copy would credit more than is left: refused, with the sums.
    second = _credit(pg_client, world, invoice["id"], reason="The rest")
    check = pg_client.get(f"/credit-notes/{second['id']}/finalize-check", headers=_h(world)).json()
    over = next(c for c in check["checks"] if c["code"] == "over_credited")
    assert over["blocking"] and invoice["number"] in over["message"] and "left to credit" in over["message"]
    refused = pg_client.post(f"/credit-notes/{second['id']}/finalize", headers=_h(world), json={})
    assert refused.status_code == 422 and "left to credit" in refused.json()["detail"]
    world["db"].expire_all()
    assert _numbers(world, "credit_note") == [done["number"]]  # the refusal took no number
    # Taking the already credited line out makes it fit.
    fuel = next(l for l in second["lines"] if l["name"] == "Fuel")
    _post(pg_client, world, f"/credit-notes/{second['id']}/lines/{fuel['id']}/remove", expect=200)
    fits = _fin(pg_client, world, second["id"], kind="credit-notes")
    assert fits["number"] == f"KR-{YEAR}-0002"
    final = _inv_get(pg_client, world, invoice["id"])
    assert final["display_status"] == "cancelled" and final["creditable"] == "0.00"


def test_a_credit_note_must_reduce_the_invoice(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world, builder="rounding")
    note = _credit(pg_client, world, invoice["id"])
    for line in note["lines"]:
        pg_client.patch(f"/credit-notes/{note['id']}/lines/{line['id']}", headers=_h(world), json={"quantity": "1"})
    response = pg_client.post(f"/credit-notes/{note['id']}/finalize", headers=_h(world), json={})
    assert response.status_code == 422 and "does not reduce the invoice" in response.json()["detail"]
    assert _numbers(world, "credit_note") == []


def test_a_credit_note_keeps_the_invoices_customer_and_tax_codes(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world, party=world["berlin"])
    # The customer's data changes after the invoice went out.
    world["berlin"].name = "Berlin Film Holding GmbH"
    world["db"].commit()
    note = _credit(pg_client, world, invoice["id"])
    assert note["recipient"]["name"] == "Berlin Film GmbH" and note["party_id"] == invoice["party_id"]
    refused = pg_client.patch(f"/credit-notes/{note['id']}", headers=_h(world), json={"party_id": str(world["orf"].id)})
    assert refused.status_code == 422 and "customer of the invoice" in refused.json()["detail"]
    done = _fin(pg_client, world, note["id"], kind="credit-notes")
    assert done["recipient"]["name"] == "Berlin Film GmbH"
    assert [l["tax_code"] for l in _ordered(done)] == [l["tax_code"] for l in _ordered(invoice)]
    assert done["totals"]["vat_total"] == "0.00"


def test_a_credit_note_of_a_part_paid_invoice_warns_and_does_not_block(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world, builder="rounding")
    _pay(pg_client, world, invoice["id"], "50.00")
    note = _credit(pg_client, world, invoice["id"])
    check = pg_client.get(f"/credit-notes/{note['id']}/finalize-check", headers=_h(world)).json()
    warning = next(c for c in check["checks"] if c["code"] == "invoice_has_payments")
    assert not warning["blocking"] and "refund" in warning["message"] and "50.00" in warning["message"]
    assert _fin(pg_client, world, note["id"], kind="credit-notes")["status"] == "finalized"
    after = _inv_get(pg_client, world, invoice["id"])
    # 271.75 credited in full, 50.00 paid: the customer is owed 50.00.
    assert after["display_status"] == "cancelled" and Decimal(after["open"]) == Decimal("-50.00")


def test_a_credit_note_reason_can_be_edited_on_the_draft_but_not_emptied(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    note = _credit(pg_client, world, invoice["id"])
    assert _patch(pg_client, world, note["id"], {"credit_reason": "Wrong project"}, kind="credit-notes")["credit_reason"] == "Wrong project"
    assert _patch(pg_client, world, note["id"], {"credit_reason": " "}, kind="credit-notes", expect=422)
    assert _inv_get(pg_client, world, note["id"], kind="credit-notes")["credit_reason"] == "Wrong project"


def test_copying_a_finalized_invoice_makes_a_fresh_draft_and_leaves_it_alone(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    _fin(pg_client, world, _credit(pg_client, world, invoice["id"])["id"], kind="credit-notes")
    copy = _post(pg_client, world, f"/invoices/{invoice['id']}/copy")
    assert copy["status"] == "draft" and copy["number"] is None and copy["id"] != invoice["id"]
    assert copy["totals"]["net"] == invoice["totals"]["net"] and len(copy["lines"]) == len(invoice["lines"])
    assert copy["source"] is None and copy["credit_notes"] == []
    assert _inv_get(pg_client, world, invoice["id"])["status"] == "finalized"
    assert "still a draft" in pg_client.post(f"/invoices/{copy['id']}/copy", headers=_h(world)).json()["detail"]


# ─── Audit ──────────────────────────────────────────────────────────────────


def test_audit_events_are_named_for_the_document_type(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    _post(pg_client, world, f"/invoices/{invoice['id']}/mark-sent", {"note": "x"}, expect=200)
    note = _credit(pg_client, world, invoice["id"])
    _post(pg_client, world, f"/credit-notes/{note['id']}/lines", {"name": "Extra"}, expect=201)
    world["db"].expire_all()
    actions = {e.action for e in world["db"].query(AuditEvent).filter(AuditEvent.company_id == world["company"].id)}
    assert {"invoice.created", "invoice.finalized", "invoice.marked_sent", "credit_note.created", "credit_note.line_added", "invoice.credit_note_started"} <= actions
    assert not {a for a in actions if a.startswith("quote.") and "invoice" in a}


# ─── Another company, and who may see invoices ──────────────────────────────


def test_another_companys_invoices_and_quotes_answer_404_on_every_route(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    invoice = _final_invoice(pg_client, world)
    note = _credit(pg_client, world, invoice["id"])
    calls = [
        ("get", f"/invoices/{invoice['id']}", None),
        ("patch", f"/invoices/{invoice['id']}", {"title": "x"}),
        ("get", f"/invoices/{invoice['id']}/preview", None),
        ("get", f"/invoices/{invoice['id']}/pdf", None),
        ("get", f"/invoices/{invoice['id']}/e-invoice.xml", None),
        ("get", f"/invoices/{invoice['id']}/xrechnung.xml", None),
        ("get", f"/credit-notes/{note['id']}/e-invoice.xml", None),
        ("get", f"/invoices/{invoice['id']}/draft.pdf", None),
        ("get", f"/invoices/{invoice['id']}/finalize-check", None),
        ("post", f"/invoices/{invoice['id']}/finalize", {}),
        ("post", f"/invoices/{invoice['id']}/mark-sent", {}),
        ("post", f"/invoices/{invoice['id']}/copy", None),
        ("post", f"/invoices/{invoice['id']}/credit-note", {"reason": "x"}),
        ("post", f"/invoices/{invoice['id']}/payments", {"paid_on": TODAY.isoformat(), "amount": "1.00"}),
        ("post", f"/invoices/{invoice['id']}/lines", {"name": "x"}),
        ("get", f"/credit-notes/{note['id']}", None),
        ("patch", f"/credit-notes/{note['id']}", {"title": "x"}),
        ("post", f"/credit-notes/{note['id']}/finalize", {}),
        ("post", f"/quotes/{quote['id']}/invoice", {}),
    ]
    for method, path, body in calls:
        response = getattr(pg_client, method)(path, headers=_h(world, "stranger"), json=body) if method != "get" else pg_client.get(path, headers=_h(world, "stranger"))
        assert response.status_code == 404, (method, path, response.status_code, response.text)
    # Creating from another company's customer or project is a 404 too.
    for body in ({"party_id": str(world["orf"].id)}, {"party_id": str(world["other_customer"].id), "project_id": world["project"]["id"]}):
        assert pg_client.post("/invoices", headers=_h(world, "stranger"), json=body).status_code == 404
    for kind in ("invoices", "credit-notes"):
        assert pg_client.get(f"/{kind}", headers=_h(world, "stranger")).json()["documents"] == []
    # A document is only ever on its own type's route.
    assert pg_client.get(f"/credit-notes/{invoice['id']}", headers=_h(world)).status_code == 404
    assert pg_client.get(f"/invoices/{note['id']}", headers=_h(world)).status_code == 404
    assert pg_client.get(f"/quotes/{invoice['id']}", headers=_h(world)).status_code == 404


READ = {"owner", "admin", "accountant", "producer"}
EDIT = {"owner", "admin", "producer"}
PAY = {"owner", "admin", "accountant", "producer"}


@pytest.mark.parametrize("role", ["owner", "admin", "accountant", "producer", "staff", "tax_advisor"])
def test_who_may_read_write_finalize_and_record_payments(pg_client, world, s3, gotenberg_stub, role):
    from apps.api.models.company import CompanyRole

    if role not in {r.value for r in CompanyRole}:
        pytest.skip("no such role")
    done = _final_invoice(pg_client, world)
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    reads = [pg_client.get(path, headers=_h(world, role)).status_code for path in (
        "/invoices", f"/invoices/{done['id']}", f"/invoices/{done['id']}/preview", f"/invoices/{done['id']}/pdf", "/credit-notes",
        f"/invoices/{done['id']}/e-invoice.xml",
    )]
    assert reads == [200] * 6 if role in READ else reads == [404] * 6, (role, reads)
    create = pg_client.post("/invoices", headers=_h(world, role), json={"party_id": str(world["orf"].id)})
    assert create.status_code == (201 if role in EDIT else 404), (role, create.text)
    from_quote = pg_client.post(f"/quotes/{quote['id']}/invoice", headers=_h(world, role), json={})
    assert from_quote.status_code == (201 if role in EDIT else 404), (role, from_quote.text)
    pay = pg_client.post(f"/invoices/{done['id']}/payments", headers=_h(world, role), json={"paid_on": TODAY.isoformat(), "amount": "1.00"})
    assert pay.status_code == (201 if role in PAY else 404), (role, pay.text)
    finalize = pg_client.post(f"/invoices/{draft['id']}/finalize", headers=_h(world, role), json={})
    assert finalize.status_code == (200 if role in EDIT else 404), (role, finalize.text)
    credit = pg_client.post(f"/invoices/{done['id']}/credit-note", headers=_h(world, role), json={"reason": "x"})
    assert credit.status_code == (201 if role in EDIT else 404), (role, credit.text)


def test_the_accountant_records_payments_but_cannot_change_what_was_invoiced(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    assert _pay(pg_client, world, done["id"], "10.00", role="accountant")["paid"] == "10.00"
    assert pg_client.patch(f"/invoices/{done['id']}", headers=_h(world, "accountant"), json={"title": "x"}).status_code == 404
    assert pg_client.post(f"/invoices/{done['id']}/credit-note", headers=_h(world, "accountant"), json={"reason": "x"}).status_code == 404
    seen = _inv_get(pg_client, world, done["id"], role="accountant")
    assert seen["paid"] == "10.00"


def test_the_invoice_permission_keys_exist_and_unknown_ones_deny_everyone():
    from apps.api.models.company import CompanyRole
    from apps.api.services.permissions import PERMISSIONS, has_permission

    assert {"invoices.view", "invoices.edit", "payments.record"} <= set(PERMISSIONS)
    for role in CompanyRole:
        assert not has_permission("invoices.vieww", role)


# ─── The real Gotenberg ─────────────────────────────────────────────────────


def test_the_real_invoice_pdf_prints_number_due_date_payment_request_and_bank(pg_client, world, s3, gotenberg):
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], {**SERVICE_PERIOD, "payment_terms_choice": "net14"})
    done = _fin(pg_client, world, draft["id"], document_date=TODAY.isoformat())
    pdf = pg_client.get(f"/invoices/{done['id']}/pdf", headers=_h(world)).content
    assert hashlib.sha256(pdf).hexdigest() == done["versions"][-1]["pdf_sha256"]
    text = " ".join(" ".join(_pdf_pages(pdf)).split())
    due = date.fromisoformat(done["due_date"])
    assert f"Rechnung {done['number']}" in text and "Rechnungsnummer" in text
    assert f"Fällig am {due.day:02d}.{due.month:02d}.{due.year}" in text
    assert f"unter Angabe der Rechnungsnummer {done['number']}" in text
    assert "IBAN" in text and "ATU12345678" in text and "None" not in text
    assert "ENTWURF" not in text and "Angebot" not in text.replace("Bezug Angebot", "")
    assert "Banking-App den QR-Code scannen" in text, "the payment QR caption is not on the stored PDF"


def _snapshot_of(world, doc):
    world["db"].expire_all()
    return world["db"].query(DocumentVersion).filter(DocumentVersion.document_id == uuid.UUID(doc["id"])).one().snapshot


def test_a_finalized_euro_invoice_snapshots_the_payment_qr_and_a_credit_note_does_not(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    snapshot = _snapshot_of(world, done)
    lines = snapshot["payment_qr"].split("\n")
    assert lines[:4] == ["BCD", "002", "1", "SCT"] and lines[5] == "YON Studio OG" and lines[6] == "AT611904300234573201"
    assert lines[7] == f"EUR{Decimal(done['totals']['gross']):.2f}" and lines[10] == f"Rechnung {done['number']}"
    # The page the stored PDF was made from carries the code.
    assert 'class="payqr"' in invoice_service.q.render_data(world["db"], world["company"].id, snapshot).html
    note = _fin(pg_client, world, _credit(pg_client, world, done["id"])["id"], kind="credit-notes")
    assert _snapshot_of(world, note)["payment_qr"] is None


def test_no_payment_qr_without_a_bank_account(pg_client, world, s3, gotenberg_stub):
    from apps.api.models.company import CompanyBankAccount

    world["db"].query(CompanyBankAccount).filter(CompanyBankAccount.company_id == world["company"].id).delete()
    world["db"].commit()
    assert _snapshot_of(world, _final_invoice(pg_client, world))["payment_qr"] is None


def test_the_real_credit_note_pdf_prints_the_correction_and_minus(pg_client, world, s3, gotenberg):
    invoice = _final_invoice(pg_client, world, document_date=TODAY.isoformat())
    note = _fin(pg_client, world, _credit(pg_client, world, invoice["id"], reason="Cancelled")["id"], kind="credit-notes")
    pdf = pg_client.get(f"/credit-notes/{note['id']}/pdf", headers=_h(world)).content
    text = " ".join(" ".join(_pdf_pages(pdf)).split())
    assert f"Rechnungskorrektur {note['number']}" in text and f"Korrektur zu Rechnung {invoice['number']}" in text
    assert "Grund: Cancelled" in text and "−€ " in text.replace("− € ", "−€ ")
