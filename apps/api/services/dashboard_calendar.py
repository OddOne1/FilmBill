"""The dashboard calendar: what happens on which day (DASH3).

Layers, each behind the permission of what it shows (COMP1 added the
last two):

* **days** — the shoot, prep, travel … days of the company's projects, for
  people who plan (`projects.edit`). Everybody else gets **their own** booked
  days only, from their own crew contact (the same source as My schedule), so
  crew never see another person's booking.
* **due** — invoice due dates (`invoices.view`) and quote expiry dates
  (`quotes.view`) of documents that are still open.
* **crew** — everybody's scheduled and booked days (`parties.view`).
* **gear** — equipment bookings by day (`devices.view`).

A **calendar** (`PRESETS`) is a named choice of layers; the server turns the
name into layers and refuses one the person may not open, so the page never
decides who sees what (`docs/design/company-calendars.md`).

An event is a date, a kind and facts (a project name, a number, a customer);
the page writes the labels in the display language. Nothing is stored for the
calendar: it is read from the projects, bookings and documents every time.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models.catalog import Item
from ..models.crew import CrewAssignment, CrewAssignmentDay, OCCUPYING_STATUSES
from ..models.document import Document
from ..models.gear import HOLDING_STATUSES, GearBooking, GearBookingDay
from ..models.party import Party
from ..models.project import Project, ProjectBlock, ProjectDay
from . import invoice_service as inv
from . import item_names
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
    #: `day`, `my_day`, `invoice_due`, `quote_expires`, `crew_day`, `gear_day`.
    kind: str
    label: str
    link: Optional[str] = None
    detail: Optional[str] = None
    #: For `day` and `my_day`: prep, shoot, travel, wrap, post, office.
    day_type: Optional[str] = None
    project_id: Optional[uuid.UUID] = None
    #: `crew_day` and `gear_day`: `scheduled` (not yet confirmed) or `booked`.
    status: Optional[str] = None
    #: `crew_day`: the person, only when the calendar shows names.
    person: Optional[str] = None
    #: `gear_day`: how many.
    quantity: Optional[int] = None
    #: Who or what: the person of a `crew_day` (only with names), the device
    #: of a `gear_day`. What the planner's timeline makes its rows from.
    subject_id: Optional[uuid.UUID] = None


class CalendarNotAllowed(Exception):
    """The person may not open this calendar (no permission for what it shows)."""


#: layer names, in the order a preset lists them
DAYS, DUE, CREW, GEAR, MINE = "days", "due", "crew", "gear", "mine"

#: Every calendar there is: the layers it shows. Which of them a person may
#: open is decided in `layers_for`.
PRESETS: dict[str, tuple[str, ...]] = {
    "company": (DAYS, DUE, CREW, GEAR),
    "projects": (DAYS, DUE),
    "people": (CREW,),
    "equipment": (GEAR,),
    "mine": (MINE,),
}
DEFAULT_PRESET = "projects"

#: The permission a calendar needs at all. A calendar without an entry shows
#: whatever its layers allow (`company`, `projects`) or the person's own days
#: (`mine`).
PRESET_PERMISSION: dict[str, str] = {"people": "parties.view", "equipment": "devices.view"}

#: The permission each layer needs; a missing one means "decided inside".
LAYER_PERMISSION: dict[str, str] = {CREW: "parties.view", GEAR: "devices.view"}


def allowed_presets(membership) -> list[str]:
    """The calendars this person may pick, in the order of `PRESETS`."""
    return [name for name in PRESETS if name not in PRESET_PERMISSION or membership.can(PRESET_PERMISSION[name])]


def layers_for(membership, preset: str, *, days: bool = True, due: bool = True) -> set[str]:
    """The layers of a calendar this person may open. Raises
    `CalendarNotAllowed` for a calendar they may not use at all, and leaves
    out, in a mixed calendar, the layers they may not open."""
    if preset not in PRESETS:
        raise ValueError(preset)
    needed = PRESET_PERMISSION.get(preset)
    if needed and not membership.can(needed):
        raise CalendarNotAllowed(preset)
    layers = set()
    for layer in PRESETS[preset]:
        permission = LAYER_PERMISSION.get(layer)
        if permission and not membership.can(permission):
            continue
        if layer == DAYS and not days:
            continue
        if layer == DUE and not due:
            continue
        layers.add(layer)
    return layers


def only_projects(query, column, project_id, hidden=()):
    """Narrow a layer to one project, or leave out the ones switched off in
    the planner. A row without a project (a document can have none) stays
    when projects are only switched off."""
    if project_id is not None:
        query = query.filter(column == project_id)
    if hidden:
        query = query.filter(or_(column.is_(None), column.notin_(list(hidden))))
    return query


def _calendar_tab(project_id, day: date, block_id=None) -> str:
    """The project's Kalender tab on that day's month, with the strip open.
    A web address: `/projects/{id}/calendar` is only the API's."""
    link = f"/projects/{project_id}?tab=calendar&month={day:%Y-%m}"
    return f"{link}&strip={block_id}" if block_id else link


