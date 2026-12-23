"""The Cross Industry Invoice (CII) XML of an invoice or credit note.

**One builder, two profiles.**

* `EN16931` — Factur-X / ZUGFeRD "EN 16931" profile. It travels *inside* the
  PDF/A-3 as `factur-x.xml`. ZUGFeRD 2.1+ and Factur-X are the same standard.
* `XRECHNUNG` — the same syntax with the German public-sector rules on top
  (Leitweg-ID as buyer reference, seller contact, payment instructions). A
  separate XML file, because XRechnung is an XML document, not a PDF.

**What the numbers are.** Nothing is calculated here. Every amount is read
from the snapshot the calculation engine produced (rule 2); this module only
*arranges* them into the structure the standard wants, and then refuses to
return a document whose own totals do not add up the way EN 16931 demands
(BR-CO-10, -13, -15). The one derived figure is the document-level
allowance/charge per tax category: the engine allocates group and document
adjustments pro rata across tax categories and reports the result as the
category's net, so what the lines do not explain is exactly that adjustment.

**Credit notes.** FilmBill stores a credit note with negative quantities and
totals. EN 16931 credit notes (type 381) carry positive amounts, so every
figure is negated on the way out and the type says what it is.

**Money is `Decimal`** end to end; nothing here touches a float.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Optional

from lxml import etree

EN16931 = "en16931"
XRECHNUNG = "xrechnung"

GUIDELINE = {
    EN16931: "urn:cen.eu:en16931:2017",
    XRECHNUNG: "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0",
}
#: Peppol BIS Billing 3.0 process id, which XRechnung 3.0 documents carry.
XRECHNUNG_PROCESS = "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"

NS_RSM = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
NS_RAM = "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
NS_UDT = "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"
NS_QDT = "urn:un:unece:uncefact:data:standard:QualifiedDataType:100"

#: UN/ECE Recommendation 20 codes for the units a line can be billed in.
#: `half_day` and `night` have no code of their own: a half day is counted in
#: whole "units" (C62) and the item name says what the unit is; a night is a
#: day for the purpose of counting.
UNIT_CODES = {
    "day": "DAY",
    "half_day": "C62",
    "hour": "HUR",
    "km": "KMT",
    "month": "MON",
    "night": "DAY",
    "piece": "C62",
    "flat": "C62",
    "week": "WEE",
}
UNIT_ONE = "C62"

#: What an exempt or reverse-charge document says when the tax code carries no
#: sentence of its own. EN 16931 requires a reason for every category except
#: S and Z (BR-E-10, BR-AE-10, BR-IC-10, BR-G-10, BR-O-10).
DEFAULT_REASONS = {
    "E": {"de": "Steuerbefreit", "en": "Exempt from VAT"},
    "AE": {"de": "Übergang der Steuerschuld auf den Leistungsempfänger (Reverse Charge)", "en": "Reverse charge"},
    "K": {"de": "Steuerfreie innergemeinschaftliche Lieferung", "en": "Intra-community supply, exempt from VAT"},
    "G": {"de": "Steuerfreie Ausfuhr", "en": "Export outside the EU, exempt from VAT"},
    "O": {"de": "Nicht steuerbar", "en": "Not subject to VAT"},
}
ZERO_RATE_CATEGORIES = {"Z", "E", "AE", "K", "G", "O"}
CATEGORIES_WITH_REASON = {"E", "AE", "K", "G", "O"}
#: Categories that need the buyer's VAT ID on the document (BR-AE-02, BR-IC-02).
CATEGORIES_NEEDING_BUYER_VAT_ID = {"AE", "K"}
SUPPORTED_CATEGORIES = {"S", "Z", "E", "AE", "K", "G", "O"}

#: Peppol "electronic address scheme" for a German Leitweg-ID, and for e-mail.
EAS_LEITWEG = "0204"
EAS_EMAIL = "EM"

ALLOWANCE_REASON = {"de": "Rabatt", "en": "Discount"}
CHARGE_REASON = {"de": "Zuschlag", "en": "Surcharge"}
TITLE = {
    ("invoice", "de"): "Rechnung",
    ("invoice", "en"): "Invoice",
    ("credit_note", "de"): "Gutschrift",
    ("credit_note", "en"): "Credit note",
}

_SCHEMA_DIR: Optional[Path] = None
_SCHEMAS: dict[str, etree.XMLSchema] = {}


class EInvoiceError(RuntimeError):
    """The XML cannot be made, or came out wrong. The message names why."""


@dataclass(frozen=True)
class Problem:
    code: str
    message: str


# ─── Number and date formats ────────────────────────────────────────────────

_CENT = Decimal("0.01")


def _d(value: Any) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    return Decimal(str(value))


def _amount(value: Decimal) -> str:
    """Two decimals, the way EN 16931 amounts are written."""
    return format(value.quantize(_CENT, rounding=ROUND_HALF_UP), "f")


def _plain(value: Decimal, *, minimum: int = 0) -> str:
    """No exponent, no trailing zeros beyond `minimum` decimals."""
    text = format(value, "f")
    if "." in text:
        whole, frac = text.split(".")
        frac = frac.rstrip("0")
        frac = frac.ljust(minimum, "0")
        text = whole + ("." + frac if frac else "")
    elif minimum:
        text += "." + "0" * minimum
    return "0" if text in ("-0", "") else text


def _day(value: Any) -> str:
    return (value if isinstance(value, date) else date.fromisoformat(str(value)[:10])).strftime("%Y%m%d")


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def effective_quantity(quantity: Any, period_value: Any, factor: Any, unit_price: Any, gross: Any, period_unit: str) -> tuple[str, str, str]:
    """`(billed quantity, unit code, unit price)` for a line.

    A FilmBill line is `quantity × period × factor × unit price`. EN 16931 has
    one quantity and one price, so the three multipliers collapse into one
    quantity — 2 persons × 3 days = 6 days — which keeps the price the one the
    customer sees. When the product would need more than four decimals (a
    rare factor on a rare period) the line is written as one piece at its
    gross amount instead of rounding the quantity: the amount stays exact.
    """
    unit = UNIT_CODES.get(period_unit, UNIT_ONE)
    # The engine's own formula (billing/calc/engine.py `_line_result`): all three
    # multipliers count, whatever the unit. Leaving one out would print a
    # quantity that does not produce the line's amount.
    multiplier = _d(quantity) * _d(period_value) * _d(factor)
    exact = multiplier == multiplier.quantize(Decimal("0.0001"))
    # Quantity × price must give the amount the page prints (to the cent), or
    # the receiving system's own line check fails (Peppol R120). When it would
    # not — a fourth decimal on both factors — the line is one piece at its
    # amount before discount: nothing is rounded, nothing is lost.
    if exact and (multiplier * _d(unit_price)).quantize(_CENT, rounding=ROUND_HALF_UP) == _d(gross).quantize(_CENT):
        return _plain(multiplier), unit, _plain(_d(unit_price), minimum=2)
    return "1", UNIT_ONE, _plain(_d(gross), minimum=2)


# ─── What is missing ────────────────────────────────────────────────────────


def _blank(value: Any) -> bool:
    return not str(value or "").strip()


def _categories(data: dict) -> set[str]:
    tax = (data.get("einvoice") or {}).get("tax") or {}
    codes = {row.get("code") for row in (data.get("totals") or {}).get("vat") or []}
    return {(tax.get(code) or {}).get("category") or "" for code in codes}


def problems(data: dict, profile: str = EN16931) -> list[Problem]:
    """What is missing for an e-invoice, one sentence each: whose problem it is,
    what is wrong, what to do (rule 17f). Empty means the XML can be made."""
    found: list[Problem] = []
    block = data.get("einvoice") or {}
    if not block:
        return [Problem("no_data", "This document was finalized before e-invoices existed, so it has no structured data.")]
    company = data.get("company") or {}
    buyer = block.get("buyer") or {}
    recipient = data.get("recipient") or {}
    categories = _categories(data)

    if _blank(company.get("name")) or _blank(company.get("street")) or _blank(company.get("zip")) or _blank(company.get("city")):
        found.append(Problem("seller_address", "Your company's address is incomplete. Add street, postcode and city in Settings → Company."))
    if _blank(company.get("country")) or len(str(company.get("country")).strip()) != 2:
        found.append(Problem("seller_country", "Your company has no country. Choose it in Settings → Company."))
    only_not_subject = categories == {"O"}
    if not only_not_subject and _blank(company.get("vat_id")) and _blank(company.get("tax_number")):
        found.append(Problem("seller_vat", "Your company has neither a VAT ID nor a tax number. Add one in Settings → Company."))
    if "O" in categories and categories != {"O"}:
        found.append(Problem("mixed_not_subject", "This document mixes lines that are not subject to VAT with taxed lines, which the e-invoice standard does not allow. Split it into two documents."))
    unsupported = categories - SUPPORTED_CATEGORIES - {""}
    if unsupported:
        found.append(Problem("tax_category", f"The tax category {', '.join(sorted(unsupported))} is not supported in e-invoices yet."))
    if "" in categories:
        found.append(Problem("tax_category", "A tax code on this document has no VAT category. Check the tax codes in Settings → Tax."))

    if _blank(recipient.get("name")):
        found.append(Problem("buyer_name", "The customer has no name."))
    if _blank(buyer.get("country")) or len(str(buyer.get("country")).strip()) != 2:
        found.append(Problem("buyer_country", "The customer's address has no country. Add it on the customer's page."))
    if categories & CATEGORIES_NEEDING_BUYER_VAT_ID and _blank(recipient.get("vat_id")):
        found.append(Problem("buyer_vat", "The customer has no VAT ID, which a reverse-charge or intra-community invoice needs. Add it on the customer's page."))
    if not (block.get("lines") or []):
        found.append(Problem("no_lines", "This document has no lines."))

    if profile == XRECHNUNG:
        if _blank(buyer.get("leitweg_id")):
            found.append(Problem("leitweg", "The customer has no Leitweg-ID, which an XRechnung needs. Add it on the customer's page."))
        if _blank(company.get("phone")):
            found.append(Problem("seller_phone", "Your company has no phone number, which an XRechnung needs. Add it in Settings → Company."))
        if _blank(company.get("email")):
            found.append(Problem("seller_email", "Your company has no email address, which an XRechnung needs. Add it in Settings → Company."))
        if _blank((company.get("bank") or {}).get("iban")):
            found.append(Problem("seller_iban", "Your company has no bank account, which an XRechnung needs for the payment details. Add it in Settings → Company."))
    return found


# ─── The XML ────────────────────────────────────────────────────────────────


def _qn(ns: str, tag: str) -> str:
    return f"{{{ns}}}{tag}"


class _Node:
    """A tiny helper so the structure below reads like the standard's tree."""

    def __init__(self, element: etree._Element):
        self.el = element

    def add(self, tag: str, text: Optional[str] = None, *, ns: str = NS_RAM, **attributes: str) -> "_Node":
        child = etree.SubElement(self.el, _qn(ns, tag), **{k: v for k, v in attributes.items() if v is not None})
        if text is not None:
            child.text = text
        return _Node(child)

    def date(self, tag: str, value: Any, *, ns: str = NS_RAM, qualified: bool = False) -> "_Node":
        """A date as `yyyymmdd` (format 102). The one place the standard writes
        the same thing in two namespaces: `FormattedIssueDateTime` uses the
        qualified data type, every other date the unqualified one."""
        node = self.add(tag, ns=ns)
        node.add("DateTimeString", _day(value), ns=NS_QDT if qualified else NS_UDT, format="102")
        return node


