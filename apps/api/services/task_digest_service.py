"""The daily task reminder (N2).

One reminder per person per **slot** per local day. A slot is the three
things a project may set for itself: the time of day, the time zone and how
many days ahead "coming up" looks (`task_service.Reminder`). A person who
works on projects with the same slot gets one reminder over all of them; a
project with its own slot gets its own.

**What is in it.** The person's open tasks, in four groups: overdue, due
today, coming up (within the days ahead) and **without a due date** (a task
without a date is never silently forgotten). Plus what changed for them since
their last reminder of the slot: tasks given to them by somebody else, and
tasks they made that a colleague ticked or reopened.

**When nothing is sent.** Nothing to say = no notification and no mail, and
no log row, so a task made later in the window still gets its reminder.

**When it is sent.** From the slot's time until six hours later, in the
slot's zone. The job runs every 15 minutes, so a worker that was down for an
hour still delivers; one that was down all morning does not send yesterday's
reminder at night.

**General tasks** (no project) follow the company's own slot, so they arrive
in the same reminder as the projects that keep the company's time.

**Who.** Active members who may read tasks. The person's own setting for the
`tasks` category decides the in-app row and the mail (`notification_prefs`).
The wording is the recipient's language.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..models.activity import Notification, NotificationType
from ..models.company import Company, CompanyMembership
from ..models.project import Project
from ..models.task import ProjectTask, TaskDigestLog
from ..models.user import User, UserStatus
from . import notification_prefs as prefs
from .permissions import has_permission
from .task_service import CLOSED_PROJECT_STATUSES, Reminder, _language, _name, effective_reminder

logger = logging.getLogger(__name__)

#: How long after its time a slot may still be sent.
WINDOW = timedelta(hours=6)
#: With no earlier reminder, "what changed" looks back this far.
FIRST_LOOKBACK = timedelta(hours=24)
#: A group longer than this ends with "… and N more".
MAX_PER_GROUP = 10


@dataclass
class Line:
    title: str
    project: str
    due: Optional[date] = None
    by: str = ""


@dataclass
class Content:
    overdue: list[Line] = field(default_factory=list)
    today: list[Line] = field(default_factory=list)
    soon: list[Line] = field(default_factory=list)
    nodate: list[Line] = field(default_factory=list)
    assigned: list[Line] = field(default_factory=list)
    ticked: list[Line] = field(default_factory=list)
    reopened: list[Line] = field(default_factory=list)
    project_ids: set[uuid.UUID] = field(default_factory=set)

    def count(self) -> int:
        return sum(len(g) for g in (self.overdue, self.today, self.soon, self.nodate, self.assigned, self.ticked, self.reopened))

    def empty(self) -> bool:
        return self.count() == 0


# ─── What to say ────────────────────────────────────────────────────────────

_TEXT = {
    "en": {
        "overdue": "Overdue", "today": "Due today", "soon": "Coming up", "nodate": "No due date",
        "assigned": "Given to you", "ticked": "Ticked off by a colleague", "reopened": "Reopened by a colleague",
        "more": "… and {n} more", "by": "from {who}", "ticked_by": "by {who}", "button": "Open the project",
        "intro": "Your tasks for today.", "title": "Your tasks",
        "t_overdue": "{n} overdue", "t_today": "{n} due today", "t_soon": "{n} coming up", "t_nodate": "{n} without a date",
        "t_news": "{n} news",
    },
    "de": {
        "overdue": "Überfällig", "today": "Heute fällig", "soon": "Demnächst fällig", "nodate": "Ohne Fälligkeitsdatum",
        "assigned": "Neu zugewiesen", "ticked": "Von Kolleg:innen erledigt", "reopened": "Von Kolleg:innen wieder geöffnet",
        "more": "… und {n} weitere", "by": "von {who}", "ticked_by": "durch {who}", "button": "Projekt öffnen",
        "intro": "Die Aufgaben für heute.", "title": "Aufgaben",
        "t_overdue": "{n} überfällig", "t_today": "{n} heute fällig", "t_soon": "{n} demnächst", "t_nodate": "{n} ohne Datum",
        "t_news": "{n} Neuigkeiten",
    },
}


def _date(value: date, language: str) -> str:
    return value.strftime("%d.%m.%Y") if language == "de" else value.strftime("%d %b %Y")


def compose(content: Content, language: str) -> tuple[str, str]:
    """(title, body) in the recipient's language. Pure: no database."""
    t = _TEXT[language if language in _TEXT else "en"]
    counts = [
        ("overdue", len(content.overdue)), ("today", len(content.today)), ("soon", len(content.soon)),
        ("nodate", len(content.nodate)),
    ]
    news = len(content.assigned) + len(content.ticked) + len(content.reopened)
    parts = [t["t_" + key].format(n=n) for key, n in counts if n]
    if news:
        parts.append(t["t_news"].format(n=news))
    title = f"{t['title']}: " + ", ".join(parts)

    def group(key: str, lines: list[Line], with_date: bool) -> list[str]:
        if not lines:
            return []
        out = [t[key] + ":"]
        for line in lines[:MAX_PER_GROUP]:
            text = f"• {line.title} ({line.project})" if line.project else f"• {line.title}"
            if with_date and line.due:
                text += f" · {_date(line.due, language)}"
            if line.by:
                text += " · " + (t["by"] if key == "assigned" else t["ticked_by"]).format(who=line.by)
            out.append(text)
        if len(lines) > MAX_PER_GROUP:
            out.append(t["more"].format(n=len(lines) - MAX_PER_GROUP))
        out.append("")
        return out

    body: list[str] = []
    body += group("overdue", content.overdue, True)
    body += group("today", content.today, False)
    body += group("soon", content.soon, True)
    body += group("nodate", content.nodate, False)
    body += group("assigned", content.assigned, False)
    body += group("ticked", content.ticked, False)
    body += group("reopened", content.reopened, False)
    return title, "\n".join(body).strip()


