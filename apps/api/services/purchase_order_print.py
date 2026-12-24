"""The purchase order as a page and a PDF (DD5a).

Printed by the same letter engine and designer as a quote, from plain data
frozen when the order is issued: the supplier, the company, the lines and the
totals never change afterwards (rules 3 and 4). The PDF is made at issue and
stored; a draft is printed on the fly with a watermark and no number.

VAT comes from the calc engine; an order with a line that names no tax code
states the net only and says so, because 0 % would be a claim nobody made.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from ..billing.calc import CalcDocument, Line, apply_vat, calculate
from ..billing.documents import Rendered
from ..billing.documents.quote import labels as L
from ..billing.documents.salutation import greeting
from ..models.company import Company
from ..models.document import DOCUMENT_TEXT_KINDS
from ..models.party import Party
from ..models.project import Project
from ..models.purchase_order import PurchaseOrder, PurchaseOrderLine
from ..models.tax import TaxCode
from ..models.user import User
from . import crew_link_service, quote_service as qs, s3_service
from .document_pdf import pdf_from_rendered

DOC_TYPE = "purchase_order"


def _text(value: Decimal) -> str:
    return format(value, "f")


def _number(value: Decimal) -> str:
    """A quantity as typed: no trailing zeros."""
    out = format(value, "f")
    return out.rstrip("0").rstrip(".") if "." in out else out


def _totals(db: Session, lines: list[PurchaseOrderLine]) -> tuple[dict, dict[str, str]]:
    """`(totals, rate of each line)`."""
    net = sum((line.amount for line in lines), Decimal("0.00"))
    totals: dict = {"sum_positions": _text(net), "adjustments": [], "net": _text(net), "vat": [], "gross": None}
    if not lines or any(line.tax_code_id is None for line in lines):
        return totals, {}
    codes = {
        str(c.id): c.rate
        for c in db.query(TaxCode).filter(TaxCode.id.in_({line.tax_code_id for line in lines}))
    }
    result = apply_vat(
        calculate(
            CalcDocument(
                children=tuple(
                    Line(id=str(l.id), unit_price=l.unit_price, quantity=l.quantity, tax_ref=str(l.tax_code_id))
                    for l in lines
                )
            )
        ),
        codes,
    )
    by_rate: dict[Decimal, list[Decimal]] = {}
    for row in result.by_tax_ref:
        sums = by_rate.setdefault(row.rate, [Decimal("0.00"), Decimal("0.00")])
        sums[0] += row.net
        sums[1] += row.vat
    totals["vat"] = [{"rate": _number(rate), "net": _text(n), "vat": _text(v)} for rate, (n, v) in sorted(by_rate.items())]
    totals["gross"] = _text(result.gross)
    return totals, {str(line.id): _number(codes[str(line.tax_code_id)]) for line in lines}


def print_data(db: Session, row: PurchaseOrder, *, draft: bool) -> dict:
    """Everything the order's page prints, as plain data."""
    company = db.get(Company, row.company_id)
    project = db.get(Project, row.project_id)
    supplier = db.get(Party, row.party_id)
    lines = (
        db.query(PurchaseOrderLine)
        .filter(PurchaseOrderLine.purchase_order_id == row.id, PurchaseOrderLine.company_id == row.company_id)
        .order_by(PurchaseOrderLine.position, PurchaseOrderLine.id)
        .all()
    )
    language = crew_link_service.language_for(supplier, company, project)
    # An issued order keeps the supplier it was issued to.
    recipient = (row.snapshot or {}).get("supplier") or qs.resolve_recipient(db, company, supplier)
    sender = db.get(User, row.issued_by or row.created_by) if (row.issued_by or row.created_by) else None
    contact = " ".join(x for x in (getattr(sender, "first_name", None), getattr(sender, "last_name", None)) if x)
    totals, rates = _totals(db, lines)
    data = {
        "schema": 1,
        "type": DOC_TYPE,
        "language": language,
        "currency": "EUR",
        "draft": draft,
        "number": None if draft else row.number,
        "version": row.revision,
        "title": project.name if project is not None else "",
        "document_date": row.order_date.isoformat(),
        "valid_until": None,
        "due_date": None,
        "service_period": [],
        "customer_no": None,
        "project": project.name if project is not None else None,
        "reference": None,
        "contact": contact or None,
        "recipient": {
            "name": recipient.get("name"), "lines": recipient.get("lines") or [], "vat_id": recipient.get("vat_id"),
        },
        "company": qs.company_block(db, company),
        "rows": [
            {
                "type": "line", "depth": 0, "name": line.description, "quantity": _text(line.quantity),
                "order_unit": line.unit, "unit_price": _text(line.unit_price), "vat_rate": rates.get(str(line.id)),
                "sum": _text(line.amount),
            }
            for line in lines
        ],
        "totals": totals,
        "legal_notes": [] if totals["gross"] is not None else [L.label("net_only", language)],
        "notes_text": None,
        "delivery_note": row.delivery_note,
        "payment_terms": row.payment_terms,
        "supplier_note": row.notes_to_supplier,
    }
    own = {"intro": row.intro_text, "closing": row.closing_text}
    for kind in DOCUMENT_TEXT_KINDS:
        text = own.get(kind)
        if text is None:
            text = qs.text_template(db, company.id, language, kind, DOC_TYPE)
        data[f"{kind}_text"] = text or None
    qs.fill_placeholders(
        data, _box_values(company, language, data["recipient"]["name"], data["project"], contact)
    )
    return data


