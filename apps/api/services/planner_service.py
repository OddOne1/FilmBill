"""The planner page: one calendar over the projects a person switches on
(PL1, `docs/design/planner.md`).

It reads the same layers as the dashboard calendar (`dashboard_calendar`),
so the two can never disagree about who sees what, and adds one of its own:
the due dates of open tasks. Nothing is stored; which projects and layers a
person has switched off is their own preference and lives with their account.

**Projects are switched off, not on.** The page sends the ones to leave out,
so a project made yesterday shows without anybody doing anything, and so does
everything that belongs to no project at all.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Iterable, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models.project import Project
from ..models.task import ProjectTask
from ..models.user import User
from . import company_entry_service as entries
from . import dashboard_calendar as calendar
from .dashboard_calendar import Event
from .permissions import scoped
from .task_service import CLOSED_PROJECT_STATUSES, _name

#: A busy six-week month of a company with several productions.
MAX_EVENTS = 3000

DAYS, DUE, CREW, GEAR, TASKS, ENTRIES = "days", "due", "crew", "gear", "tasks", "entries"
#: Every layer, in the order the page lists them.
LAYERS = (DAYS, CREW, GEAR, DUE, TASKS, ENTRIES)


def allowed_layers(membership) -> list[str]:
    """The layers this person may open. Project days are everybody's who may
    open the page: planners see all of them, everybody else their own."""
    allowed = {
        DAYS: True,
        CREW: membership.can(calendar.LAYER_PERMISSION[calendar.CREW]),
        GEAR: membership.can(calendar.LAYER_PERMISSION[calendar.GEAR]),
        DUE: membership.can("invoices.view") or membership.can("quotes.view"),
        TASKS: membership.can("tasks.view"),
        ENTRIES: membership.can("entries.view"),
    }
    return [layer for layer in LAYERS if allowed[layer]]


def projects(db: Session, membership) -> list[Project]:
    """The projects that can be switched on and off: every one that is not
    archived, by name."""
    rows = scoped(db.query(Project), membership).filter(Project.status != "archived").all()
    return sorted(rows, key=lambda p: (p.name.casefold(), p.project_number))


def _task_days(db: Session, membership, start: date, end: date, hidden, today: date, limit: int) -> list[Event]:
    """Open tasks by their due date."""
    query = (
        # Scoped on the task alone first: scoping a joined project would drop
        # the general tasks, which have none.
        scoped(db.query(ProjectTask), membership)
        .outerjoin(Project, Project.id == ProjectTask.project_id)
        .add_columns(Project.name)
        .filter(
            ProjectTask.status == "open",
            ProjectTask.due_date >= start,
            ProjectTask.due_date <= end,
            or_(ProjectTask.project_id.is_(None), Project.status.notin_(CLOSED_PROJECT_STATUSES)),
        )
    )
    query = calendar.only_projects(query, ProjectTask.project_id, None, hidden)
    rows = query.order_by(ProjectTask.due_date, ProjectTask.title).limit(limit).all()
    owner_ids = {task.owner_id for task, _ in rows if task.owner_id}
    owners = {u.id: _name(u) for u in db.query(User).filter(User.id.in_(list(owner_ids))).all()} if owner_ids else {}
    return [
        Event(
            task.due_date,
            "task_due",
            task.title,
            f"/projects/{task.project_id}" if task.project_id else "/planner?tab=tasks",
            project_name,
            None,
            task.project_id,
            "overdue" if task.due_date < today else None,
            owners.get(task.owner_id),
            # PL5: what a drag in the month moves.
            subject_id=task.id,
        )
        for task, project_name in rows
    ]


def _entry_days(db: Session, membership, start: date, end: date, people: bool, gear: bool) -> list[Event]:
    """Company entries, one event a day. `people` and `gear` add one for each
    person and item on them, so that the rows per person and per item show
    who and what is away."""
    cid = membership.company_id
    rows = entries.between(db, cid, start, end)
    ids = [r.id for r in rows]
    who = entries.people_of(db, cid, ids) if people else {}
    what = entries.gear_of(db, cid, ids) if gear else {}
    out: list[Event] = []
    for row in rows:
        link = f"/planner?entry={row.id}"
        for day in entries.days_of(row, start, end):
            out.append(Event(day, "entry", row.title, link))
            for party_id, name in who.get(row.id, []):
                out.append(Event(day, "crew_day", row.title, link, person=name, subject_id=party_id))
            for device, quantity in what.get(row.id, []):
                out.append(
                    Event(
                        day, "gear_day", device.name, link, detail=row.title,
                        quantity=quantity, subject_id=device.id,
                    )
                )
    return out


def events(
    db: Session,
    membership,
    start: date,
    end: date,
    *,
    layers: Optional[Iterable[str]] = None,
    hidden: Iterable[uuid.UUID] = (),
    today: Optional[date] = None,
) -> tuple[list[Event], bool]:
    """The events between two dates, and whether some had to be left out.

    `layers` is what the person wants to see (None: everything); a layer they
    may not open is left out whatever they ask for.
    """
    today = today or date.today()
    hidden = frozenset(hidden)
    allowed = allowed_layers(membership)
    wanted = set(allowed) if layers is None else set(allowed) & set(layers)
    # One more than the limit, so that "left out" is known and not guessed.
    ask = MAX_EVENTS + 1
    out: list[Event] = []
    if DAYS in wanted:
        if membership.can("projects.edit"):
            out += calendar._project_days(db, membership, start, end, None, hidden)
        else:
            out += calendar._own_days(db, membership, start, end, None, hidden)
    if DUE in wanted:
        out += calendar._due(db, membership, start, end, None, today, hidden)
    if CREW in wanted:
        out += calendar._crew_days(db, membership, start, end, None, True, hidden, ask)
    if GEAR in wanted:
        out += calendar._gear_days(db, membership, start, end, None, hidden, ask)
    if TASKS in wanted:
        out += _task_days(db, membership, start, end, hidden, today, ask)
    if ENTRIES in wanted:
        # Entries belong to no project, so no switched-off project hides them.
        out += _entry_days(
            db, membership, start, end,
            CREW in wanted, GEAR in wanted,
        )
    out.sort(key=lambda e: (e.date, e.kind, e.label))
    return out[:MAX_EVENTS], len(out) > MAX_EVENTS
