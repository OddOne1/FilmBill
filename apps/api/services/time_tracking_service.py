"""Time tracker (TT1): hours from start and end, overtime, and the overtime quote.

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
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from ..core.rounding import quantize_amount, quantize_qty
from ..models.catalog import RATE_BILL, Item
from ..models.crew import OCCUPYING_STATUSES, CrewAssignment, CrewAssignmentDay
from ..models.document import Document
from ..models.party import Party
from ..models.project import Project, ProjectBlock, ProjectStop
from ..models.time_entry import TimeEntry
from . import audit, item_names, quote_service
from .budget_service import rate_for

TIME_AUDITED: tuple[str, ...] = (
    "work_date", "start_time", "end_time", "break_minutes", "worked_minutes", "note", "assignment_id",
)
TIME_SAVED = "time_entry.saved"
TIME_REMOVED = "time_entry.removed"
OVERTIME_QUOTED = "time_entry.overtime_quoted"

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


def open_overtime(project: Project, entry: TimeEntry, quote: Optional[Document]) -> int:
    return max(0, overtime_minutes(project, entry.worked_minutes) - quoted_now(entry, quote))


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
    found = people(db, membership, project, {e.assignment_id for e in entries})
    rows: dict[uuid.UUID, SummaryRow] = {}
    for e in entries:
        row = rows.setdefault(e.assignment_id, SummaryRow(person=found[e.assignment_id]))
        row.days += 1
        row.worked += e.worked_minutes
        row.overtime += overtime_minutes(project, e.worked_minutes)
        row.open_overtime += open_overtime(project, e, quotes.get(e.quote_id))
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
        return entry
    before = _snapshot(existing)
    existing.start_time, existing.end_time, existing.break_minutes = start, end, brk
    existing.worked_minutes, existing.note = minutes, note
    db.flush()
    after = _snapshot(existing)
    if before != after:
        audit.record(db, actor, existing, TIME_SAVED, before, after, fields=TIME_AUDITED, company_id=existing.company_id)
    return existing


def remove_entry(db: Session, entry: TimeEntry, *, actor: audit.Actor) -> None:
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


# ─── Overtime to a quote ────────────────────────────────────────────────────


@dataclass
class OvertimePerson:
    person: Person
    minutes: int = 0
    entries: list[tuple[date, int]] = field(default_factory=list)
    hourly_rate: Optional[Decimal] = None
    #: `hour` = the role's own hourly rate; `day` = derived from its day rate; None = nothing to suggest.
    rate_source: Optional[str] = None


@dataclass
class OvertimeGroup:
    stop: Optional[ProjectStop]
    customer: Optional[Party]
    people: list[OvertimePerson]


def suggested_rate(db: Session, project: Project, item: Optional[Item]) -> tuple[Optional[Decimal], Optional[str]]:
    if item is None:
        return None, None
    hourly = rate_for(db, item, rate_type=RATE_BILL, period_unit="hour")
    if hourly:
        return quantize_amount(Decimal(hourly)), "hour"
    daily = rate_for(db, item, rate_type=RATE_BILL, period_unit="day")
    if daily and Decimal(project.base_hours) > 0:
        return quantize_amount(Decimal(daily) / Decimal(project.base_hours) * Decimal(project.overtime_factor)), "day"
    return None, None


def customer_for(db: Session, project: Project, stop: Optional[ProjectStop]) -> Optional[Party]:
    party_id = (stop.client_party_id if stop is not None and stop.client_party_id else None) or project.client_party_id
    return db.get(Party, party_id) if party_id else None


def open_groups(db: Session, membership, project: Project) -> list[OvertimeGroup]:
    entries = db.query(TimeEntry).filter(TimeEntry.company_id == membership.company_id, TimeEntry.project_id == project.id).order_by(TimeEntry.work_date).all()
    quotes = _quotes_of(db, entries)
    found = people(db, membership, project, {e.assignment_id for e in entries})
    role_ids = {p.assignment.role_item_id for p in found.values() if p.assignment.role_item_id}
    items = {i.id: i for i in db.query(Item).filter(Item.id.in_(role_ids)).all()} if role_ids else {}
    by_person: dict[uuid.UUID, OvertimePerson] = {}
    for e in entries:
        minutes = open_overtime(project, e, quotes.get(e.quote_id))
        if minutes <= 0:
            continue
        row = by_person.setdefault(e.assignment_id, OvertimePerson(person=found[e.assignment_id]))
        row.minutes += minutes
        row.entries.append((e.work_date, minutes))
    groups: dict[Optional[uuid.UUID], OvertimeGroup] = {}
    for row in by_person.values():
        row.hourly_rate, row.rate_source = suggested_rate(db, project, items.get(row.person.assignment.role_item_id))
        stop = row.person.stop
        group = groups.setdefault(stop.id if stop else None, OvertimeGroup(stop=stop, customer=customer_for(db, project, stop), people=[]))
        group.people.append(row)
    for group in groups.values():
        group.people.sort(key=lambda r: (r.person.party.name or "").casefold())
    return sorted(groups.values(), key=lambda g: (g.stop is not None, g.stop.position if g.stop else 0, g.stop.name if g.stop else ""))


def quote_overtime(
    db: Session,
    membership,
    project: Project,
    *,
    stop_id: Optional[uuid.UUID],
    rates: dict[uuid.UUID, Decimal],
    title: Optional[str],
    actor: audit.Actor,
) -> Document:
    """A DRAFT quote on the stop with one line per person; marks the minutes as offered."""
    groups = [g for g in open_groups(db, membership, project) if (g.stop.id if g.stop else None) == stop_id]
    if not groups:
        raise TimeError("There is no unquoted overtime for this part of the project. Reload the page; somebody may have quoted it already.")
    group = groups[0]
    chosen = [p for p in group.people if p.person.assignment.id in rates]
    if not chosen:
        raise TimeError("Choose at least one person to charge overtime for.")
    if group.customer is None:
        raise TimeError("This project has no customer yet. Choose one on the Overview tab, then create the overtime quote.")
    for p in chosen:
        rate = rates[p.person.assignment.id]
        if rate < 0:
            raise TimeError(f"The hourly rate for {p.person.party.name} cannot be negative.")
    stop = group.stop
    try:
        doc = quote_service.create(
            db, membership, budget_row=None, party_row=group.customer, language=None, view_mode=None,
            actor=actor, project_row=project, title=None, stop_id=stop.id if stop else None,
        )
    except quote_service.QuoteError as error:
        raise TimeError(str(error)) from None
    german = doc.language == "de"
    place = stop.name if stop else project.name
    doc.title = (title or "").strip()[:255] or (f"Überstunden – {place}" if german else f"Overtime – {place}")
    for p in chosen:
        base = Decimal(project.base_hours).normalize()
        if german:
            name = f"Überstunden {p.person.party.name}"
            detail = ", ".join(f"{d.strftime('%d.%m.')} {say_hours(m)}" for d, m in p.entries)
            description = (f"{p.person.role_name}: " if p.person.role_name else "") + f"über {base:f} h/Tag: {detail}"
        else:
            name = f"Overtime {p.person.party.name}"
            detail = ", ".join(f"{d.strftime('%d %b')} {say_hours(m)}" for d, m in p.entries)
            description = (f"{p.person.role_name}: " if p.person.role_name else "") + f"beyond {base:f} h/day: {detail}"
        quote_service.add_line(
            db, membership, doc,
            {
                "name": name, "description": description, "kind": "labor", "quantity": hours(p.minutes),
                "period_value": Decimal(1), "period_unit": "hour", "unit_price": rates[p.person.assignment.id],
            },
            actor=actor,
        )
    ids = {p.person.assignment.id for p in chosen}
    for e in db.query(TimeEntry).filter(TimeEntry.project_id == project.id, TimeEntry.assignment_id.in_(ids)).all():
        before_quote = db.get(Document, e.quote_id) if e.quote_id else None
        extra = open_overtime(project, e, before_quote)
        if extra > 0:
            e.quoted_overtime_minutes = quoted_now(e, before_quote) + extra
            e.quote_id = doc.id
    db.flush()
    audit.record(
        db, actor, doc, OVERTIME_QUOTED, None,
        {"people": [p.person.party.name for p in chosen], "minutes": sum(p.minutes for p in chosen)},
        reason="overtime from the time tracker, as a draft quote", company_id=doc.company_id,
    )
    return doc
