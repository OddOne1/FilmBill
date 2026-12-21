"""A project's numbers: how many shoot days, travel days, stops, people, items
of gear, places and call sheets, and the caller's own days (the Overview's
"Project in numbers" card, Mathias 2026-12-21: "all kinds of metrics ... a quick
glimpse of important or interesting stats").

**Only counts and dates, never money, rates or names.** Nothing here is
calculated that a screen could not count itself; it is counted here so the
screen does no arithmetic and so each part is held back from a role that may
not see it. Every part is `None` when the caller has no right to it:

* days, stops, call sheets, own days: `projects.view` (the route's right); call
  sheets also need `callsheets.view`;
* team: `parties.view` (D134: staff see only their own days);
* gear: `devices.view`;
* locations: `locations.view`; hotel stays and nights also `parties.view`
  (hotels are for roles that see the crew, D150).

Everything is scoped to the caller's company and this project, and a retired
day, strip, stop, booking or stay is never counted.
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models.call_sheet import CallSheet
from ..models.crew import (
    ASSIGNMENT_BOOKED,
    ASSIGNMENT_DECLINED,
    ASSIGNMENT_SCHEDULED,
    OCCUPYING_STATUSES,
    CrewAssignment,
    CrewAssignmentDay,
)
from ..models.gear import GEAR_BOOKED, GEAR_SCHEDULED, HOLDING_STATUSES, GearBooking, GearBookingDay
from ..models.location import HotelStay, ProjectLocation
from ..models.project import PROJECT_DAY_TYPES, Project, ProjectBlock, ProjectDay, ProjectStop
from ..schemas.project_numbers import (
    NumbersDays,
    NumbersGear,
    NumbersPlaces,
    NumbersStops,
    NumbersTeam,
    NumbersYou,
    ProjectNumbers,
)
from . import team_crew_service
from .permissions import scoped


def _days(db: Session, membership, project: Project) -> NumbersDays:
    rows = (
        scoped(db.query(ProjectDay.type, func.count(ProjectDay.id), func.min(ProjectDay.date), func.max(ProjectDay.date)), membership)
        .filter(ProjectDay.project_id == project.id, ProjectDay.is_active.is_(True))
        .group_by(ProjectDay.type)
        .all()
    )
    counts = {kind: 0 for kind in PROJECT_DAY_TYPES}
    first: Optional[date] = None
    last: Optional[date] = None
    for kind, count, low, high in rows:
        counts[kind] = count
        first = low if first is None or low < first else first
        last = high if last is None or high > last else last
    return NumbersDays(
        **counts,
        total=sum(counts.values()),
        first_date=first,
        last_date=last,
        span_days=((last - first).days + 1) if first is not None and last is not None else None,
    )


def _stops(db: Session, membership, project: Project) -> NumbersStops:
    rows = (
        scoped(db.query(ProjectStop.status, func.count(ProjectStop.id)), membership)
        .filter(ProjectStop.project_id == project.id, ProjectStop.is_active.is_(True))
        .group_by(ProjectStop.status)
        .all()
    )
    by_status = dict(rows)
    cancelled = by_status.get("cancelled", 0)
    return NumbersStops(
        active=sum(by_status.values()) - cancelled,
        done=by_status.get("done", 0),
        cancelled=cancelled,
    )


def _live_blocks(db: Session, membership, project: Project):
    return (
        scoped(db.query(ProjectBlock.id), membership)
        .filter(ProjectBlock.project_id == project.id, ProjectBlock.is_active.is_(True))
        .subquery()
    )


def _team(db: Session, membership, project: Project) -> NumbersTeam:
    blocks = _live_blocks(db, membership, project)
    base = scoped(db.query(CrewAssignment), membership).filter(
        CrewAssignment.project_id == project.id, CrewAssignment.block_id.in_(db.query(blocks.c.id))
    )
    occupying = base.filter(CrewAssignment.status.in_(OCCUPYING_STATUSES))
    people = occupying.with_entities(func.count(func.distinct(CrewAssignment.party_id))).scalar() or 0
    booked = (
        base.filter(CrewAssignment.status == ASSIGNMENT_BOOKED)
        .with_entities(func.count(func.distinct(CrewAssignment.party_id)))
        .scalar()
        or 0
    )
    scheduled = (
        base.filter(CrewAssignment.status == ASSIGNMENT_SCHEDULED)
        .with_entities(func.count(func.distinct(CrewAssignment.party_id)))
        .scalar()
        or 0
    )
    declined = (
        base.filter(CrewAssignment.status == ASSIGNMENT_DECLINED)
        .with_entities(func.count(func.distinct(CrewAssignment.party_id)))
        .scalar()
        or 0
    )
    person_days = (
        scoped(db.query(func.count(CrewAssignmentDay.id)).select_from(CrewAssignmentDay), membership)
        .join(CrewAssignment, CrewAssignment.id == CrewAssignmentDay.assignment_id)
        .filter(
            CrewAssignment.project_id == project.id,
            CrewAssignment.block_id.in_(db.query(blocks.c.id)),
            CrewAssignment.status.in_(OCCUPYING_STATUSES),
            CrewAssignmentDay.is_active.is_(True),
        )
        .scalar()
        or 0
    )
    return NumbersTeam(people=people, booked=booked, scheduled=scheduled, declined=declined, person_days=person_days)


def _gear(db: Session, membership, project: Project) -> NumbersGear:
    blocks = _live_blocks(db, membership, project)
    base = scoped(db.query(GearBooking), membership).filter(
        GearBooking.project_id == project.id, GearBooking.block_id.in_(db.query(blocks.c.id))
    )
    holding = base.filter(GearBooking.status.in_(HOLDING_STATUSES))
    items = holding.with_entities(func.count(func.distinct(GearBooking.device_id))).scalar() or 0
    booked = (
        base.filter(GearBooking.status == GEAR_BOOKED)
        .with_entities(func.count(func.distinct(GearBooking.device_id)))
        .scalar()
        or 0
    )
    scheduled = (
        base.filter(GearBooking.status == GEAR_SCHEDULED)
        .with_entities(func.count(func.distinct(GearBooking.device_id)))
        .scalar()
        or 0
    )
    item_days = (
        scoped(db.query(func.count(GearBookingDay.id)).select_from(GearBookingDay), membership)
        .join(GearBooking, GearBooking.id == GearBookingDay.booking_id)
        .filter(
            GearBooking.project_id == project.id,
            GearBooking.block_id.in_(db.query(blocks.c.id)),
            GearBooking.status.in_(HOLDING_STATUSES),
            GearBookingDay.is_active.is_(True),
        )
        .scalar()
        or 0
    )
    return NumbersGear(items=items, booked=booked, scheduled=scheduled, item_days=item_days)


def _places(db: Session, membership, project: Project, *, with_hotels: bool) -> NumbersPlaces:
    locations = (
        scoped(db.query(func.count(ProjectLocation.id)), membership)
        .filter(ProjectLocation.project_id == project.id, ProjectLocation.is_active.is_(True))
        .scalar()
        or 0
    )
    if not with_hotels:
        return NumbersPlaces(locations=locations)
    stays = (
        scoped(db.query(HotelStay.check_in, HotelStay.check_out), membership)
        .filter(HotelStay.project_id == project.id, HotelStay.is_active.is_(True))
        .all()
    )
    nights = sum(max((out - in_).days, 0) for in_, out in stays)
    return NumbersPlaces(locations=locations, hotel_stays=len(stays), hotel_nights=nights)


def _you(db: Session, membership, project: Project) -> Optional[NumbersYou]:
    party = team_crew_service.linked_contact(db, membership.company_id, membership.user.id)
    if party is None or not party.is_crew:
        return None
    rows = (
        scoped(db.query(CrewAssignmentDay.date, CrewAssignment.status).select_from(CrewAssignmentDay), membership)
        .join(CrewAssignment, CrewAssignment.id == CrewAssignmentDay.assignment_id)
        .join(ProjectBlock, ProjectBlock.id == CrewAssignment.block_id)
        .filter(
            CrewAssignment.project_id == project.id,
            CrewAssignment.party_id == party.id,
            CrewAssignment.status.in_(OCCUPYING_STATUSES),
            CrewAssignmentDay.is_active.is_(True),
            ProjectBlock.is_active.is_(True),
        )
        .all()
    )
    if not rows:
        return None
    dates = [d for d, _ in rows]
    return NumbersYou(
        days=len(rows),
        booked_days=sum(1 for _, status in rows if status == ASSIGNMENT_BOOKED),
        first_date=min(dates),
        last_date=max(dates),
    )


def project_numbers(db: Session, membership, project: Project) -> ProjectNumbers:
    can = membership.can
    sees_crew = can("parties.view")
    call_sheets = None
    if can("callsheets.view"):
        call_sheets = (
            scoped(db.query(func.count(CallSheet.id)), membership)
            .filter(CallSheet.project_id == project.id, CallSheet.is_active.is_(True))
            .scalar()
            or 0
        )
    return ProjectNumbers(
        days=_days(db, membership, project),
        stops=_stops(db, membership, project),
        team=_team(db, membership, project) if sees_crew else None,
        gear=_gear(db, membership, project) if can("devices.view") else None,
        places=_places(db, membership, project, with_hotels=sees_crew) if can("locations.view") else None,
        call_sheets=call_sheets,
        you=_you(db, membership, project),
    )
