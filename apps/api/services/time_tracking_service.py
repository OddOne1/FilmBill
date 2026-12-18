"""Time tracker (TT1/TT2): hours from start and end, and what counts as overtime.

**TT2 (SCOPE D299):** overtime is no longer put on a draft quote from here. It is
calculated on an overtime sheet (`overtime_sheet_service`), approved, and only
then added to an invoice. What follows about quotes is the TT1 history: overtime
already quoted stays excluded from sheets.

**What is decided here, in one place** (SCOPE D286):

* Hours are `end - start - break`. An end at or before the start is a shift
  that ends after midnight (22:00 to 02:00 is 4 h). Nothing over 24 h, and a
  break that eats the whole shift is refused.
* The break is unpaid and typed per entry; a new entry takes the project's
  default break (0 unless the project sets one).
* Overtime is **per person per day**: the minutes beyond the project's base
  hours. A project that is `overtime_all_in` counts hours and has no overtime.
  The base hours of the project at the time of reading apply (nothing is
  frozen), because the entries are working material and not a document.
* Overtime is only ever charged through a **draft quote** on the stop the
  person's strip belongs to. Charged minutes are remembered on the entry
  (`quoted_overtime_minutes`), so offering twice never charges the same hour
  twice; a discarded or withdrawn quote releases its minutes again.
* The hourly price is a suggestion the person confirms in the window: the
  role's own hourly bill rate, else its day rate / base hours x the project's
  overtime factor, else nothing (the person types it).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from ..core.rounding import quantize_qty
from ..models.catalog import Item
from ..models.crew import OCCUPYING_STATUSES, CrewAssignment, CrewAssignmentDay
from ..models.activity import Notification, NotificationType
from ..models.company import CompanyMembership, CompanyRole
from ..models.document import Document
from ..models.overtime_sheet import OvertimeSheetLine
from ..models.party import Party
from ..models.project import Project, ProjectBlock, ProjectStop
from ..models.time_entry import TimeEntry
from ..models.user import User, UserStatus
from . import audit, item_names, overtime_rules

TIME_AUDITED: tuple[str, ...] = (
    "work_date", "start_time", "end_time", "break_minutes", "worked_minutes", "note", "assignment_id",
)
TIME_SAVED = "time_entry.saved"
TIME_REMOVED = "time_entry.removed"

MAX_MINUTES = 24 * 60


class TimeError(ValueError):
    """A refusal a person can act on. The router answers 422 (409 for a conflict)."""


class TimeConflict(TimeError):
    """The request is fine but the state refuses it. A 409."""


# ─── Arithmetic ─────────────────────────────────────────────────────────────


def worked_minutes(start: time, end: time, break_minutes: int) -> int:
    """Minutes worked. An end at or before the start ends after midnight."""
    if break_minutes < 0:
        raise TimeError("The break cannot be negative. Type 0 for no break.")
    first = start.hour * 60 + start.minute
    last = end.hour * 60 + end.minute
    if first == last:
        raise TimeError(
            "Start and end are the same time. Type when the day ended; "
            "an end before the start counts as after midnight."
        )
    span = last - first if last > first else last + MAX_MINUTES - first
    total = span - break_minutes
    if total <= 0:
        raise TimeError(f"The break ({break_minutes} min) is as long as the whole shift. Shorten the break or fix the times.")
    return total


def base_minutes(project: Project) -> int:
    return int((Decimal(project.base_hours) * 60).to_integral_value())


def overtime_minutes(project: Project, worked: int) -> int:
    """Minutes beyond the base hours; 0 on an all-in project."""
    if project.overtime_all_in:
        return 0
    return max(0, worked - base_minutes(project))


def hours(minutes: int) -> Decimal:
    """Minutes as hours, for a quote quantity (rounded by the one rounding module)."""
    return quantize_qty(Decimal(minutes) / Decimal(60))


def say_hours(minutes: int) -> str:
    return f"{minutes // 60}:{minutes % 60:02d} h"


# ─── What counts as already offered ─────────────────────────────────────────


def _released(entry: TimeEntry, quote: Optional[Document]) -> bool:
    """True when the quote this entry's overtime went into no longer holds it."""
    return quote is None or not quote.is_active or quote.withdrawn_at is not None


def quoted_now(entry: TimeEntry, quote: Optional[Document]) -> int:
    if entry.quote_id is None or _released(entry, quote):
        return 0
    return entry.quoted_overtime_minutes


