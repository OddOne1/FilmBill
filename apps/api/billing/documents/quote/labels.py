"""Every word, date and number a quote prints by itself, in German and English.

The C1 call-sheet pattern (`callsheet/labels.py`): one table, both languages
for every key, chosen by the document's `language`. What a person types —
item names, intro and closing text, payment terms — is printed as typed.

**Formatting only, never arithmetic.** Amounts arrive as decimal strings from
the engine; this module turns `"1234.5"` into `€ 1.234,50` by moving
characters, not by computing anything (CLAUDE.md rule 2).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

LANGUAGES: tuple[str, ...] = ("de", "en")

MONTHS_EN = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)

LABELS: dict[str, dict[str, str]] = {
    "quote": {"de": "Angebot", "en": "Quote"},
    # I1: invoices and credit notes print through the same layout.
    "invoice": {"de": "Rechnung", "en": "Invoice"},
    # P3: the invoices of a billing plan.
    "advance": {"de": "Anzahlungsrechnung", "en": "Advance invoice"},
    "partial": {"de": "Teilrechnung", "en": "Partial invoice"},
    "final": {"de": "Schlussrechnung", "en": "Final invoice"},
    "billing_line_share": {
        "de": "{label}: {share} % der Gesamtleistung laut Angebot {quote}.",
        "en": "{label}: {share} % of the total service according to quote {quote}.",
    },
    "billing_line_amount": {
        "de": "{label}: Teilbetrag {amount} netto der Gesamtleistung laut Angebot {quote}.",
        "en": "{label}: part of the total service according to quote {quote}, {amount} net.",
    },
    "billing_line_final": {
        "de": "{label}: Abrechnung der Gesamtleistung laut Angebot {quote} abzüglich der bisherigen Rechnungen.",
        "en": "{label}: settlement of the total service according to quote {quote} less the previous invoices.",
    },
    "service_total": {"de": "Gesamtleistung", "en": "Total service"},
    "this_invoice": {"de": "Diese Rechnung ({share} %)", "en": "This invoice ({share} %)"},
    "this_invoice_amount": {"de": "Diese Rechnung ({amount} netto)", "en": "This invoice ({amount} net)"},
    "this_credit_note": {"de": "Diese Korrektur", "en": "This credit note"},
    "less_previous": {"de": "Abzüglich bisheriger Rechnungen", "en": "Less previous invoices"},
    "col_invoice": {"de": "Rechnung", "en": "Invoice"},
    "col_net": {"de": "Netto", "en": "Net"},
    "col_vat_amount": {"de": "USt", "en": "VAT"},
    "col_gross": {"de": "Brutto", "en": "Gross"},
    "balance_due": {"de": "Restbetrag", "en": "Balance due"},
    "dated": {"de": "vom {date}", "en": "dated {date}"},
    "credit_note": {"de": "Rechnungskorrektur", "en": "Credit note"},
    "number_invoice": {"de": "Rechnungsnummer", "en": "Invoice number"},
    "number_credit_note": {"de": "Korrekturnummer", "en": "Credit note number"},
    "due_date": {"de": "Fällig am", "en": "Due date"},
    "quote_ref": {"de": "Bezug Angebot", "en": "Quote"},
    "corrects": {"de": "Korrektur zu Rechnung", "en": "Corrects invoice"},
    "correction_line": {
        "de": "Korrektur zu Rechnung {number} vom {date}.",
        "en": "Correction of invoice {number} dated {date}.",
    },
    "credit_reason": {"de": "Grund: {reason}", "en": "Reason: {reason}"},
    "payment_due": {
        "de": "Bitte überweisen Sie den Betrag bis {date} unter Angabe der Rechnungsnummer {number}.",
        "en": "Please transfer the amount by {date}, quoting invoice number {number}.",
    },
    "payment_due_no_number": {
        "de": "Bitte überweisen Sie den Betrag bis {date}.",
        "en": "Please transfer the amount by {date}.",
    },
    "payment_ref_only": {
        "de": "Bitte überweisen Sie den Betrag unter Angabe der Rechnungsnummer {number}.",
        "en": "Please transfer the amount, quoting invoice number {number}.",
    },
    "epc_remittance": {"de": "Rechnung {number}", "en": "Invoice {number}"},
    "epc_caption": {
        "de": "Mit der Banking-App den QR-Code scannen: Empfänger, IBAN, Betrag und Zahlungsreferenz sind schon ausgefüllt.",
        "en": "Scan the QR code with your banking app: payee, IBAN, amount and reference are filled in.",
    },
    "version": {"de": "Version {n}", "en": "Version {n}"},
    "draft": {"de": "ENTWURF", "en": "DRAFT"},
    "draft_watermark": {"de": "ENTWURF / DRAFT", "en": "ENTWURF / DRAFT"},
    "number": {"de": "Angebotsnummer", "en": "Quote number"},
    "date": {"de": "Datum", "en": "Date"},
    "valid_until": {"de": "Gültig bis", "en": "Valid until"},
    # DD4: the amount line of the summary in an email.
    "mail_amount_quote": {"de": "Angebotssumme brutto", "en": "Quote total incl. VAT"},
    "mail_amount_invoice": {"de": "Rechnungsbetrag", "en": "Invoice amount"},
    "mail_amount_credit_note": {"de": "Gutschriftsbetrag", "en": "Credit amount"},
    "mail_amount_reminder": {"de": "Offener Betrag", "en": "Amount open"},
    "mail_amount_order_confirmation": {"de": "Auftragssumme brutto", "en": "Order total incl. VAT"},
    "mail_amount_purchase_order": {"de": "Bestellsumme brutto", "en": "Order total incl. VAT"},
    "mail_amount_purchase_order_net": {"de": "Bestellsumme netto", "en": "Order total excl. VAT"},
    "mail_call_sheet": {"de": "Call Sheet {name}", "en": "Call sheet {name}"},
    "mail_revision": {"de": "Revision", "en": "Revision"},
    "mail_job": {"de": "Einsatz", "en": "Job"},
    "mail_role": {"de": "Funktion", "en": "Role"},
    "mail_dates": {"de": "Termine", "en": "Dates"},
    "mail_place": {"de": "Ort", "en": "Place"},
    "customer_no": {"de": "Kundennummer", "en": "Customer no."},
    "purchase_order": {"de": "Bestellung", "en": "Purchase order"},
    "number_purchase_order": {"de": "Bestellnummer", "en": "Order no."},
    "delivery": {"de": "Lieferung", "en": "Delivery"},
    "delivery_note": {"de": "Lieferschein", "en": "Delivery note"},
    "number_delivery_note": {"de": "Lieferschein-Nr.", "en": "Delivery note no."},
    "letter": {"de": "Schreiben", "en": "Letter"},
    "equipment_list": {"de": "Geräteliste", "en": "Equipment list"},
    "col_dates": {"de": "Zeitraum", "en": "Dates"},
    "col_note": {"de": "Hinweis", "en": "Note"},
    "other_gear": {"de": "Sonstiges", "en": "Other"},
    "handed_over": {"de": "Übergeben von (Datum, Unterschrift)", "en": "Handed over by (date, signature)"},
    "received_by": {"de": "Übernommen von (Datum, Unterschrift)", "en": "Received by (date, signature)"},
    "unit_pieces": {"de": "Stk.", "en": "pcs"},
    "order_confirmation": {"de": "Auftragsbestätigung", "en": "Order confirmation"},
    "number_order_confirmation": {"de": "Auftragsnummer", "en": "Order confirmation no."},
    "overtime_sheet": {"de": "Überstundennachweis", "en": "Overtime sheet"},
    "col_date": {"de": "Datum", "en": "Date"},
    "subtotal": {"de": "Summe", "en": "Subtotal"},
    "col_day_kind": {"de": "Tagesart", "en": "Kind of day"},
    "col_worked": {"de": "Gearbeitet", "en": "Worked"},
    "col_overtime": {"de": "Überstunden", "en": "Overtime"},
    "col_surcharge": {"de": "Zuschlag", "en": "Surcharge"},
    "col_hourly": {"de": "Stundensatz", "en": "Hourly price"},
    "col_hours": {"de": "Stunden", "en": "Hours"},
    "ot_overtime": {"de": "Überstunden", "en": "Overtime"},
    "ot_night": {"de": "Nachtzuschlag", "en": "Night surcharge"},
    "ot_saturday": {"de": "Samstagszuschlag", "en": "Saturday surcharge"},
    "ot_day": {"de": "Sonn-/Feiertagszuschlag", "en": "Sunday/holiday surcharge"},
    "day_saturday": {"de": "Samstag", "en": "Saturday"},
    "day_weekday": {"de": "Werktag", "en": "Weekday"},
    "day_rest_day": {"de": "Ruhetag", "en": "Rest day"},
    "day_holiday": {"de": "Feiertag", "en": "Public holiday"},
    "reminder_title_1": {"de": "Zahlungserinnerung", "en": "Payment reminder"},
    "reminder_title_2": {"de": "2. Zahlungserinnerung", "en": "Second reminder"},
    "reminder_title_3": {"de": "Letzte Mahnung", "en": "Final reminder"},
    "col_invoice_date": {"de": "Rechnungsdatum", "en": "Invoice date"},
    "col_due_date": {"de": "Fällig am", "en": "Due date"},
    "col_invoice_amount": {"de": "Rechnungsbetrag", "en": "Invoice amount"},
    "col_settled": {"de": "Bezahlt / gutgeschrieben", "en": "Paid / credited"},
    "col_open": {"de": "Offen", "en": "Open"},
    "open_amount": {"de": "Offener Betrag", "en": "Amount open"},
    "supplier_note": {"de": "Hinweis", "en": "Note"},
    "supplier_vat_id": {"de": "UID-Nr. Lieferant", "en": "Supplier VAT ID"},
    "net_only": {"de": "Alle Beträge netto, zuzüglich Umsatzsteuer, soweit anwendbar.", "en": "All amounts are net of VAT, which is added where applicable."},
    "project": {"de": "Projekt", "en": "Project"},
    "reference": {"de": "Ihre Referenz", "en": "Your reference"},
    "contact": {"de": "Ansprechpartner", "en": "Contact"},
    "service_period": {"de": "Leistungszeitraum", "en": "Service period"},
    "vat_id": {"de": "UID-Nr. Kunde", "en": "Customer VAT ID"},
    # Columns.
    "col_name": {"de": "Bezeichnung", "en": "Name"},
    "col_description": {"de": "Beschreibung / Seriennr.", "en": "Description / serial"},
    "col_amount": {"de": "Menge", "en": "Amount"},
    "col_days": {"de": "Tage", "en": "Days"},
    "col_price": {"de": "Preis", "en": "Price"},
    "col_discount": {"de": "Rabatt", "en": "Discount"},
    "col_vat": {"de": "USt", "en": "VAT"},
    "col_sum": {"de": "Summe", "en": "Sum"},
    "factor": {"de": "Faktor {f}", "en": "factor {f}"},
    # Totals.
    "sum_positions": {"de": "Summe Positionen", "en": "Sum of positions"},
    "net": {"de": "Summe netto", "en": "Total net"},
    "vat_line": {"de": "USt {rate} auf {base}", "en": "VAT {rate} on {base}"},
    "gross": {"de": "Gesamtbetrag brutto", "en": "Total gross"},
    # Blocks.
    "validity": {
        "de": "Dieses Angebot ist gültig bis {date}.",
        "en": "This quote is valid until {date}.",
    },
    "payment_terms": {"de": "Zahlungsbedingungen", "en": "Payment terms"},
    "page": {"de": "Seite", "en": "Page"},
    "of": {"de": "von", "en": "of"},
    # Footer.
    "footer_company": {"de": "Unternehmen", "en": "Company"},
    "footer_legal": {"de": "Rechtliches", "en": "Legal"},
    "footer_bank": {"de": "Bankverbindung", "en": "Bank details"},
    "vat_id_own": {"de": "UID", "en": "VAT ID"},
    "tax_number": {"de": "Steuernummer", "en": "Tax number"},
    "register": {"de": "Firmenbuch", "en": "Company register"},
    "court": {"de": "Firmenbuchgericht", "en": "Register court"},
    "directors": {"de": "Geschäftsführung", "en": "Managing directors"},
    "iban": {"de": "IBAN", "en": "IBAN"},
    "bic": {"de": "BIC", "en": "BIC"},
}

#: Period units as printed next to the days column, singular and plural.
UNITS: dict[str, dict[str, tuple[str, str]]] = {
    "day": {"de": ("Tag", "Tage"), "en": ("day", "days")},
    "half_day": {"de": ("Halbtag", "Halbtage"), "en": ("half day", "half days")},
    "hour": {"de": ("Std.", "Std."), "en": ("hour", "hours")},
    "week": {"de": ("Woche", "Wochen"), "en": ("week", "weeks")},
    "month": {"de": ("Monat", "Monate"), "en": ("month", "months")},
    "night": {"de": ("Nacht", "Nächte"), "en": ("night", "nights")},
    "km": {"de": ("km", "km"), "en": ("km", "km")},
    "piece": {"de": ("Stk.", "Stk."), "en": ("pc", "pcs")},
    "flat": {"de": ("pauschal", "pauschal"), "en": ("flat", "flat")},
}

CURRENCY_SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£"}


def language_of(value: Optional[str]) -> str:
    return value if value in LANGUAGES else "de"


def label(key: str, language: Optional[str], **values: str) -> str:
    text = LABELS[key][language_of(language)]
    return text.format(**values) if values else text


def unit_label(unit: str, value: Decimal, language: Optional[str]) -> str:
    one, many = UNITS.get(unit, {}).get(language_of(language), (unit, unit))
    return one if value == 1 else many


def _group_digits(digits: str, sep: str) -> str:
    out = []
    for i, ch in enumerate(reversed(digits)):
        if i and i % 3 == 0:
            out.append(sep)
        out.append(ch)
    return "".join(reversed(out))


def _split(value: Decimal | str, places: Optional[int]) -> tuple[str, str, str]:
    """`(sign, integer digits, fraction digits)` of a decimal, as characters.

    `places` fixes the fraction length (money: 2) by quantizing the Decimal —
    exact, no float — or, when None, trims trailing zeros (quantities)."""
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    if places is not None:
        number = number.quantize(Decimal(1).scaleb(-places))
    if number == 0:
        number = abs(number)  # never "-0.00": a credit note's zero VAT is zero
    text = format(number, "f")
    sign = ""
    if text.startswith("-"):
        sign, text = "-", text[1:]
    whole, _, fraction = text.partition(".")
    if places is None:
        fraction = fraction.rstrip("0")
    return sign, whole or "0", fraction


def fmt_number(value: Decimal | str, language: Optional[str], *, places: Optional[int] = None) -> str:
    """`1.234,5` (de) / `1,234.5` (en)."""
    lang = language_of(language)
    sign, whole, fraction = _split(value, places)
    thousands, point = (".", ",") if lang == "de" else (",", ".")
    body = _group_digits(whole, thousands)
    return f"{sign}{body}{point}{fraction}" if fraction else f"{sign}{body}"


def fmt_money(value: Decimal | str, currency: str, language: Optional[str]) -> str:
    """`€ 1.234,56` (de) / `€1,234.56` (en); a code for other currencies."""
    lang = language_of(language)
    number = fmt_number(value, lang, places=2)
    sign = ""
    if number.startswith("-"):
        sign, number = "−", number[1:]
    symbol = CURRENCY_SYMBOLS.get(currency)
    if symbol is None:
        return f"{sign}{currency} {number}"
    return f"{sign}{symbol} {number}" if lang == "de" else f"{sign}{symbol}{number}"


def fmt_percent(value: Decimal | str, language: Optional[str]) -> str:
    """`20 %` (de) / `20%` (en)."""
    lang = language_of(language)
    number = fmt_number(value, lang)
    return f"{number} %" if lang == "de" else f"{number}%"


def fmt_date(d: Optional[date | str], language: Optional[str]) -> str:
    """`14.07.2026` (de) / `14 July 2026` (en). Empty for no date."""
    if not d:
        return ""
    if isinstance(d, str):
        d = date.fromisoformat(d)
    if language_of(language) == "de":
        return f"{d.day:02d}.{d.month:02d}.{d.year}"
    return f"{d.day} {MONTHS_EN[d.month - 1]} {d.year}"
