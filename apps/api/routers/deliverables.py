"""A project's deliverables and review rounds (B3, D278).

**Permissions.** `projects.view` reads (staff included: it is the production's
own plan); `projects.edit` changes. A missing permission is a 404, and so is
another company's project or deliverable (rule 6). **No DELETE route**: a
deliverable that is not wanted is archived (`is_active` false).
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..models.deliverable import Deliverable
from ..schemas.deliverable import (
    DeliverableCreate,
    DeliverableList,
    DeliverableOut,
    DeliverableUpdate,
    DeliveredRequest,
    RoundClose,
    RoundOut,
    RoundSend,
)
from ..services import deliverable_service as service
from . import quotes as base

router = APIRouter(tags=["projects"])

can_view = require("projects.view")
can_edit = require("projects.edit")


def _out(db: Session, rows: list[Deliverable]) -> list[DeliverableOut]:
    rounds = service.rounds_of(db, [r.id for r in rows])
    today = date.today()
    out = []
    for row in rows:
        out.append(
            DeliverableOut(
                id=row.id, project_id=row.project_id, name=row.name, format=row.format, due_date=row.due_date, status=row.status,
                delivered_on=row.delivered_on, notes=row.notes, is_active=row.is_active, late=service.is_late(row, today),
                created_at=row.created_at,
                rounds=[
                    RoundOut(
                        number=r.number, sent_on=r.sent_on, feedback_due=r.feedback_due, outcome=r.outcome, closed_on=r.closed_on,
                        note=r.note, feedback=r.feedback,
                        waiting_late=bool(r.outcome == "open" and r.feedback_due and r.feedback_due < today),
                    )
                    for r in rounds[row.id]
                ],
            )
        )
    return out


def _deliverable(db: Session, membership: Membership, deliverable_id: uuid.UUID) -> Deliverable:
    row = service.get(db, membership, deliverable_id)
    if row is None:
        base._not_found()
    return row


@router.get("/projects/{project_id}/deliverables", response_model=DeliverableList)
def list_deliverables(
    project_id: uuid.UUID,
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    if service.project_of(db, membership, project_id) is None:
        base._not_found()
    return DeliverableList(deliverables=_out(db, service.for_project(db, membership, project_id, include_archived=include_archived)))


@router.post("/projects/{project_id}/deliverables", response_model=DeliverableOut, status_code=status.HTTP_201_CREATED)
def create_deliverable(
    project_id: uuid.UUID, body: DeliverableCreate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    project = service.project_of(db, membership, project_id)
    if project is None:
        base._not_found()
    row = base._run(
        db,
        lambda: service.create(
            db, membership, project, name=body.name, format=body.format, due_date=body.due_date, notes=body.notes,
            actor=base._actor(request, membership),
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.patch("/deliverables/{deliverable_id}", response_model=DeliverableOut)
def update_deliverable(
    deliverable_id: uuid.UUID, body: DeliverableUpdate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _deliverable(db, membership, deliverable_id)
    base._run(
        db,
        lambda: service.update(
            db, row, name=body.name, format=body.format, due_date=body.due_date, notes=body.notes, is_active=body.is_active,
            actor=base._actor(request, membership),
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.post("/deliverables/{deliverable_id}/rounds", response_model=DeliverableOut, status_code=status.HTTP_201_CREATED)
def send_round(
    deliverable_id: uuid.UUID, body: RoundSend, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _deliverable(db, membership, deliverable_id)
    base._run(
        db,
        lambda: service.send_for_review(
            db, row, sent_on=body.sent_on, feedback_due=body.feedback_due, note=body.note, actor=base._actor(request, membership)
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.post("/deliverables/{deliverable_id}/rounds/{number}/close", response_model=DeliverableOut)
def close_round(
    deliverable_id: uuid.UUID, number: int, body: RoundClose, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _deliverable(db, membership, deliverable_id)
    base._run(
        db,
        lambda: service.close_round(
            db, row, number, outcome=body.outcome, closed_on=body.closed_on, feedback=body.feedback, actor=base._actor(request, membership)
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.post("/deliverables/{deliverable_id}/delivered", response_model=DeliverableOut)
def mark_delivered(
    deliverable_id: uuid.UUID, body: DeliveredRequest, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _deliverable(db, membership, deliverable_id)
    base._run(db, lambda: service.mark_delivered(db, row, delivered_on=body.delivered_on, actor=base._actor(request, membership)))
    db.refresh(row)
    return _out(db, [row])[0]
