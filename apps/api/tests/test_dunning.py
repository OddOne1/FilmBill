"""Payment reminders (D276). Real PostgreSQL and a real local SMTP server.

The thing under test is the message a mail server receives (the invoice's own
stored PDF, the reminder's words) and the notice written only AFTER the server
accepted it, so the main tests read both. Dates are computed inside each test
(`date.today()` at call time), never at import.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.document import DocumentVersion
from apps.api.models.dunning import DunningNotice, DunningSettings

from .test_invoices_api import SERVICE_PERIOD, _fin, _inv_get, _invoice, _patch, _pay  # noqa: F401
from .test_quote_email import (  # noqa: F401 — fixtures are used by name
    CUSTOMER_MAIL,
    _address,
    _h,
    mailserver,
    queue_only,
    run_worker,
)
from .test_quotes_api import gotenberg_stub, s3, world  # noqa: F401


def _late(client, world, days_late: int):
    """A finalized invoice that fell due `days_late` days ago (net 14)."""
    draft = _invoice(client, world)
    _patch(client, world, draft["id"], {**SERVICE_PERIOD, "payment_terms_choice": "net14"})
    issued = date.today() - timedelta(days=14 + days_late)
    return _fin(client, world, draft["id"], document_date=issued.isoformat())


def _overdue(client, world, role="owner"):
    response = client.get("/dunning/overdue", headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()


def _draft(client, world, doc_id, level, expect=200, role="owner"):
    response = client.get(f"/invoices/{doc_id}/reminder-draft", params={"level": level}, headers=_h(world, role))
    assert response.status_code == expect, response.text
    return response.json()


def _body(level, **over):
    body = {"level": level, "to": [CUSTOMER_MAIL], "cc": [], "subject": "Reminder", "body": "Please pay.", "copy_to_me": False, "send_again": False}
    body.update(over)
    return body


def _send(client, world, doc_id, level, expect=202, role="owner", **over):
    response = client.post(f"/invoices/{doc_id}/send-reminder", headers=_h(world, role), json=_body(level, **over))
    assert response.status_code == expect, response.text
    return response.json()


def _rate(client, world, rate="9.200", l1=7, l2=21, l3=35):
    response = client.put(
        "/dunning/settings", headers=_h(world),
        json={"level1_days": l1, "level2_days": l2, "level3_days": l3, "interest_rate": rate},
    )
    assert response.status_code == 200, response.text


def _notices(world, doc_id):
    world["db"].expire_all()
    return world["db"].query(DunningNotice).filter(DunningNotice.document_id == uuid.UUID(doc_id)).order_by(DunningNotice.sent_at).all()


# ─── What is late ───────────────────────────────────────────────────────────


def test_only_late_invoices_with_something_open_are_listed_with_the_level_whose_time_has_come(pg_client, world, s3, gotenberg_stub):
    # Finalized oldest first: a document may not be dated before the series' last one.
    oldest = _late(pg_client, world, 40)
    paid = _late(pg_client, world, 30)
    _pay(pg_client, world, paid["id"], paid["totals"]["gross"])
    mid = _late(pg_client, world, 10)
    fresh = _late(pg_client, world, 3)
    not_due = _invoice(pg_client, world)
    _patch(pg_client, world, not_due["id"], {**SERVICE_PERIOD, "payment_terms_choice": "net14"})
    _fin(pg_client, world, not_due["id"])

    listed = _overdue(pg_client, world)["invoices"]
    assert [i["number"] for i in listed] == [oldest["number"], mid["number"], fresh["number"]]
    by_days = {i["days_overdue"]: i for i in listed}
    assert set(by_days) == {40, 10, 3}
    assert by_days[40]["suggested_level"] == 3 and by_days[10]["suggested_level"] == 1 and by_days[3]["suggested_level"] is None
    assert all(i["level"] == 0 and i["interest"] is None for i in listed)
    assert by_days[10]["open"] == mid["totals"]["gross"]


def test_a_part_payment_lowers_what_is_open_and_a_full_credit_note_takes_it_off_the_list(pg_client, world, s3, gotenberg_stub):
    invoice = _late(pg_client, world, 10)
    gross = Decimal(invoice["totals"]["gross"])
    _pay(pg_client, world, invoice["id"], "100.00")
    (row,) = _overdue(pg_client, world)["invoices"]
    assert Decimal(row["open"]) == gross - Decimal("100.00")
    # Pay the rest: it leaves the list.
    _pay(pg_client, world, invoice["id"], str(gross - Decimal("100.00")))
    assert _overdue(pg_client, world)["invoices"] == []


# ─── The wording and the interest ───────────────────────────────────────────


def test_the_draft_names_the_invoice_the_open_amount_and_the_days_and_leaves_nothing_unfilled(pg_client, world, s3, gotenberg_stub):
    _address(world, world["orf"])
    invoice = _late(pg_client, world, 25)
    for level in (1, 2, 3):
        draft = _draft(pg_client, world, invoice["id"], level)
        assert invoice["number"] in draft["subject"] and invoice["number"] in draft["body"]
        assert "{" not in draft["subject"] + draft["body"]
        assert draft["to"] == [CUSTOMER_MAIL] and draft["attachment_name"] == f"{invoice['number']}.pdf"
    first, second, third = (_draft(pg_client, world, invoice["id"], n)["subject"] for n in (1, 2, 3))
    assert len({first, second, third}) == 3
    assert "25" in _draft(pg_client, world, invoice["id"], 2)["body"]


def test_interest_is_named_from_level_two_and_only_when_the_company_set_a_rate(pg_client, world, s3, gotenberg_stub):
    _address(world, world["orf"])
    invoice = _late(pg_client, world, 25)
    gross = Decimal(invoice["totals"]["gross"])
    assert "Interest" not in _draft(pg_client, world, invoice["id"], 3)["body"] and "Verzugszinsen" not in _draft(pg_client, world, invoice["id"], 3)["body"]

    _rate(pg_client, world, "9.200")
    expected = (gross * Decimal("9.2") / 100 * 25 / 365).quantize(Decimal("0.01"))
    assert Decimal(_overdue(pg_client, world)["invoices"][0]["interest"]) == expected
    one = _draft(pg_client, world, invoice["id"], 1)["body"]
    assert "Interest" not in one and "Verzugszinsen" not in one
    two = _draft(pg_client, world, invoice["id"], 2)["body"]
    assert ("Interest at" in two or "Verzugszinsen" in two)
    digits = f"{expected:,.2f}"
    german = digits.replace(",", "X").replace(".", ",").replace("X", ".")
    assert digits in two or german in two


# ─── Sending ────────────────────────────────────────────────────────────────


def test_the_server_receives_the_invoices_stored_pdf_and_the_notice_is_written_after_acceptance(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    invoice = _late(pg_client, world, 25)
    _rate(pg_client, world, "9.200")
    world["db"].expire_all()
    version = world["db"].query(DocumentVersion).filter(DocumentVersion.document_id == uuid.UUID(invoice["id"])).one()
    stored = s3.get_object(Bucket="filmbill-test", Key=version.pdf_key)["Body"].read()
    draft = _draft(pg_client, world, invoice["id"], 2)

    _send(pg_client, world, invoice["id"], 2, subject=draft["subject"], body=draft["body"])

    message = mailserver.parsed()
    assert message["Subject"] == draft["subject"]
    (attachment,) = list(message.iter_attachments())
    assert attachment.get_content() == stored and hashlib.sha256(stored).hexdigest() == version.pdf_sha256
    (notice,) = _notices(world, invoice["id"])
    assert notice.level == 2 and notice.days_overdue == 25
    assert notice.open_amount == Decimal(invoice["totals"]["gross"])
    assert notice.interest_rate == Decimal("9.200") and notice.interest_amount is not None and notice.interest_amount > 0
    assert notice.recipients["to"] == [CUSTOMER_MAIL]
    actions = {e.action for e in world["db"].query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(invoice["id"]))}
    assert {"invoice.reminder_queued", "invoice.reminder_sent"} <= actions
    (row,) = _overdue(pg_client, world)["invoices"]
    assert row["level"] == 2 and row["last_sent_at"] and row["suggested_level"] is None


def test_a_level_one_reminder_stores_no_interest_even_when_a_rate_is_set(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _address(world, world["orf"])
    invoice = _late(pg_client, world, 10)
    _rate(pg_client, world, "9.200")
    _send(pg_client, world, invoice["id"], 1)
    (notice,) = _notices(world, invoice["id"])
    assert notice.level == 1 and notice.interest_amount is None and notice.interest_rate is None


def test_a_refused_mail_writes_no_notice_and_the_level_stays(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _address(world, world["orf"])
    invoice = _late(pg_client, world, 10)
    mailserver.refuse_rcpt = True
    _send(pg_client, world, invoice["id"], 1)
    assert _notices(world, invoice["id"]) == []
    assert _overdue(pg_client, world)["invoices"][0]["level"] == 0


def test_the_same_level_needs_send_again_and_a_double_click_is_still_one_send(pg_client, world, s3, gotenberg_stub, mailserver, run_worker):
    _address(world, world["orf"])
    invoice = _late(pg_client, world, 10)
    _send(pg_client, world, invoice["id"], 1)
    refused = _send(pg_client, world, invoice["id"], 1, expect=409)
    assert "Reminder 1" in refused["detail"] and "Send again" in refused["detail"]
    # Ticked, it goes — but not inside the double-click window.
    again = _send(pg_client, world, invoice["id"], 1, expect=409, send_again=True)
    assert "just queued" in again["detail"]
    with patch("apps.api.services.quote_email_service.DOUBLE_CLICK_SECONDS", 0):
        _send(pg_client, world, invoice["id"], 1, send_again=True)
    assert len(_notices(world, invoice["id"])) == 2 and len(mailserver.messages) == 2


def test_a_reminder_for_an_invoice_that_is_not_late_is_refused_in_words(pg_client, world, s3, gotenberg_stub, queue_only):
    _address(world, world["orf"])
    paid = _late(pg_client, world, 10)
    _pay(pg_client, world, paid["id"], paid["totals"]["gross"])
    draft = _invoice(pg_client, world)
    assert "not overdue" in _draft(pg_client, world, paid["id"], 1, expect=422)["detail"]
    assert "not overdue" in _send(pg_client, world, paid["id"], 1, expect=422)["detail"]
    # A draft is refused in the reminder's own words, on both routes.
    assert "finalized invoice" in _draft(pg_client, world, draft["id"], 1, expect=422)["detail"]
    assert "finalized invoice" in _send(pg_client, world, draft["id"], 1, expect=422)["detail"]
    assert queue_only == []


def test_the_level_must_be_one_two_or_three(pg_client, world, s3, gotenberg_stub, queue_only):
    invoice = _late(pg_client, world, 10)
    assert _draft(pg_client, world, invoice["id"], 4, expect=422)
    assert _send(pg_client, world, invoice["id"], 0, expect=422)
    assert queue_only == []


# ─── Settings and permissions ───────────────────────────────────────────────


def test_the_timing_has_defaults_changes_are_audited_and_must_grow(pg_client, world, s3, gotenberg_stub):
    first = pg_client.get("/dunning/settings", headers=_h(world)).json()
    assert first == {"level1_days": 7, "level2_days": 21, "level3_days": 35, "interest_rate": None}
    _rate(pg_client, world, "4.000", l1=5, l2=10, l3=20)
    assert pg_client.get("/dunning/settings", headers=_h(world)).json() == {
        "level1_days": 5, "level2_days": 10, "level3_days": 20, "interest_rate": "4.000"
    }
    world["db"].expire_all()
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "dunning.settings_changed").count() == 1
    for bad in ({"level1_days": 10, "level2_days": 10, "level3_days": 20}, {"level1_days": 5, "level2_days": 10, "level3_days": 400}):
        response = pg_client.put("/dunning/settings", headers=_h(world), json={**bad, "interest_rate": None})
        assert response.status_code == 422, response.text
    too_high = pg_client.put("/dunning/settings", headers=_h(world), json={"level1_days": 1, "level2_days": 2, "level3_days": 3, "interest_rate": "100.5"})
    assert too_high.status_code == 422
    # Nothing was half-saved.
    assert pg_client.get("/dunning/settings", headers=_h(world)).json()["level1_days"] == 5
    assert world["db"].query(DunningSettings).count() == 1


def test_the_settings_need_the_company_settings_permission_and_a_reminder_needs_invoice_editing(pg_client, world, s3, gotenberg_stub, queue_only):
    invoice = _late(pg_client, world, 10)
    # A producer may send reminders but does not change the company's timing.
    put = pg_client.put(
        "/dunning/settings", headers=_h(world, "producer"),
        json={"level1_days": 1, "level2_days": 2, "level3_days": 3, "interest_rate": None},
    )
    assert put.status_code == 404
    assert pg_client.get("/dunning/settings", headers=_h(world, "producer")).status_code == 200
    # Staff see no invoices at all.
    assert pg_client.get("/dunning/overdue", headers=_h(world, "staff")).status_code == 404
    assert _send(pg_client, world, invoice["id"], 1, expect=404, role="accountant")["detail"]
    assert _draft(pg_client, world, invoice["id"], 1, expect=404, role="accountant")["detail"]
    assert queue_only == []