def open_overtime(project: Project, entry: TimeEntry, quote: Optional[Document], on_sheet: bool = False) -> int:
    """Overtime not yet on a sheet (or a TT1 quote)."""
    if on_sheet:
        return 0
    return max(0, overtime_minutes(project, entry.worked_minutes) - quoted_now(entry, quote))


def sheets_of(db: Session, entries: Iterable[TimeEntry]) -> dict[uuid.UUID, uuid.UUID]:
    """entry id → the overtime sheet its overtime is on."""
    ids = [e.id for e in entries]
    if not ids:
        return {}
    rows = db.query(OvertimeSheetLine.time_entry_id, OvertimeSheetLine.sheet_id).filter(OvertimeSheetLine.time_entry_id.in_(ids)).all()
    return {entry_id: sheet_id for entry_id, sheet_id in rows}


def _quotes_of(db: Session, entries: Iterable[TimeEntry]) -> dict[uuid.UUID, Document]:
    ids = {e.quote_id for e in entries if e.quote_id is not None}
    if not ids:
        return {}
    return {d.id: d for d in db.query(Document).filter(Document.id.in_(ids)).all()}


# ─── Reading ────────────────────────────────────────────────────────────────


@dataclass
class Person:
    assignment: CrewAssignment
    party: Party
    role_name: Optional[str]
    block: ProjectBlock
    stop: Optional[ProjectStop]


def people(db: Session, membership, project: Project, assignment_ids: Optional[Iterable[uuid.UUID]] = None) -> dict[uuid.UUID, Person]:
    """Everybody who is scheduled or booked on this project (and, when asked, those named)."""
    language = membership.company.default_language
    query = (
        db.query(CrewAssignment, Party, ProjectBlock)
        .join(Party, Party.id == CrewAssignment.party_id)
        .join(ProjectBlock, ProjectBlock.id == CrewAssignment.block_id)
        .filter(CrewAssignment.company_id == membership.company_id, CrewAssignment.project_id == project.id)
    )
    if assignment_ids is not None:
        query = query.filter(CrewAssignment.id.in_(list(assignment_ids)))
    else:
        query = query.filter(CrewAssignment.status.in_(OCCUPYING_STATUSES), ProjectBlock.is_active.is_(True))
    rows = query.all()
    role_ids = {a.role_item_id for a, _, _ in rows if a.role_item_id}
    roles = {i.id: i for i in db.query(Item).filter(Item.id.in_(role_ids)).all()} if role_ids else {}
    stop_ids = {b.stop_id for _, _, b in rows if b.stop_id}
    stops = {s.id: s for s in db.query(ProjectStop).filter(ProjectStop.id.in_(stop_ids)).all()} if stop_ids else {}
    return {
        a.id: Person(
            assignment=a,
            party=p,
            role_name=item_names.item_name(roles[a.role_item_id], language) if a.role_item_id in roles else None,
            block=b,
            stop=stops.get(b.stop_id) if b.stop_id else None,
        )
        for a, p, b in rows
    }


@dataclass
class DayRow:
    person: Person
    planned_call: Optional[time]
    planned_wrap: Optional[time]
    entry: Optional[TimeEntry]
    sheet_id: Optional[uuid.UUID] = None


