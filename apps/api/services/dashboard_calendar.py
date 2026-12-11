"""The dashboard calendar: what happens on which day (DASH3).

Two layers, each behind the permission of what it shows:

* **days** — the shoot, prep, travel … days of the company's projects, for
  people who plan (`projects.edit`). Everybody else gets **their own** booked
  days only, from their own crew contact (the same source as My schedule), so
  crew never see another person's booking.
* **due** — invoice due dates (`invoices.view`) and quote expiry dates
  (`quotes.view`) of documents that are still open.

An event is a date, a kind and facts (a project name, a number, a customer);
the page writes the labels in the display language. Nothing is stored for the
calendar: it is read from the projects, bookings and documents every time.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Optional

from sqlalchemy.orm import Session

from ..models.document import Document
from ..models.project import Project, ProjectDay
from . import invoice_service as inv
from . import quote_service as quotes
from . import team_crew_service
from .permissions import scoped

#: A month view plus the days of the neighbouring weeks needs at most 42; a
#: little more leaves room for a wide list. Longer asks are refused.
MAX_RANGE_DAYS = 62
MAX_EVENTS = 500
_NOT_A_WORKING_DAY = "off"


@dataclass
class Event:
    date: date
    #: `day`, `my_day`, `invoice_due`, `quote_expires`.
    kind: str
    label: str
    link: Optional[str] = None
    detail: Optional[str] = None
    #: For `day` and `my_day`: prep, shoot, travel, wrap, post, office.
    day_type: Optional[str] = None
    project_id: Optional[uuid.UUID] = None


def _project_days(db: Session, membership, start: date, end: date, project_id) -> list[Event]:
    query = (
        scoped(db.query(ProjectDay, Project.name), membership)
        .join(Project, Project.id == ProjectDay.project_id)
        .filter(
            ProjectDay.is_active.is_(True),
            ProjectDay.date >= start,
            ProjectDay.date <= end,
            ProjectDay.type != _NOT_A_WORKING_DAY,
            Project.status != "archived",
        )
    )
    if project_id is not None:
        query = query.filter(ProjectDay.project_id == project_id)
    seen: set[tuple] = set()
    out = []
    for day, name in query.order_by(ProjectDay.date, Project.name).all():
        key = (day.project_id, day.date, day.type)
        if key in seen:
            continue
        seen.add(key)
        out.append(Event(day.date, "day", name, f"/projects/{day.project_id}/calendar", None, day.type, day.project_id))
    return out


def _own_days(db: Session, membership, start: date, end: date, project_id) -> list[Event]:
    party = team_crew_service.linked_contact(db, membership.company_id, membership.user.id)
    if party is None or not party.is_crew:
        return []
    out = []
    for entry in team_crew_service.my_schedule(db, membership.company_id, party.id):
        if project_id is not None and entry.assignment.project_id != project_id:
            continue
        for day in entry.days:
            if start <= day.date <= end and day.day_type != _NOT_A_WORKING_DAY:
                out.append(
                    Event(day.date, "my_day", entry.project_name, f"/my/schedule", entry.role_name, day.day_type, entry.assignment.project_id)
                )
    return out


def _due(db: Session, membership, start: date, end: date, project_id, today: date) -> list[Event]:
    out: list[Event] = []

    def base(types):
        query = scoped(db.query(Document), membership).filter(Document.type.in_(types), Document.is_active.is_(True))
        if project_id is not None:
            query = query.filter(Document.project_id == project_id)
        return query

    if membership.can("invoices.view"):
        rows = base((inv.INVOICE,)).filter(Document.status != "draft", Document.due_date >= start, Document.due_date <= end).all()
        figures = inv.amounts_for(db, rows)
        for doc in rows:
            if inv.derived_status(doc, figures.get(doc.id), today) in ("paid", "cancelled"):
                continue
            customer = (doc.recipient or {}).get("name")
            out.append(Event(doc.due_date, "invoice_due", doc.number or "", f"/invoices/{doc.id}", customer, None, doc.project_id))
    if membership.can("quotes.view"):
        rows = (
            base((quotes.QUOTE,))
            .filter(
                Document.status.in_(("finalized", "sent")),
                Document.withdrawn_at.is_(None),
                Document.superseded_at.is_(None),
                Document.valid_until >= start,
                Document.valid_until <= end,
            )
            .all()
        )
        for doc in rows:
            customer = (doc.recipient or {}).get("name")
            out.append(Event(doc.valid_until, "quote_expires", doc.number or "", f"/quotes/{doc.id}", customer, None, doc.project_id))
    return out


def events(
    db: Session,
    membership,
    start: date,
    end: date,
    *,
    project_id: Optional[uuid.UUID] = None,
    days: bool = True,
    due: bool = True,
    today: Optional[date] = None,
) -> list[Event]:
    today = today or date.today()
    out: list[Event] = []
    if days:
        if membership.can("projects.edit"):
            out += _project_days(db, membership, start, end, project_id)
        else:
            out += _own_days(db, membership, start, end, project_id)
    if due:
        out += _due(db, membership, start, end, project_id, today)
    out.sort(key=lambda e: (e.date, e.kind, e.label))
    return out[:MAX_EVENTS]
