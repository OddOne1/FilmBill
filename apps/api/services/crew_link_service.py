"""Crew confirm links (CL1): the rules behind the no-login page.

**What a link is.** One live link per crew assignment. Its address is a
bearer secret, so the page holds nothing worth stealing: the job's days, call
and wrap, place and role, never a rate, a budget, another person or another
booking. A link can answer an open question and nothing else.

**A yes books nobody** (Mathias, 2026-12-23): a producer may ask several people
for the same job. A yes is recorded as "available" (an event on the link, the
booking stays `scheduled`) and the producer books whom they want. A no sets
the booking to `declined`. After an answer the person can only *ask* the
producer for a change. A yes counts for the job as it stood: when the days,
times, place or role change before the person is booked, the page asks again.

**A read never changes anything.** Mail scanners open links, so `view` only
reads (`touch` writes a diagnostic timestamp that is never shown as "read").
Only `answer`, `request_change` and `set_updates` write, and they are `POST`s.

**An answer binds to what the person saw.** Every view carries a hash of the
terms (role, strip, days, call, wrap, place). The answer must send that hash
back; if the producer changed the job meanwhile it is refused with
`Changed` and the page shows the new terms.

**A no moves the status through the producers' own path**
(`crew_assignment_service.set_status`), with an `Actor` that has no user, so
the audit log, the clash rules and the dashboard to-dos all see a normal
booking change.

No commit anywhere in this module: the caller commits.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from ..config import settings
from ..models.activity import Notification, NotificationType
from ..models.catalog import Item
from ..models.company import Company, CompanyMembership
from ..models.crew import (
    ASSIGNMENT_BOOKED,
    ASSIGNMENT_CANCELLED,
    ASSIGNMENT_DECLINED,
    ASSIGNMENT_SCHEDULED,
    CrewAssignment,
    CrewAssignmentDay,
)
from ..models.crew_link import CrewLink, CrewLinkEvent
from ..models.party import Party
from ..models.project import Project, ProjectBlock, ProjectDay
from ..models.user import User
from . import audit, crew_assignment_service as assignments, item_names, secrets_service
from .ics import UID_SUFFIX, IcsEvent, render as render_ics
from .permissions import has_permission

#: A link stops working this long after the last day of the job.
LINGER = timedelta(days=7)
#: A job with no days yet: the link is good for this long from now.
NO_DAYS_VALIDITY = timedelta(days=30)
#: The ways a link is made known to somebody.
ASKED_KINDS = ("sent_email", "copied", "reminded")

STATE_ASK = "ask"
STATE_AVAILABLE = "available"  # said yes, not booked
STATE_YES = "yes"  # booked
STATE_NO = "no"
STATE_CANCELLED = "cancelled"
STATE_EXPIRED = "expired"


class LinkError(Exception):
    """Something the person or the producer can read and act on. Surfaces as a 409 or 422."""


class Changed(LinkError):
    """The job changed after the person looked at it."""


class Unavailable(LinkError):
    """The link no longer takes this action (already answered, expired, cancelled)."""


# ─── The token ──────────────────────────────────────────────────────────────


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def address(token: str) -> str:
    """The page address as a browser sees it (the web app serves `/c/<token>`)."""
    return f"{settings.frontend_url.rstrip('/')}/c/{token}"


def token_of(link: CrewLink) -> Optional[str]:
    """The secret, or None when it can no longer be decrypted (`jwt_secret` changed)."""
    return secrets_service.decrypt_secret(link.token_enc)


def find(db: Session, token: str) -> Optional[CrewLink]:
    """The live link for this secret, or None. Unknown and revoked are the same answer."""
    if not token or len(token) > 200:
        return None
    return (
        db.query(CrewLink)
        .filter(CrewLink.token_hash == hash_token(token), CrewLink.revoked_at.is_(None))
        .first()
    )


# ─── What the page shows ────────────────────────────────────────────────────


@dataclass
class TermsDay:
    date: date
    call_time: Optional[time]
    wrap_time: Optional[time]
    location: Optional[str]
    day_type: str


@dataclass
class Terms:
    project_name: str
    strip_name: str
    role_name: Optional[str]
    days: list[TermsDay]
    location: Optional[str]
    company_name: str
    company_phone: Optional[str]
    contact_name: Optional[str]
    person_name: str
    language: str
    timezone: str = "UTC"
    #: The role by id, not by name: the hash must not change with the page language.
    role_key: Optional[str] = None
    hash: str = ""


@dataclass
class View:
    state: str
    link: CrewLink
    assignment: CrewAssignment
    terms: Optional[Terms] = None
    #: The producer changed the job after the person was asked.
    changed: bool = False
    answered_at: Optional[datetime] = None
    reason: Optional[str] = None
    change_requested: bool = False
    extra: dict = field(default_factory=dict)


def language_for(party: Party, company: Company, project: Optional[Project] = None) -> str:
    """The project's main language, else the person's, else the company's."""
    for value in (project.language if project is not None else None, party.language, company.default_language):
        if value and value.lower().startswith("de"):
            return "de"
        if value and value.lower().startswith("en"):
            return "en"
    return "en"


