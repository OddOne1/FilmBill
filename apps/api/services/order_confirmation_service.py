"""The order confirmation (DD6b): made from an accepted quote.

The page is the quote's as it was finalized (same lines, prices, taxes and
legal notes, nothing computed again), under its own number, date and texts,
with today's company data. No commit anywhere in this module.
"""

from __future__ import annotations

import copy
import hashlib
import uuid
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..models.company import Company
from ..models.document import Document
from ..models.order_confirmation import OC_DOCUMENT_TYPE, OrderConfirmation
from ..models.user import User
from . import audit
from . import number_series as numbering
from . import quote_service as qs
from . import s3_service
from .document_pdf import pdf_from_rendered

DOC_TYPE = "order_confirmation"
AUDITED = ("status", "number", "quote_id", "document_date", "cancel_reason")
ISSUED = "order_confirmation.issued"
CANCELLED = "order_confirmation.cancelled"


def _source(db: Session, quote: Document) -> dict:
    """The quote's finalized page data, if the quote may be confirmed."""
    if quote.status != "accepted":
        raise qs.QuoteConflict("Only an accepted quote can be confirmed. Mark this quote as accepted first.")
    version = qs.versions(db, [quote.id]).get(quote.id)
    if version is None or not version.snapshot:
        raise qs.QuoteConflict("This quote has no finalized version to confirm.")
    return version.snapshot


def standing(db: Session, quote: Document) -> Optional[OrderConfirmation]:
    return (
        db.query(OrderConfirmation)
        .filter(OrderConfirmation.quote_id == quote.id, OrderConfirmation.status == "issued")
        .first()
    )


def _values(db: Session, quote: Document) -> dict[str, str]:
    return qs.text_values(db, quote)


def text_options(db: Session, quote: Document) -> list[dict]:
    """The texts each box can take, filled in, in the quote's language."""
    return qs.page_text_options(db, quote.company_id, quote.language, DOC_TYPE, _values(db, quote))


def page_data(
    db: Session, company: Company, quote: Document, *, document_date: date, texts: dict[str, Optional[str]],
    number: Optional[str] = None,
) -> dict:
    source = _source(db, quote)
    data = copy.deepcopy(source)
    data.update(
        type=DOC_TYPE, draft=number is None, number=number, version=1,
        document_date=document_date.isoformat(), valid_until=None, due_date=None,
        company=qs.company_block(db, company), payment_qr=None,
        quote_ref={"number": source.get("number"), "date": source.get("document_date")},
        notes_text=source.get("notes_text"), extra_text=None,
    )
    for kind in ("intro", "closing"):
        text = texts.get(kind)
        if text is None:
            text = qs.text_template(db, company.id, data["language"], kind, DOC_TYPE)
        data[f"{kind}_text"] = text or None
    qs.fill_placeholders(data, _values(db, quote))
    return data


def preview(db: Session, company: Company, quote: Document, *, document_date: date, texts: dict[str, Optional[str]]) -> bytes:
    data = page_data(db, company, quote, document_date=document_date, texts=texts)
    rendered, _ = qs.render_with_snapshot(db, company.id, data)
    return pdf_from_rendered(rendered)


def issue(
    db: Session, company: Company, quote: Document, user: User, *, document_date: date,
    texts: dict[str, Optional[str]], actor: audit.Actor,
) -> OrderConfirmation:
    """Number it, print it, store it. One transaction, no commit: a PDF service
    that does not answer rolls the number back with everything else."""
    # Held until commit, so two presses cannot both find no confirmation.
    db.query(Document).filter(Document.id == quote.id).with_for_update().one()
    _source(db, quote)
    existing = standing(db, quote)
    if existing is not None:
        raise qs.QuoteConflict(
            f"This quote is already confirmed with {existing.number}. Cancel that one first to make a new one."
        )
    row_id = uuid.uuid4()
    plan = numbering.allocate_number(
        db, company_id=company.id, document_type=OC_DOCUMENT_TYPE, document_date=document_date,
        entity_type="order_confirmations", entity_id=row_id, actor=actor,
    )
    data = page_data(db, company, quote, document_date=document_date, texts=texts, number=plan.number)
    rendered, layout_snapshot = qs.render_with_snapshot(db, company.id, data)
    pdf = pdf_from_rendered(rendered)
    digest = hashlib.sha256(pdf).hexdigest()
    key = f"documents/{company.id}/order-confirmations/{row_id}/{digest[:16]}.pdf"
    s3_service.put_object(key, pdf, content_type="application/pdf")
    row = OrderConfirmation(
        id=row_id, company_id=company.id, quote_id=quote.id, number=plan.number, status="issued",
        document_date=document_date, snapshot=data, pdf_key=key, pdf_sha256=digest, pdf_bytes=len(pdf),
        layout_snapshot=layout_snapshot, issued_by=actor.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, ISSUED, None, audit.snapshot(row, AUDITED), fields=AUDITED)
    return row


def cancel(db: Session, row: OrderConfirmation, *, reason: str, actor: audit.Actor) -> OrderConfirmation:
    reason = (reason or "").strip()
    if not reason:
        raise qs.QuoteError("Say why this order confirmation is cancelled. Type a short reason.")
    locked = db.query(OrderConfirmation).filter(OrderConfirmation.id == row.id).with_for_update().one()
    if locked.status == "cancelled":
        raise qs.QuoteConflict(f"Order confirmation {locked.number} is already cancelled.")
    before = audit.snapshot(locked, AUDITED)
    locked.status = "cancelled"
    locked.cancelled_at = datetime.now(timezone.utc)
    locked.cancel_reason = reason[:500]
    db.flush()
    audit.record(db, actor, locked, CANCELLED, before, audit.snapshot(locked, AUDITED), reason=reason, fields=AUDITED)
    return locked


def stored(row: OrderConfirmation) -> bytes:
    """The bytes made at issue, checked against their hash."""
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=row.pdf_key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != row.pdf_sha256:
        raise qs.QuoteError("The stored PDF of this order confirmation no longer matches the file made when it was issued. Tell your administrator.")
    return body
