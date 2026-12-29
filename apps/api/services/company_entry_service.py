"""Company entries (PL4): what happens outside every project.

See `models/company_entry.py` for what an entry is. Everybody who may open a
project sees entries (`entries.view`); whoever books crew and equipment adds
and changes them (`entries.edit`). The people and equipment on an entry are
read by the crew clash check (`crew_assignment_service.occupations`) and the
equipment overbooking check (`gear_booking_service.load`), so an entry counts
wherever a booking would.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models.company_entry import CompanyEntry, CompanyEntryGear, CompanyEntryPerson
from ..models.device import Device
from ..models.party import Party
from . import audit
from .permissions import scoped

#: An entry longer than this is a mistake in one of the two dates.
MAX_DAYS = 366

ENTRY_CREATED = "company_entry.created"
ENTRY_CHANGED = "company_entry.changed"
ENTRY_REMOVED = "company_entry.removed"
AUDITED = ("title", "start_date", "end_date", "note", "people", "equipment")


class EntryError(ValueError):
    """A refusal with a sentence a person can read (422)."""


class EntryNotFound(Exception):
    """Another company's, or a missing, entry, person or item (404)."""


@dataclass(frozen=True)
class GearWish:
    device_id: uuid.UUID
    quantity: int = 1


def days_of(entry: CompanyEntry, start: date, end: date) -> list[date]:
    """The entry's days inside `start` to `end`."""
    first, last = max(entry.start_date, start), min(entry.end_date, end)
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


# ─── Reading ────────────────────────────────────────────────────────────────


def get(db: Session, membership, entry_id: uuid.UUID) -> CompanyEntry:
    row = (
        scoped(db.query(CompanyEntry), membership)
        .filter(CompanyEntry.id == entry_id, CompanyEntry.is_active.is_(True))
        .first()
    )
    if row is None:
        raise EntryNotFound
    return row


def between(db: Session, company_id: uuid.UUID, start: date, end: date) -> list[CompanyEntry]:
    return (
        db.query(CompanyEntry)
        .filter(
            CompanyEntry.company_id == company_id,
            CompanyEntry.is_active.is_(True),
            CompanyEntry.start_date <= end,
            CompanyEntry.end_date >= start,
        )
        .order_by(CompanyEntry.start_date, CompanyEntry.title)
        .all()
    )


def people_of(db: Session, company_id: uuid.UUID, entry_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[tuple[uuid.UUID, str]]]:
    out: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = {eid: [] for eid in entry_ids}
    if not entry_ids:
        return out
    rows = (
        db.query(CompanyEntryPerson.entry_id, Party.id, Party.name)
        .join(Party, Party.id == CompanyEntryPerson.party_id)
        .filter(CompanyEntryPerson.company_id == company_id, CompanyEntryPerson.entry_id.in_(entry_ids))
        .order_by(func.lower(Party.name), Party.id)
        .all()
    )
    for entry_id, party_id, name in rows:
        out[entry_id].append((party_id, name))
    return out


def gear_of(db: Session, company_id: uuid.UUID, entry_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[tuple[Device, int]]]:
    out: dict[uuid.UUID, list[tuple[Device, int]]] = {eid: [] for eid in entry_ids}
    if not entry_ids:
        return out
    rows = (
        db.query(CompanyEntryGear.entry_id, Device, CompanyEntryGear.quantity)
        .join(Device, Device.id == CompanyEntryGear.device_id)
        .filter(CompanyEntryGear.company_id == company_id, CompanyEntryGear.entry_id.in_(entry_ids))
        .all()
    )
    for entry_id, device, quantity in rows:
        out[entry_id].append((device, quantity))
    for items in out.values():
        items.sort(key=lambda pair: (pair[0].name.casefold(), str(pair[0].id)))
    return out


def crew_options(db: Session, company_id: uuid.UUID) -> list[Party]:
    return (
        db.query(Party)
        .filter(Party.company_id == company_id, Party.is_crew.is_(True), Party.is_active.is_(True))
        .order_by(func.lower(Party.name), Party.id)
        .all()
    )


