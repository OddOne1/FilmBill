"""The EPC / GiroCode payment QR: the text a banking app reads, and that the
invoice page really carries a code made from exactly that text."""

from __future__ import annotations

import base64
import io
import re
from decimal import Decimal

import pytest
import qrcode
from PIL import Image
from qrcode.constants import ERROR_CORRECT_M

from apps.api.billing.documents.quote import render_quote
from apps.api.billing.documents.quote.epc import PAYLOAD_MAX_BYTES, epc_payload

GOOD = dict(
    name="YON Studio OG", iban="AT61 1904 3002 3457 3201", bic="BKAUATWW", amount=Decimal("1234.50"),
    currency="EUR", remittance="Rechnung AR-2026-0001",
)


def test_the_payload_is_the_twelve_lines_of_the_epc_standard():
    payload = epc_payload(**GOOD)
    assert payload.split("\n") == [
        "BCD", "002", "1", "SCT", "BKAUATWW", "YON Studio OG", "AT611904300234573201", "EUR1234.50",
        "", "", "Rechnung AR-2026-0001", "",
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"currency": "CHF"},  # the format has no other currency than euro
        {"amount": Decimal("0")},
        {"amount": Decimal("-5.00")},  # a credit is not a payment request
        {"iban": "AT61 1904 3002 3457 3202"},  # check digits wrong
        {"iban": ""},
        {"iban": None},
        {"name": "  "},
    ],
)
def test_no_code_when_a_transfer_could_not_be_made_from_it(change):
    assert epc_payload(**{**GOOD, **change}) is None


def test_a_missing_or_malformed_bic_is_left_out_not_guessed():
    assert epc_payload(**{**GOOD, "bic": None}).split("\n")[4] == ""
    assert epc_payload(**{**GOOD, "bic": "BKAU"}).split("\n")[4] == ""
    assert epc_payload(**{**GOOD, "bic": " bkauatww "}).split("\n")[4] == "BKAUATWW"


def test_long_names_are_cut_and_line_breaks_cannot_shift_the_fields():
    payload = epc_payload(**{**GOOD, "name": "A" * 90 + "\nInjected", "remittance": "x\ny" + "z" * 200})
    lines = payload.split("\n")
    assert len(lines) == 12 and len(lines[5]) == 70 and len(lines[10]) == 140 and lines[10].startswith("x y")
    assert len(payload.encode()) <= PAYLOAD_MAX_BYTES


def test_cents_are_exact_never_float():
    assert epc_payload(**{**GOOD, "amount": Decimal("0.10")}).split("\n")[7] == "EUR0.10"
    assert epc_payload(**{**GOOD, "amount": Decimal("19999999.99")}).split("\n")[7] == "EUR19999999.99"


def _data(**over):
    base = {
        "type": "invoice", "language": "de", "currency": "EUR", "number": "AR-2026-0001", "draft": False,
        "document_date": "2026-12-10", "due_date": "2026-12-24", "title": "Spot",
        "company": {"name": "YON Studio OG", "bank": {"bank_name": "Bank", "iban": "AT611904300234573201", "bic": None}},
        "recipient": {"name": "ORF", "lines": ["ORF"]}, "rows": [], "totals": {"sum_positions": "1029.17", "adjustments": [], "net": "1029.17", "gross": "1234.50", "vat": []},
        "legal_notes": [], "payment_qr": epc_payload(**GOOD),
    }
    return {**base, **over}


def _matrix_of_png(uri: str):
    image = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1]))).convert("L")
    return image, image.size[0]


def test_the_invoice_page_carries_a_code_drawn_from_exactly_that_text():
    html = render_quote(_data(), None, None).html
    found = re.search(r'<div class="payqr"><img src="(data:image/png;base64,[^"]+)"', html)
    assert found, "the invoice page has no payment code"
    image, side = _matrix_of_png(found.group(1))
    code = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=6, border=2)
    code.add_data(epc_payload(**GOOD))
    code.make(fit=True)
    expected = code.get_matrix()  # includes the border
    assert side == len(expected) * 6
    for y, row in enumerate(expected):
        for x, dark in enumerate(row):
            assert (image.getpixel((x * 6 + 3, y * 6 + 3)) < 128) == dark, (x, y)
    assert "Banking-App" in html


def test_a_different_payload_draws_a_different_code():
    other = epc_payload(**{**GOOD, "amount": Decimal("99.00")})
    one = re.search(r'payqr"><img src="([^"]+)"', render_quote(_data(), None, None).html).group(1)
    two = re.search(r'payqr"><img src="([^"]+)"', render_quote(_data(payment_qr=other), None, None).html).group(1)
    assert one != two


@pytest.mark.parametrize("over", [{"payment_qr": None}, {"type": "credit_note"}, {"type": "quote"}])
def test_no_code_without_a_payload_and_never_on_a_credit_note_or_quote(over):
    assert "payqr" not in render_quote(_data(**over), None, None).html.replace(".payqr", "")