# ─── Who is due what ────────────────────────────────────────────────────────


def _slot_start(day: date, reminder: Reminder) -> Optional[datetime]:
    try:
        return datetime.combine(day, reminder.time, tzinfo=ZoneInfo(reminder.timezone))
    except (ZoneInfoNotFoundError, ValueError):
        return None


def due_day(reminder: Reminder, now: datetime) -> Optional[date]:
    """The local day whose reminder may be sent now, or None. Looks at today's
    and yesterday's so a late-evening slot still counts after midnight."""
    try:
        local = now.astimezone(ZoneInfo(reminder.timezone))
    except (ZoneInfoNotFoundError, ValueError):
        return None
    for day in (local.date(), local.date() - timedelta(days=1)):
        start = _slot_start(day, reminder)
        if start is not None and start <= local < start + WINDOW:
            return day
    return None


def _in_slot(project_ids: list[uuid.UUID], general: bool):
    """The tasks a slot covers: its projects', and the general ones when the
    slot is the company's own."""
    in_projects = ProjectTask.project_id.in_(project_ids)
    return or_(in_projects, ProjectTask.project_id.is_(None)) if general else in_projects


def build_content(
    db: Session,
    company_id: uuid.UUID,
    user: User,
    project_ids: list[uuid.UUID],
    reminder: Reminder,
    day: date,
    since: datetime,
    general: bool = False,
) -> Content:
    """What this person is to be told for the projects of one slot."""
    content = Content()
    projects = {p.id: p for p in db.query(Project).filter(Project.company_id == company_id, Project.id.in_(project_ids)).all()}
    soon_until = day + timedelta(days=reminder.lead_days)
    rows = (
        db.query(ProjectTask)
        .filter(ProjectTask.company_id == company_id, _in_slot(project_ids, general))
        .order_by(ProjectTask.due_date.asc().nullslast(), ProjectTask.created_at, ProjectTask.id)
        .all()
    )
    names: dict[uuid.UUID, str] = {}

    def who(user_id: Optional[uuid.UUID]) -> str:
        if user_id is None:
            return ""
        if user_id not in names:
            names[user_id] = _name(db.get(User, user_id))
        return names[user_id]

    for row in rows:
        project = projects.get(row.project_id)
        if project is None and row.project_id is not None:
            continue
        name = project.name if project else ""
        line = Line(row.title, name, row.due_date)
        mine = row.owner_id == user.id
        if row.status == "open" and mine:
            if row.due_date is None:
                bucket = content.nodate
            elif row.due_date < day:
                bucket = content.overdue
            elif row.due_date == day:
                bucket = content.today
            elif row.due_date <= soon_until:
                bucket = content.soon
            else:
                bucket = None
            if bucket is not None:
                bucket.append(line)
                content.project_ids.add(row.project_id)
        # News. Never about the person's own actions.
        if row.status == "open" and mine and row.assigned_at and row.assigned_at > since and row.assigned_by_id not in (None, user.id):
            content.assigned.append(Line(row.title, name, row.due_date, who(row.assigned_by_id)))
            content.project_ids.add(row.project_id)
        if row.created_by_id == user.id and row.changed_at and row.changed_at > since and row.changed_by_id not in (None, user.id):
            target = content.ticked if row.changed_kind == "done" and row.status == "done" else content.reopened if row.changed_kind == "reopened" and row.status == "open" else None
            if target is not None:
                target.append(Line(row.title, name, row.due_date, who(row.changed_by_id)))
                content.project_ids.add(row.project_id)
    return content