def _party(parent: _Node, tag: str, *, name: str, legal_id: Optional[str] = None, contact: Optional[dict] = None,
           street: Optional[str] = None, street2: Optional[str] = None, zip_code: Optional[str] = None,
           city: Optional[str] = None, country: Optional[str] = None, address: Optional[tuple[str, str]] = None,
           vat_id: Optional[str] = None, tax_number: Optional[str] = None, party_id: Optional[str] = None) -> _Node:
    node = parent.add(tag)
    if party_id:
        node.add("ID", party_id)
    node.add("Name", name)
    if legal_id:
        node.add("SpecifiedLegalOrganization").add("ID", legal_id)
    if contact and any(contact.values()):
        c = node.add("DefinedTradeContact")
        if contact.get("name"):
            c.add("PersonName", contact["name"])
        if contact.get("phone"):
            c.add("TelephoneUniversalCommunication").add("CompleteNumber", contact["phone"])
        if contact.get("email"):
            c.add("EmailURIUniversalCommunication").add("URIID", contact["email"])
    a = node.add("PostalTradeAddress")
    if zip_code:
        a.add("PostcodeCode", zip_code)
    if street:
        a.add("LineOne", street)
    if street2:
        a.add("LineTwo", street2)
    if city:
        a.add("CityName", city)
    a.add("CountryID", country or "")
    if address:
        node.add("URIUniversalCommunication").add("URIID", address[1], schemeID=address[0])
    if vat_id:
        node.add("SpecifiedTaxRegistration").add("ID", vat_id, schemeID="VA")
    if tax_number:
        node.add("SpecifiedTaxRegistration").add("ID", tax_number, schemeID="FC")
    return node