def _box_values(company: Company, language: str, supplier: Optional[str], project: Optional[str], contact: str) -> dict[str, str]:
    """What is known before the order is issued; the rest stays in braces until it is printed."""
    return {
        "salutation": greeting(None, language),
        "supplier_name": supplier or "",
        "project_name": project or "",
        "company_name": company.display_name,
        "contact_name": contact or company.display_name,
    }


def text_options(db: Session, company: Company, supplier: Party, project: Project, user: User) -> tuple[str, list[dict]]:
    """`(language, texts)`: what each box of a new or draft order to this
    supplier can take, filled in; the one marked main is what an order without
    its own text prints."""
    language = crew_link_service.language_for(supplier, company, project)
    contact = " ".join(x for x in (user.first_name, user.last_name) if x)
    values = _box_values(company, language, qs.resolve_recipient(db, company, supplier).get("name"), project.name, contact)
    out = []
    for kind in ("intro", "closing"):
        rows = qs.text_templates(db, company.id, language, kind, DOC_TYPE)
        entries = [(r.id, r.name, r.body, r.is_main) for r in rows]
        if not (rows and rows[0].is_main):
            entries.insert(0, (None, None, qs.built_in_text(language, kind, DOC_TYPE), True))
        out.extend(
            {"kind": kind, "id": id_, "name": name, "body": qs.fill_text(body, values, tuple(values)), "is_main": main}
            for id_, name, body, main in entries
        )
    return language, out


def render(db: Session, company_id, data: dict) -> tuple[Rendered, Optional[dict]]:
    """The page, and the layout and theme it was printed with."""
    return qs.render_with_snapshot(db, company_id, data)


def freeze(db: Session, row: PurchaseOrder) -> None:
    """Make, store and record the order's PDF. Called inside the issue
    transaction (or once, for an order issued before there was a PDF)."""
    data = print_data(db, row, draft=False)
    rendered, layout_snapshot = render(db, row.company_id, data)
    pdf = pdf_from_rendered(rendered)
    # The email that carries this file later is written in the file's language.
    row.snapshot = {**(row.snapshot or {}), "language": data["language"]}
    digest = hashlib.sha256(pdf).hexdigest()
    key = f"documents/{row.company_id}/purchase-orders/{row.id}/r{row.revision}-{digest[:16]}.pdf"
    s3_service.put_object(key, pdf, content_type="application/pdf")
    row.pdf_key, row.pdf_sha256, row.pdf_bytes = key, digest, len(pdf)
    row.layout_snapshot = layout_snapshot
    db.flush()


def stored(row: PurchaseOrder) -> bytes:
    """The bytes made at issue, checked against their hash."""
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=row.pdf_key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != row.pdf_sha256:
        raise qs.QuoteError("The stored PDF of this order no longer matches the file made when it was issued. Tell your administrator.")
    return body