def _candidates(db: Session, company_id: uuid.UUID, project_ids: list[uuid.UUID], general: bool = False) -> set[uuid.UUID]:
    rows = db.query(ProjectTask).filter(ProjectTask.company_id == company_id, _in_slot(project_ids, general)).all()
    out: set[uuid.UUID] = set()
    for row in rows:
        if row.status == "open" and row.owner_id:
            out.add(row.owner_id)
        if row.created_by_id and row.changed_at:
            out.add(row.created_by_id)
    return out


def _eligible(db: Session, company: Company, user: User) -> bool:
    if user.deleted_at is not None or user.status == UserStatus.deactivated:
        return False
    record = (
        db.query(CompanyMembership)
        .filter(CompanyMembership.company_id == company.id, CompanyMembership.user_id == user.id, CompanyMembership.revoked_at.is_(None))
        .first()
    )
    return record is not None and record.is_active() and has_permission("tasks.view", record.role, company)


@dataclass
class Mail:
    to_email: str
    kwargs: dict


def run_due(db: Session, now: Optional[datetime] = None) -> dict:
    """Send every reminder that is due. Returns counts, for the log."""
    now = now or datetime.now(timezone.utc)
    sent = 0
    mails: list[Mail] = []
    company_ids = [c for (c,) in db.query(ProjectTask.company_id).distinct().all()]
    for company_id in company_ids:
        company = db.get(Company, company_id)
        if company is None:
            continue
        projects = (
            db.query(Project)
            .filter(
                Project.company_id == company_id,
                Project.id.in_(db.query(ProjectTask.project_id).filter(ProjectTask.company_id == company_id)),
                Project.status.notin_(CLOSED_PROJECT_STATUSES),
            )
            .all()
        )
        slots: dict[str, tuple[Reminder, list[uuid.UUID]]] = {}
        for project in projects:
            reminder = effective_reminder(company, project)
            slots.setdefault(reminder.key, (reminder, []))[1].append(project.id)
        company_key = None
        if db.query(ProjectTask.id).filter(ProjectTask.company_id == company_id, ProjectTask.project_id.is_(None)).first():
            reminder = effective_reminder(company, None)
            company_key = reminder.key
            slots.setdefault(company_key, (reminder, []))
        for key, (reminder, project_ids) in slots.items():
            general = key == company_key
            day = due_day(reminder, now)
            if day is None:
                continue
            for user_id in _candidates(db, company_id, project_ids, general):
                user = db.get(User, user_id)
                if user is None or not _eligible(db, company, user):
                    continue
                if db.query(TaskDigestLog).filter_by(user_id=user_id, company_id=company_id, slot=key, local_date=day).first():
                    continue
                in_app = prefs.should_create_notification(user, "tasks")
                by_mail = prefs.should_send_email(user, "tasks")
                if not in_app and not by_mail:
                    continue
                last = (
                    db.query(TaskDigestLog.sent_at)
                    .filter_by(user_id=user_id, company_id=company_id, slot=key)
                    .order_by(TaskDigestLog.sent_at.desc())
                    .first()
                )
                since = last[0] if last else now - FIRST_LOOKBACK
                content = build_content(db, company_id, user, project_ids, reminder, day, since, general)
                if content.empty():
                    continue
                try:
                    with db.begin_nested():
                        db.add(TaskDigestLog(company_id=company_id, user_id=user_id, slot=key, local_date=day, item_count=content.count()))
                        db.flush()
                except IntegrityError:  # another beat process was first
                    continue
                language = _language(user)
                title, body = compose(content, language)
                single = next(iter(content.project_ids)) if len(content.project_ids) == 1 else None
                if single:
                    link = f"/projects/{single}?tab=overview"
                else:
                    # Only general tasks: the planner is where they are.
                    link = "/planner?tab=tasks" if content.project_ids == {None} else "/"
                if in_app:
                    db.add(Notification(user_id=user_id, type=NotificationType.task, title=title[:255], body=body[:2000], link=link, read=False))
                if by_mail:
                    t = _TEXT[language if language in _TEXT else "en"]
                    base = (settings.frontend_url or "").rstrip("/")
                    mails.append(
                        Mail(user.email, {
                            "subject": title[:200], "heading": title[:200], "text": t["intro"], "link": base + link,
                            "button": t["button"] if single else ("Aufgaben öffnen" if language == "de" else "Open FilmBill"),
                            "quote": body, "language": language,
                        })
                    )
                sent += 1
        db.commit()
    _dispatch(mails)
    return {"reminders": sent, "mails": len(mails)}


def _dispatch(mails: list[Mail]) -> None:
    """Hand the mails to the worker. After the commit; never raises."""
    if not mails:
        return
    try:
        from ..tasks.celery_app import send_task_safe
        from ..tasks.email_tasks import send_notification_email

        for mail in mails:
            send_task_safe(send_notification_email, mail.to_email, **mail.kwargs)
    except Exception:  # pragma: no cover - a mail that cannot be queued must not undo the reminder
        logger.warning("Could not queue a task reminder mail", exc_info=True)
