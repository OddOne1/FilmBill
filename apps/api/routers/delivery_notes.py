"""Delivery notes and equipment lists of a project (DD6).

**Permissions.** As the Gear tab: `projects.view` reads, `projects.edit`
makes and cancels a delivery note. Another company's project, strip, contact
or note is a 404 (rule 6). **No DELETE route and no edit**: a wrong delivery
note is cancelled with a reason and a new one is made.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from ..billing.documents.quote import labels as L
from ..database import get_db
from ..middleware.company import Membership, require
from ..models.delivery_note import DeliveryNote
from ..models.party import Party
from ..models.project import Project, ProjectBlock
from ..schemas.delivery_note import (
    DeliveryNoteCancel,
    DeliveryNoteDraft,
    DeliveryNoteIn,
    DeliveryNoteList,
    DeliveryNoteOut,
    EquipmentListMail,
    GearListLine,
)
from ..schemas.quote import EmailDraft, Language, SendEmailRequest
from ..services import delivery_note_service as service
from ..services import page_email_service as pages
from ..services.permissions import scoped
from . import page_email_common as mail
from . import quotes as base

router = APIRouter(tags=["projects"])

can_view = require("projects.view")
can_edit = require("projects.edit")

_PDF = {200: {"content": {"application/pdf": {}}}}


def _project(db: Session, membership: Membership, project_id: uuid.UUID) -> Project:
    row = scoped(db.query(Project), membership).filter(Project.id == project_id).first()
    if row is None:
        base._not_found()
    return row


def _note(db: Session, membership: Membership, delivery_note_id: uuid.UUID) -> DeliveryNote:
    row = scoped(db.query(DeliveryNote), membership).filter(DeliveryNote.id == delivery_note_id).first()
    if row is None:
        base._not_found()
    return row


def _party(db: Session, membership: Membership, party_id: uuid.UUID) -> Party:
    row = scoped(db.query(Party), membership).filter(Party.id == party_id).first()
    if row is None:
        base._not_found()
    return row


def _scope(
    db: Session, membership: Membership, project: Project, block_id: Optional[uuid.UUID],
    date_from: Optional[date], date_to: Optional[date],
) -> service.Scope:
    base._run(db, lambda: service.check_scope(date_from, date_to))
    block = None
    if block_id is not None:
        block = (
            scoped(db.query(ProjectBlock), membership)
            .filter(ProjectBlock.id == block_id, ProjectBlock.project_id == project.id, ProjectBlock.is_active.is_(True))
            .first()
        )
        if block is None:
            base._not_found()
    return service.Scope(block=block, date_from=date_from, date_to=date_to)


def _out(db: Session, rows: list[DeliveryNote]) -> list[DeliveryNoteOut]:
    names = (
        dict(db.query(Party.id, Party.name).filter(Party.id.in_({r.party_id for r in rows})).all()) if rows else {}
    )
    sends = pages.history(db, rows[0].company_id, pages.NOTE, [r.id for r in rows]) if rows else {}
    return [
        DeliveryNoteOut(
            id=row.id, number=row.number, status=row.status, document_date=row.document_date, party_id=row.party_id,
            party_name=names.get(row.party_id),
            lines=sum(1 for r in row.snapshot.get("rows", []) if r.get("type") == "line"),
            cancel_reason=row.cancel_reason, created_at=row.created_at,
            emails=pages.emails_out(sends.get(row.id, [])),
        )
        for row in rows
    ]


@router.get("/projects/{project_id}/equipment-list", responses=_PDF)
def equipment_list(
    project_id: uuid.UUID,
    block_id: Optional[uuid.UUID] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    language: Optional[Language] = Query(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """The gear booked and scheduled on the project, as a PDF. Stored nowhere."""
    project = _project(db, membership, project_id)
    scope = _scope(db, membership, project, block_id, date_from, date_to)
    body = base._run(
        db,
        lambda: service.equipment_list(db, membership.company, project, membership.user, scope, language, date.today()),
    )
    return base._pdf_response(body, f"equipment-{project.project_number}.pdf".replace("/", "-"))


@router.get("/projects/{project_id}/delivery-note-draft", response_model=DeliveryNoteDraft)
def delivery_note_draft(
    project_id: uuid.UUID,
    block_id: Optional[uuid.UUID] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    language: Optional[Language] = Query(default=None),
    party_id: Optional[uuid.UUID] = None,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """What a new delivery note starts with. Reads only. Without `party_id`
    the project's customer (or the strip's stop's) is proposed."""
    project = _project(db, membership, project_id)
    scope = _scope(db, membership, project, block_id, date_from, date_to)
    party = _party(db, membership, party_id) if party_id else service.recipient_party(db, project, scope)
    language = language or service.language_for(membership.company, project, party)
    unit = L.label("unit_pieces", language)
    return DeliveryNoteDraft(
        language=language,
        party_id=party.id if party else None,
        party_name=party.name if party else None,
        lines=[
            GearListLine(name=item.name, quantity=str(item.quantity), unit=unit, category=item.category)
            for item in service.gear_items(db, project, scope, language)
        ],
        texts=service.text_options(db, membership.company, project, party, membership.user, language),
    )


