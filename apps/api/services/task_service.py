"""Tasks (N2; general tasks without a project since PL2).

See `models/task.py` for what a task is. Rules in one place:

* **Who reads.** Everybody who may open the project (`tasks.view`), staff
  included: they see all tasks of the project, not only their own.
* **Who writes.** Everybody with `tasks.edit` (the same people) may add a task,
  and may tick or reopen *any* task; the screen says who did it and the
  creator is told. Changing or deleting a task is for its creator, or for
  somebody with `tasks.manage` (owner, admin, accountant, producer).
* **Who is told, at once, in the app only.** A new owner is told they were
  given a task by someone else. The creator is told when a colleague ticks or
  reopens their task. Nobody is told about their own action. Mail is not sent
  here: the daily reminder carries it (`task_digest_service`), so one person
  gets one mail a day, never one per tick.
* **Every change is audited** (created, assigned, done, reopened, changed,
  deleted).
* **A due date is optional.** A task without one is never overdue, and still
  appears in its owner's daily reminder.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models.activity import Notification, NotificationType
from ..models.company import Company, CompanyMembership
from ..models.project import Project, ProjectBlock, ProjectDay, ProjectStop
from ..models.task import TASK_DETAILS_MAX, TASK_TITLE_MAX, ProjectTask
from ..models.user import User, UserStatus
from ..schemas.task import MyTask, MyTasks, TaskPerson, TaskResponse
from . import audit
from . import notification_prefs as prefs
from .permissions import has_permission, scoped

TASK_AUDITED = ("title", "details", "owner_id", "due_date", "stop_id", "status")
TASK_CREATED = "task.created"
TASK_CHANGED = "task.changed"
TASK_ASSIGNED = "task.assigned"
TASK_DONE = "task.done"
TASK_REOPENED = "task.reopened"
TASK_DELETED = "task.deleted"

DEFAULT_REMINDER_TIME = dtime(7, 0)
DEFAULT_LEAD_DAYS = 1
MAX_LEAD_DAYS = 14

_STARTER_FILE = Path(__file__).resolve().parent.parent / "data" / "starter_tasks.json"
#: A project that is over has no daily reminder and no entry on "My tasks".
CLOSED_PROJECT_STATUSES = ("archived",)


#: The planner shows this many ticked-off tasks, the newest first.
MAX_DONE = 200


class TaskError(Exception):
    """A refusal with a sentence a person can read (422)."""


class TaskNotFound(Exception):
    """Another company's, or a missing, task, stop or person (404)."""


# ─── Names, time zones, the reminder a project follows ──────────────────────


def _name(user: Optional[User]) -> str:
    if user is None:
        return ""
    return f"{user.first_name or ''} {user.last_name or ''}".strip() or user.email


def _language(user: User) -> str:
    value = (user.preferences or {}).get("language") if isinstance(user.preferences, dict) else None
    return value if value in ("en", "de") else "en"


def valid_zone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise TaskError("This time zone is not known. Pick one from the list, for example Europe/Vienna.") from None
    return name


class Reminder:
    """The daily reminder a project follows: time, time zone, days ahead."""

    __slots__ = ("time", "timezone", "lead_days")

    def __init__(self, time: dtime, timezone: str, lead_days: int):
        self.time, self.timezone, self.lead_days = time, timezone, lead_days

    @property
    def key(self) -> str:
        return f"{self.time.strftime('%H:%M')}|{self.timezone}|{self.lead_days}"

    def today(self, now: Optional[datetime] = None) -> date:
        now = now or datetime.now(timezone.utc)
        try:
            return now.astimezone(ZoneInfo(self.timezone)).date()
        except (ZoneInfoNotFoundError, ValueError):  # a zone removed from the system's database
            return now.astimezone(timezone.utc).date()


def effective_reminder(company: Company, project: Optional[Project]) -> Reminder:
    """The project's own values where it has them, the company's where not,
    each one on its own (a project may change only the time zone)."""
    return Reminder(
        (project.task_reminder_time if project is not None and project.task_reminder_time is not None else None)
        or company.task_reminder_time
        or DEFAULT_REMINDER_TIME,
        (project.task_reminder_timezone if project is not None and project.task_reminder_timezone else None)
        or company.timezone
        or "UTC",
        project.task_reminder_lead_days
        if project is not None and project.task_reminder_lead_days is not None
        else (company.task_reminder_lead_days if company.task_reminder_lead_days is not None else DEFAULT_LEAD_DAYS),
    )