def _project_days(db: Session, membership, start: date, end: date, project_id, hidden=()) -> list[Event]:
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
    query = only_projects(query, ProjectDay.project_id, project_id, hidden)
    seen: set[tuple] = set()
    out = []
    for day, name in query.order_by(ProjectDay.date, Project.name).all():
        key = (day.project_id, day.date, day.type)
        if key in seen:
            continue
        seen.add(key)
        link = _calendar_tab(day.project_id, day.date, day.block_id)
        out.append(Event(day.date, "day", name, link, None, day.type, day.project_id))
    return out


def _own_days(db: Session, membership, start: date, end: date, project_id, hidden=()) -> list[Event]:
    party = team_crew_service.linked_contact(db, membership.company_id, membership.user.id)
    if party is None or not party.is_crew:
        return []
    out = []
    for entry in team_crew_service.my_schedule(db, membership.company_id, party.id):
        if project_id is not None and entry.assignment.project_id != project_id:
            continue
        if entry.assignment.project_id in hidden:
            continue
        for day in entry.days:
            if start <= day.date <= end and day.day_type != _NOT_A_WORKING_DAY:
                out.append(
                    Event(day.date, "my_day", entry.project_name, f"/my/schedule", entry.role_name, day.day_type, entry.assignment.project_id)
                )
    return out


def _due(db: Session, membership, start: date, end: date, project_id, today: date, hidden=()) -> list[Event]:
    out: list[Event] = []

    def base(types):
        query = scoped(db.query(Document), membership).filter(Document.type.in_(types), Document.is_active.is_(True))
        return only_projects(query, Document.project_id, project_id, hidden)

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