def _terms_hash(terms: Terms) -> str:
    payload = {
        "project": terms.project_name,
        "strip": terms.strip_name,
        "role": terms.role_key,
        "days": [
            [d.date.isoformat(), d.call_time.isoformat() if d.call_time else None,
             d.wrap_time.isoformat() if d.wrap_time else None, d.location]
            for d in terms.days
        ],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _active_days(db: Session, assignment: CrewAssignment) -> list[CrewAssignmentDay]:
    return assignments.active_days(db, [assignment.id])[assignment.id]


def terms_for(
    db: Session, assignment: CrewAssignment, *, creator: Optional[User] = None, language: Optional[str] = None
) -> Terms:
    """What this person is being asked to do. Resolved like the call sheet and
    My schedule do: the person's own call and wrap, else the day's, else the
    strip's; the day's place, else the strip's. Off days are left out."""
    company = db.get(Company, assignment.company_id)
    project = db.get(Project, assignment.project_id)
    block = db.get(ProjectBlock, assignment.block_id)
    party = db.get(Party, assignment.party_id)
    language = language if language in ("en", "de") else language_for(party, company, project)
    role = db.get(Item, assignment.role_item_id) if assignment.role_item_id else None
    pdays = {
        d.date: d
        for d in db.query(ProjectDay).filter(
            ProjectDay.company_id == assignment.company_id,
            ProjectDay.block_id == block.id,
            ProjectDay.is_active.is_(True),
        )
    }
    days: list[TermsDay] = []
    for row in _active_days(db, assignment):
        pday = pdays.get(row.date)
        day_type = pday.type if pday else block.type
        if day_type == "off":
            continue
        days.append(
            TermsDay(
                date=row.date,
                call_time=row.call_time or (pday.call_time if pday else None) or block.default_call_time,
                wrap_time=row.wrap_time or (pday.wrap_time if pday else None) or block.default_wrap_time,
                location=(pday.location if pday else None) or block.location,
                day_type=day_type,
            )
        )
    terms = Terms(
        project_name=project.name,
        strip_name=assignments.strip_name(block),
        role_name=item_names.item_name(role, language) if role is not None else None,
        days=days,
        location=block.location,
        company_name=company.display_name,
        company_phone=company.phone,
        contact_name=" ".join(p for p in (creator.first_name, creator.last_name) if p) if creator else None,
        person_name=party.first_name or party.name,
        language=language,
        timezone=company.timezone or "UTC",
        role_key=str(assignment.role_item_id) if assignment.role_item_id else None,
    )
    terms.hash = _terms_hash(terms)
    return terms


def expiry_for(db: Session, assignment: CrewAssignment, *, now: Optional[datetime] = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    days = _active_days(db, assignment)
    if not days:
        return now + NO_DAYS_VALIDITY
    last = max(d.date for d in days) + LINGER
    return datetime.combine(last, time(23, 59, 59), tzinfo=timezone.utc)


# ─── Events ─────────────────────────────────────────────────────────────────


def record_event(
    db: Session,
    link: CrewLink,
    kind: str,
    *,
    actor: Optional[uuid.UUID] = None,
    terms_hash: Optional[str] = None,
    revision_number: Optional[int] = None,
    payload: Optional[dict] = None,
) -> CrewLinkEvent:
    # A time of our own, not the database's: `now()` is the START of the
    # transaction, so every event of one request would share it and their order
    # would be a coin toss.
    row = CrewLinkEvent(
        company_id=link.company_id,
        link_id=link.id,
        at=datetime.now(timezone.utc),
        kind=kind,
        actor=actor,
        terms_hash=terms_hash,
        revision_number=revision_number,
        payload=payload or {},
    )
    db.add(row)
    db.flush()
    return row


def events(db: Session, link: CrewLink) -> list[CrewLinkEvent]:
    return (
        db.query(CrewLinkEvent)
        .filter(CrewLinkEvent.company_id == link.company_id, CrewLinkEvent.link_id == link.id)
        .order_by(CrewLinkEvent.at, CrewLinkEvent.id)
        .all()
    )


def latest_answer(db: Session, assignment: CrewAssignment) -> Optional[CrewLinkEvent]:
    """The person's last yes or no, over every link this booking ever had: a
    new link must not forget what was said on the old one."""
    return (
        db.query(CrewLinkEvent)
        .join(CrewLink, CrewLink.id == CrewLinkEvent.link_id)
        .filter(
            CrewLinkEvent.company_id == assignment.company_id,
            CrewLink.assignment_id == assignment.id,
            CrewLinkEvent.kind.in_(("answered_yes", "answered_no")),
        )
        .order_by(CrewLinkEvent.at.desc(), CrewLinkEvent.id.desc())
        .first()
    )


#: What can supersede a "not this time": a new ask, or an answer of their own.
_SINCE_KINDS = ("sent_email", "copied", "reminded", "answered_yes", "answered_no", "told_filled", "told_booked")


def told_not_this_time(db: Session, assignment: CrewAssignment) -> bool:
    """The producer emailed this person "not this time", and has not asked again since."""
    newest = (
        db.query(CrewLinkEvent.kind)
        .join(CrewLink, CrewLink.id == CrewLinkEvent.link_id)
        .filter(
            CrewLinkEvent.company_id == assignment.company_id,
            CrewLink.assignment_id == assignment.id,
            CrewLinkEvent.kind.in_(_SINCE_KINDS),
        )
        .order_by(CrewLinkEvent.at.desc(), CrewLinkEvent.id.desc())
        .first()
    )
    return newest is not None and newest[0] == "told_filled"


def last_asked_hash(db: Session, link: CrewLink) -> Optional[str]:
    """The terms as they stood the last time the person was told about this job."""
    row = (
        db.query(CrewLinkEvent)
        .filter(
            CrewLinkEvent.company_id == link.company_id,
            CrewLinkEvent.link_id == link.id,
            CrewLinkEvent.kind.in_(ASKED_KINDS),
        )
        .order_by(CrewLinkEvent.at.desc(), CrewLinkEvent.id.desc())
        .first()
    )
    return row.terms_hash if row else None


# ─── Making and ending links (producers) ────────────────────────────────────


def live_link(db: Session, assignment: CrewAssignment) -> Optional[CrewLink]:
    return (
        db.query(CrewLink)
        .filter(
            CrewLink.company_id == assignment.company_id,
            CrewLink.assignment_id == assignment.id,
            CrewLink.revoked_at.is_(None),
        )
        .first()
    )


def _make(db: Session, assignment: CrewAssignment, user_id: Optional[uuid.UUID], now: datetime) -> tuple[CrewLink, str]:
    token = new_token()
    link = CrewLink(
        company_id=assignment.company_id,
        assignment_id=assignment.id,
        token_hash=hash_token(token),
        token_enc=secrets_service.encrypt_secret(token),
        created_by=user_id,
        expires_at=expiry_for(db, assignment, now=now),
    )
    db.add(link)
    db.flush()
    return link, token


def ensure_link(
    db: Session, assignment: CrewAssignment, *, user_id: Optional[uuid.UUID], now: Optional[datetime] = None
) -> tuple[CrewLink, str]:
    """The live link and its secret; made when there is none. A link whose
    secret cannot be read any more (the server's key changed) is replaced."""
    now = now or datetime.now(timezone.utc)
    if assignment.status == ASSIGNMENT_CANCELLED:
        raise LinkError("This person is no longer on this strip, so there is no link to make. Restore them first.")
    link = live_link(db, assignment)
    if link is not None:
        token = token_of(link)
        if token is not None:
            link.expires_at = expiry_for(db, assignment, now=now)
            return link, token
        return rotate(db, link, assignment, user_id=user_id, now=now)
    link, token = _make(db, assignment, user_id, now)
    creator = db.get(User, user_id) if user_id else None
    record_event(db, link, "created", actor=user_id, terms_hash=terms_for(db, assignment, creator=creator).hash)
    return link, token


def rotate(
    db: Session, link: CrewLink, assignment: CrewAssignment, *, user_id: Optional[uuid.UUID], now: Optional[datetime] = None
) -> tuple[CrewLink, str]:
    """A new address; the old one stops working at once. Updates stay as they were."""
    now = now or datetime.now(timezone.utc)
    old_updates = link.updates_on
    link.revoked_at = now
    record_event(db, link, "rotated", actor=user_id)
    db.flush()
    fresh, token = _make(db, assignment, user_id, now)
    fresh.updates_on = old_updates
    creator = db.get(User, user_id) if user_id else None
    record_event(db, fresh, "created", actor=user_id, terms_hash=terms_for(db, assignment, creator=creator).hash)
    return fresh, token


def revoke_for(db: Session, assignment: CrewAssignment, *, now: Optional[datetime] = None) -> None:
    """The person left the job: the address stops working."""
    link = live_link(db, assignment)
    if link is not None and link.revoked_at is None:
        link.revoked_at = now or datetime.now(timezone.utc)
        db.flush()


# ─── What a person sees ─────────────────────────────────────────────────────


def _header(db: Session, link: CrewLink, assignment: CrewAssignment, language: Optional[str]) -> dict:
    """Who to ask, for the pages that show no job (cancelled, expired)."""
    company = db.get(Company, link.company_id)
    party = db.get(Party, assignment.party_id)
    creator = db.get(User, link.created_by) if link.created_by else None
    return {
        "company_name": company.display_name,
        "company_phone": company.phone,
        "contact_name": " ".join(p for p in (creator.first_name, creator.last_name) if p) if creator else None,
        "person_name": party.first_name or party.name,
        "language": language if language in ("en", "de") else language_for(party, company, db.get(Project, assignment.project_id)),
    }


def view(
    db: Session, link: CrewLink, *, now: Optional[datetime] = None, language: Optional[str] = None
) -> View:
    """The state of the job for the person behind this link. Reads only."""
    now = now or datetime.now(timezone.utc)
    assignment = db.get(CrewAssignment, link.assignment_id)
    if assignment.status == ASSIGNMENT_CANCELLED:
        return View(state=STATE_CANCELLED, link=link, assignment=assignment, extra=_header(db, link, assignment, language))
    if now > link.expires_at:
        return View(state=STATE_EXPIRED, link=link, assignment=assignment, extra=_header(db, link, assignment, language))
    latest = latest_answer(db, assignment)
    declined_by_producer = assignment.status == ASSIGNMENT_DECLINED and (latest is None or latest.kind != "answered_no")
    if declined_by_producer or (assignment.status == ASSIGNMENT_SCHEDULED and told_not_this_time(db, assignment)):
        # Declined by the producer, or emailed "not this time": the page must
        # not claim the person said no. It shows no job, like a cancellation.
        return View(state=STATE_CANCELLED, link=link, assignment=assignment, extra=_header(db, link, assignment, language))
    creator = db.get(User, link.created_by) if link.created_by else None
    terms = terms_for(db, assignment, creator=creator, language=language)
    out = View(state=STATE_ASK, link=link, assignment=assignment, terms=terms)
    said_yes = latest is not None and latest.kind == "answered_yes"
    if assignment.status == ASSIGNMENT_BOOKED:
        out.state = STATE_YES
    elif assignment.status == ASSIGNMENT_DECLINED:
        out.state = STATE_NO
    elif said_yes and latest.terms_hash == terms.hash:
        out.state = STATE_AVAILABLE
    else:
        asked = last_asked_hash(db, link)
        out.changed = said_yes or (asked is not None and asked != terms.hash)
    if out.state != STATE_ASK and latest is not None:
        out.answered_at = latest.at
        out.reason = (latest.payload or {}).get("reason")
    if out.state != STATE_ASK:
        out.change_requested = any(
            e.kind == "change_requested" and (out.answered_at is None or e.at >= out.answered_at)
            for e in events(db, link)
        )
    return out


def touch(db: Session, link: CrewLink, *, now: Optional[datetime] = None) -> None:
    """A diagnostic timestamp, written at most once a minute. Never shown as "read"."""
    now = now or datetime.now(timezone.utc)
    if link.last_opened_at is None or now - link.last_opened_at > timedelta(minutes=1):
        link.last_opened_at = now


# ─── What a person does ─────────────────────────────────────────────────────


def _local_stamp(company: Company, now: datetime) -> str:
    try:
        zone = ZoneInfo(company.timezone or "UTC")
    except Exception:  # pragma: no cover - an unknown zone name
        zone = timezone.utc
    return now.astimezone(zone).strftime("%d %b %Y %H:%M")


def notify_planners(db: Session, link: CrewLink, title: str, body: str, project_id: uuid.UUID) -> int:
    """One notification to everybody in the company who may edit projects, and to whoever made the link."""
    company = db.get(Company, link.company_id)
    people: dict[uuid.UUID, bool] = {}
    for membership in db.query(CompanyMembership).filter(
        CompanyMembership.company_id == link.company_id, CompanyMembership.revoked_at.is_(None)
    ):
        if membership.is_active() and has_permission("projects.edit", membership.role, company):
            people[membership.user_id] = True
    if link.created_by:
        people[link.created_by] = True
    made = 0
    for user_id in people:
        user = db.get(User, user_id)
        if user is None or user.deleted_at is not None:
            continue
        db.add(
            Notification(
                user_id=user_id, type=NotificationType.crew, title=title[:200], body=body[:2000],
                link=f"/projects/{project_id}", read=False,
            )
        )
        made += 1
    db.flush()
    return made


def answer(
    db: Session,
    link: CrewLink,
    *,
    yes: bool,
    seen_hash: str,
    reason: Optional[str] = None,
    ip: Optional[str] = None,
    user_agent: Optional[str] = None,
    now: Optional[datetime] = None,
) -> View:
    """The person says yes or no to an open question. A yes books nothing; a no
    sets the booking to `declined`. Raises `Changed` when the job is not what
    they looked at, `Unavailable` when there is nothing to answer."""
    now = now or datetime.now(timezone.utc)
    current = view(db, link, now=now)
    if current.state == STATE_CANCELLED:
        raise Unavailable("This job is no longer going ahead for you, so there is nothing to answer.")
    if current.state == STATE_EXPIRED:
        raise Unavailable("This link is no longer valid, so it cannot take an answer. Ask your producer for a new one.")
    if current.state != STATE_ASK:
        raise Unavailable(
            "This job has been answered already. To change your answer, use “Change my answer” and your producer will be told."
        )
    if seen_hash != current.terms.hash:
        raise Changed("The details of this job changed since you opened it. Please read them again, then answer.")
    assignment = current.assignment
    party = db.get(Party, assignment.party_id)
    company = db.get(Company, link.company_id)
    reason = (reason or "").strip()[:500] or None
    actor = audit.Actor(user_id=None, company_id=link.company_id, ip=(ip or None) and ip[:64],
                        user_agent=(user_agent or None) and user_agent[:512])
    if not yes:
        stamp = _local_stamp(company, now)
        note = f"Declined by link, {stamp}: {reason}" if reason else f"Declined by link, {stamp}"
        assignments.set_status(
            db, row=assignment, name=party.name, wanted=ASSIGNMENT_DECLINED, note=note, actor=actor,
        )
    record_event(
        db, link, "answered_yes" if yes else "answered_no", terms_hash=current.terms.hash,
        payload={"reason": reason} if reason else {},
    )
    audit.record(
        db, actor, link, "crew_link.answered", None,
        {"answer": "yes" if yes else "no", "party_id": str(party.id), "assignment_id": str(assignment.id)},
        entity_type="crew_links",
    )
    if yes and not link.updates_on:
        link.updates_on = True
        record_event(db, link, "updates_on", payload={"how": "said yes"})
    where = f"{current.terms.strip_name} · {current.terms.project_name}"
    notify_planners(
        db, link,
        f"{party.name} {'is available for' if yes else 'declined'} {current.terms.strip_name}",
        f"{party.name} said yes to {where} by link. They are not booked yet: book them on the crew list."
        if yes
        else f"{party.name} said no to {where} by link." + (f" “{reason}”" if reason else ""),
        assignment.project_id,
    )
    return view(db, link, now=now)


def request_change(
    db: Session, link: CrewLink, *, note: Optional[str], ip: Optional[str] = None, now: Optional[datetime] = None
) -> View:
    """After an answer, the person can only tell the producer they want to change it."""
    now = now or datetime.now(timezone.utc)
    current = view(db, link, now=now)
    if current.state not in (STATE_AVAILABLE, STATE_YES, STATE_NO):
        raise Unavailable("There is no answer to change yet. Please answer the question first.")
    note = (note or "").strip()[:500] or None
    party = db.get(Party, current.assignment.party_id)
    record_event(db, link, "change_requested", terms_hash=current.terms.hash, payload={"note": note} if note else {})
    audit.record(
        db, audit.Actor(user_id=None, company_id=link.company_id, ip=(ip or None) and ip[:64]), link,
        "crew_link.change_requested", None, {"party_id": str(party.id)}, entity_type="crew_links",
    )
    notify_planners(
        db, link,
        f"{party.name} wants to change their answer",
        f"{party.name} asked to change their answer for {current.terms.strip_name} · {current.terms.project_name}."
        + (f" “{note}”" if note else ""),
        current.assignment.project_id,
    )
    return view(db, link, now=now)


def set_updates(db: Session, link: CrewLink, *, on: bool, now: Optional[datetime] = None) -> View:
    """The person stops (or restarts) the emails about this job. Never changes the booking."""
    now = now or datetime.now(timezone.utc)
    current = view(db, link, now=now)
    if current.state in (STATE_CANCELLED, STATE_EXPIRED):
        raise Unavailable("This link is no longer valid, so it cannot change your emails.")
    if link.updates_on != on:
        link.updates_on = on
        record_event(db, link, "updates_on" if on else "updates_off", payload={"how": "by the person"})
        if not on:
            party = db.get(Party, current.assignment.party_id)
            notify_planners(
                db, link, f"{party.name} stopped the emails about {current.terms.strip_name}",
                f"{party.name} no longer gets updates for {current.terms.strip_name} · {current.terms.project_name}. "
                "Their booking status is unchanged.",
                current.assignment.project_id,
            )
    return view(db, link, now=now)


# ─── The calendar entry ─────────────────────────────────────────────────────


def ics(view_: View, *, now: Optional[datetime] = None) -> str:
    """One calendar entry per working day, for the job as it stands now. Timed
    when call and wrap are both known, otherwise all day. Only what the page shows."""
    terms = view_.terms
    if terms is None:
        raise Unavailable("This link is no longer valid, so there is nothing to add to your calendar.")
    now = now or datetime.now(timezone.utc)
    try:
        zone = ZoneInfo(terms.timezone)
    except Exception:  # pragma: no cover
        zone = timezone.utc
    status = "CONFIRMED" if view_.assignment.status == ASSIGNMENT_BOOKED else "TENTATIVE"
    out = []
    for day in terms.days:
        description = "\n".join(
            p for p in (terms.role_name, f"{terms.contact_name} {terms.company_phone or ''}".strip() or None) if p
        )
        if day.call_time is not None and day.wrap_time is not None:
            start = datetime.combine(day.date, day.call_time, tzinfo=zone)
            finish = datetime.combine(day.date if day.wrap_time > day.call_time else day.date + timedelta(days=1), day.wrap_time, tzinfo=zone)
            begin, end = start.astimezone(timezone.utc), finish.astimezone(timezone.utc)
        else:
            begin = end = day.date
        out.append(
            IcsEvent(
                uid=f"crewlink-{view_.assignment.id}-{day.date:%Y%m%d}{UID_SUFFIX}",
                summary=f"{terms.project_name} · {terms.role_name or terms.strip_name}",
                start=begin,
                end=end,
                description=description or None,
                location=day.location,
                status=status,
            )
        )
    stamp = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
    return render_ics(out, name=terms.project_name, stamp=stamp, feed=False)


# ─── The producer's overview ────────────────────────────────────────────────


def chips(db: Session, company_id: uuid.UUID, project_id: uuid.UUID, *, now: Optional[datetime] = None) -> list[dict]:
    """One entry per person on the project (not cancelled): what the link says about them.
    Three queries, however many people. Reads only."""
    now = now or datetime.now(timezone.utc)
    rows = (
        db.query(CrewAssignment)
        .filter(
            CrewAssignment.company_id == company_id,
            CrewAssignment.project_id == project_id,
            CrewAssignment.status != ASSIGNMENT_CANCELLED,
        )
        .all()
    )
    ids = [r.id for r in rows]
    links_ = (
        db.query(CrewLink).filter(CrewLink.company_id == company_id, CrewLink.assignment_id.in_(ids)).all()
        if ids
        else []
    )
    by_assignment = {link.assignment_id: link for link in links_ if link.revoked_at is None}
    owner = {link.id: link.assignment_id for link in links_}
    # Every link's events: an answer given on a replaced link still counts.
    history: dict[uuid.UUID, list[CrewLinkEvent]] = {}
    if links_:
        for event in (
            db.query(CrewLinkEvent)
            .filter(CrewLinkEvent.company_id == company_id, CrewLinkEvent.link_id.in_(list(owner)))
            .order_by(CrewLinkEvent.at, CrewLinkEvent.id)
        ):
            history.setdefault(owner[event.link_id], []).append(event)
    out = []
    for row in rows:
        link = by_assignment.get(row.id)
        chip = {
            "assignment_id": row.id, "party_id": row.party_id, "status": row.status, "has_link": link is not None,
            "asked_at": None, "asked_via": None, "answer": None, "answered_at": None, "reason": None,
            "change_requested": False, "updates_on": False, "expired": False, "changed": False,
            "told": None, "told_at": None,
        }
        if link is not None:
            chip["updates_on"] = link.updates_on
            chip["expired"] = now > link.expires_at
        asked = answered = since = booked_mail = None
        for event in history.get(row.id, []):
            if event.kind in _SINCE_KINDS:
                since = event
            if event.kind == "told_booked":
                booked_mail = event
            current_link = link is not None and event.link_id == link.id
            if event.kind in ("sent_email", "reminded") and current_link:
                asked = (event, "email")
            elif event.kind == "copied" and current_link:
                asked = (event, "copied")
            elif event.kind in ("answered_yes", "answered_no"):
                answered = event
                chip["change_requested"] = False
            elif event.kind == "change_requested" and answered is not None:
                chip["change_requested"] = True
        if asked is not None:
            chip["asked_at"], chip["asked_via"] = asked[0].at, asked[1]
        if answered is not None:
            chip["answer"] = "yes" if answered.kind == "answered_yes" else "no"
            chip["answered_at"] = answered.at
            chip["reason"] = (answered.payload or {}).get("reason")
        if row.status == ASSIGNMENT_BOOKED and booked_mail is not None:
            chip["told"], chip["told_at"] = "booked", booked_mail.at
        elif row.status != ASSIGNMENT_BOOKED and since is not None and since.kind == "told_filled":
            chip["told"], chip["told_at"] = "filled", since.at
        if row.status == ASSIGNMENT_SCHEDULED:
            # Against what they said yes to, else against what they were last asked.
            seen = answered if chip["answer"] == "yes" else (asked[0] if asked else None)
            if seen is not None and seen.terms_hash:
                chip["changed"] = seen.terms_hash != terms_for(db, row).hash
        out.append(chip)
    return out
