"""An invented document for the designer's preview.

The shape of `print_data`'s answer with made-up customers and lines, under the
company's own letterhead, so a layout can be looked at before any real quote
exists. The amounts are written here as constants that add up; nothing is
computed (rule 2), and nothing here is ever stored or numbered.
"""

from __future__ import annotations

import copy

_TEXT = {
    "de": {
        "recipient": ["Muster Film GmbH", "Frau Erika Muster", "Beispielgasse 1", "1010 Wien"],
        "title": "Beispielprojekt",
        "project": "Beispielprojekt",
        "group_a": "Kamera",
        "group_b": "Crew",
        "line_a": "Kamerapaket",
        "line_a_text": "Body mit Objektiven",
        "line_b": "Kameraassistenz",
        "terms": "Zahlbar innerhalb von 14 Tagen ohne Abzug.",
    },
    "en": {
        "recipient": ["Sample Film Ltd", "Ms Jane Sample", "1 Example Street", "London"],
        "title": "Sample project",
        "project": "Sample project",
        "group_a": "Camera",
        "group_b": "Crew",
        "line_a": "Camera package",
        "line_a_text": "Body with lenses",
        "line_b": "Camera assistant",
        "terms": "Payable within 14 days without deduction.",
    },
}

#: Stands for the person named in a closing text.
SAMPLE_CONTACT = "Alex Muster"

_NUMBERS = {"quote": "AN-0000", "invoice": "RE-0000", "credit_note": "GS-0000", "order_confirmation": "AB-0000", "dunning_letter": "RE-0000", "overtime_sheet": None, "letter": None}

_TOTALS = {
    "sum_positions": "939.17", "adjustments": [], "net": "939.17",
    "vat": [{"rate": "20", "net": "939.17", "vat": "187.83"}], "gross": "1127.00",
}
_CREDIT_TOTALS = {
    "sum_positions": "-939.17", "adjustments": [], "net": "-939.17",
    "vat": [{"rate": "20", "net": "-939.17", "vat": "-187.83"}], "gross": "-1127.00",
}


def _sample_order(language: str, company: dict) -> dict:
    """An invented purchase order for the designer."""
    german = language == "de"
    supplier = ["Muster Verleih GmbH", "Lagerstraße 2", "1100 Wien"]
    return {
        "type": "purchase_order", "language": language, "currency": "EUR", "number": "BE-2026-0007", "version": 1,
        "draft": False, "document_date": "2026-03-02", "valid_until": None, "due_date": None,
        "title": "Beispielprojekt" if german else "Sample project",
        "service_period": [], "customer_no": None, "project": "Beispielprojekt" if german else "Sample project",
        "company": company,
        "recipient": {"name": supplier[0], "lines": supplier, "vat_id": "ATU00000000"},
        "rows": [
            {"type": "line", "depth": 0, "name": "Lichtpaket" if german else "Lighting package",
             "quantity": "3", "order_unit": "Tage" if german else "days", "unit_price": "250.00", "vat_rate": "20", "sum": "750.00"},
            {"type": "line", "depth": 0, "name": "Lieferung und Abholung" if german else "Delivery and pickup",
             "quantity": "1", "unit_price": "120.00", "vat_rate": "20", "sum": "120.00"},
        ],
        "totals": {"sum_positions": "870.00", "adjustments": [], "net": "870.00",
                   "vat": [{"rate": "20", "net": "870.00", "vat": "174.00"}], "gross": "1044.00"},
        "legal_notes": [],
        "delivery_note": "Studio 1, 1070 Wien, 09.03.2026",
        "payment_terms": "Zahlbar innerhalb von 14 Tagen netto." if german else "Payable within 14 days net.",
        "supplier_note": "Bitte Lieferschein beilegen." if german else "Please include a delivery note.",
        "intro_text": None, "closing_text": None, "notes_text": None,
    }