def _active_member_ids(db: Session, company_id: uuid.UUID, user_ids: set[uuid.UUID]) -> set[uuid.UUID]:
    if not user_ids:
        return set()
    rows = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.company_id == company_id,
            CompanyMembership.user_id.in_(list(user_ids)),
            CompanyMembership.revoked_at.is_(None),
        )
        .all()
    )
    return {r.user_id for r in rows if r.is_active()}


# ─── Reading ────────────────────────────────────────────────────────────────


def get_task(db: Session, membership, project_id: uuid.UUID, task_id: uuid.UUID) -> ProjectTask:
    row = (
        scoped(db.query(ProjectTask), membership)
        .filter(ProjectTask.project_id == project_id, ProjectTask.id == task_id)
        .first()
    )
    if row is None:
        raise TaskNotFound()
    return row


def list_tasks(
    db: Session, membership, project_id: uuid.UUID, *, include_done: bool = True, stop_id: Optional[uuid.UUID] = None
) -> list[ProjectTask]:
    query = scoped(db.query(ProjectTask), membership).filter(ProjectTask.project_id == project_id)
    if not include_done:
        query = query.filter(ProjectTask.status == "open")
    if stop_id is not None:
        query = query.filter(ProjectTask.stop_id == stop_id)
    rows = query.all()
    # Open before done; dated before undated, soonest first; then oldest first.
    return sorted(
        rows,
        key=lambda r: (
            r.status != "open",
            r.due_date is None,
            r.due_date or date.max,
            r.done_at or r.created_at if r.status != "open" else r.created_at,
            r.id,
        ),
    )


def get_any_task(db: Session, membership, task_id: uuid.UUID) -> ProjectTask:
    """A task of this company by its id alone, general or of any project."""
    row = scoped(db.query(ProjectTask), membership).filter(ProjectTask.id == task_id).first()
    if row is None:
        raise TaskNotFound()
    return row


def project_of(db: Session, membership, row: ProjectTask) -> Optional[Project]:
    if row.project_id is None:
        return None
    return scoped(db.query(Project), membership).filter(Project.id == row.project_id).first()


def _not_in_a_closed_project(query):
    """General tasks and the tasks of projects that are still open."""
    return query.outerjoin(Project, Project.id == ProjectTask.project_id).filter(
        or_(ProjectTask.project_id.is_(None), Project.status.notin_(CLOSED_PROJECT_STATUSES))
    )


def all_tasks(db: Session, membership) -> tuple[list[ProjectTask], bool]:
    """Every open task, and the newest ticked-off ones; whether older ones
    were left out. Tasks of archived projects are not listed."""
    query = _not_in_a_closed_project(scoped(db.query(ProjectTask), membership))
    open_rows = query.filter(ProjectTask.status == "open").all()
    open_rows.sort(key=lambda r: (r.due_date is None, r.due_date or date.max, r.created_at, r.id))
    done = (
        query.filter(ProjectTask.status == "done")
        .order_by(ProjectTask.done_at.desc(), ProjectTask.id)
        .limit(MAX_DONE + 1)
        .all()
    )
    return open_rows + done[:MAX_DONE], len(done) > MAX_DONE


def _person(user: Optional[User], active: set[uuid.UUID]) -> Optional[TaskPerson]:
    if user is None:
        return None
    return TaskPerson(id=user.id, name=_name(user), former=user.id not in active)