def _crew_days(
    db: Session, membership, start: date, end: date, project_id, show_names: bool, hidden=(), limit: int = MAX_EVENTS
) -> list[Event]:
    """Everybody's scheduled and booked days. Declined and cancelled bookings
    and retired strips and days are left out. Needs `parties.view` (D134);
    the caller has checked."""
    query = (
        db.query(CrewAssignmentDay.date, CrewAssignment)
        .select_from(CrewAssignmentDay)
        .join(CrewAssignment, CrewAssignment.id == CrewAssignmentDay.assignment_id)
    )
    query = scoped(query, membership).filter(
        CrewAssignmentDay.is_active.is_(True),
        CrewAssignmentDay.date >= start,
        CrewAssignmentDay.date <= end,
        CrewAssignment.status.in_(OCCUPYING_STATUSES),
    )
    query = only_projects(query, CrewAssignment.project_id, project_id, hidden)
    rows = query.order_by(CrewAssignmentDay.date).limit(limit).all()
    if not rows:
        return []
    cid = membership.company_id
    projects = dict(
        db.query(Project.id, Project.name)
        .filter(Project.company_id == cid, Project.id.in_({a.project_id for _, a in rows}), Project.status != "archived")
        .all()
    )
    live_blocks = {
        b
        for (b,) in db.query(ProjectBlock.id).filter(
            ProjectBlock.company_id == cid, ProjectBlock.id.in_({a.block_id for _, a in rows}), ProjectBlock.is_active.is_(True)
        )
    }
    role_ids = {a.role_item_id for _, a in rows if a.role_item_id}
    roles = (
        dict(
            db.query(Item.id, item_names.display_name_sql(Item.name_en, Item.name_de))
            .filter(Item.company_id == cid, Item.id.in_(role_ids))
            .all()
        )
        if role_ids
        else {}
    )
    names = {}
    if show_names:
        names = dict(db.query(Party.id, Party.name).filter(Party.company_id == cid, Party.id.in_({a.party_id for _, a in rows})).all())
    out = []
    for day, assignment in rows:
        if assignment.project_id not in projects or assignment.block_id not in live_blocks:
            continue
        out.append(
            Event(
                day,
                "crew_day",
                projects[assignment.project_id],
                _calendar_tab(assignment.project_id, day, assignment.block_id),
                roles.get(assignment.role_item_id),
                None,
                assignment.project_id,
                assignment.status,
                names.get(assignment.party_id) if show_names else None,
                subject_id=assignment.party_id if show_names else None,
            )
        )
    return out


def _gear_days(db: Session, membership, start: date, end: date, project_id, hidden=(), limit: int = MAX_EVENTS) -> list[Event]:
    """Equipment bookings by day: the item, how many, and for which project.
    Cancelled bookings and retired days are left out. Needs `devices.view`;
    the caller has checked."""
    query = (
        db.query(GearBookingDay.date, GearBooking)
        .select_from(GearBookingDay)
        .join(GearBooking, GearBooking.id == GearBookingDay.booking_id)
    )
    query = scoped(query, membership).filter(
        GearBookingDay.is_active.is_(True),
        GearBookingDay.date >= start,
        GearBookingDay.date <= end,
        GearBooking.status.in_(HOLDING_STATUSES),
    )
    query = only_projects(query, GearBooking.project_id, project_id, hidden)
    rows = query.order_by(GearBookingDay.date).limit(limit).all()
    if not rows:
        return []
    cid = membership.company_id
    projects = dict(
        db.query(Project.id, Project.name)
        .filter(Project.company_id == cid, Project.id.in_({b.project_id for _, b in rows}), Project.status != "archived")
        .all()
    )
    from ..models.device import Device

    devices = dict(db.query(Device.id, Device.name).filter(Device.company_id == cid, Device.id.in_({b.device_id for _, b in rows})).all())
    out = []
    for day, booking in rows:
        if booking.project_id not in projects:
            continue
        out.append(
            Event(
                day,
                "gear_day",
                devices.get(booking.device_id) or "",
                _calendar_tab(booking.project_id, day, booking.block_id),
                projects[booking.project_id],
                None,
                booking.project_id,
                booking.status,
                None,
                booking.quantity,
                subject_id=booking.device_id,
            )
        )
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
    calendar: str = DEFAULT_PRESET,
    show_names: bool = True,
) -> list[Event]:
    """The events of one calendar (`PRESETS`) between two dates. Raises
    `CalendarNotAllowed` for a calendar the person may not open."""
    today = today or date.today()
    layers = layers_for(membership, calendar, days=days, due=due)
    out: list[Event] = []
    if DAYS in layers:
        if membership.can("projects.edit"):
            out += _project_days(db, membership, start, end, project_id)
        else:
            out += _own_days(db, membership, start, end, project_id)
    if MINE in layers:
        out += _own_days(db, membership, start, end, project_id)
    if DUE in layers:
        out += _due(db, membership, start, end, project_id, today)
    if CREW in layers:
        out += _crew_days(db, membership, start, end, project_id, show_names)
    if GEAR in layers:
        out += _gear_days(db, membership, start, end, project_id)
    out.sort(key=lambda e: (e.date, e.kind, e.label))
    return out[:MAX_EVENTS]
