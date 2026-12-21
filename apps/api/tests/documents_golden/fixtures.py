"""Documents whose page is pinned byte for byte (DD1).

The expected files next to this module were written by `render_quote` as it
was on `main` at e57219a, BEFORE letter mode existed: they are what the old
fixed template printed, kept so the designed default layout can be compared
with something that is not itself (rule 17b). Change one only on purpose, in
a commit that says why the printed page changed.
"""

from __future__ import annotations

from decimal import Decimal

from apps.api.billing.documents.quote.epc import epc_payload

COMPANY = {
    "name": "YON Studio OG", "legal_form": "OG", "street": "Teststraße 1", "zip": "1010", "city": "Wien",
    "phone": "+43 1 234", "email": "office@yon.test", "website": "yon.test", "vat_id": "ATU12345678",
    "tax_number": "12/345/6789", "register_number": "FN 123456a", "register_court": "Handelsgericht Wien",
    "managing_directors": "Mathias Test",
    "bank": {"bank_name": "Bank Austria", "iban": "AT611904300234573201", "bic": "BKAUATWW"},
}
RECIPIENT = {"name": "ORF", "lines": ["ORF", "Würzburggasse 30", "1136 Wien"], "vat_id": "ATU99999999"}

ROWS = [
    {"type": "group", "depth": 0, "title": "Kamera", "description": "Camera package\nwith lenses", "sum": "900.00"},
    {"type": "line", "depth": 1, "name": "ARRI Alexa Mini", "description": "Body + PL mount", "serial": "SN 4711",
     "factor": "1.5", "quantity": "2", "period_value": "3", "period_unit": "day", "unit_price": "150.00",
     "discount": {"mode": "percent", "value": "10"}, "vat_rate": "20", "sum": "810.00"},
    {"type": "group_row", "depth": 1, "title": "Lens kit", "description": "Primes", "quantity": "1", "period_value": "3",
     "period_unit": "day", "price": "30.00", "vat_rate": "20", "sum": "90.00"},
    {"type": "group", "depth": 0, "title": "Crew", "sum": "129.17"},
    {"type": "line", "depth": 1, "name": "DoP <b>", "quantity": "1", "period_value": "1", "period_unit": "day",
     "unit_price": "129.17", "vat_rate": "20", "sum": "129.17"},
    {"type": "adjustment", "depth": 0, "label": "Production fee", "amount": "0.00"},
]
TOTALS = {
    "sum_positions": "1029.17", "adjustments": [{"label": "Rabatt 5 %", "amount": "-51.46"}], "net": "977.71",
    "vat": [{"rate": "20", "net": "977.71", "vat": "195.54"}], "gross": "1173.25",
}


def base(**over) -> dict:
    data = {
        "type": "quote", "language": "de", "currency": "EUR", "number": "AN-2026-0007", "draft": False,
        "document_date": "2026-12-10", "valid_until": "2027-01-09", "title": "Spot Frühling",
        "service_period": ["2027-02-01", "2027-02-03"], "customer_no": "K-100", "project": "Frühling",
        "contact": "Mathias", "company": COMPANY, "recipient": RECIPIENT, "rows": ROWS, "totals": TOTALS,
        "legal_notes": ["Reverse charge: Steuerschuld geht auf den Leistungsempfänger über."],
        "intro_text": "Guten Tag,\nanbei unser Angebot.", "closing_text": "Mit freundlichen Grüßen",
        "payment_terms": "14 Tage netto", "signature": "Mathias Test\nYON Studio OG", "version": 1,
    }
    return {**data, **over}


GOOD = dict(name="YON Studio OG", iban="AT61 1904 3002 3457 3201", bic="BKAUATWW", amount=Decimal("1173.25"),
            currency="EUR", remittance="Rechnung AR-2026-0001")

CASES: dict[str, dict] = {
    "quote_de": base(),
    "quote_en_v2": base(language="en", version=2, number="Q-2026-0007"),
    "quote_draft": base(draft=True, number=None),
    "quote_empty": base(rows=[], legal_notes=[], intro_text=None, closing_text=None, payment_terms=None,
                        signature=None, service_period=None, customer_no=None, project=None, contact=None,
                        valid_until=None, title=None),
    "invoice_de": base(type="invoice", number="AR-2026-0001", due_date="2026-12-24", valid_until=None,
                       quote_ref={"number": "AN-2026-0007"}, payment_qr=epc_payload(**GOOD)),
    "invoice_advance_en": base(
        type="invoice", language="en", number="AR-2026-0002", due_date="2026-12-24", valid_until=None,
        payment_qr=epc_payload(**GOOD), quote_ref={"number": "Q-2026-0007"},
        totals={**TOTALS, "billing": {"kind": "advance", "label": "50 % on acceptance", "share": "50",
                                       "amount": None, "deductions": []},
                "service_total": TOTALS}),
    "invoice_final_de": base(
        type="invoice", number="AR-2026-0003", due_date="2026-12-24", valid_until=None, payment_qr=None,
        quote_ref={"number": "AN-2026-0007"},
        totals={**TOTALS, "billing": {"kind": "final", "label": "Rest", "share": None, "amount": None,
                                       "deductions": [{"number": "AR-2026-0002", "date": "2026-12-11",
                                                       "rows": [{"rate": "20", "net": "488.86", "vat": "97.77",
                                                                 "gross": "586.63"}]}]},
                "service_total": TOTALS}),
    "credit_note_de": base(type="credit_note", number="GS-2026-0001", valid_until=None,
                           corrects={"number": "AR-2026-0001", "date": "2026-12-10"}, credit_reason="Falsche Menge"),
}
