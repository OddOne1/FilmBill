"""Recurring invoices (D277).

* `GET /recurring-invoices` (optionally `?source_id=`): the schedules.
* `POST /invoices/{id}/recurring`: make one from a finalized invoice.
* `PATCH /recurring-invoices/{id}`: change the interval, the next date, the end
  date, or pause and resume (`is_active`).

No DELETE: a schedule that made drafts is history. Stopping is pausing.

**Permissions.** `invoices.view` reads; `invoices.edit` makes and changes. A
missing permission is a 404, and so is another company's invoice or schedule
(rule 6).
"""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..models.document import Document
from ..models.recurring import RecurringInvoice
from ..schemas.recurring import RecurringCreate, RecurringList, RecurringOut, RecurringUpdate
from ..services import invoice_service as inv, recurring_service as rec
from ..services.permissions import scoped
from . import quotes as base

router = APIRouter(tags=["invoices"])

can_view = require("invoices.view")
can_edit = require("invoices.edit")


def _out(db: Session, rows: list[RecurringInvoice]) -> list[RecurringOut]:
    docs = {d.id: d for d in db.query(Document).filter(Document.id.in_([r.source_document_id for r in rows])).all()} if rows else {}
    summaries = {s.id: s for s in base._summaries(db, list(docs.values()))} if docs else {}
    out = []
    for r in rows:
        doc = docs.get(r.source_document_id)
        summary = summaries.get(r.source_document_id)
        out.append(
            RecurringOut(
                id=r.id, source_id=r.source_document_id, source_number=doc.number if doc else None,
                customer_name=summary.customer_name if summary else None, project_name=summary.project_name if summary else None,
                currency=doc.currency if doc else "EUR", gross=format(inv.gross_of(doc), "f") if doc else "0.00",
                every_months=r.every_months, next_run=r.next_run, end_date=r.end_date, is_active=r.is_active, runs=r.runs,
                last_run_on=r.last_run_on, last_document_id=r.last_document_id, last_error=r.last_error, created_at=r.created_at,
            )
        )
    return out


def _schedule(db: Session, membership: Membership, schedule_id: uuid.UUID) -> RecurringInvoice:
    row = scoped(db.query(RecurringInvoice), membership).filter(RecurringInvoice.id == schedule_id).first()
    if row is None:
        base._not_found()
    return row


@router.get("/recurring-invoices", response_model=RecurringList)
def list_schedules(
    source_id: Optional[uuid.UUID] = Query(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    query = scoped(db.query(RecurringInvoice), membership)
    if source_id is not None:
        query = query.filter(RecurringInvoice.source_document_id == source_id)
    rows = query.order_by(RecurringInvoice.next_run, RecurringInvoice.created_at).all()
    return RecurringList(schedules=_out(db, rows))


@router.post("/invoices/{doc_id}/recurring", response_model=RecurringOut, status_code=status.HTTP_201_CREATED)
def create_schedule(
    doc_id: uuid.UUID, body: RecurringCreate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    doc = inv.get(db, membership, doc_id, inv.INVOICE)
    if doc is None:
        base._not_found()
    row = base._run(
        db,
        lambda: rec.create(
            db, membership, doc, every_months=body.every_months, first_run=body.first_run, end_date=body.end_date,
            actor=base._actor(request, membership),
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.patch("/recurring-invoices/{schedule_id}", response_model=RecurringOut)
def change_schedule(
    schedule_id: uuid.UUID, body: RecurringUpdate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _schedule(db, membership, schedule_id)
    base._run(
        db,
        lambda: rec.update(
            db, row, every_months=body.every_months, next_run=body.next_run, end_date=body.end_date,
            is_active=body.is_active, actor=base._actor(request, membership),
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]