def responses(db: Session, membership, rows: list[ProjectTask]) -> list[TaskResponse]:
    """The wire shape: names resolved, overdue worked out, the caller's rights."""
    user_ids: set[uuid.UUID] = set()
    for row in rows:
        user_ids |= {u for u in (row.owner_id, row.created_by_id, row.done_by_id) if u}
    users = {u.id: u for u in db.query(User).filter(User.id.in_(list(user_ids))).all()} if user_ids else {}
    active = _active_member_ids(db, membership.company_id, user_ids)
    project_ids = list({row.project_id for row in rows if row.project_id})
    projects = (
        {p.id: p for p in scoped(db.query(Project), membership).filter(Project.id.in_(project_ids)).all()}
        if project_ids
        else {}
    )
    stops = (
        {
            s.id: s.name
            for s in scoped(db.query(ProjectStop), membership).filter(ProjectStop.project_id.in_(project_ids)).all()
        }
        if project_ids
        else {}
    )
    today = {key: effective_reminder(membership.company, projects.get(key)).today() for key in {r.project_id for r in rows}}
    can_manage = membership.can("tasks.manage")
    me = membership.user.id
    out = []
    for row in rows:
        mine = row.created_by_id == me
        project = projects.get(row.project_id)
        out.append(
            TaskResponse(
                id=row.id,
                project_id=row.project_id,
                project_name=project.name if project else None,
                stop_id=row.stop_id,
                stop_name=stops.get(row.stop_id) if row.stop_id else None,
                title=row.title,
                details=row.details,
                owner=_person(users.get(row.owner_id), active) if row.owner_id else None,
                created_by=_person(users.get(row.created_by_id), active) if row.created_by_id else None,
                due_date=row.due_date,
                status=row.status,
                done_at=row.done_at,
                done_by=_person(users.get(row.done_by_id), active) if row.done_by_id else None,
                overdue=row.status == "open" and row.due_date is not None and row.due_date < today[row.project_id],
                created_at=row.created_at,
                can_edit=mine or can_manage,
                can_remove=mine or can_manage,
            )
        )
    return out


def people(db: Session, membership) -> list[TaskPerson]:
    """Who can be given a task: active members who may read the project's tasks."""
    rows = (
        db.query(User, CompanyMembership)
        .join(CompanyMembership, CompanyMembership.user_id == User.id)
        .filter(CompanyMembership.company_id == membership.company_id, CompanyMembership.revoked_at.is_(None))
        .all()
    )
    out: list[TaskPerson] = []
    seen: set[uuid.UUID] = set()
    for user, record in rows:
        if user.id in seen or not record.is_active() or user.deleted_at is not None or user.status == UserStatus.deactivated:
            continue
        if not has_permission("tasks.view", record.role, membership.company):
            continue
        seen.add(user.id)
        out.append(TaskPerson(id=user.id, name=_name(user)))
    return sorted(out, key=lambda p: p.name.casefold())


def my_tasks(db: Session, membership, *, limit: int = 5, project_id: Optional[uuid.UUID] = None) -> MyTasks:
    """The caller's own open tasks over every open project of the company."""
    query = _not_in_a_closed_project(scoped(db.query(ProjectTask), membership)).filter(
        ProjectTask.owner_id == membership.user.id, ProjectTask.status == "open"
    )
    if project_id is not None:
        query = query.filter(ProjectTask.project_id == project_id)
    rows = query.all()
    project_ids = list({r.project_id for r in rows if r.project_id})
    projects = {p.id: p for p in scoped(db.query(Project), membership).filter(Project.id.in_(project_ids)).all()} if project_ids else {}
    today = {key: effective_reminder(membership.company, projects.get(key)).today() for key in {r.project_id for r in rows}}
    rows.sort(key=lambda r: (r.due_date is None, r.due_date or date.max, r.created_at, r.id))
    overdue = [r for r in rows if r.due_date is not None and r.due_date < today[r.project_id]]
    creators = {r.created_by_id for r in rows[:limit] if r.created_by_id}
    users = {u.id: u for u in db.query(User).filter(User.id.in_(list(creators))).all()} if creators else {}
    active = _active_member_ids(db, membership.company_id, creators)
    # Overdue first: it is what the widget is for.
    ordered = overdue + [r for r in rows if r not in overdue]
    return MyTasks(
        tasks=[
            MyTask(
                id=r.id,
                project_id=r.project_id,
                project_name=projects[r.project_id].name if r.project_id else None,
                title=r.title,
                due_date=r.due_date,
                overdue=r in overdue,
                created_by=_person(users.get(r.created_by_id), active) if r.created_by_id else None,
            )
            for r in ordered[:limit]
        ],
        open_count=len(rows),
        overdue_count=len(overdue),
    )


# ─── Writing ────────────────────────────────────────────────────────────────