def _electronic_address(buyer: dict, recipient_email: Optional[str], profile: str) -> Optional[tuple[str, str]]:
    if profile == XRECHNUNG and not _blank(buyer.get("leitweg_id")):
        return (EAS_LEITWEG, _text(buyer["leitweg_id"]))
    peppol = _text(buyer.get("peppol_id"))
    match = re.fullmatch(r"(\d{4}):(\S+)", peppol)
    if match:
        return (match.group(1), match.group(2))
    if recipient_email:
        return (EAS_EMAIL, _text(recipient_email))
    return None


def _reason_for(category: str, note: Optional[str], language: str) -> Optional[str]:
    if category not in CATEGORIES_WITH_REASON:
        return None
    return _text(note) or DEFAULT_REASONS[category]["de" if language == "de" else "en"]


def build_xml(data: dict, profile: str = EN16931) -> bytes:
    """The CII XML for `data`, or `EInvoiceError` saying what is missing or wrong."""
    if profile not in GUIDELINE:
        raise EInvoiceError(f"Unknown e-invoice profile {profile!r}.")
    missing = problems(data, profile)
    if missing:
        raise EInvoiceError(" ".join(p.message for p in missing))

    block = data["einvoice"]
    company = data["company"]
    recipient = data.get("recipient") or {}
    buyer = block.get("buyer") or {}
    totals = data["totals"]
    language = "de" if data.get("language") == "de" else "en"
    currency = data.get("currency") or "EUR"
    is_credit = data.get("type") == "credit_note"
    sign = Decimal("-1") if is_credit else Decimal("1")
    tax = block.get("tax") or {}
    plan = bool((totals or {}).get("billing"))

    def signed(value: Any) -> Decimal:
        return _d(value) * sign

    # ── Lines, and the tax category each belongs to ──
    lines: list[dict] = []
    for i, source in enumerate(block["lines"], start=1):
        lines.append({**source, "id": str(i), "net_d": signed(source["net"]), "discount_d": signed(source.get("discount") or "0"),
                      "quantity_d": signed(source["quantity"])})
    line_total = sum((l["net_d"] for l in lines), Decimal("0"))
    net_by_code: dict[str, Decimal] = {}
    for l in lines:
        net_by_code[l["tax_code"]] = net_by_code.get(l["tax_code"], Decimal("0")) + l["net_d"]

    # ── Tax breakdown straight from the engine, and what the lines do not explain ──
    vat_rows = []
    for row in totals["vat"]:
        info = tax.get(row["code"]) or {}
        vat_rows.append({
            "code": row["code"], "category": info["category"], "rate": _d(info.get("rate", row.get("rate"))),
            "basis": signed(row["net"]), "amount": signed(row["vat"]), "note": info.get("note"),
        })
    allowances: list[dict] = []
    charges: list[dict] = []
    for row in vat_rows:
        extra = row["basis"] - net_by_code.get(row["code"], Decimal("0"))
        if extra == 0:
            continue
        entry = {"amount": abs(extra), "category": row["category"], "rate": row["rate"]}
        if extra < 0:
            allowances.append({**entry, "reason": _adjustment_reason(data, "discount", language)})
        else:
            charges.append({**entry, "reason": _adjustment_reason(data, "surcharge", language)})
    allowance_total = sum((a["amount"] for a in allowances), Decimal("0"))
    charge_total = sum((c["amount"] for c in charges), Decimal("0"))
    basis_total = signed(totals["net"])
    tax_total = sum((r["amount"] for r in vat_rows), Decimal("0"))
    grand_total = signed(totals["gross"])

    # The standard's own arithmetic, checked before anything is embedded.
    if line_total - allowance_total + charge_total != basis_total:
        raise EInvoiceError("The e-invoice lines do not add up to the invoice total. Nothing was embedded.")
    if sum((r["basis"] for r in vat_rows), Decimal("0")) != basis_total:
        raise EInvoiceError("The VAT breakdown does not add up to the invoice net total. Nothing was embedded.")
    if basis_total + tax_total != grand_total or tax_total != signed(totals["vat_total"]):
        raise EInvoiceError("The VAT total does not match the invoice total. Nothing was embedded.")

    root = etree.Element(_qn(NS_RSM, "CrossIndustryInvoice"), nsmap={"rsm": NS_RSM, "ram": NS_RAM, "udt": NS_UDT, "qdt": NS_QDT})
    top = _Node(root)

    context = top.add("ExchangedDocumentContext", ns=NS_RSM)
    if profile == XRECHNUNG:
        context.add("BusinessProcessSpecifiedDocumentContextParameter").add("ID", XRECHNUNG_PROCESS)
    context.add("GuidelineSpecifiedDocumentContextParameter").add("ID", GUIDELINE[profile])

    header = top.add("ExchangedDocument", ns=NS_RSM)
    header.add("ID", data["number"])
    header.add("TypeCode", "381" if is_credit else "380")
    header.date("IssueDateTime", data["document_date"])
    if is_credit and data.get("corrects", {}).get("reason"):
        header.add("IncludedNote").add("Content", _text(data["corrects"]["reason"]))
    # The company's own note under the legal notes is on the printed page, so
    # the structured data says it too.
    if data.get("notes_text"):
        header.add("IncludedNote").add("Content", _text(data["notes_text"]))

    trade = top.add("SupplyChainTradeTransaction", ns=NS_RSM)

    for l in lines:
        item = trade.add("IncludedSupplyChainTradeLineItem")
        item.add("AssociatedDocumentLineDocument").add("LineID", l["id"])
        product = item.add("SpecifiedTradeProduct")
        product.add("Name", _text(l["name"]) or "-")
        if _text(l.get("description")):
            product.add("Description", _text(l["description"]))
        item.add("SpecifiedLineTradeAgreement").add("NetPriceProductTradePrice").add("ChargeAmount", l["unit_price"])
        item.add("SpecifiedLineTradeDelivery").add("BilledQuantity", _plain(l["quantity_d"]), unitCode=l["unit"])
        settlement = item.add("SpecifiedLineTradeSettlement")
        info = tax[l["tax_code"]]
        t = settlement.add("ApplicableTradeTax")
        t.add("TypeCode", "VAT")
        t.add("CategoryCode", info["category"])
        t.add("RateApplicablePercent", _plain(_d(info["rate"]), minimum=0))
        if l["discount_d"]:
            ac = settlement.add("SpecifiedTradeAllowanceCharge")
            ac.add("ChargeIndicator").add("Indicator", "false" if l["discount_d"] > 0 else "true", ns=NS_UDT)
            ac.add("ActualAmount", _amount(abs(l["discount_d"])))
            ac.add("Reason", ALLOWANCE_REASON[language] if l["discount_d"] > 0 else CHARGE_REASON[language])
        settlement.add("SpecifiedTradeSettlementLineMonetarySummation").add("LineTotalAmount", _amount(l["net_d"]))

    # ── Agreement: who sells, who buys ──
    agreement = trade.add("ApplicableHeaderTradeAgreement")
    if profile == XRECHNUNG:
        agreement.add("BuyerReference", _text(buyer["leitweg_id"]))
    seller_contact = {"name": _text(data.get("contact")) or (_text(company.get("name")) if profile == XRECHNUNG else None),
                      "phone": _text(company.get("phone")) or None, "email": _text(company.get("email")) or None}
    only_not_subject = _categories(data) == {"O"}
    vat_id = None if only_not_subject else (_text(company.get("vat_id")).replace(" ", "") or None)
    tax_number = None if only_not_subject or vat_id else (_text(company.get("tax_number")) or None)
    _party(
        agreement, "SellerTradeParty", name=_text(company["name"]), legal_id=_text(company.get("register_number")) or None,
        contact=seller_contact, street=_text(company["street"]), zip_code=_text(company["zip"]), city=_text(company["city"]),
        country=_text(company["country"]).upper(), address=(EAS_EMAIL, _text(company["email"])) if not _blank(company.get("email")) else None,
        vat_id=vat_id, tax_number=tax_number,
    )
    buyer_vat = None if only_not_subject else (_text(recipient.get("vat_id")).replace(" ", "") or None)
    buyer_name = _text(recipient["name"])
    _party(
        agreement, "BuyerTradeParty", name=buyer_name, party_id=_text(data.get("customer_no")) or None,
        street=_text(buyer.get("street")) or None, street2=_text(buyer.get("street2")) or None,
        zip_code=_text(buyer.get("zip")) or None, city=_text(buyer.get("city")) or None,
        country=_text(buyer["country"]).upper(), address=_electronic_address(buyer, buyer.get("email"), profile), vat_id=buyer_vat,
    )
    if not _blank(data.get("reference")):
        agreement.add("BuyerOrderReferencedDocument").add("IssuerAssignedID", _text(data["reference"]))

    # ── Delivery: when the service was provided ──
    delivery = trade.add("ApplicableHeaderTradeDelivery")
    period = data.get("service_period")
    if period:
        # The day the service ended (BT-72); a longer service also states its
        # whole period below (BG-14). An empty delivery element would be
        # refused by the Peppol rules, so it is only written when it has a date.
        delivery.add("ActualDeliverySupplyChainEvent").date("OccurrenceDateTime", period[1])

    # ── Settlement ──
    settlement = trade.add("ApplicableHeaderTradeSettlement")
    if (company.get("bank") or {}).get("iban"):
        settlement.add("PaymentReference", data["number"])
    settlement.add("InvoiceCurrencyCode", currency)
    iban = _text((company.get("bank") or {}).get("iban")).replace(" ", "")
    if iban:
        means = settlement.add("SpecifiedTradeSettlementPaymentMeans")
        means.add("TypeCode", "58" if currency == "EUR" else "30")
        means.add("PayeePartyCreditorFinancialAccount").add("IBANID", iban)
        bic = _text((company.get("bank") or {}).get("bic")).replace(" ", "")
        if bic:
            means.add("PayeeSpecifiedCreditorFinancialInstitution").add("BICID", bic)
    for row in vat_rows:
        t = settlement.add("ApplicableTradeTax")
        t.add("CalculatedAmount", _amount(row["amount"]))
        t.add("TypeCode", "VAT")
        reason = _reason_for(row["category"], row["note"], language)
        if reason:
            t.add("ExemptionReason", reason)
        t.add("BasisAmount", _amount(row["basis"]))
        t.add("CategoryCode", row["category"])
        t.add("RateApplicablePercent", _plain(row["rate"]))
    if period and period[0] != period[1]:
        billing_period = settlement.add("BillingSpecifiedPeriod")
        billing_period.date("StartDateTime", period[0])
        billing_period.date("EndDateTime", period[1])
    for charge_indicator, entries in (("false", allowances), ("true", charges)):
        for entry in entries:
            ac = settlement.add("SpecifiedTradeAllowanceCharge")
            ac.add("ChargeIndicator").add("Indicator", charge_indicator, ns=NS_UDT)
            ac.add("ActualAmount", _amount(entry["amount"]))
            ac.add("Reason", entry["reason"])
            ct = ac.add("CategoryTradeTax")
            ct.add("TypeCode", "VAT")
            ct.add("CategoryCode", entry["category"])
            ct.add("RateApplicablePercent", _plain(entry["rate"]))
    terms_text = _text(data.get("payment_terms"))
    # BR-CO-25: an amount to pay needs a due date or payment terms. A document
    # that names neither is, by default, payable on receipt — so the XML says
    # "due on the document date" rather than leaving the payer to guess. (A
    # credit note's amount is positive in EN 16931, so the rule applies to it too.)
    due = data.get("due_date") or (data["document_date"] if grand_total > 0 and not terms_text else None)
    if terms_text or due:
        terms = settlement.add("SpecifiedTradePaymentTerms")
        if terms_text:
            terms.add("Description", terms_text)
        if due:
            terms.date("DueDateDateTime", due)
    summation = settlement.add("SpecifiedTradeSettlementHeaderMonetarySummation")
    summation.add("LineTotalAmount", _amount(line_total))
    summation.add("ChargeTotalAmount", _amount(charge_total))
    summation.add("AllowanceTotalAmount", _amount(allowance_total))
    summation.add("TaxBasisTotalAmount", _amount(basis_total))
    summation.add("TaxTotalAmount", _amount(tax_total), currencyID=currency)
    summation.add("GrandTotalAmount", _amount(grand_total))
    summation.add("DuePayableAmount", _amount(grand_total))
    if is_credit and data.get("corrects"):
        ref = settlement.add("InvoiceReferencedDocument")
        ref.add("IssuerAssignedID", data["corrects"]["number"])
        if data["corrects"].get("date"):
            ref.date("FormattedIssueDateTime", data["corrects"]["date"], qualified=True)

    xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)
    _validate(xml)
    return xml


