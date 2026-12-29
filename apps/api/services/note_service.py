"""Notes on a project, a stop or a day, and the mentions in them (N1).

See `models/note.py` for what a note is. Rules in one place:

* **Who reads what.** Everybody who may open the project reads its notes
  (`notes.view`); a note marked *management only* is hidden from staff **by
  the query**, not by the screen.
* **Who may be mentioned.** A member of the company who can read *that* note.
  A mention of somebody who cannot is refused with their name, never dropped
  silently. A mention is stored in the body as `@[<user id>]`.
* **Who is told.** A new mention notifies the mentioned person once (in the
  app, and by mail as their settings say). An edit notifies only the people it
  adds. A reply also tells the author of the note replied to. Nobody is
  notified about their own note.
* **Mail leaves the app's access control**, so a management-only note's text is
  never put in a mail; the mail says that there is a note and where.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..config import settings
from ..models.activity import Notification, NotificationType
from ..models.company import CompanyMembership, CompanyRole
from ..models.note import NOTE_BODY_MAX, NoteAttachment, NoteMention, ProjectNote
from ..models.vault import VaultFile
from ..models.project import Project, ProjectBlock, ProjectDay, ProjectStop
from ..models.user import User, UserStatus
from ..schemas.note import NoteAttachmentOut, NoteAuthor, NotePart, NotePerson, NoteResponse
from . import notification_prefs as prefs
from . import vault_service
from .permissions import has_permission, scoped

MENTION = re.compile(r"@\[([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\]")

#: Who sees a note marked "management only".
MANAGEMENT_ROLES = frozenset({CompanyRole.owner, CompanyRole.admin, CompanyRole.accountant, CompanyRole.producer})
#: Who may remove somebody else's note.
MODERATORS = frozenset({CompanyRole.owner, CompanyRole.admin})

EXCERPT = 200


class NoteError(Exception):
    """A refusal with a sentence a person can read (422)."""


class NoteNotFound(Exception):
    """Another company's, a hidden or a missing note, stop or day (404)."""


def sees_management_notes(role: CompanyRole) -> bool:
    return role in MANAGEMENT_ROLES


# ─── Reading ────────────────────────────────────────────────────────────────


def _visible(db: Session, membership, project_id: uuid.UUID):
    query = scoped(db.query(ProjectNote), membership).filter(ProjectNote.project_id == project_id)
    if not sees_management_notes(membership.role):
        query = query.filter(ProjectNote.management_only.is_(False))
    return query


def get_note(db: Session, membership, project_id: uuid.UUID, note_id: uuid.UUID) -> ProjectNote:
    row = _visible(db, membership, project_id).filter(ProjectNote.id == note_id).first()
    if row is None:
        raise NoteNotFound()
    return row


def list_notes(
    db: Session,
    membership,
    project_id: uuid.UUID,
    *,
    stop_id: Optional[uuid.UUID] = None,
    day_id: Optional[uuid.UUID] = None,
    project_level: bool = False,
) -> list[ProjectNote]:
    query = _visible(db, membership, project_id)
    if day_id is not None:
        query = query.filter(ProjectNote.day_id == day_id)
    elif stop_id is not None:
        in_stop = [
            d for (d,) in scoped(db.query(ProjectDay.id), membership)
            .join(ProjectBlock, ProjectBlock.id == ProjectDay.block_id)
            .filter(ProjectDay.project_id == project_id, ProjectBlock.stop_id == stop_id)
            .all()
        ]
        condition = ProjectNote.stop_id == stop_id
        if in_stop:
            condition = condition | ProjectNote.day_id.in_(in_stop)
        query = query.filter(condition)
    elif project_level:
        query = query.filter(ProjectNote.stop_id.is_(None), ProjectNote.day_id.is_(None))
    rows = query.order_by(ProjectNote.created_at, ProjectNote.id).all()
    # A reply of a note that is not visible is not visible either.
    ids = {r.id for r in rows}
    return [r for r in rows if r.parent_id is None or r.parent_id in ids]


def _name(user: Optional[User]) -> str:
    if user is None:
        return ""
    return f"{user.first_name or ''} {user.last_name or ''}".strip() or user.email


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


def mentioned_ids(body: str) -> list[uuid.UUID]:
    seen: list[uuid.UUID] = []
    for raw in MENTION.findall(body or ""):
        value = uuid.UUID(raw)
        if value not in seen:
            seen.append(value)
    return seen