def gear_options(db: Session, company_id: uuid.UUID) -> list[Device]:
    rows = db.query(Device).filter(Device.company_id == company_id, Device.is_active.is_(True)).all()
    return sorted(rows, key=lambda d: (d.name.casefold(), str(d.id)))


# ─── Writing ────────────────────────────────────────────────────────────────


def _snapshot(db: Session, row: CompanyEntry) -> dict:
    return {
        "title": row.title,
        "start_date": row.start_date,
        "end_date": row.end_date,
        "note": row.note,
        "people": sorted(str(pid) for pid, _ in people_of(db, row.company_id, [row.id])[row.id]),
        "equipment": sorted(f"{d.id} x{q}" for d, q in gear_of(db, row.company_id, [row.id])[row.id]),
    }


def _check_people(db: Session, company_id: uuid.UUID, ids: list[uuid.UUID], already: set[uuid.UUID]) -> list[uuid.UUID]:
    wanted = list(dict.fromkeys(ids))
    if not wanted:
        return []
    found = {p.id: p for p in db.query(Party).filter(Party.company_id == company_id, Party.id.in_(wanted))}
    for party_id in wanted:
        party = found.get(party_id)
        if party is None:
            raise EntryNotFound
        # Somebody already on the entry stays, whatever happened to their contact since.
        if party_id not in already and not (party.is_crew and party.is_active):
            raise EntryError(f"{party.name} is not an active crew contact. Choose somebody else.")
    return wanted


def _check_gear(db: Session, company_id: uuid.UUID, wishes: list[GearWish], already: set[uuid.UUID]) -> list[GearWish]:
    if len({w.device_id for w in wishes}) != len(wishes):
        raise EntryError("One piece of equipment is listed twice. List it once, with the number you need.")
    if not wishes:
        return []
    found = {
        d.id: d
        for d in db.query(Device).filter(Device.company_id == company_id, Device.id.in_([w.device_id for w in wishes]))
    }
    for wish in wishes:
        device = found.get(wish.device_id)
        if device is None:
            raise EntryNotFound
        if wish.device_id not in already and not device.is_active:
            raise EntryError(f"{device.name} is switched off in the equipment list. Choose something else.")
        if wish.quantity < 1 or wish.quantity > device.quantity_owned:
            raise EntryError(
                f"Your company owns {device.quantity_owned} of {device.name}. Choose a number from 1 to that."
            )
    return wishes


def _clean(title: str, start: date, end: date, note: Optional[str]) -> tuple[str, Optional[str]]:
    title = (title or "").strip()
    if not title:
        raise EntryError("The entry has no title. Give it one, such as “Office closed”.")
    if end < start:
        raise EntryError("The entry ends before it starts. Swap the two dates.")
    if (end - start).days + 1 > MAX_DAYS:
        raise EntryError("The entry is longer than a year. Check the two dates.")
    return title, (note or "").strip() or None


def _write_links(db: Session, row: CompanyEntry, people: list[uuid.UUID], gear: list[GearWish]) -> None:
    db.query(CompanyEntryPerson).filter(CompanyEntryPerson.entry_id == row.id).delete(synchronize_session=False)
    db.query(CompanyEntryGear).filter(CompanyEntryGear.entry_id == row.id).delete(synchronize_session=False)
    for party_id in people:
        db.add(CompanyEntryPerson(company_id=row.company_id, entry_id=row.id, party_id=party_id))
    for wish in gear:
        db.add(
            CompanyEntryGear(
                company_id=row.company_id, entry_id=row.id, device_id=wish.device_id, quantity=wish.quantity
            )
        )
    db.flush()


