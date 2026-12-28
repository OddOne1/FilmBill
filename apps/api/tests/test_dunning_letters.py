"""Reminder letters (DD6c). Real PostgreSQL and a real local SMTP server.

What these tests are about: the letter states **what is open and the day to pay
by**, under the invoice's own number, and charges nothing; the mail a server
receives carries **the letter and the invoice's stored PDF**; the notice keeps
the letter only **after** the server accepted it; a PDF service that does not
answer sends nothing; another company gets 404.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, timedelta
from decimal import Decimal

from apps.api.models.document import DocumentVersion

from .test_dunning import _late, _notices, _overdue, _rate, _send
from .test_invoices_api import _pay
from .test_quote_email import _address, _h, mailserver, queue_only, run_worker  # noqa: F401
from .test_quotes_api import gotenberg_stub, s3, world  # noqa: F401


def _letter(**over):
    return {"pay_by": (date.today() + timedelta(days=7)).isoformat(), "intro_text": None, "closing_text": None, **over}


def _preview(client, world, invoice, level=1, expect=200, role="owner", **over):
    response = client.post(
        f"/invoices/{invoice['id']}/reminder-letter/preview", headers=_h(world, role), json={"level": level, **_letter(**over)}
    )
    assert response.status_code == expect, response.text
    return response


def test_the_letter_states_what_is_open_and_when_to_pay_and_charges_nothing(pg_client, world, s3, gotenberg_stub):
    invoice = _late(pg_client, world, 25)
    _rate(pg_client, world, "9.200")
    _pay(pg_client, world, invoice["id"], "100.00")
    _preview(pg_client, world, invoice, level=2)
    page = gotenberg_stub["pages"][-1].decode()
    due = date.today() + timedelta(days=7)
    assert "Second reminder" in page or "2. Zahlungserinnerung" in page
    assert invoice["number"] in page and due.strftime("%d.%m.%Y") in page
    gross, open_amount = Decimal(invoice["totals"]["gross"]), Decimal(invoice["totals"]["gross"]) - Decimal("100.00")
    for amount in (gross, open_amount, Decimal("100.00")):
        whole, cents = f"{amount:,.2f}".split(".")
        assert f"{whole},{cents}" in page or f"{whole}.{cents}" in page or f"{whole.replace(',', '.')},{cents}" in page, amount
    assert "Interest" not in page and "Verzugszinsen" not in page
    assert "{" not in page.split("</style>")[-1]
    assert _notices(world, invoice["id"]) == []


def test_each_level_opens_differently_and_the_texts_can_be_changed(pg_client, world, s3, gotenberg_stub):
    invoice = _late(pg_client, world, 25)
    drafts = []
    for level in (1, 2, 3):
        response = pg_client.get(f"/invoices/{invoice['id']}/reminder-letter", params={"level": level}, headers=_h(world))
        assert response.status_code == 200, response.text
        drafts.append({t["kind"]: t["body"] for t in response.json()["texts"] if t["is_main"]})
        assert response.json()["pay_by"] == (date.today() + timedelta(days=7)).isoformat()
    assert len({d["intro"] for d in drafts}) == 3 and all("{" not in d["intro"] for d in drafts)
    _preview(pg_client, world, invoice, intro_text="Bitte um {total_gross} zu {number}.", closing_text="")
    page = gotenberg_stub["pages"][-1].decode()
    assert f"zu {invoice['number']}." in page


def test_a_pay_date_in_the_past_and_an_invoice_that_is_not_late_are_refused(pg_client, world, s3, gotenberg_stub):
    invoice = _late(pg_client, world, 25)
    refused = _preview(pg_client, world, invoice, expect=422, pay_by=(date.today() - timedelta(days=1)).isoformat())
    assert "today or later" in refused.json()["detail"]
    _pay(pg_client, world, invoice["id"], invoice["totals"]["gross"])
    assert "not overdue" in _preview(pg_client, world, invoice, expect=422).json()["detail"]


def test_the_server_receives_the_letter_and_the_invoice_and_the_notice_keeps_the_letter(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    invoice = _late(pg_client, world, 25)
    world["db"].expire_all()
    version = world["db"].query(DocumentVersion).filter(DocumentVersion.document_id == uuid.UUID(invoice["id"])).one()

    _send(pg_client, world, invoice["id"], 1, letter=_letter())

    letter, attached = list(mailserver.parsed().iter_attachments())
    assert invoice["number"] in letter.get_filename() and letter.get_filename() != attached.get_filename()
    assert hashlib.sha256(attached.get_content()).hexdigest() == version.pdf_sha256
    (notice,) = _notices(world, invoice["id"])
    assert notice.pay_by == date.today() + timedelta(days=7)
    assert hashlib.sha256(letter.get_content()).hexdigest() == notice.letter_sha256

    (row,) = _overdue(pg_client, world)["invoices"]
    assert row["last_letter_id"] == str(notice.id)
    stored = pg_client.get(f"/dunning/notices/{notice.id}/letter", headers=_h(world))
    assert stored.status_code == 200 and stored.content == letter.get_content()
    assert pg_client.get(f"/dunning/notices/{notice.id}/letter", headers=_h(world, "stranger")).status_code == 404


def test_without_a_letter_only_the_invoice_goes_and_a_dead_pdf_service_sends_nothing(
    pg_client, world, s3, gotenberg_stub, mailserver, run_worker
):
    _address(world, world["orf"])
    invoice = _late(pg_client, world, 25)
    gotenberg_stub["fail"] = True
    _send(pg_client, world, invoice["id"], 1, expect=502, letter=_letter())
    assert mailserver.messages == []
    assert _notices(world, invoice["id"]) == []
    gotenberg_stub["fail"] = False
    _send(pg_client, world, invoice["id"], 1)
    (only,) = list(mailserver.parsed().iter_attachments())
    assert only.get_filename() == f"{invoice['number']}.pdf"
    (notice,) = _notices(world, invoice["id"])
    assert notice.letter_key is None
    (row,) = _overdue(pg_client, world)["invoices"]
    assert row["last_letter_id"] is None