def responses(db: Session, membership, project_id: uuid.UUID, rows: list[ProjectNote]) -> list[NoteResponse]:
    """The wire shape: names resolved, bodies split, the caller's rights worked out."""
    user_ids: set[uuid.UUID] = {r.author_id for r in rows if r.author_id}
    for row in rows:
        if row.deleted_at is None:
            user_ids |= set(mentioned_ids(row.body))
    users = {u.id: u for u in db.query(User).filter(User.id.in_(list(user_ids))).all()} if user_ids else {}
    active = _active_member_ids(db, membership.company_id, user_ids)
    day_ids = [r.day_id for r in rows if r.day_id]
    day_stop: dict[uuid.UUID, Optional[uuid.UUID]] = {}
    if day_ids:
        for day_id, stop in (
            scoped(db.query(ProjectDay.id, ProjectBlock.stop_id), membership)
            .join(ProjectBlock, ProjectBlock.id == ProjectDay.block_id, isouter=True)
            .filter(ProjectDay.id.in_(day_ids))
            .all()
        ):
            day_stop[day_id] = stop
    me = membership.user.id
    attached = attachments_of(db, membership, [r.id for r in rows if r.deleted_at is None])
    out = []
    for row in rows:
        removed = row.deleted_at is not None
        parts: list[NotePart] = []
        if not removed:
            position = 0
            for match in MENTION.finditer(row.body):
                if match.start() > position:
                    parts.append(NotePart(kind="text", text=row.body[position:match.start()]))
                who = uuid.UUID(match.group(1))
                parts.append(
                    NotePart(kind="mention", text=_name(users.get(who)) or "?", user_id=who, former=who not in active)
                )
                position = match.end()
            if position < len(row.body):
                parts.append(NotePart(kind="text", text=row.body[position:]))
        author = users.get(row.author_id) if row.author_id else None
        mine = row.author_id == me
        out.append(
            NoteResponse(
                id=row.id,
                project_id=row.project_id,
                stop_id=row.stop_id,
                day_stop_id=day_stop.get(row.day_id) if row.day_id else None,
                day_id=row.day_id,
                day_date=row.day_date,
                day_removed=bool(row.day_date and row.day_id is None),
                parent_id=row.parent_id,
                author=(
                    NoteAuthor(id=author.id, name=_name(author), former=author.id not in active) if author else None
                ),
                body="" if removed else row.body,
                parts=parts,
                management_only=row.management_only,
                created_at=row.created_at,
                edited_at=row.edited_at,
                removed=removed,
                attachments=attached.get(row.id, []),
                can_edit=mine and not removed,
                can_remove=(mine or membership.role in MODERATORS) and not removed,
            )
        )
    return out


def people(db: Session, membership, *, management_only: bool = False) -> list[NotePerson]:
    """Who may be mentioned on a note: active members who can read it, by name."""
    rows = (
        db.query(User, CompanyMembership)
        .join(CompanyMembership, CompanyMembership.user_id == User.id)
        .filter(CompanyMembership.company_id == membership.company_id, CompanyMembership.revoked_at.is_(None))
        .all()
    )
    out: list[NotePerson] = []
    seen: set[uuid.UUID] = set()
    for user, record in rows:
        if user.id in seen or not record.is_active() or user.deleted_at is not None or user.status == UserStatus.deactivated:
            continue
        if not has_permission("notes.view", record.role, membership.company):
            continue
        if management_only and record.role not in MANAGEMENT_ROLES:
            continue
        seen.add(user.id)
        out.append(NotePerson(id=user.id, name=_name(user)))
    return sorted(out, key=lambda p: p.name.casefold())


# ─── Writing ────────────────────────────────────────────────────────────────


@dataclass
class Outbox:
    """Mails to send once the transaction has committed."""

    mails: list[dict]


def _check_body(body: str, *, has_documents: bool = False) -> str:
    text = (body or "").strip()
    if not text and not has_documents:
        raise NoteError("This note is empty. Type what the team should know, or attach a document.")
    if len(text) > NOTE_BODY_MAX:
        raise NoteError(f"This note is too long. Keep it under {NOTE_BODY_MAX} characters.")
    return text