def _adjustment_reason(data: dict, kind: str, language: str) -> str:
    """The labels of the adjustments the customer sees, as the one reason of the
    document-level allowance or charge ("Loyalty discount, Weekend surcharge")."""
    labels = []
    for row in data.get("rows") or []:
        if row.get("type") == "adjustment" and row.get("label"):
            amount = _d(row.get("amount"))
            if (kind == "discount") == (amount < 0):
                labels.append(_text(row["label"]))
    for adjustment in (data.get("totals") or {}).get("adjustments") or []:
        amount = _d(adjustment.get("amount"))
        if (kind == "discount") == (amount < 0) and adjustment.get("label"):
            labels.append(_text(adjustment["label"]))
    unique = list(dict.fromkeys(labels))
    if unique:
        return ", ".join(unique)[:250]
    return (ALLOWANCE_REASON if kind == "discount" else CHARGE_REASON)[language]


# ─── Schema check ───────────────────────────────────────────────────────────


def _schema_dir() -> Path:
    global _SCHEMA_DIR
    if _SCHEMA_DIR is None:
        try:
            import drafthorse
        except ImportError as exc:  # pragma: no cover - declared in requirements
            raise EInvoiceError("The e-invoice schema files are not installed (package drafthorse).") from exc
        _SCHEMA_DIR = Path(os.path.dirname(drafthorse.__file__)) / "schema"
    return _SCHEMA_DIR


def _validate(xml: bytes) -> None:
    """The official Factur-X EN 16931 XSD (the CII syntax with the EN 16931
    cardinalities). Any error is a bug here, never a user problem — so it is
    raised, not returned."""
    schema = _SCHEMAS.get("en16931")
    if schema is None:
        schema = etree.XMLSchema(file=str(_schema_dir() / "Factur-X_1.0.07_EN16931.xsd"))
        _SCHEMAS["en16931"] = schema
    document = etree.fromstring(xml)
    if not schema.validate(document):
        first = schema.error_log[0]
        raise EInvoiceError(f"The e-invoice XML does not match the EN 16931 schema (line {first.line}: {first.message}).")
