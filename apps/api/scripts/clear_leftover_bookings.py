"""Clear the crew and gear bookings that strip changes left behind (D377).

Before D377, removing, moving or shortening a strip left its bookings where
they were. This finds two things and nothing else:

* open bookings (crew or gear) on a strip that **was removed** — they are
  cancelled, as with the cross on the row;
* booked days on a strip that still exists but dated **outside** it — they are
  unticked. The person or item stays on the strip.

Nothing is deleted. Without `--write` it only lists what it would change.

Run on the server, from the repo root, inside the api container:

    docker compose -f docker-compose.server-test.yml --env-file .env.server-test -p filmbill-v2 \\
      exec api python -m apps.api.scripts.clear_leftover_bookings

Add `--write` to apply it.
"""

import sys

from sqlalchemy.orm import Session

from apps.api.database import SessionLocal
from apps.api.models.company import Company
from apps.api.models.crew import ASSIGNMENT_CANCELLED, CrewAssignment
from apps.api.models.device import Device
from apps.api.models.gear import GEAR_CANCELLED, GearBooking
from apps.api.models.party import Party
from apps.api.models.project import Project, ProjectBlock
from apps.api.services import audit, calendar_push_service, strip_bookings  # noqa: F401 - push registers itself


def _blocks(db: Session) -> list[ProjectBlock]:
    """Every strip with a crew assignment or gear booking."""
    crew = db.query(CrewAssignment.block_id).filter(CrewAssignment.status != ASSIGNMENT_CANCELLED)
    gear = db.query(GearBooking.block_id).filter(GearBooking.status != GEAR_CANCELLED)
    any_crew = db.query(CrewAssignment.block_id)
    any_gear = db.query(GearBooking.block_id)
    return (
        db.query(ProjectBlock)
        .filter(
            # Removed strips matter only while something on them is still open.
            (ProjectBlock.is_active.is_(False) & (ProjectBlock.id.in_(crew) | ProjectBlock.id.in_(gear)))
            | (ProjectBlock.is_active.is_(True) & (ProjectBlock.id.in_(any_crew) | ProjectBlock.id.in_(any_gear)))
        )
        .order_by(ProjectBlock.company_id, ProjectBlock.start_date, ProjectBlock.id)
        .all()
    )


def _name(db: Session, row) -> str:
    if isinstance(row, CrewAssignment):
        return db.get(Party, row.party_id).name
    return f"{row.quantity} × {db.get(Device, row.device_id).name}"


def _where(db: Session, block: ProjectBlock) -> str:
    company = db.get(Company, block.company_id)
    project = db.get(Project, block.project_id)
    return (
        f"{company.display_name} / {project.name} / strip “{block.label or block.type.capitalize()}” "
        f"{block.start_date} to {block.end_date}"
    )


def run(db: Session, *, write: bool) -> list[str]:
    """The lines to print, one per booking touched. Commits only with `write`."""
    lines: list[str] = []
    for block in _blocks(db):
        actor = audit.Actor.system(block.company_id)
        if not block.is_active:
            rows = strip_bookings.open_crew(db, block) + strip_bookings.open_gear(db, block)
            for row in rows:
                lines.append(f"CANCEL  {_name(db, row)} ({row.status}) on REMOVED {_where(db, block)}")
            if write:
                strip_bookings.cancel_all(db, block, actor=actor)
            continue
        crew_query, gear_query = strip_bookings.outside_days(db, block)
        stray: dict = {}
        for day, row in crew_query.all() + gear_query.all():
            stray.setdefault(row.id, (row, []))[1].append(day.date)
        for row, dates in stray.values():
            listed = ", ".join(str(d) for d in sorted(dates))
            lines.append(f"UNTICK  {_name(db, row)} ({row.status}) on {listed}, outside {_where(db, block)}")
        if write and stray:
            strip_bookings.trim_to_strip(db, block, actor=actor)
    if write:
        db.commit()
    else:
        db.rollback()
    return lines


def main(argv: list[str]) -> int:
    write = "--write" in argv
    if [a for a in argv if a != "--write"]:
        print("Usage: python -m apps.api.scripts.clear_leftover_bookings [--write]")
        return 2
    db = SessionLocal()
    try:
        lines = run(db, write=write)
    finally:
        db.close()
    if not lines:
        print("No leftover bookings. Nothing to change.")
        return 0
    print("\n".join(lines))
    if write:
        print(f"\nDone: {len(lines)} leftover booking(s) cleared. Nothing was deleted.")
    else:
        print(f"\nNothing was changed. {len(lines)} leftover booking(s) found. Add --write to clear them.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