def _check_mentions(db: Session, membership, text: str, *, management_only: bool) -> list[uuid.UUID]:
    wanted = mentioned_ids(text)
    if not wanted:
        return []
    allowed = {p.id for p in people(db, membership, management_only=management_only)}
    for user_id in wanted:
        if user_id in allowed:
            continue
        user = db.get(User, user_id)
        member = user_id in _active_member_ids(db, membership.company_id, {user_id})
        if user is None or not member:
            raise NoteError("A person you mentioned is not on this company's team. Pick the name from the list.")
        raise NoteError(
            f"{_name(user)} cannot read a management-only note, so they cannot be mentioned. "
            "Leave them out, or make the note visible to everyone."
        )
    return wanted


def _scope(db: Session, membership, project: Project, stop_id, day_id):
    if stop_id is not None and day_id is not None:
        raise NoteError("A note belongs to a stop or to a day, not to both.")
    stop = day = None
    if stop_id is not None:
        stop = scoped(db.query(ProjectStop), membership).filter(ProjectStop.id == stop_id, ProjectStop.project_id == project.id).first()
        if stop is None:
            raise NoteNotFound()
    if day_id is not None:
        day = scoped(db.query(ProjectDay), membership).filter(ProjectDay.id == day_id, ProjectDay.project_id == project.id).first()
        if day is None:
            raise NoteNotFound()
    return stop, day


def create_note(
    db: Session,
    membership,
    project: Project,
    *,
    body: str,
    stop_id: Optional[uuid.UUID],
    day_id: Optional[uuid.UUID],
    parent_id: Optional[uuid.UUID],
    management_only: bool,
    attachment_ids: Optional[list[uuid.UUID]] = None,
) -> tuple[ProjectNote, Outbox]:
    text = _check_body(body, has_documents=bool(attachment_ids))
    parent = None
    if parent_id is not None:
        parent = get_note(db, membership, project.id, parent_id)  # hidden or foreign parent = not found
        if parent.parent_id is not None or parent.deleted_at is not None:
            raise NoteError("A reply goes to the first note of a conversation, not to another reply.")
        stop_id, day_id, management_only = parent.stop_id, parent.day_id, parent.management_only
    if management_only and not sees_management_notes(membership.role):
        raise NoteError("Only owners, admins, accountants and producers can write a management-only note.")
    stop, day = _scope(db, membership, project, stop_id, day_id)
    wanted = _check_mentions(db, membership, text, management_only=management_only)
    files = _openable_files(db, membership, attachment_ids or [])
    row = ProjectNote(
        company_id=project.company_id,
        project_id=project.id,
        stop_id=stop.id if stop else None,
        day_id=day.id if day else None,
        day_date=day.date if day else (parent.day_date if parent else None),
        parent_id=parent.id if parent else None,
        author_id=membership.user.id,
        body=text,
        management_only=management_only,
    )
    db.add(row)
    db.flush()
    _attach(db, membership, row, files)
    notify = list(wanted)
    reply_to = parent.author_id if parent is not None else None
    outbox = Outbox(mails=[])
    for user_id in wanted:
        db.add(NoteMention(company_id=project.company_id, note_id=row.id, user_id=user_id))
    db.flush()
    _notify(db, membership, project, row, mentioned=notify, replied_to=reply_to, outbox=outbox)
    return row, outbox


def update_note(
    db: Session, membership, project: Project, note: ProjectNote, *, body: str, attachment_ids: Optional[list[uuid.UUID]] = None
) -> tuple[ProjectNote, Outbox]:
    if note.deleted_at is not None:
        raise NoteNotFound()
    if note.author_id != membership.user.id:
        raise NoteError("Only the person who wrote a note can change it.")
    if attachment_ids is not None:
        carries = bool(attachment_ids)
    else:
        carries = scoped(db.query(NoteAttachment.id), membership).filter(NoteAttachment.note_id == note.id).first() is not None
    text = _check_body(body, has_documents=carries)
    wanted = _check_mentions(db, membership, text, management_only=note.management_only)
    already = {m.user_id for m in scoped(db.query(NoteMention), membership).filter(NoteMention.note_id == note.id).all()}
    added = [u for u in wanted if u not in already]
    if text != note.body:
        note.body = text
        note.edited_at = datetime.now(timezone.utc)
    for user_id in added:
        db.add(NoteMention(company_id=note.company_id, note_id=note.id, user_id=user_id))
    db.flush()
    if attachment_ids is not None:
        _set_attachments(db, membership, note, attachment_ids)
    outbox = Outbox(mails=[])
    _notify(db, membership, project, note, mentioned=added, replied_to=None, outbox=outbox)
    return note, outbox


