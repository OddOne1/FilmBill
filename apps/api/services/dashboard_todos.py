"""The to-dos on the dashboard: things that need a person, worked out from
what is already stored (DASH2).

**Derived, never stored.** There is no task table behind this. Every call
looks at the documents and bookings of the company and says what is overdue,
about to expire, unanswered, forgotten in draft, or unconfirmed. So it is
always right, it empties itself when the cause is fixed, and it cannot be
ticked off by hand (manual tasks, SCOPE §11.2, are a separate thing and not
built).

**Every kind carries the permission that lets a person see its subject.**
Somebody who may not see invoices never learns that one is overdue; a
crew member, who holds none of these, sees an empty list.

**The sentence is the screen's.** An item is a kind and the facts (a number,
a name, a count of days); the page writes the sentence in the person's
display language. Names and numbers are data and are not translated.

**Hide for a week.** A person can hide one item for seven days
(`dashboard_snoozes`); it comes back by itself, or at once with *Show hidden
again*. The key is `kind:entity-id`, so the same invoice is a different item
once it is a different kind (overdue instead of due soon).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models.crew import ASSIGNMENT_DECLINED, ASSIGNMENT_SCHEDULED, CrewAssignment, CrewAssignmentDay
from ..models.dashboard import DashboardSnooze
from ..models.document import Document
from ..models.party import Party
from ..models.project import Project
from . import invoice_service as inv
from . import quote_service as quotes
from .permissions import scoped

#: Thresholds, in one place. A day count is a calendar count.
DUE_SOON_DAYS = 7
QUOTE_EXPIRING_DAYS = 3
QUOTE_UNANSWERED_DAYS = 7
DRAFT_STALE_DAYS = 7
CREW_SCHEDULED_DAYS = 14
CREW_DECLINED_DAYS = 21
SNOOZE_DAYS = 7
MAX_ITEMS = 50

#: Most urgent first.
KINDS: dict[str, tuple[str, int]] = {
    # kind: (permission that shows it, base urgency)
    "invoice_overdue": ("invoices.view", 100),
    "crew_declined": ("projects.edit", 80),
    "quote_expiring": ("quotes.view", 70),
    "invoice_due_soon": ("invoices.view", 60),
    "crew_unconfirmed": ("projects.edit", 50),
    "quote_unanswered": ("quotes.view", 40),
    "draft_stale": ("quotes.view", 20),  # the permission of its own document type is checked too
}
_DRAFT_PERMISSION = {"quote": "quotes.view", "invoice": "invoices.view", "credit_note": "invoices.view"}


@dataclass
class Item:
    kind: str
    entity_id: uuid.UUID
    link: str
    subject: Optional[str] = None
    detail: Optional[str] = None
    #: Days overdue, until it is due or expires, since it was sent, since it
    #: was last touched, or until the first day: the number the sentence needs.
    days: Optional[int] = None
    project_id: Optional[uuid.UUID] = None
    project_name: Optional[str] = None
    urgency: int = 0
    #: Which document type a draft is, so the sentence can name it.
    doc_type: Optional[str] = None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.entity_id}"


@dataclass
class Todos:
    items: list[Item] = field(default_factory=list)
    hidden: int = 0


def _today() -> date:
    return date.today()


def _customer(doc: Document) -> Optional[str]:
    return (doc.recipient or {}).get("name")


def _document_items(db: Session, membership, project_id: Optional[uuid.UUID], today: date) -> list[Item]:
    out: list[Item] = []
    now = datetime.now(timezone.utc)
    can_invoices = membership.can("invoices.view")
    can_quotes = membership.can("quotes.view")

    def base(types):
        query = scoped(db.query(Document), membership).filter(Document.type.in_(types), Document.is_active.is_(True))
        if project_id is not None:
            query = query.filter(Document.project_id == project_id)
        return query

    if can_invoices:
        horizon = today + timedelta(days=DUE_SOON_DAYS)
        candidates = (
            base((inv.INVOICE,))
            .filter(Document.status != "draft", Document.due_date.isnot(None), Document.due_date <= horizon)
            .all()
        )
        figures = inv.amounts_for(db, candidates)
        for doc in candidates:
            state = inv.derived_status(doc, figures.get(doc.id), today)
            if state == "overdue":
                days = (today - doc.due_date).days
                out.append(Item("invoice_overdue", doc.id, f"/invoices/{doc.id}", doc.number, _customer(doc), days, doc.project_id,
                                urgency=KINDS["invoice_overdue"][1] + min(days, 60)))
            elif state in ("finalized", "sent", "partially_paid"):
                days = (doc.due_date - today).days
                out.append(Item("invoice_due_soon", doc.id, f"/invoices/{doc.id}", doc.number, _customer(doc), days, doc.project_id,
                                urgency=KINDS["invoice_due_soon"][1] - days))

    if can_quotes:
        open_quotes = (
            base((quotes.QUOTE,))
            .filter(Document.status.in_(("finalized", "sent")), Document.withdrawn_at.is_(None), Document.superseded_at.is_(None))
            .all()
        )
        for doc in open_quotes:
            expiring = doc.valid_until is not None and today <= doc.valid_until <= today + timedelta(days=QUOTE_EXPIRING_DAYS)
            if expiring:
                days = (doc.valid_until - today).days
                out.append(Item("quote_expiring", doc.id, f"/quotes/{doc.id}", doc.number, _customer(doc), days, doc.project_id,
                                urgency=KINDS["quote_expiring"][1] - days))
            elif doc.status == "sent" and doc.sent_at is not None and doc.sent_at <= now - timedelta(days=QUOTE_UNANSWERED_DAYS):
                days = (now - doc.sent_at).days
                out.append(Item("quote_unanswered", doc.id, f"/quotes/{doc.id}", doc.number, _customer(doc), days, doc.project_id,
                                urgency=KINDS["quote_unanswered"][1] + min(days, 30)))

    allowed_drafts = tuple(t for t, p in _DRAFT_PERMISSION.items() if membership.can(p))
    if allowed_drafts:
        stale = (
            base(allowed_drafts)
            .filter(Document.status == "draft", Document.updated_at <= now - timedelta(days=DRAFT_STALE_DAYS))
            .all()
        )
        for doc in stale:
            link = {"quote": "quotes", "invoice": "invoices", "credit_note": "credit-notes"}[doc.type]
            days = (now - doc.updated_at).days
            out.append(Item("draft_stale", doc.id, f"/{link}/{doc.id}", doc.title or _customer(doc), _customer(doc), days, doc.project_id,
                            urgency=KINDS["draft_stale"][1] + min(days, 30), doc_type=doc.type))
    return out


def _crew_items(db: Session, membership, project_id: Optional[uuid.UUID], today: date) -> list[Item]:
    # Confirming crew is the planner's job: staff may open a project but do
    # not plan it, and see only their own schedule (My schedule).
    if not membership.can("projects.edit"):
        return []
    first_day = func.min(CrewAssignmentDay.date)
    query = (
        scoped(db.query(CrewAssignment, first_day), membership)
        .join(CrewAssignmentDay, CrewAssignmentDay.assignment_id == CrewAssignment.id)
        .filter(
            CrewAssignmentDay.is_active.is_(True),
            CrewAssignment.status.in_((ASSIGNMENT_SCHEDULED, ASSIGNMENT_DECLINED)),
        )
        .group_by(CrewAssignment.id)
    )
    if project_id is not None:
        query = query.filter(CrewAssignment.project_id == project_id)
    out: list[Item] = []
    for row, first in query.all():
        days = (first - today).days
        declined = row.status == ASSIGNMENT_DECLINED
        if days < 0 or days > (CREW_DECLINED_DAYS if declined else CREW_SCHEDULED_DAYS):
            continue
        kind = "crew_declined" if declined else "crew_unconfirmed"
        out.append(Item(kind, row.id, f"/projects/{row.project_id}", None, None, days, row.project_id,
                        urgency=KINDS[kind][1] - days))
        out[-1].subject = str(row.party_id)  # replaced by the person's name below
    return out


def _names(db: Session, membership, items: list[Item]) -> None:
    """Fill in project names and crew names with two queries."""
    project_ids = {i.project_id for i in items if i.project_id}
    names = {
        p.id: p.name
        for p in scoped(db.query(Project), membership).filter(Project.id.in_(project_ids))
    } if project_ids else {}
    people_ids = {uuid.UUID(i.subject) for i in items if i.kind.startswith("crew_")}
    people = {
        p.id: p.name
        for p in scoped(db.query(Party), membership).filter(Party.id.in_(people_ids))
    } if people_ids else {}
    for item in items:
        item.project_name = names.get(item.project_id)
        if item.kind.startswith("crew_"):
            item.subject = people.get(uuid.UUID(item.subject))
            item.detail = item.project_name


def todos(db: Session, membership, *, project_id: Optional[uuid.UUID] = None, today: Optional[date] = None) -> Todos:
    """What needs this person, most urgent first, without what they hid."""
    today = today or _today()
    items = _document_items(db, membership, project_id, today) + _crew_items(db, membership, project_id, today)
    hidden_keys = {
        row.item_key
        for row in scoped(db.query(DashboardSnooze), membership).filter(
            DashboardSnooze.user_id == membership.user.id, DashboardSnooze.until >= today
        )
    }
    shown = [i for i in items if i.key not in hidden_keys]
    shown.sort(key=lambda i: (-i.urgency, i.kind, str(i.entity_id)))
    shown = shown[:MAX_ITEMS]
    _names(db, membership, shown)
    return Todos(items=shown, hidden=len(items) - len([i for i in items if i.key not in hidden_keys]))


def hide(db: Session, membership, key: str, today: Optional[date] = None) -> None:
    """Hide one item for a week. Old rows are cleared on the way."""
    today = today or _today()
    scoped(db.query(DashboardSnooze), membership).filter(
        DashboardSnooze.user_id == membership.user.id, DashboardSnooze.until < today
    ).delete(synchronize_session=False)
    row = (
        scoped(db.query(DashboardSnooze), membership)
        .filter(DashboardSnooze.user_id == membership.user.id, DashboardSnooze.item_key == key)
        .first()
    )
    until = today + timedelta(days=SNOOZE_DAYS)
    if row is None:
        db.add(DashboardSnooze(id=uuid.uuid4(), company_id=membership.company_id, user_id=membership.user.id, item_key=key, until=until))
    else:
        row.until = until


def show_hidden_again(db: Session, membership) -> None:
    scoped(db.query(DashboardSnooze), membership).filter(DashboardSnooze.user_id == membership.user.id).delete(
        synchronize_session=False
    )
