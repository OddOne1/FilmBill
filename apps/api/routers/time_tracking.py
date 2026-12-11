"""Time tracker (TT1): what each crew member worked, per day, and the overtime quote.

**Who may do what.** Reading needs `projects.view` and `parties.view` (staff see
no crew names, D111, so they see no times either). Writing an entry needs
`projects.edit` and `parties.view`. Everything that touches overtime prices
(`/time/overtime`) also needs `quotes.view`, and creating the quote needs
`quotes.edit`. A missing permission is a 404, like everywhere.

**No DELETE route.** `POST .../entries/{id}/remove` clears a day.

**Overtime is only ever a draft quote.** Nothing here creates or touches an
invoice.
"""

import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..models.project import Project
from ..models.time_entry import TimeEntry
from ..schemas.time_tracking import (
    OvertimeDay,
    OvertimeGroupResponse,
    OvertimeOpen,
    OvertimePersonResponse,
    OvertimeQuoteRequest,
    OvertimeQuoteResponse,
    TimeDay,
    TimeDayRow,
    TimeEntryResponse,
    TimeEntryWrite,
    TimePerson,
    TimeSummary,
    TimeSummaryRow,
)
from ..services import audit, time_tracking_service as service
from ..services.permissions import scoped
from .projects import _project_or_404

router = APIRouter(tags=["projects"])

MAX_RANGE_DAYS = 400


def _not_found():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def can_view(membership: Membership = Depends(require("projects.view"))) -> Membership:
    if not membership.can("parties.view"):
        _not_found()
    return membership


def can_change(membership: Membership = Depends(require("projects.edit"))) -> Membership:
    if not membership.can("parties.view"):
        _not_found()
    return membership


def can_see_overtime(membership: Membership = Depends(can_view)) -> Membership:
    if not membership.can("quotes.view"):
        _not_found()
    return membership


def can_quote_overtime(membership: Membership = Depends(can_change)) -> Membership:
    if not membership.can("quotes.edit") or not membership.can("quotes.view"):
        _not_found()
    return membership


def _refuse(error: Exception):
    code = status.HTTP_409_CONFLICT if isinstance(error, service.TimeConflict) else status.HTTP_422_UNPROCESSABLE_ENTITY
    raise HTTPException(status_code=code, detail=str(error)) from None


def _person(p: service.Person) -> TimePerson:
    return TimePerson(
        assignment_id=p.assignment.id,
        party_id=p.party.id,
        name=p.party.name,
        role_name=p.role_name,
        strip_name=p.block.label,
        stop_id=p.stop.id if p.stop else None,
        stop_name=p.stop.name if p.stop else None,
    )


def _entry(project: Project, entry: TimeEntry, quote) -> TimeEntryResponse:
    return TimeEntryResponse(
        id=entry.id,
        assignment_id=entry.assignment_id,
        work_date=entry.work_date,
        start_time=entry.start_time,
        end_time=entry.end_time,
        break_minutes=entry.break_minutes,
        worked_minutes=entry.worked_minutes,
        overtime_minutes=service.overtime_minutes(project, entry.worked_minutes),
        open_overtime_minutes=service.open_overtime(project, entry, quote),
        note=entry.note,
    )


def _entry_or_404(db: Session, membership: Membership, project: Project, entry_id: uuid.UUID) -> TimeEntry:
    row = (
        scoped(db.query(TimeEntry), membership)
        .filter(TimeEntry.id == entry_id, TimeEntry.project_id == project.id)
        .first()
    )
    if row is None:
        _not_found()
    return row


