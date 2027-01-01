"""What happens to the crew and gear bookings when their strip changes (D374).

A booking belongs to a strip and carries its own days (D132, D136). So when
the strip moves, shrinks or is removed, the bookings have to follow in the
same transaction. Left behind, they are days the project calendar cannot show
but "my calendar", the equipment calendar, the planner, the feeds and the
clash check still count.

* **Removed** strip: every open booking on it is cancelled, as with the cross
  on its row. Nothing is deleted.
* **Moved** strip: every booked day moves by the same number of days. A
  `booked` entry goes back to `scheduled`: the confirmation was for the old
  dates.
* **Shortened** strip: the days that left are unticked. The person or item
  stays on the strip.

No commit anywhere in this module.
"""

from datetime import timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models.crew import (
    ASSIGNMENT_BOOKED,
    ASSIGNMENT_CANCELLED,
    ASSIGNMENT_SCHEDULED,
    CrewAssignment,
    CrewAssignmentDay,
)
from ..models.gear import GEAR_BOOKED, GEAR_CANCELLED, GEAR_SCHEDULED, GearBooking, GearBookingDay
from ..models.project import ProjectBlock
from . import audit
from . import crew_assignment_service as crew
from . import gear_booking_service as gear
from .calendar_service import say

REMOVED_NOTE = "The strip was removed."


def open_crew(db: Session, block: ProjectBlock) -> list[CrewAssignment]:
    return (
        db.query(CrewAssignment)
        .filter(
            CrewAssignment.company_id == block.company_id,
            CrewAssignment.block_id == block.id,
            CrewAssignment.status != ASSIGNMENT_CANCELLED,
        )
        .order_by(CrewAssignment.created_at, CrewAssignment.id)
        .all()
    )


def open_gear(db: Session, block: ProjectBlock) -> list[GearBooking]:
    return (
        db.query(GearBooking)
        .filter(
            GearBooking.company_id == block.company_id,
            GearBooking.block_id == block.id,
            GearBooking.status != GEAR_CANCELLED,
        )
        .order_by(GearBooking.created_at, GearBooking.id)
        .all()
    )


def cancel_all(db: Session, block: ProjectBlock, *, actor: audit.Actor) -> tuple[int, int]:
    """Cancel every open booking on the strip. Returns (people, gear bookings)."""
    people = open_crew(db, block)
    for row in people:
        crew.remove_assignment(db, row=row, actor=actor)
    bookings = open_gear(db, block)
    for row in bookings:
        before = gear._snapshot(db, row, with_days=False)
        row.status = GEAR_CANCELLED
        row.removal_note = REMOVED_NOTE
        db.flush()
        audit.record(
            db, actor, row, "gear_booking.removed", before, gear._snapshot(db, row, with_days=False),
            fields=gear.BOOKING_FIELDS,
        )
    return len(people), len(bookings)


def _day_rows(db: Session, block: ProjectBlock):
    """The active booked days of the strip, whatever the booking's status: a
    cancelled entry that is restored later must not come back on old dates."""
    crew_days = (
        db.query(CrewAssignmentDay, CrewAssignment)
        .join(CrewAssignment, CrewAssignment.id == CrewAssignmentDay.assignment_id)
        .filter(
            CrewAssignment.company_id == block.company_id,
            CrewAssignment.block_id == block.id,
            CrewAssignmentDay.is_active.is_(True),
        )
    )
    gear_days = (
        db.query(GearBookingDay, GearBooking)
        .join(GearBooking, GearBooking.id == GearBookingDay.booking_id)
        .filter(
            GearBooking.company_id == block.company_id,
            GearBooking.block_id == block.id,
            GearBookingDay.is_active.is_(True),
        )
    )
    return crew_days, gear_days


def _crew_dates(db: Session, row: CrewAssignment) -> dict:
    return {"days": crew._days_snapshot(crew.active_days(db, [row.id])[row.id])}


def _gear_dates(db: Session, row: GearBooking) -> dict:
    return {"days": [d.isoformat() for d in gear.active_dates(db, [row.id])[row.id]]}


def _record_days(db: Session, actor: audit.Actor, action: str, row, before: dict, after: dict) -> None:
    audit.record(db, actor, row, action, before, after, fields=("days",))


def move_days(db: Session, block: ProjectBlock, offset: int, *, actor: audit.Actor) -> int:
    """Move every booked day by `offset` days, and put booked entries back to
    scheduled. Returns how many entries were booked and now need confirming."""
    crew_query, gear_query = _day_rows(db, block)
    reopened = 0
    for query, dates_of, action in (
        (crew_query, _crew_dates, "crew_assignment.days_set"),
        (gear_query, _gear_dates, "gear_booking.days_set"),
    ):
        found = query.all()
        rows = {row.id: row for _, row in found}
        before = {key: dates_of(db, row) for key, row in rows.items()}
        # One row at a time, the far end first: the unique index per booking
        # and date is checked row by row (as for the strip's own days).
        for day, _ in sorted(found, key=lambda pair: pair[0].date, reverse=offset > 0):
            day.date = day.date + timedelta(days=offset)
            db.flush()
        for key, row in rows.items():
            _record_days(db, actor, action, row, before[key], dates_of(db, row))

    note = f"The strip moved {say(block.start_date - timedelta(days=offset))} to {say(block.start_date)}. Confirm the new dates."
    for row in open_crew(db, block):
        if row.status != ASSIGNMENT_BOOKED:
            continue
        before = crew._snapshot(db, row, with_days=False)
        crew._apply_status(row, ASSIGNMENT_SCHEDULED, note, actor.user_id)
        db.flush()
        audit.record(
            db, actor, row, "crew_assignment.status_changed", before, crew._snapshot(db, row, with_days=False),
            fields=crew.ASSIGNMENT_FIELDS,
        )
        reopened += 1
    for row in open_gear(db, block):
        if row.status != GEAR_BOOKED:
            continue
        before = gear._snapshot(db, row, with_days=False)
        gear._apply_status(row, GEAR_SCHEDULED, note, actor.user_id)
        db.flush()
        audit.record(
            db, actor, row, "gear_booking.status_changed", before, gear._snapshot(db, row, with_days=False),
            fields=gear.BOOKING_FIELDS,
        )
        reopened += 1
    return reopened


def outside_days(db: Session, block: ProjectBlock):
    """The active booked days dated outside the strip: `(crew, gear)` queries."""
    crew_query, gear_query = _day_rows(db, block)
    return (
        crew_query.filter(
            or_(CrewAssignmentDay.date < block.start_date, CrewAssignmentDay.date > block.end_date)
        ),
        gear_query.filter(or_(GearBookingDay.date < block.start_date, GearBookingDay.date > block.end_date)),
    )


def trim_to_strip(db: Session, block: ProjectBlock, *, actor: audit.Actor) -> int:
    """Untick the booked days outside the strip. Returns how many."""
    crew_query, gear_query = outside_days(db, block)
    count = 0
    for query, dates_of, action in (
        (crew_query, _crew_dates, "crew_assignment.days_set"),
        (gear_query, _gear_dates, "gear_booking.days_set"),
    ):
        found = query.all()
        rows = {row.id: row for _, row in found}
        before = {key: dates_of(db, row) for key, row in rows.items()}
        for day, _ in found:
            day.is_active = False
        db.flush()
        for key, row in rows.items():
            _record_days(db, actor, action, row, before[key], dates_of(db, row))
        count += len(found)
    return count
