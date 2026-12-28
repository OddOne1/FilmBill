"""Order confirmations of a quote (DD6b).

**Permissions.** As the quote itself: `quotes.view` reads, `quotes.edit` makes
and cancels. Another company's quote or confirmation is a 404 (rule 6).
**No DELETE route and no edit.**
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..models.order_confirmation import OrderConfirmation
from ..schemas.quote import EmailDraft, SendEmailRequest
from ..schemas.order_confirmation import (
    OrderConfirmationCancel,
    OrderConfirmationIn,
    OrderConfirmationList,
    OrderConfirmationOut,
)
from ..services import order_confirmation_service as service
from ..services import page_email_service as pages
from ..services.permissions import scoped
from . import page_email_common as mail
from . import quotes as base

router = APIRouter(tags=["quotes"])

can_view = require("quotes.view")
can_edit = require("quotes.edit")

_PDF = {200: {"content": {"application/pdf": {}}}}


def _row(db: Session, membership: Membership, confirmation_id: uuid.UUID) -> OrderConfirmation:
    row = scoped(db.query(OrderConfirmation), membership).filter(OrderConfirmation.id == confirmation_id).first()
    if row is None:
        base._not_found()
    return row


def _out(db: Session, rows: list[OrderConfirmation]) -> list[OrderConfirmationOut]:
    sends = pages.history(db, rows[0].company_id, pages.CONFIRMATION, [r.id for r in rows]) if rows else {}
    return [
        OrderConfirmationOut(
            id=row.id, number=row.number, status=row.status, document_date=row.document_date,
            cancel_reason=row.cancel_reason, created_at=row.created_at,
            emails=pages.emails_out(sends.get(row.id, [])),
        )
        for row in rows
    ]


@router.get("/quotes/{quote_id}/order-confirmations", response_model=OrderConfirmationList)
def list_confirmations(quote_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    quote = base._quote(db, membership, quote_id)
    rows = (
        scoped(db.query(OrderConfirmation), membership)
        .filter(OrderConfirmation.quote_id == quote.id)
        .order_by(OrderConfirmation.created_at.desc(), OrderConfirmation.number.desc())
        .all()
    )
    can_create = quote.status == "accepted" and not any(r.status == "issued" for r in rows)
    return OrderConfirmationList(
        order_confirmations=_out(db, rows),
        can_create=can_create,
        texts=service.text_options(db, quote) if can_create else [],
    )


@router.post("/quotes/{quote_id}/order-confirmations/preview", responses=_PDF)
def preview_confirmation(
    quote_id: uuid.UUID, body: OrderConfirmationIn, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The page as it would print, watermarked and without a number. Saves nothing."""
    quote = base._quote(db, membership, quote_id)
    pdf = base._run(
        db,
        lambda: service.preview(
            db, membership.company, quote, document_date=body.document_date,
            texts={"intro": body.intro_text, "closing": body.closing_text},
        ),
    )
    return base._pdf_response(pdf, "order-confirmation-preview.pdf")


@router.post("/quotes/{quote_id}/order-confirmations", response_model=OrderConfirmationOut, status_code=status.HTTP_201_CREATED)
def make_confirmation(
    quote_id: uuid.UUID, body: OrderConfirmationIn, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Number, print and store the confirmation of an accepted quote."""
    quote = base._quote(db, membership, quote_id)
    row = base._run(
        db,
        lambda: service.issue(
            db, membership.company, quote, membership.user, document_date=body.document_date,
            texts={"intro": body.intro_text, "closing": body.closing_text},
            actor=base._actor(request, membership),
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.get("/order-confirmations/{confirmation_id}/pdf", responses=_PDF)
def confirmation_pdf(confirmation_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The file made at issue, byte for byte."""
    row = _row(db, membership, confirmation_id)
    body = base._run(db, lambda: service.stored(row))
    return base._pdf_response(body, f"{row.number}.pdf".replace("/", "-"))


@router.post("/order-confirmations/{confirmation_id}/cancel", response_model=OrderConfirmationOut)
def cancel_confirmation(
    confirmation_id: uuid.UUID, body: OrderConfirmationCancel, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _row(db, membership, confirmation_id)
    base._run(db, lambda: service.cancel(db, row, reason=body.reason, actor=base._actor(request, membership)))
    db.refresh(row)
    return _out(db, [row])[0]


@router.get("/order-confirmations/{confirmation_id}/email-draft", response_model=EmailDraft)
def confirmation_email_draft(
    confirmation_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _row(db, membership, confirmation_id)
    return mail.draft(db, membership, lambda: pages.of_confirmation(db, row))


@router.post(
    "/order-confirmations/{confirmation_id}/send-email", response_model=OrderConfirmationOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def send_confirmation_email(
    confirmation_id: uuid.UUID, body: SendEmailRequest, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _row(db, membership, confirmation_id)
    mail.send(db, membership, request, body, lambda: pages.of_confirmation(db, row))
    db.refresh(row)
    return _out(db, [row])[0]