@router.get("/projects/{project_id}/time/day", response_model=TimeDay)
def read_day(
    project_id: uuid.UUID,
    day: date = Query(alias="date"),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    project = _project_or_404(db, membership, project_id)
    rows, quotes = service.day_rows(db, membership, project, day)
    return TimeDay(
        date=day,
        base_hours=project.base_hours,
        overtime_all_in=project.overtime_all_in,
        default_break_minutes=project.default_break_minutes,
        rows=[
            TimeDayRow(
                person=_person(r.person),
                planned_call=r.planned_call,
                planned_wrap=r.planned_wrap,
                entry=_entry(project, r.entry, quotes.get(r.entry.quote_id)) if r.entry else None,
            )
            for r in rows
        ],
    )


@router.get("/projects/{project_id}/time/summary", response_model=TimeSummary)
def read_summary(
    project_id: uuid.UUID,
    date_from: Optional[date] = Query(default=None, alias="from"),
    date_to: Optional[date] = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    project = _project_or_404(db, membership, project_id)
    if date_from and date_to:
        if date_to < date_from:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The end of the range is before its start. Swap the two dates.",
            )
        if (date_to - date_from).days > MAX_RANGE_DAYS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"The range is longer than {MAX_RANGE_DAYS} days. Choose a shorter one.",
            )
    rows = service.summary(db, membership, project, date_from, date_to)
    return TimeSummary(
        base_hours=project.base_hours,
        overtime_all_in=project.overtime_all_in,
        rows=[
            TimeSummaryRow(
                person=_person(r.person), days=r.days, worked_minutes=r.worked,
                overtime_minutes=r.overtime, open_overtime_minutes=r.open_overtime,
            )
            for r in rows
        ],
    )


@router.put("/projects/{project_id}/time/entries", response_model=TimeEntryResponse)
def save_entry(
    project_id: uuid.UUID,
    body: TimeEntryWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    project = _project_or_404(db, membership, project_id)
    try:
        entry = service.save_entry(
            db, membership, project,
            assignment_id=body.assignment_id, work_date=body.work_date, start=body.start_time, end=body.end_time,
            break_minutes=body.break_minutes, note=body.note, actor=audit.actor_from(request, membership=membership),
        )
    except LookupError:
        db.rollback()
        _not_found()
    except service.TimeError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    db.refresh(entry)
    from ..models.document import Document

    return _entry(project, entry, db.get(Document, entry.quote_id) if entry.quote_id else None)


@router.post("/projects/{project_id}/time/entries/{entry_id}/remove", status_code=status.HTTP_204_NO_CONTENT)
def remove_entry(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    project = _project_or_404(db, membership, project_id)
    entry = _entry_or_404(db, membership, project, entry_id)
    try:
        service.remove_entry(db, entry, actor=audit.actor_from(request, membership=membership))
    except service.TimeError as error:
        db.rollback()
        _refuse(error)
    db.commit()


@router.get("/projects/{project_id}/time/overtime", response_model=OvertimeOpen)
def read_overtime(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_see_overtime),
):
    project = _project_or_404(db, membership, project_id)
    groups = service.open_groups(db, membership, project)
    return OvertimeOpen(
        base_hours=project.base_hours,
        overtime_factor=project.overtime_factor,
        groups=[
            OvertimeGroupResponse(
                stop_id=g.stop.id if g.stop else None,
                stop_name=g.stop.name if g.stop else None,
                customer_id=g.customer.id if g.customer else None,
                customer_name=g.customer.name if g.customer else None,
                people=[
                    OvertimePersonResponse(
                        person=_person(p.person),
                        minutes=p.minutes,
                        days=[OvertimeDay(date=d, minutes=m) for d, m in p.entries],
                        hourly_rate=p.hourly_rate,
                        rate_source=p.rate_source,
                    )
                    for p in g.people
                ],
            )
            for g in groups
        ],
    )


@router.post("/projects/{project_id}/time/overtime/quote", response_model=OvertimeQuoteResponse, status_code=status.HTTP_201_CREATED)
def quote_overtime(
    project_id: uuid.UUID,
    body: OvertimeQuoteRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_quote_overtime),
):
    """A DRAFT quote on the stop, one line per person. Never an invoice."""
    from ..models.project import ProjectStop

    project = _project_or_404(db, membership, project_id)
    if body.stop_id is not None:
        stop = (
            scoped(db.query(ProjectStop), membership)
            .filter(ProjectStop.id == body.stop_id, ProjectStop.project_id == project.id)
            .first()
        )
        if stop is None:
            _not_found()
    rates = {line.assignment_id: line.hourly_rate for line in body.lines}
    try:
        doc = service.quote_overtime(
            db, membership, project, stop_id=body.stop_id, rates=rates, title=body.title,
            actor=audit.actor_from(request, membership=membership),
        )
    except service.TimeError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    offered = db.query(TimeEntry).filter(TimeEntry.quote_id == doc.id).all()
    return OvertimeQuoteResponse(
        quote_id=doc.id,
        title=doc.title,
        people=len({e.assignment_id for e in offered}),
        minutes=sum(e.quoted_overtime_minutes for e in offered),
    )