def create(
    db: Session, membership, *, title: str, start: date, end: date, note: Optional[str],
    people: list[uuid.UUID], gear: list[GearWish], actor: audit.Actor,
) -> CompanyEntry:
    title, note = _clean(title, start, end, note)
    people = _check_people(db, membership.company_id, people, set())
    gear = _check_gear(db, membership.company_id, gear, set())
    row = CompanyEntry(
        company_id=membership.company_id, title=title, start_date=start, end_date=end, note=note,
        is_active=True, created_by_id=membership.user.id,
    )
    db.add(row)
    db.flush()
    _write_links(db, row, people, gear)
    audit.record(db, actor, row, ENTRY_CREATED, None, _snapshot(db, row), fields=AUDITED)
    return row


def update(
    db: Session, membership, row: CompanyEntry, *, title: str, start: date, end: date, note: Optional[str],
    people: list[uuid.UUID], gear: list[GearWish], actor: audit.Actor,
) -> CompanyEntry:
    before = _snapshot(db, row)
    title, note = _clean(title, start, end, note)
    had_people = {pid for pid, _ in people_of(db, row.company_id, [row.id])[row.id]}
    had_gear = {d.id for d, _ in gear_of(db, row.company_id, [row.id])[row.id]}
    people = _check_people(db, row.company_id, people, had_people)
    gear = _check_gear(db, row.company_id, gear, had_gear)
    row.title, row.start_date, row.end_date, row.note = title, start, end, note
    row.updated_at = datetime.now(timezone.utc)
    _write_links(db, row, people, gear)
    audit.record(db, actor, row, ENTRY_CHANGED, before, _snapshot(db, row), fields=AUDITED)
    return row


def move(db: Session, row: CompanyEntry, days: int, *, actor: audit.Actor) -> CompanyEntry:
    """PL5: the whole entry, `days` later (or earlier), as long as it was."""
    before = _snapshot(db, row)
    try:
        row.start_date, row.end_date = row.start_date + timedelta(days=days), row.end_date + timedelta(days=days)
    except OverflowError:
        raise EntryError("The entry cannot be moved that far. Change its two dates instead.") from None
    if days:
        row.updated_at = datetime.now(timezone.utc)
        db.flush()
        audit.record(db, actor, row, ENTRY_CHANGED, before, _snapshot(db, row), fields=AUDITED)
    return row


def remove(db: Session, row: CompanyEntry, *, actor: audit.Actor) -> None:
    before = _snapshot(db, row)
    row.is_active = False
    db.flush()
    audit.record(db, actor, row, ENTRY_REMOVED, before, None, fields=AUDITED)


# ─── Warnings ───────────────────────────────────────────────────────────────


def warnings(db: Session, row: CompanyEntry) -> list[str]:
    """What the entry's people and equipment already have on its days. Told
    after saving; nothing is refused for it."""
    from . import crew_assignment_service as crew
    from . import gear_booking_service as gear

    dates = days_of(row, row.start_date, row.end_date)
    out: list[str] = []
    people = people_of(db, row.company_id, [row.id])[row.id]
    # Keyed by the person: the key only has to tell the answers apart.
    found = crew.clashes_for(db, row.company_id, [(pid, pid, name, dates) for pid, name in people]) if people else {}
    for clash in [c for pid, _ in people for c in found.get(pid, [])]:
        if clash.entry_id == row.id:
            continue
        when = crew.say_dates(clash.dates)
        if clash.kind == "assignment":
            out.append(f"{clash.party_name} is already on {clash.project_name} on {when}. Check with them.")
        else:
            why = f" ({clash.reason})" if clash.reason else ""
            out.append(f"{clash.party_name} is already not available on {when}{why}.")
    items = [device for device, _ in gear_of(db, row.company_id, [row.id])[row.id]]
    if items:
        numbers = gear.availability(db, row.company_id, items, dates)
        for device in items:
            short = [d.date for d in numbers[device.id].days if d.available < 0]
            if short:
                out.append(
                    f"{device.name} is overbooked on {crew.say_dates(short)}: your company owns "
                    f"{device.quantity_owned}. Check the bookings on those days."
                )
    return out