def _check_title(title: Optional[str]) -> str:
    text = (title or "").strip()
    if not text:
        raise TaskError("This task has no title. Write what has to be done.")
    if len(text) > TASK_TITLE_MAX:
        raise TaskError(f"This title is too long. Keep it under {TASK_TITLE_MAX} characters.")
    return text


def _check_details(details: Optional[str]) -> Optional[str]:
    text = (details or "").strip()
    if len(text) > TASK_DETAILS_MAX:
        raise TaskError(f"These details are too long. Keep them under {TASK_DETAILS_MAX} characters.")
    return text or None


def _check_owner(db: Session, membership, owner_id: uuid.UUID) -> uuid.UUID:
    allowed = {p.id for p in people(db, membership)}
    if owner_id not in allowed:
        raise TaskError("This person cannot be given a task here. Pick a name from the list.")
    return owner_id


def _check_stop(db: Session, membership, project: Optional[Project], stop_id: Optional[uuid.UUID]) -> Optional[uuid.UUID]:
    if stop_id is None:
        return None
    if project is None:
        raise TaskError("This task has no project, so it cannot belong to a stop.")
    stop = scoped(db.query(ProjectStop), membership).filter(ProjectStop.id == stop_id, ProjectStop.project_id == project.id).first()
    if stop is None:
        raise TaskNotFound()
    return stop.id


def _snapshot(row: ProjectTask) -> dict:
    return audit.snapshot(row, TASK_AUDITED)


def _tell(db: Session, user_id: Optional[uuid.UUID], actor_id: uuid.UUID, company_id: uuid.UUID, project: Optional[Project], task: ProjectTask, *, kind: str, who: User) -> None:
    """One in-app row for one person, in their language, if they want it and
    are a member who may read the task. Never the actor themselves."""
    if user_id is None or user_id == actor_id:
        return
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None or user.status == UserStatus.deactivated:
        return
    if user_id not in _active_member_ids(db, company_id, {user_id}):
        return
    if not prefs.should_create_notification(user, "tasks"):
        return
    de = _language(user) == "de"
    name = _name(who)
    titles = {
        "assigned": (f"Neue Aufgabe von {name}", f"{name} gave you a task"),
        "done": (f"Aufgabe erledigt von {name}", f"{name} ticked off your task"),
        "reopened": (f"Aufgabe wieder geöffnet von {name}", f"{name} reopened your task"),
    }[kind]
    title = f"{titles[0] if de else titles[1]}: {task.title}"
    db.add(
        Notification(
            user_id=user_id,
            type=NotificationType.task,
            title=title[:255],
            body=project.name if project else ("Ohne Projekt" if de else "Without a project"),
            link=link_to(project, task),
            read=False,
        )
    )


def link_to(project: Optional[Project], task: Optional[ProjectTask] = None) -> str:
    if project is None:
        return "/planner?tab=tasks"
    return f"/projects/{project.id}?tab=overview#tasks" + (f"-{task.id}" if task else "")


def create_task(
    db: Session,
    membership,
    project: Optional[Project],
    *,
    title: str,
    details: Optional[str],
    owner_id: Optional[uuid.UUID],
    due_date: Optional[date],
    stop_id: Optional[uuid.UUID],
    actor: audit.Actor,
    starter_key: Optional[str] = None,
) -> ProjectTask:
    text = _check_title(title)
    me = membership.user
    owner = _check_owner(db, membership, owner_id or me.id)
    now = datetime.now(timezone.utc)
    row = ProjectTask(
        company_id=membership.company_id,
        project_id=project.id if project else None,
        stop_id=_check_stop(db, membership, project, stop_id),
        title=text,
        details=_check_details(details),
        owner_id=owner,
        created_by_id=me.id,
        due_date=due_date,
        status="open",
        assigned_at=now if owner != me.id else None,
        assigned_by_id=me.id if owner != me.id else None,
        starter_key=starter_key,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, TASK_CREATED, None, _snapshot(row), fields=TASK_AUDITED)
    _tell(db, owner, me.id, membership.company_id, project, row, kind="assigned", who=me)
    db.flush()
    return row


def _may_change(membership, row: ProjectTask) -> None:
    if row.created_by_id != membership.user.id and not membership.can("tasks.manage"):
        raise TaskError("Only the person who made a task, or a producer, admin or owner, can change it.")