def day_rows(db: Session, membership, project: Project, day: date) -> tuple[list[DayRow], dict[uuid.UUID, Document]]:
    """Everybody planned on `day` (an active assignment day) plus anybody who already has an entry for it."""
    from ..models.project import ProjectDay

    planned = (
        db.query(CrewAssignmentDay, ProjectDay)
        .join(CrewAssignment, CrewAssignment.id == CrewAssignmentDay.assignment_id)
        .outerjoin(
            ProjectDay,
            (ProjectDay.block_id == CrewAssignment.block_id)
            & (ProjectDay.date == CrewAssignmentDay.date)
            & (ProjectDay.is_active.is_(True)),
        )
        .filter(
            CrewAssignment.company_id == membership.company_id,
            CrewAssignment.project_id == project.id,
            CrewAssignment.status.in_(OCCUPYING_STATUSES),
            CrewAssignmentDay.date == day,
            CrewAssignmentDay.is_active.is_(True),
        )
        .all()
    )
    entries = {
        e.assignment_id: e
        for e in db.query(TimeEntry).filter(
            TimeEntry.company_id == membership.company_id, TimeEntry.project_id == project.id, TimeEntry.work_date == day
        )
    }
    wanted = {cad.assignment_id for cad, _ in planned} | set(entries)
    found = people(db, membership, project, wanted)
    plan = {cad.assignment_id: (cad, pd) for cad, pd in planned}
    out = []
    for aid, person in found.items():
        cad, pd = plan.get(aid, (None, None))
        call = (cad.call_time if cad and cad.call_time else None) or (pd.call_time if pd and pd.call_time else None) or person.block.default_call_time
        wrap = (cad.wrap_time if cad and cad.wrap_time else None) or (pd.wrap_time if pd and pd.wrap_time else None) or person.block.default_wrap_time
        out.append(DayRow(person=person, planned_call=call, planned_wrap=wrap, entry=entries.get(aid)))
    out.sort(key=lambda r: (r.person.party.name or "").casefold())
    on_sheets = sheets_of(db, entries.values())
    for row in out:
        row.sheet_id = on_sheets.get(row.entry.id) if row.entry else None
    return out, _quotes_of(db, entries.values())


@dataclass
class SummaryRow:
    person: Person
    days: int = 0
    worked: int = 0
    overtime: int = 0
    open_overtime: int = 0


def summary(
    db: Session, membership, project: Project, date_from: Optional[date], date_to: Optional[date]
) -> list[SummaryRow]:
    query = db.query(TimeEntry).filter(TimeEntry.company_id == membership.company_id, TimeEntry.project_id == project.id)
    if date_from is not None:
        query = query.filter(TimeEntry.work_date >= date_from)
    if date_to is not None:
        query = query.filter(TimeEntry.work_date <= date_to)
    entries = query.all()
    quotes = _quotes_of(db, entries)
    on_sheets = sheets_of(db, entries)
    found = people(db, membership, project, {e.assignment_id for e in entries})
    rows: dict[uuid.UUID, SummaryRow] = {}
    for e in entries:
        row = rows.setdefault(e.assignment_id, SummaryRow(person=found[e.assignment_id]))
        row.days += 1
        row.worked += e.worked_minutes
        row.overtime += overtime_minutes(project, e.worked_minutes)
        row.open_overtime += open_overtime(project, e, quotes.get(e.quote_id), e.id in on_sheets)
    return sorted(rows.values(), key=lambda r: ((r.person.party.name or "").casefold(), r.person.block.start_date))


# ─── Writing ────────────────────────────────────────────────────────────────


def _snapshot(entry: TimeEntry) -> dict:
    return audit.snapshot(entry, TIME_AUDITED)


def save_entry(
    db: Session,
    membership,
    project: Project,
    *,
    assignment_id: uuid.UUID,
    work_date: date,
    start: time,
    end: time,
    break_minutes: Optional[int],
    note: Optional[str],
    actor: audit.Actor,
) -> TimeEntry:
    """Create or replace the one entry of this person on this day."""
    if not project.time_tracking:
        raise TimeError("Time tracking is switched off for this project. Switch it on under Settings to record hours.")
    found = people(db, membership, project, [assignment_id])
    person = found.get(assignment_id)
    if person is None:
        raise LookupError("assignment")
    if person.assignment.status not in OCCUPYING_STATUSES:
        raise TimeError(f"{person.party.name} is no longer scheduled on this project. Time can only be recorded for people who are.")
    block = person.block
    if not block.is_active or not (block.start_date <= work_date <= block.end_date):
        raise TimeError(
            f"{person.party.name} is on {block.label or 'this strip'} from {block.start_date.isoformat()} to "
            f"{block.end_date.isoformat()}. {work_date.isoformat()} is outside it; change the booking first."
        )
    note = (note or "").strip() or None
    if note and len(note) > 500:
        raise TimeError(f"The note is {len(note)} characters long; the limit is 500. Shorten it.")
    existing = (
        db.query(TimeEntry)
        .filter(TimeEntry.assignment_id == assignment_id, TimeEntry.work_date == work_date)
        .with_for_update()
        .first()
    )
    if existing is not None and sheets_of(db, [existing]):
        raise TimeConflict(
            f"{person.party.name}'s overtime on {work_date.isoformat()} is on an overtime sheet. "
            "Discard the draft sheet, or reopen the sheet, before you change this day."
        )
    brk = break_minutes if break_minutes is not None else (existing.break_minutes if existing else project.default_break_minutes)
    minutes = worked_minutes(start, end, brk)
    if existing is None:
        entry = TimeEntry(
            company_id=membership.company_id, project_id=project.id, assignment_id=assignment_id,
            work_date=work_date, start_time=start, end_time=end, break_minutes=brk, worked_minutes=minutes,
            note=note, created_by=actor.user_id,
        )
        db.add(entry)
        db.flush()
        audit.record(db, actor, entry, TIME_SAVED, None, _snapshot(entry), fields=TIME_AUDITED, company_id=entry.company_id)
        warn_long_day(db, membership, project, person, entry, previous=0)
        return entry
    previous = existing.worked_minutes
    before = _snapshot(existing)
    existing.start_time, existing.end_time, existing.break_minutes = start, end, brk
    existing.worked_minutes, existing.note = minutes, note
    db.flush()
    after = _snapshot(existing)
    if before != after:
        audit.record(db, actor, existing, TIME_SAVED, before, after, fields=TIME_AUDITED, company_id=existing.company_id)
        warn_long_day(db, membership, project, person, existing, previous=previous)
    return existing