def _page(db: Session, membership: Membership, project: Project, body: DeliveryNoteIn) -> dict:
    scope = _scope(db, membership, project, body.block_id, body.date_from, body.date_to)
    return {
        "scope": scope,
        "language": body.language,
        "document_date": body.document_date,
        "lines": [
            service.NoteLine(name=l.name.strip(), quantity=l.quantity, unit=(l.unit or "").strip() or None,
                             note=(l.note or "").strip() or None, category=(l.category or "").strip() or None)
            for l in body.lines
        ],
        "texts": {"intro": body.intro_text, "closing": body.closing_text},
    }


@router.post("/projects/{project_id}/delivery-notes/preview", responses=_PDF)
def preview_delivery_note(
    project_id: uuid.UUID, body: DeliveryNoteIn, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The note as it would print, watermarked and without a number. Saves nothing."""
    project = _project(db, membership, project_id)
    party = _party(db, membership, body.party_id)
    page = _page(db, membership, project, body)
    pdf = base._run(
        db,
        lambda: service.preview(
            db, membership.company_id, service.note_data(db, membership.company, project, party, membership.user, **page)
        ),
    )
    return base._pdf_response(pdf, "delivery-note-preview.pdf")


@router.get("/projects/{project_id}/delivery-notes", response_model=DeliveryNoteList)
def list_delivery_notes(project_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    project = _project(db, membership, project_id)
    rows = (
        scoped(db.query(DeliveryNote), membership)
        .filter(DeliveryNote.project_id == project.id)
        .order_by(DeliveryNote.created_at.desc(), DeliveryNote.number.desc())
        .all()
    )
    return DeliveryNoteList(delivery_notes=_out(db, rows))


@router.post("/projects/{project_id}/delivery-notes", response_model=DeliveryNoteOut, status_code=status.HTTP_201_CREATED)
def make_delivery_note(
    project_id: uuid.UUID, body: DeliveryNoteIn, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Number, print and store a delivery note. It cannot be changed afterwards."""
    project = _project(db, membership, project_id)
    party = _party(db, membership, body.party_id)
    page = _page(db, membership, project, body)
    row = base._run(
        db,
        lambda: service.issue(
            db, membership.company, project, party, membership.user, actor=base._actor(request, membership), **page
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.get("/delivery-notes/{delivery_note_id}/pdf", responses=_PDF)
def delivery_note_pdf(delivery_note_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The file made at issue, byte for byte."""
    row = _note(db, membership, delivery_note_id)
    body = base._run(db, lambda: service.stored(row))
    return base._pdf_response(body, f"{row.number}.pdf".replace("/", "-"))


@router.post("/delivery-notes/{delivery_note_id}/cancel", response_model=DeliveryNoteOut)
def cancel_delivery_note(
    delivery_note_id: uuid.UUID, body: DeliveryNoteCancel, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _note(db, membership, delivery_note_id)
    base._run(db, lambda: service.cancel(db, row, reason=body.reason, actor=base._actor(request, membership)))
    db.refresh(row)
    return _out(db, [row])[0]


@router.get("/delivery-notes/{delivery_note_id}/email-draft", response_model=EmailDraft)
def delivery_note_email_draft(
    delivery_note_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _note(db, membership, delivery_note_id)
    return mail.draft(db, membership, lambda: pages.of_note(db, row))


@router.post(
    "/delivery-notes/{delivery_note_id}/send-email", response_model=DeliveryNoteOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def send_delivery_note_email(
    delivery_note_id: uuid.UUID, body: SendEmailRequest, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _note(db, membership, delivery_note_id)
    mail.send(db, membership, request, body, lambda: pages.of_note(db, row))
    db.refresh(row)
    return _out(db, [row])[0]


def _list_mail(db: Session, project: Project) -> EquipmentListMail:
    sends = pages.history(db, project.company_id, pages.LIST, [project.id])
    return EquipmentListMail(id=project.id, emails=pages.emails_out(sends.get(project.id, [])))


def _list_page(
    db: Session, membership: Membership, project_id: uuid.UUID, block_id: Optional[uuid.UUID],
    date_from: Optional[date], date_to: Optional[date], language: Optional[str],
):
    project = _project(db, membership, project_id)
    scope = _scope(db, membership, project, block_id, date_from, date_to)
    return project, lambda: pages.of_equipment_list(
        db, membership.company, project, membership.user, scope, language, date.today()
    )


@router.get("/projects/{project_id}/equipment-list/emails", response_model=EquipmentListMail)
def equipment_list_emails(project_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    return _list_mail(db, _project(db, membership, project_id))


@router.get("/projects/{project_id}/equipment-list/email-draft", response_model=EmailDraft)
def equipment_list_email_draft(
    project_id: uuid.UUID,
    block_id: Optional[uuid.UUID] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    language: Optional[Language] = Query(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    _, page = _list_page(db, membership, project_id, block_id, date_from, date_to, language)
    return mail.draft(db, membership, page)


@router.post(
    "/projects/{project_id}/equipment-list/send-email", response_model=EquipmentListMail,
    status_code=status.HTTP_202_ACCEPTED,
)
def send_equipment_list_email(
    project_id: uuid.UUID,
    body: SendEmailRequest,
    request: Request,
    block_id: Optional[uuid.UUID] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    language: Optional[Language] = Query(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The list is made from the gear as it is when Send is pressed."""
    project, page = _list_page(db, membership, project_id, block_id, date_from, date_to, language)
    mail.send(db, membership, request, body, page)
    return _list_mail(db, project)
