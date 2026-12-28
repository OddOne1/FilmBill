"""Plain letters to a contact (DD6e).

**Permissions.** `parties.view` reads, `parties.edit` writes and deletes.
Another company's contact or letter is a 404 (rule 6).
"""

from __future__ import annotations

import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..models.letter import Letter
from ..schemas.letter import LetterIn, LetterList, LetterOut
from ..schemas.quote import EmailDraft, SendEmailRequest
from ..services import letter_service as service
from ..services import page_email_service as pages
from ..services.permissions import scoped
from . import page_email_common as mail
from . import quotes as base
from .parties import _party_or_404

router = APIRouter(tags=["parties"])

can_view = require("parties.view")
can_edit = require("parties.edit")

_PDF = {200: {"content": {"application/pdf": {}}}}


def _row(db: Session, membership: Membership, letter_id: uuid.UUID) -> Letter:
    row = scoped(db.query(Letter), membership).filter(Letter.id == letter_id).first()
    if row is None:
        base._not_found()
    return row


def _out(db: Session, rows: list[Letter]) -> list[LetterOut]:
    sends = pages.history(db, rows[0].company_id, pages.LETTER, [r.id for r in rows]) if rows else {}
    return [
        LetterOut(
            id=row.id, subject=row.subject, language=row.language, document_date=row.document_date,
            created_at=row.created_at, emails=pages.emails_out(sends.get(row.id, [])),
        )
        for row in rows
    ]


def _fields(body: LetterIn) -> dict:
    return dict(
        language=body.language, document_date=body.document_date, subject=body.subject, body=body.body,
        closing=body.closing,
    )


@router.get("/parties/{party_id}/letters", response_model=LetterList)
def list_letters(
    party_id: uuid.UUID,
    language: Optional[Literal["de", "en"]] = Query(None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    party = _party_or_404(db, membership, party_id)
    rows = (
        scoped(db.query(Letter), membership)
        .filter(Letter.party_id == party.id)
        .order_by(Letter.created_at.desc(), Letter.id)
        .all()
    )
    lang = service.language_for(membership.company, party, language)
    return LetterList(
        letters=_out(db, rows), language=lang,
        texts=service.text_options(db, membership.company, party, membership.user, lang),
    )


@router.post("/parties/{party_id}/letters/preview", responses=_PDF)
def preview_letter(
    party_id: uuid.UUID, body: LetterIn, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    """The page as it would print, watermarked. Saves nothing."""
    party = _party_or_404(db, membership, party_id)
    pdf = base._run(db, lambda: service.preview(db, membership.company, party, membership.user, **_fields(body)))
    return base._pdf_response(pdf, "letter-preview.pdf")


@router.post("/parties/{party_id}/letters", response_model=LetterOut, status_code=status.HTTP_201_CREATED)
def make_letter(
    party_id: uuid.UUID, body: LetterIn, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    party = _party_or_404(db, membership, party_id)
    row = base._run(
        db,
        lambda: service.make(
            db, membership.company, party, membership.user, actor=base._actor(request, membership), **_fields(body)
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.get("/letters/{letter_id}/pdf", responses=_PDF)
def letter_pdf(letter_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The file made then, byte for byte."""
    row = _row(db, membership, letter_id)
    body = base._run(db, lambda: service.stored(row))
    return base._pdf_response(body, service.file_name(row))


@router.delete("/letters/{letter_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_letter(
    letter_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _row(db, membership, letter_id)
    base._run(db, lambda: service.delete(db, row, actor=base._actor(request, membership)))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/letters/{letter_id}/email-draft", response_model=EmailDraft)
def letter_email_draft(letter_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    row = _row(db, membership, letter_id)
    return mail.draft(db, membership, lambda: pages.of_letter(db, row))


@router.post("/letters/{letter_id}/send-email", response_model=LetterOut, status_code=status.HTTP_202_ACCEPTED)
def send_letter_email(
    letter_id: uuid.UUID, body: SendEmailRequest, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _row(db, membership, letter_id)
    mail.send(db, membership, request, body, lambda: pages.of_letter(db, row))
    db.refresh(row)
    return _out(db, [row])[0]
