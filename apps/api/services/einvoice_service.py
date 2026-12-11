"""E-invoice output for invoices and credit notes: PDF/A-3 with the structured
data inside (Factur-X / ZUGFeRD, EN 16931), and XRechnung for customers that
need it.

Two halves, kept apart on purpose:

* `block(...)` runs while the snapshot is being made and writes **what the XML
  needs and the printed page does not carry** into it: the lines as the
  engine priced them (one quantity, one price, one discount, one tax code
  each — independent of whether the page shows lines or groups), the VAT
  category of every code used, and the customer's address and routing ids.
  After finalize the snapshot is frozen (rule 4), so the XML can be explained
  from it and rebuilt from it.
* `render(...)` turns a rendered page and that snapshot into the stored bytes:
  the PDF/A-3, the XML embedded in it, and the separate XRechnung file.

The XML itself is `billing/einvoice` (pure); the PDF work is Gotenberg
(`pdf_service`). Nothing here calculates money (rule 2).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Optional

from ..billing import einvoice
from ..billing.documents import Rendered
from ..billing.einvoice import cii
from ..models.company import Company
from ..models.party import Party
from . import quote_service as q
from .document_pdf import pdf_from_rendered
from .pdf_service import PdfRenderError, embed_factur_x
from .pdfa import to_pdfa3b

logger = logging.getLogger(__name__)

PDFA_FLAVOUR = "PDF/A-3b"


# ─── Into the snapshot ──────────────────────────────────────────────────────


def _walk(t: "q.Tree", group_id=None):
    for kind, row in q.children_of(t, group_id):
        if kind == q.LINE:
            yield row
        else:
            yield from _walk(t, row.id)


def _lines(db, doc, data: dict, computed: "q.Computed", t: "q.Tree") -> list[dict]:
    """One entry per invoice line, in the order the document prints them."""
    totals = data.get("totals") or {}
    billing = totals.get("billing")
    if billing:
        # An invoice of a billing plan bills a share of the service, or the
        # balance after the earlier invoices — not its lines. One line per VAT
        # rate carries exactly what this invoice bills.
        ref = data.get("quote_ref") or data.get("corrects") or {}
        label = " – ".join(p for p in (billing.get("label"), ref.get("number")) if p) or "Partial invoice"
        out = []
        for row in totals.get("vat") or []:
            net = Decimal(row["net"])
            out.append({
                "name": label, "description": "", "unit": cii.UNIT_ONE,
                "quantity": "-1" if net < 0 else "1", "unit_price": q._s(abs(net)), "discount": None,
                "net": row["net"], "tax_code": row["code"],
            })
        return out
    out = []
    for line in _walk(t):
        numbers = computed.line_numbers.get(str(line.id)) or {}
        quantity, unit, price = cii.effective_quantity(
            line.quantity, line.period_value, line.factor, line.unit_price, numbers.get("gross_before_discount"), line.period_unit
        )
        discount = numbers.get("discount_amount")
        out.append({
            "name": line.name, "description": line.description or "", "unit": unit,
            "quantity": quantity, "unit_price": price,
            "discount": discount if discount and Decimal(discount) != 0 else None,
            "net": numbers.get("net") or "0.00", "tax_code": q.effective_code(doc, line),
        })
    return out


def block(db, doc, data: dict, computed: "q.Computed", tables: "q.TaxTables", recipient: dict) -> dict:
    """The `einvoice` part of an invoice's or credit note's snapshot."""
    t = q.tree(db, doc)
    lines = _lines(db, doc, data, computed, t)
    codes = {line["tax_code"] for line in lines} | {row["code"] for row in (data.get("totals") or {}).get("vat") or []}
    tax = {}
    for code in sorted(c for c in codes if c):
        row = tables.codes.get(code)
        if row is None:
            continue
        tax[code] = {
            "category": row.category, "rate": q._s(row.rate),
            "note": (row.legal_notes or {}).get(doc.language) or "",
        }
    address = recipient.get("address") or {}
    routing = recipient.get("einvoice_routing") or {}
    return {
        "schema": 1,
        "lines": lines,
        "tax": tax,
        "buyer": {
            "street": address.get("street"), "street2": address.get("street2"), "zip": address.get("zip"),
            "city": address.get("city"), "country": address.get("country") or recipient.get("country"),
            "email": recipient.get("email"),
            "leitweg_id": routing.get("leitweg_id"), "peppol_id": routing.get("peppol_id"),
        },
    }


# ─── Before finalize ────────────────────────────────────────────────────────


@dataclass
class Preflight:
    problems: list[cii.Problem]
    xrechnung_problems: list[cii.Problem]
    wants_xrechnung: bool

    @property
    def message(self) -> Optional[str]:
        """The one sentence for the finalize dialog, or None when all is well."""
        if not (self.problems or (self.wants_xrechnung and self.xrechnung_problems)):
            return None
        listed = self.xrechnung_problems if self.wants_xrechnung else self.problems
        text = " ".join(p.message for p in listed)
        if self.wants_xrechnung:
            return f"This customer receives XRechnung, but the structured invoice cannot be made yet. {text}"
        return (
            "The invoice will be finalized as a PDF/A-3 without the structured e-invoice data inside, "
            f"because information is missing. {text}"
        )


def preflight(db, doc) -> Preflight:
    """What would stop the XML if this draft were finalized today."""
    computed = q.compute(db, doc)
    # The customer as finalize will freeze them (a credit note keeps the invoice's).
    party_row = db.get(Party, doc.party_id)
    recipient = (
        q.resolve_recipient(db, db.get(Company, doc.company_id), party_row)
        if party_row is not None and doc.type != q.CREDIT_NOTE
        else None
    )
    data = q.print_data(db, doc, draft=False, number="PREVIEW", computed=computed, recipient=recipient)
    wants = bool(((data.get("einvoice") or {}).get("buyer") or {}).get("leitweg_id"))
    return Preflight(
        problems=einvoice.problems(data, einvoice.EN16931),
        xrechnung_problems=einvoice.problems(data, einvoice.XRECHNUNG) if wants else [],
        wants_xrechnung=wants,
    )


# ─── At finalize ────────────────────────────────────────────────────────────


@dataclass
class Output:
    """What finalize stores for an invoice or credit note."""

    pdf: bytes
    conformance: str
    xml: Optional[bytes] = None
    xrechnung: Optional[bytes] = None
    #: Why there is no XML inside the PDF, when there is not. Kept with the
    #: version: an invoice without structured data must say so afterwards.
    note: Optional[str] = None


def render(rendered: Rendered, data: dict) -> Output:
    """The PDF/A-3 of an invoice or credit note, with its XML inside when the
    data allows, and the XRechnung file when the customer is a Leitweg-ID customer.

    A failure of Gotenberg raises, exactly as the plain PDF always did: nothing
    is finalized without a stored PDF. Missing *data* is different — the
    invoice is still a valid PDF/A-3, and the version records that it carries
    no XML and why. A customer that needs XRechnung is the one case where
    missing data stops finalize (`invoice_service` checks that before this
    runs, so reaching it here with problems is a bug and raises)."""
    kind = "credit_note" if data.get("type") == "credit_note" else "invoice"
    title = f"{cii.TITLE[(kind, 'de' if data.get('language') == 'de' else 'en')]} {data.get('number') or ''}".strip()
    try:
        pdf = to_pdfa3b(pdf_from_rendered(rendered), title=title)
    except ValueError as error:
        raise PdfRenderError(str(error)) from error
    out = Output(pdf=pdf, conformance=PDFA_FLAVOUR)
    problems = einvoice.problems(data, einvoice.EN16931)
    if problems:
        out.note = " ".join(p.message for p in problems)
    else:
        try:
            out.xml = einvoice.build_xml(data, einvoice.EN16931)
        except einvoice.EInvoiceError as error:
            # Our own mapping failed its own checks. Never silent: logged, and
            # written on the version. The PDF is still the legal document.
            logger.error("E-invoice XML for %s was not made: %s", data.get("number"), error)
            out.note = f"The structured data could not be made: {error}"
        else:
            out.pdf = embed_factur_x(pdf, out.xml)
    if ((data.get("einvoice") or {}).get("buyer") or {}).get("leitweg_id"):
        try:
            out.xrechnung = einvoice.build_xml(data, einvoice.XRECHNUNG)
        except einvoice.EInvoiceError as error:
            raise q.QuoteError(f"The XRechnung for this customer could not be made. {error}") from error
    return out


# ─── After finalize ─────────────────────────────────────────────────────────

EMBEDDED = "embedded"
XRECHNUNG_FILE = "xrechnung"


def stored_xml(db, doc, which: str):
    """The stored XML of a finalized invoice or credit note, hash-checked, with
    its version row. `QuoteConflict` (a 409 with a sentence) when there is none:
    a draft, an invoice from before e-invoices, or one finalized with data missing."""
    import hashlib

    from . import s3_service

    version = q.stored_version(db, doc)
    key, digest = (
        (version.einvoice_xml_key, version.einvoice_xml_sha256) if which == EMBEDDED else (version.xrechnung_key, version.xrechnung_sha256)
    )
    if not key:
        if which == EMBEDDED:
            reason = version.einvoice_note or "It was finalized before e-invoices existed."
            raise q.QuoteConflict(f"This {q.noun(doc)} has no structured e-invoice data. {reason}")
        raise q.QuoteConflict(f"No XRechnung was made for this {q.noun(doc)}: its customer has no Leitweg-ID.")
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != digest:
        raise q.StoredPdfMismatch(key)
    return body, version