def daily_limit(membership) -> int:
    """The legal daily limit in minutes for the company's country (12 h when no rules exist for it)."""
    rules = overtime_rules.rules_for_country(membership.company.address_country)
    return rules.max_daily_minutes if rules else 12 * 60


def warn_long_day(db: Session, membership, project: Project, person: Person, entry: TimeEntry, *, previous: int) -> int:
    """Tell the people who run the project when a recorded day goes above the legal limit.

    **A notice, never a block** (Mathias, 2026-12-18): the hours are kept and can
    still be charged. Sent once when a day crosses the limit, not on every save
    of a day that was already over it. Returns how many notices were made.
    """
    limit = daily_limit(membership)
    if entry.worked_minutes <= limit or previous > limit:
        return 0
    german = membership.company.default_language == "de"
    day = entry.work_date.strftime("%d.%m.") if german else entry.work_date.strftime("%d %b")
    name, hours_text, limit_text = person.party.name or "", say_hours(entry.worked_minutes), say_hours(limit)
    if german:
        title = f"{name}: mehr als {limit // 60} Stunden an einem Tag"
        body = f"Für {name} sind am {day} {hours_text} erfasst (Projekt {project.name}). Das liegt über der gesetzlichen Grenze von {limit_text}. Die Stunden bleiben erfasst und können verrechnet werden."
    else:
        title = f"{name}: more than {limit // 60} hours in one day"
        body = f"{name} is recorded with {hours_text} on {day} (project {project.name}). That is above the legal limit of {limit_text}. The hours stay recorded and can still be charged."
    rows = (
        db.query(User, CompanyMembership)
        .join(CompanyMembership, CompanyMembership.user_id == User.id)
        .filter(
            CompanyMembership.company_id == membership.company_id,
            CompanyMembership.revoked_at.is_(None),
            CompanyMembership.role.in_((CompanyRole.owner, CompanyRole.admin, CompanyRole.producer)),
        )
        .all()
    )
    made, seen = 0, set()
    for user, member in rows:
        if user.id in seen or not member.is_active() or user.deleted_at is not None or user.status == UserStatus.deactivated:
            continue
        seen.add(user.id)
        db.add(Notification(
            user_id=user.id, type=NotificationType.project, title=title[:255], body=body[:2000],
            link=f"/projects/{project.id}?tab=time", read=False,
        ))
        made += 1
    db.flush()
    return made


def remove_entry(db: Session, entry: TimeEntry, *, actor: audit.Actor) -> None:
    if sheets_of(db, [entry]):
        raise TimeConflict(
            "This day's overtime is on an overtime sheet. Discard the draft sheet, or reopen the sheet, then clear the day."
        )
    quote = db.get(Document, entry.quote_id) if entry.quote_id else None
    if quoted_now(entry, quote):
        raise TimeConflict(
            f"This day's overtime is already in the draft quote {quote.title or 'for overtime'}. "
            "Take it off that quote first (remove its line, or discard the quote), then clear the day."
        )
    before = _snapshot(entry)
    db.delete(entry)
    db.flush()
    audit.record(db, actor, entry, TIME_REMOVED, before, None, fields=TIME_AUDITED, company_id=entry.company_id)