def _sample_gear(doc_type: str, language: str, company: dict) -> dict:
    """An invented delivery note or equipment list for the designer."""
    german = language == "de"
    words = _TEXT.get(language) or _TEXT["en"]
    listed = doc_type == "equipment_list"
    unit = "Stk." if german else "pcs"
    dates = "09.03. – 11.03.2026"

    def line(name: str, quantity: str) -> dict:
        return {
            "type": "line", "depth": 1, "name": name, "quantity": quantity, "order_unit": unit,
            "description": dates if listed else None,
        }

    return {
        "type": doc_type, "language": language, "currency": "EUR",
        "number": None if listed else "LS-2026-0007", "version": 1, "draft": False,
        "document_date": "2026-03-09", "valid_until": None, "due_date": None,
        "title": words["title"], "service_period": ["2026-03-09", "2026-03-11"], "customer_no": "K-1000",
        "project": words["project"], "company": company,
        "recipient": {"name": words["recipient"][0], "lines": list(words["recipient"])},
        "rows": [
            {"type": "group", "depth": 0, "title": words["group_a"]},
            line("Kamerakoffer" if german else "Camera case", "1"),
            line("Objektiv 35 mm" if german else "35 mm lens", "2"),
            {"type": "group", "depth": 0, "title": "Licht" if german else "Lighting"},
            line("LED-Panel", "4"),
        ],
        "totals": {}, "legal_notes": [], "intro_text": None, "closing_text": None, "notes_text": None,
    }


def sample_document(doc_type: str, language: str, company: dict) -> dict:
    """A document of `doc_type` in `language` under `company` (a `company_block`)."""
    if doc_type == "purchase_order":
        return _sample_order(language, company)
    if doc_type in ("delivery_note", "equipment_list"):
        return _sample_gear(doc_type, language, company)
    words = _TEXT.get(language) or _TEXT["en"]
    credit = doc_type == "credit_note"
    sign = "-" if credit else ""
    data = {
        "type": doc_type,
        "language": language,
        "currency": "EUR",
        "number": _NUMBERS.get(doc_type, "AN-0000"),
        "version": 1,
        "draft": False,
        "document_date": "2026-03-02",
        "valid_until": "2026-04-01" if doc_type == "quote" else None,
        "due_date": "2026-03-16" if doc_type == "invoice" else None,
        "title": words["title"],
        "service_period": ["2026-03-09", "2026-03-11"],
        "customer_no": "K-1000",
        "project": words["project"],
        "company": company,
        "recipient": {"name": words["recipient"][0], "lines": list(words["recipient"]), "vat_id": "ATU00000000"},
        "rows": [
            {"type": "group", "depth": 0, "title": words["group_a"], "sum": f"{sign}810.00"},
            {
                "type": "line", "depth": 1, "name": words["line_a"], "description": words["line_a_text"],
                "quantity": f"{sign}2", "period_value": "3", "period_unit": "day", "unit_price": "150.00",
                "discount": {"mode": "percent", "value": "10"}, "vat_rate": "20", "sum": f"{sign}810.00",
            },
            {"type": "group", "depth": 0, "title": words["group_b"], "sum": f"{sign}129.17"},
            {
                "type": "line", "depth": 1, "name": words["line_b"], "quantity": f"{sign}1", "period_value": "1",
                "period_unit": "day", "unit_price": "129.17", "vat_rate": "20", "sum": f"{sign}129.17",
            },
        ],
        "totals": copy.deepcopy(_CREDIT_TOTALS if credit else _TOTALS),
        "legal_notes": [],
        # The introduction and closing text are the company's presets; the
        # caller fills them in.
        "intro_text": None,
        "closing_text": None,
        "notes_text": None,
        "extra_text": None,
        "payment_terms": None if credit else words["terms"],
    }
    if doc_type == "dunning_letter":
        data["rows"] = []
        data["reminder"] = {
            "level": 1, "invoice_date": "2026-02-02", "due_date": "2026-02-16", "gross": data["totals"]["gross"],
            "settled": "0.00", "open": data["totals"]["gross"], "pay_by": "2026-03-09",
        }
        data["service_period"] = []
    if doc_type == "letter":
        data.update(rows=[], totals={}, service_period=[], title="", project=None)
        data["subject"] = "Betreff des Schreibens" if language == "de" else "Subject of the letter"
    if doc_type == "overtime_sheet":
        data["rows"] = []
        data["invoice_ref"] = "RE-0000"
        day = {"kind": "weekday", "worked": "12:00 h", "overtime": "2:00 h"}
        data["overtime"] = {
            "total": "300.00",
            "groups": [{
                "person": "Alex Muster", "role": "Gaffer", "percent": "50", "hours": "4", "price": "75.00",
                "amount": "300.00", "days": [{**day, "date": "2026-03-09"}, {**day, "date": "2026-03-10"}],
            }],
        }
    if doc_type == "order_confirmation":
        data["quote_ref"] = {"number": "AN-0000", "date": "2026-02-20"}
    if credit:
        data["corrects"] = {"number": "RE-0000", "date": "2026-02-20", "reason": None}
    return data
