"""Deliverables and review rounds (B3, D278).

What a project delivers and how each piece got approved. The status moves by
the actions below, never by typing, so a deliverable cannot say "approved"
without a round that was approved (an unreviewed one is marked delivered
directly, which says so):

* a new deliverable is `planned`;
* `send_for_review` opens a round and makes it `in_review` (one open round at
  a time);
* `close_round` with `changes` makes it `in_progress` again, with `approved`
  `approved`;
* `mark_delivered` makes it `delivered` (refused while a round is open).

A delivered deliverable is final; an archived one (`is_active` false) takes no
actions. **Late** = due date passed and not delivered.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Optional

from sqlalchemy.orm import Session

from ..models.deliverable import Deliverable, DeliverableRound
from ..models.project import Project
from . import audit
from .permissions import scoped
from .quote_service import QuoteConflict, QuoteError


def project_of(db: Session, membership, project_id: uuid.UUID) -> Optional[Project]:
    return scoped(db.query(Project), membership).filter(Project.id == project_id).first()


def get(db: Session, membership, deliverable_id: uuid.UUID) -> Optional[Deliverable]:
    return scoped(db.query(Deliverable), membership).filter(Deliverable.id == deliverable_id).first()


def for_project(db: Session, membership, project_id: uuid.UUID, *, include_archived: bool = False) -> list[Deliverable]:
    query = scoped(db.query(Deliverable), membership).filter(Deliverable.project_id == project_id)
    if not include_archived:
        query = query.filter(Deliverable.is_active.is_(True))
    return query.order_by(Deliverable.due_date.is_(None), Deliverable.due_date, Deliverable.created_at).all()


def rounds_of(db: Session, deliverable_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[DeliverableRound]]:
    out: dict[uuid.UUID, list[DeliverableRound]] = {d: [] for d in deliverable_ids}
    if deliverable_ids:
        for r in db.query(DeliverableRound).filter(DeliverableRound.deliverable_id.in_(deliverable_ids)).order_by(DeliverableRound.number):
            out[r.deliverable_id].append(r)
    return out


def is_late(row: Deliverable, today: Optional[date] = None) -> bool:
    today = today or date.today()
    return bool(row.is_active and row.due_date and row.due_date < today and row.status != "delivered")


def _clean_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise QuoteError("This deliverable has no name. Type what is delivered, for example “Main film 60 s”.")
    return name


def _snapshot(row: Deliverable) -> dict:
    return {
        "name": row.name, "format": row.format, "due_date": row.due_date.isoformat() if row.due_date else None,
        "status": row.status, "notes": row.notes, "is_active": row.is_active,
    }


def create(db: Session, membership, project: Project, *, name: str, format: Optional[str], due_date: Optional[date], notes: Optional[str], actor: audit.Actor) -> Deliverable:
    row = Deliverable(
        company_id=project.company_id, project_id=project.id, name=_clean_name(name), format=(format or "").strip() or None,
        due_date=due_date, notes=(notes or "").strip() or None, status="planned", created_by=actor.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, "deliverable.created", None, _snapshot(row))
    return row


def update(db: Session, row: Deliverable, *, name: str, format: Optional[str], due_date: Optional[date], notes: Optional[str], is_active: bool, actor: audit.Actor) -> Deliverable:
    if not is_active and any(r.outcome == "open" for r in rounds_of(db, [row.id])[row.id]):
        raise QuoteConflict("This deliverable has a round waiting for feedback. Close the round first, then archive it.")
    before = _snapshot(row)
    row.name, row.format, row.due_date, row.notes, row.is_active = _clean_name(name), (format or "").strip() or None, due_date, (notes or "").strip() or None, is_active
    db.flush()
    audit.record(db, actor, row, "deliverable.changed", before, _snapshot(row))
    return row


def _live(row: Deliverable) -> None:
    if not row.is_active:
        raise QuoteConflict("This deliverable is archived. Restore it to change it.")
    if row.status == "delivered":
        raise QuoteConflict("This deliverable was delivered. A delivered deliverable is final.")


def _open_round(db: Session, row: Deliverable) -> Optional[DeliverableRound]:
    return db.query(DeliverableRound).filter(DeliverableRound.deliverable_id == row.id, DeliverableRound.outcome == "open").first()


def send_for_review(
    db: Session, row: Deliverable, *, sent_on: date, feedback_due: Optional[date], note: Optional[str], actor: audit.Actor
) -> DeliverableRound:
    _live(row)
    if _open_round(db, row) is not None:
        raise QuoteConflict("A round is already waiting for feedback. Close it with the customer's answer before starting the next.")
    if feedback_due is not None and feedback_due < sent_on:
        raise QuoteError("The feedback date is before the day it was sent. Choose a later date or leave it empty.")
    number = (max((r.number for r in rounds_of(db, [row.id])[row.id]), default=0)) + 1
    rnd = DeliverableRound(
        company_id=row.company_id, deliverable_id=row.id, number=number, sent_on=sent_on, feedback_due=feedback_due,
        note=(note or "").strip() or None, outcome="open", created_by=actor.user_id,
    )
    db.add(rnd)
    before = row.status
    row.status = "in_review"
    db.flush()
    audit.record(db, actor, row, "deliverable.round_sent", {"status": before}, {"status": row.status, "round": number, "sent_on": sent_on.isoformat()})
    return rnd


def close_round(
    db: Session, row: Deliverable, number: int, *, outcome: str, closed_on: date, feedback: Optional[str], actor: audit.Actor
) -> DeliverableRound:
    _live(row)
    rnd = db.query(DeliverableRound).filter(DeliverableRound.deliverable_id == row.id, DeliverableRound.number == number).first()
    if rnd is None:
        raise LookupError("round")
    if rnd.outcome != "open":
        raise QuoteConflict(f"Round {number} is already closed.")
    if outcome not in ("changes", "approved"):
        raise QuoteError("A round ends with “changes wanted” or “approved”.")
    if closed_on < rnd.sent_on:
        raise QuoteError("The answer is dated before the day the round was sent. Check the date.")
    rnd.outcome, rnd.closed_on, rnd.feedback = outcome, closed_on, (feedback or "").strip() or None
    before = row.status
    row.status = "approved" if outcome == "approved" else "in_progress"
    db.flush()
    audit.record(db, actor, row, "deliverable.round_closed", {"status": before}, {"status": row.status, "round": number, "outcome": outcome})
    return rnd


def mark_delivered(db: Session, row: Deliverable, *, delivered_on: date, actor: audit.Actor) -> Deliverable:
    _live(row)
    if _open_round(db, row) is not None:
        raise QuoteConflict("A round is still waiting for feedback. Close it before marking this deliverable as delivered.")
    before = row.status
    row.status, row.delivered_on = "delivered", delivered_on
    db.flush()
    audit.record(db, actor, row, "deliverable.delivered", {"status": before}, {"status": row.status, "delivered_on": delivered_on.isoformat()})
    return row