def remove_note(db: Session, membership, note: ProjectNote) -> None:
    if note.deleted_at is not None:
        raise NoteNotFound()
    if note.author_id != membership.user.id and membership.role not in MODERATORS:
        raise NoteError("Only the person who wrote a note, or an owner or admin, can remove it.")
    note.deleted_at = datetime.now(timezone.utc)
    db.flush()



# ─── Documents on a note (V3b) ──────────────────────────────────────────────

ATTACHMENT_REFUSED = (
    "One of the documents you chose cannot be opened by you. Remove it from the note, "
    "or ask an owner or admin for access to its folder."
)


def attachments_of(db: Session, membership, note_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[NoteAttachmentOut]]:
    """What each note carries, as this reader may see it: a document in a folder they cannot open, or one in the
    trash, says so and never gives its name."""
    if not note_ids:
        return {}
    links = (
        scoped(db.query(NoteAttachment), membership)
        .filter(NoteAttachment.note_id.in_(note_ids))
        .order_by(NoteAttachment.created_at, NoteAttachment.id)
        .all()
    )
    if not links:
        return {}
    files = {f.id: f for f in scoped(db.query(VaultFile), membership).filter(VaultFile.id.in_({l.file_id for l in links}))}
    access = vault_service.Access.build(db, membership)
    openable = [f for f in files.values() if f.deleted_at is None and f.folder_id in access.by_id and access.level(access.by_id[f.folder_id]) is not None]
    versions = vault_service.versions_of(db, [f.id for f in openable])
    shown = {f.id for f in openable}
    out: dict[uuid.UUID, list[NoteAttachmentOut]] = {}
    for link in links:
        file = files.get(link.file_id)
        if file is not None and file.id in shown and versions[file.id]:
            v = versions[file.id][-1]
            item = NoteAttachmentOut(
                id=link.id, status="ok", file_id=file.id, folder_id=file.folder_id, name=file.name, content_type=v.content_type,
                size_bytes=v.size_bytes,
                thumb_url=vault_service.link_for(v, download=False, thumb=True) if v.thumb_key else None,
            )
        elif file is None or file.deleted_at is not None:
            item = NoteAttachmentOut(id=link.id, status="removed")
        else:
            item = NoteAttachmentOut(id=link.id, status="hidden")
        out.setdefault(link.note_id, []).append(item)
    return out


def _openable_files(db: Session, membership, ids: list[uuid.UUID]) -> list[VaultFile]:
    """The documents named, in the order given, each one the writer may open now; anything else is refused."""
    wanted = list(dict.fromkeys(ids))
    if not wanted:
        return []
    found = {f.id: f for f in scoped(db.query(VaultFile), membership).filter(VaultFile.id.in_(wanted), VaultFile.deleted_at.is_(None))}
    access = vault_service.Access.build(db, membership)
    out = []
    for file_id in wanted:
        file = found.get(file_id)
        folder = access.by_id.get(file.folder_id) if file else None
        if file is None or folder is None or access.level(folder) is None:
            raise NoteError(ATTACHMENT_REFUSED)
        out.append(file)
    return out


def _attach(db: Session, membership, note: ProjectNote, files: list[VaultFile]) -> None:
    # One transaction has one `now()`, so rows added together would tie and come back in any order. A microsecond
    # apart keeps them in the order the person chose them, however many there are (D368).
    first = datetime.now(timezone.utc)
    for place, file in enumerate(files):
        db.add(NoteAttachment(
            company_id=note.company_id, note_id=note.id, file_id=file.id, added_by=membership.user.id,
            created_at=first + timedelta(microseconds=place),
        ))
    db.flush()


def _set_attachments(db: Session, membership, note: ProjectNote, ids: list[uuid.UUID]) -> None:
    """Exactly `ids` stay among what the writer can see. A document they cannot open stays (they could not know of
    it); one in the trash is let go, so an edit tidies up "File removed"."""
    files = _openable_files(db, membership, ids)
    keep = {f.id for f in files}
    access = vault_service.Access.build(db, membership)
    current = scoped(db.query(NoteAttachment), membership).filter(NoteAttachment.note_id == note.id).all()
    known = {l.file_id: l for l in current}
    by_id = {f.id: f for f in scoped(db.query(VaultFile), membership).filter(VaultFile.id.in_(list(known)))} if known else {}
    for file_id, link in known.items():
        file = by_id.get(file_id)
        folder = access.by_id.get(file.folder_id) if file else None
        visible = file is not None and file.deleted_at is None and folder is not None and access.level(folder) is not None
        trashed = file is None or file.deleted_at is not None
        if file_id not in keep and (visible or trashed):
            db.delete(link)
    db.flush()
    _attach(db, membership, note, [f for f in files if f.id not in known])


