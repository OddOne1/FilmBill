"""Recurring invoices (D277).

An invoice that repeats every N months. On the schedule's `next_run` a daily
task makes a **draft** copy of the source invoice with its service period moved
on, and tells the person who set it up. **Nothing is ever finalized or sent by
the system**: finalizing assigns the gap-free number and is the legal act
(UStG §11), and what goes out should be looked at first.

* One schedule per source invoice, which must be a finalized, ordinary
  invoice (not one of a billing plan, which has its own milestones).
* A schedule runs at most once per day and **never catches up with several
  drafts**: a run that was missed for three months makes one draft, for the
  latest period due, and says that it skipped periods (`steps` > 1).
* A copy that cannot be made (the customer was archived, the person who set it
  up left the company) is recorded on the schedule in words and the person is
  told once; the schedule stays active and tries again tomorrow.
* All dates are data on the schedule; no country is known here (rule 7).
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from ..core.i18n import localised
from ..models.activity import Notification, NotificationType
from ..models.document import Document
from ..models.recurring import RecurringInvoice
from ..models.user import User
from . import audit, invoice_service as inv, quote_service as qs
from .permissions import active_membership_in

#: What a person can pick. The API takes any whole number from 1 to 24.
CHOICES = (1, 2, 3, 6, 12)


def add_months(day: date, months: int) -> date:
    """`day` moved by whole months. A date that is the last day of its month
    moves to the last day of the target month (28 Feb + 1 month = 31 Mar, the
    way a monthly service period end behaves); any other day keeps its number,
    clamped to the target month's length (31 Jan + 1 month = 28 Feb only if
    31 Jan was the last day, otherwise 30 Jan + 1 month = 28 Feb)."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    was_last = day.day == calendar.monthrange(day.year, day.month)[1]
    return date(year, month, last if was_last else min(day.day, last))


def _source(db: Session, membership, doc_id: uuid.UUID) -> Document:
    row = inv.get(db, membership, doc_id, inv.INVOICE)
    if row is None:
        raise LookupError("invoice")
    return row


@localised
def refusal(doc: Document) -> Optional[str]:
    """Why this invoice cannot repeat, or None."""
    if doc.type != inv.INVOICE:
        return "Only an invoice can repeat."
    if doc.status == "draft":
        return "This invoice is still a draft. Finalize it first; the repeating drafts are copies of a finalized invoice."
    if doc.billing_item_id is not None:
        return "This invoice belongs to a billing plan, which has its own milestones. Make a new invoice from it to repeat that."
    return None


def get_for(db: Session, membership, doc: Document) -> Optional[RecurringInvoice]:
    return (
        db.query(RecurringInvoice)
        .filter(RecurringInvoice.company_id == membership.company.id, RecurringInvoice.source_document_id == doc.id)
        .first()
    )


def _check(every_months: int, next_run: date, end_date: Optional[date], today: date) -> None:
    if not 1 <= every_months <= 24:
        raise qs.QuoteError("An invoice can repeat every 1 to 24 months.")
    if next_run < today:
        raise qs.QuoteError("The next draft cannot be in the past. Choose today or a later date.")
    if end_date is not None and end_date < next_run:
        raise qs.QuoteError("The end date is before the first draft. Choose a later end date or leave it empty.")


def create(
    db: Session, membership, doc: Document, *, every_months: int, first_run: date, end_date: Optional[date],
    actor: audit.Actor, today: Optional[date] = None,
) -> RecurringInvoice:
    today = today or date.today()
    why = refusal(doc)
    if why:
        raise qs.QuoteConflict(why)
    if get_for(db, membership, doc) is not None:
        raise qs.QuoteConflict("This invoice already repeats. Change or stop its schedule under Invoices → Repeating.")
    _check(every_months, first_run, end_date, today)
    row = RecurringInvoice(
        company_id=doc.company_id, source_document_id=doc.id, created_by=actor.user_id, every_months=every_months,
        next_run=first_run, end_date=end_date, is_active=True,
    )
    db.add(row)
    db.flush()
    audit.record(
        db, actor, row, "recurring_invoice.created", None,
        {"source": doc.number, "every_months": every_months, "next_run": first_run.isoformat(), "end_date": end_date.isoformat() if end_date else None},
    )
    return row