def update_task(
    db: Session,
    membership,
    project: Optional[Project],
    row: ProjectTask,
    *,
    fields: dict,
    actor: audit.Actor,
) -> ProjectTask:
    _may_change(membership, row)
    before = _snapshot(row)
    me = membership.user
    owner_changed = False
    if "title" in fields:
        row.title = _check_title(fields["title"])
    if "details" in fields:
        row.details = _check_details(fields["details"])
    if "due_date" in fields:
        row.due_date = fields["due_date"]
    if "stop_id" in fields:
        row.stop_id = _check_stop(db, membership, project, fields["stop_id"])
    if "owner_id" in fields:
        if fields["owner_id"] is None:
            raise TaskError("A task needs an owner. Pick a name from the list.")
        new_owner = _check_owner(db, membership, fields["owner_id"])
        if new_owner != row.owner_id:
            row.owner_id = new_owner
            row.assigned_at = datetime.now(timezone.utc)
            row.assigned_by_id = me.id
            owner_changed = True
    db.flush()
    after = _snapshot(row)
    if before != after:
        audit.record(db, actor, row, TASK_ASSIGNED if owner_changed else TASK_CHANGED, before, after, fields=TASK_AUDITED)
    if owner_changed:
        _tell(db, row.owner_id, me.id, membership.company_id, project, row, kind="assigned", who=me)
    db.flush()
    return row


def set_done(db: Session, membership, project: Optional[Project], row: ProjectTask, *, done: bool, actor: audit.Actor) -> ProjectTask:
    """Tick or reopen. Anybody who may write tasks may do either to any task."""
    if (row.status == "done") == done:
        return row  # already so; ticking twice must not re-notify
    before = _snapshot(row)
    me = membership.user
    now = datetime.now(timezone.utc)
    row.status = "done" if done else "open"
    row.done_at = now if done else None
    row.done_by_id = me.id if done else None
    row.changed_at, row.changed_by_id, row.changed_kind = now, me.id, "done" if done else "reopened"
    db.flush()
    audit.record(db, actor, row, TASK_DONE if done else TASK_REOPENED, before, _snapshot(row), fields=TASK_AUDITED)
    _tell(db, row.created_by_id, me.id, membership.company_id, project, row, kind="done" if done else "reopened", who=me)
    db.flush()
    return row


def delete_task(db: Session, membership, row: ProjectTask, *, actor: audit.Actor) -> None:
    _may_change(membership, row)
    audit.record(db, actor, row, TASK_DELETED, _snapshot(row), None, fields=TASK_AUDITED)
    db.delete(row)
    db.flush()


# ─── Starter tasks ──────────────────────────────────────────────────────────


def starter_definitions() -> list[dict]:
    return json.loads(_STARTER_FILE.read_text(encoding="utf-8"))["tasks"]


def add_starter_tasks(db: Session, membership, project: Project, *, actor: audit.Actor) -> tuple[list[ProjectTask], list[str]]:
    """The short list every production starts with, dated from the first day.

    Adds what is missing and leaves what is there: a task counts as there when
    it carries the starter key, or has exactly the starter title (a person may
    have typed it already). The owner is the person who clicked."""
    language = _language(membership.user)
    existing = scoped(db.query(ProjectTask), membership).filter(ProjectTask.project_id == project.id).all()
    keys = {t.starter_key for t in existing if t.starter_key}
    titles = {t.title.casefold() for t in existing}
    added: list[ProjectTask] = []
    skipped: list[str] = []
    for item in starter_definitions():
        title = item["title"].get(language) or item["title"]["en"]
        if item["key"] in keys or title.casefold() in titles or item["title"]["en"].casefold() in titles or item["title"].get("de", "").casefold() in titles:
            skipped.append(title)
            continue
        added.append(
            create_task(
                db, membership, project,
                title=title, details=None, owner_id=None,
                due_date=project.start_date + timedelta(days=int(item["offset_days"])),
                stop_id=None, actor=actor, starter_key=item["key"],
            )
        )
    return added, skipped


# ─── The daily reminder settings ────────────────────────────────────────────


def check_lead_days(value: Optional[int]) -> Optional[int]:
    if value is not None and not 0 <= value <= MAX_LEAD_DAYS:
        raise TaskError(f"Days ahead must be between 0 and {MAX_LEAD_DAYS}.")
    return value