# ─── Telling people ─────────────────────────────────────────────────────────


def _language(user: User) -> str:
    value = (user.preferences or {}).get("language") if isinstance(user.preferences, dict) else None
    return value if value in ("en", "de") else "en"


def _where(db: Session, project: Project, note: ProjectNote, language: str) -> str:
    de = language == "de"
    if note.stop_id:
        stop = db.get(ProjectStop, note.stop_id)
        return f"{project.name} · {stop.name if stop else ''}".rstrip(" ·")
    if note.day_date:
        return f"{project.name} · {note.day_date.strftime('%d.%m.%Y') if de else note.day_date.strftime('%d %b %Y')}"
    return project.name


def _plain(db: Session, body: str) -> str:
    ids = mentioned_ids(body)
    names = {u.id: _name(u) for u in db.query(User).filter(User.id.in_(ids)).all()} if ids else {}
    return MENTION.sub(lambda m: "@" + names.get(uuid.UUID(m.group(1)), "?"), body)


def link_to(project: Project, note: ProjectNote) -> str:
    return f"/projects/{project.id}?tab=documents&sub=notes&note={note.id}"


def _notify(db: Session, membership, project: Project, note: ProjectNote, *, mentioned, replied_to, outbox: Outbox) -> None:
    """In-app rows now; mails queued in `outbox` for after the commit."""
    me = membership.user
    targets: list[tuple[uuid.UUID, str]] = []
    for user_id in mentioned:
        targets.append((user_id, "mention"))
    if replied_to is not None and replied_to not in mentioned:
        targets.append((replied_to, "reply"))
    for user_id, kind in targets:
        if user_id == me.id:
            continue
        user = db.get(User, user_id)
        if user is None or user.deleted_at is not None or user.status == UserStatus.deactivated:
            continue
        if user_id not in _active_member_ids(db, note.company_id, {user_id}):
            continue
        if not prefs.should_create_notification(user, "mentions"):
            continue
        language = _language(user)
        de = language == "de"
        who = _name(me)
        where = _where(db, project, note, language)
        if kind == "mention":
            title = f"Erwähnung von {who}: {where}" if de else f"{who} mentioned you on {where}"
        else:
            title = f"Antwort von {who} auf eine Notiz: {where}" if de else f"{who} replied to your note on {where}"
        excerpt = _plain(db, note.body)
        excerpt = excerpt if len(excerpt) <= EXCERPT else excerpt[: EXCERPT - 1] + "…"
        link = link_to(project, note)
        db.add(Notification(user_id=user_id, type=NotificationType.note, title=title[:255], body=excerpt, link=link, read=False))
        if prefs.should_send_email(user, "mentions"):
            base = (settings.frontend_url or "").rstrip("/")
            outbox.mails.append(
                {
                    "to_email": user.email,
                    "subject": title[:200],
                    "heading": title[:200],
                    "text": ("Eine Notiz im Projekt wartet." if de else "A note in a project is waiting for you."),
                    "link": base + link,
                    "button": "Notiz öffnen" if de else "Open the note",
                    # Mail is outside the app's access control: no text of a management-only note.
                    "quote": None if note.management_only else _plain(db, note.body)[:1000],
                    "language": language,
                }
            )
    db.flush()


def dispatch(outbox: Outbox) -> None:
    """Hand the mails to the worker. Call AFTER the commit; never raises."""
    if not outbox.mails:
        return
    try:
        from ..tasks.celery_app import send_task_safe
        from ..tasks.email_tasks import send_notification_email

        for job in outbox.mails:
            to_email = job["to_email"]
            send_task_safe(send_notification_email, to_email, **{k: v for k, v in job.items() if k != "to_email"})
    except Exception:  # pragma: no cover - a mail that cannot be queued must not undo the note
        import logging

        logging.getLogger(__name__).warning("Could not queue a mention mail", exc_info=True)