def update(
    db: Session, row: RecurringInvoice, *, every_months: int, next_run: date, end_date: Optional[date], is_active: bool,
    actor: audit.Actor, today: Optional[date] = None,
) -> RecurringInvoice:
    today = today or date.today()
    # A paused schedule may keep an old date; it is checked when it is switched on again.
    if is_active:
        _check(every_months, next_run, end_date, today)
    elif not 1 <= every_months <= 24:
        raise qs.QuoteError("An invoice can repeat every 1 to 24 months.")
    before = {"every_months": row.every_months, "next_run": row.next_run.isoformat(), "end_date": row.end_date.isoformat() if row.end_date else None, "is_active": row.is_active}
    row.every_months, row.next_run, row.end_date, row.is_active = every_months, next_run, end_date, is_active
    if is_active:
        row.last_error = None
    db.flush()
    after = {"every_months": every_months, "next_run": next_run.isoformat(), "end_date": end_date.isoformat() if end_date else None, "is_active": is_active}
    audit.record(db, actor, row, "recurring_invoice.changed", before, after)
    return row


def shifted_period(source: Document, months: int) -> tuple[Optional[date], Optional[date]]:
    start, end = source.service_period_start, source.service_period_end
    return (add_months(start, months) if start else None, add_months(end, months) if end else None)


def run_one(db: Session, row: RecurringInvoice, *, today: date) -> Optional[Document]:
    """Make one draft for a due schedule and move it on. Raises on a refusal;
    the caller records it. No commit."""
    source = db.get(Document, row.source_document_id)
    user = db.get(User, row.created_by) if row.created_by else None
    if source is None or source.company_id != row.company_id:
        raise qs.QuoteConflict("The invoice this schedule repeats could not be found.")
    membership = _membership(db, user, row.company_id)
    if membership is None:
        raise qs.QuoteConflict(
            "The person who set up this schedule is no longer in the company, so no draft was made. "
            "Open the schedule and set it up again."
        )
    steps = 0
    when = row.next_run
    while when <= today:
        steps += 1
        when = add_months(when, row.every_months)
    actor = audit.Actor(user_id=user.id, company_id=row.company_id)
    draft = inv.copy_invoice(db, membership, source, actor=actor)
    shift = row.period_shift_months + row.every_months * steps
    draft.service_period_start, draft.service_period_end = shifted_period(source, shift)
    row.period_shift_months = shift
    row.runs += 1
    row.last_run_on = today
    row.last_document_id = draft.id
    row.last_error = None
    row.next_run = when
    if row.end_date is not None and when > row.end_date:
        row.is_active = False
    db.flush()
    audit.record(
        db, actor, row, "recurring_invoice.ran", None,
        {"draft": str(draft.id), "steps": steps, "next_run": when.isoformat(), "active": row.is_active},
    )
    skipped = steps - 1
    body = f"A draft invoice was made from {source.number}. Review it, then finalize and send it."
    if skipped:
        body += f" {skipped} earlier period(s) were skipped because the run was late; the draft is for the latest period."
    if not row.is_active:
        body += " This was the last one: the schedule has reached its end date."
    db.add(
        Notification(
            user_id=user.id, type=NotificationType.document, title=f"Draft invoice made from {source.number}",
            body=body, link=f"/invoices/{draft.id}", read=False,
        )
    )
    db.flush()
    return draft


def _membership(db: Session, user: Optional[User], company_id):
    if user is None:
        return None
    record = active_membership_in(db, user, company_id)
    if record is None:
        return None
    from ..middleware.company import Membership
    from ..models.company import Company

    company = db.get(Company, company_id)
    return Membership(user=user, company=company, record=record) if company is not None else None


def run_due(db: Session, *, today: Optional[date] = None) -> dict:
    """Run every active schedule whose time has come. Each in its own
    savepoint, so one refusal never stops the others. Commits per schedule."""
    today = today or date.today()
    ids = [
        r.id
        for r in db.query(RecurringInvoice.id)
        .filter(RecurringInvoice.is_active.is_(True), RecurringInvoice.next_run <= today)
        .all()
    ]
    made, failed = 0, 0
    for row_id in ids:
        row = (
            db.query(RecurringInvoice)
            .filter(RecurringInvoice.id == row_id, RecurringInvoice.is_active.is_(True), RecurringInvoice.next_run <= today)
            .with_for_update(skip_locked=True)
            .first()
        )
        if row is None:  # another run took it, or it was paused meanwhile
            continue
        try:
            with db.begin_nested():
                run_one(db, row, today=today)
            db.commit()
            made += 1
        except (qs.QuoteError, qs.QuoteConflict, LookupError) as error:
            db.rollback()
            row = db.get(RecurringInvoice, row_id)
            first_time = row.last_error != str(error)
            row.last_error = str(error)[:1000]
            if first_time and row.created_by:
                db.add(
                    Notification(
                        user_id=row.created_by, type=NotificationType.document,
                        title="A repeating invoice could not be made", body=str(error)[:1000], link="/invoices", read=False,
                    )
                )
            db.commit()
            failed += 1
    return {"due": len(ids), "made": made, "failed": failed}
