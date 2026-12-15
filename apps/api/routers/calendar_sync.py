"""Calendar sync, first step (CAL1): what goes into my calendar, and my feed's secret address.

* `GET/PUT /me/calendar…` — the global choice of categories; the feed.
* `GET/PUT /projects/{id}/calendar-sync` — this person's choice for one project.
* `GET /calendar/feed/{token}.ics` — **the one unauthenticated route that returns
  business data**: the address *is* the credential. It answers 404 for an unknown
  or revoked token and for a person who lost access, re-checks the person's
  permissions on every request (nothing is cached across permission changes),
  and is rate limited per address when the token is wrong.

Everything under `/me` and `/projects/…` is the signed-in person's own: the
person comes from the login, never from the request, so there is no way to read
or change someone else's choices.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from ..config import settings
from ..core import i18n
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, current_membership, require
from ..models.calendar_sync import CalendarFeedToken, CalendarProjectOverride, CalendarSyncPrefs
from ..models.project import Project
from ..schemas.calendar_sync import (
    CalendarCategoriesWrite,
    CalendarFeedCreated,
    CalendarFeedInfo,
    CalendarProjectChoice,
    CalendarSettings,
    FeedCalendar,
    ProjectCalendarSync,
    ProjectCalendarSyncWrite,
)
from ..services import audit
from ..services import calendar_feed_service as feed
from ..services import calendar_scope as scope_service
from ..services import redis_service
from ..services.permissions import scoped
from .projects import _project_or_404

router = APIRouter(tags=["calendar"])

#: A feed read at most once a minute updates `last_fetched_at`; a calendar app
#: that polls every few minutes should not write a row each time.
_TOUCH_AFTER = timedelta(minutes=1)
#: Wrong tokens per address: 30 in ten minutes.
_MISS_LIMIT = 30
_MISS_WINDOW = 600


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _own_feed(db: Session, membership: Membership, calendar: str = scope_service.CHOICE):
    return (
        scoped(db.query(CalendarFeedToken), membership)
        .filter(CalendarFeedToken.user_id == membership.user.id, CalendarFeedToken.calendar == calendar)
        .first()
    )


def _own_feeds(db: Session, membership: Membership):
    return (
        scoped(db.query(CalendarFeedToken), membership)
        .filter(CalendarFeedToken.user_id == membership.user.id)
        .order_by(CalendarFeedToken.created_at)
        .all()
    )


def _check_calendar(db: Session, membership: Membership, calendar: str) -> None:
    """A person may make an address only for a calendar that could hold
    something for them (the same rule that decides what is offered)."""
    if calendar != scope_service.CHOICE and calendar not in scope_service.feed_calendars(
        scope_service.available(db, membership)
    ):
        _unprocessable("This calendar is not available to you, so it has no address to make.")


def _feed_url(token: str) -> str:
    return f"{settings.frontend_url}/api/calendar/feed/{token}.ics"


def _unprocessable(detail: str):
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


# ─── My settings ────────────────────────────────────────────────────────────


@router.get("/me/calendar", response_model=CalendarSettings)
def read_my_calendar(
    db: Session = Depends(get_db), membership: Membership = Depends(current_membership)
):
    scope = scope_service.load(db, membership)
    events = feed.collect(db, membership, language=i18n.current_language())
    counts = feed.counts(events)
    names = dict(
        scoped(db.query(Project.id, Project.name), membership)
        .filter(Project.id.in_(list(scope.overrides)))
        .all()
    ) if scope.overrides else {}
    projects = [
        CalendarProjectChoice(
            project_id=project_id,
            project_name=names[project_id],
            mode=mode,
            categories=scope_service.clean(categories, scope.allowed) if mode == "only" else [],
        )
        for project_id, (mode, categories) in scope.overrides.items()
        if project_id in names
    ]
    projects.sort(key=lambda p: p.project_name.lower())
    rows = _own_feeds(db, membership)
    own = next((r for r in rows if r.calendar == scope_service.CHOICE), None)
    return CalendarSettings(
        available=scope.allowed,
        categories=scope.global_categories,
        feed=CalendarFeedInfo.model_validate(own) if own else None,
        calendar_feeds=[CalendarFeedInfo.model_validate(r) for r in rows if r.calendar != scope_service.CHOICE],
        feed_calendars=scope_service.feed_calendars(scope.allowed),
        projects=projects,
        preview=counts,
        total=len(events),
    )


@router.put("/me/calendar/categories", response_model=CalendarSettings)
def write_my_categories(
    body: CalendarCategoriesWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(current_membership),
):
    allowed = scope_service.available(db, membership)
    chosen = scope_service.clean(body.categories, allowed)
    row = (
        scoped(db.query(CalendarSyncPrefs), membership)
        .filter(CalendarSyncPrefs.user_id == membership.user.id)
        .first()
    )
    before = {"categories": list(row.categories)} if row else {"categories": list(allowed)}
    if row is None:
        row = CalendarSyncPrefs(company_id=membership.company_id, user_id=membership.user.id, categories=chosen)
        db.add(row)
        db.flush()
    else:
        row.categories = chosen
    audit.record(
        db, audit.actor_from(request, membership=membership), row, "calendar.categories_changed",
        before=before, after={"categories": chosen},
    )
    for token in _own_feeds(db, membership):
        token.language = feed.normal_language(i18n.current_language())
    db.commit()
    return read_my_calendar(db=db, membership=membership)


@router.post("/me/calendar/feed", response_model=CalendarFeedCreated, status_code=status.HTTP_201_CREATED)
def make_my_feed(
    request: Request,
    calendar: FeedCalendar = Query(default="choice", description="`choice`, or one of the dashboard's calendars"),
    db: Session = Depends(get_db),
    membership: Membership = Depends(current_membership),
):
    """Make the feed's secret address, or replace it (the old one stops at once).
    The address is in this answer and nowhere else."""
    _check_calendar(db, membership, calendar)
    token = secrets.token_urlsafe(32)
    row = _own_feed(db, membership, calendar)
    language = feed.normal_language(i18n.current_language())
    if row is None:
        row = CalendarFeedToken(
            company_id=membership.company_id,
            user_id=membership.user.id,
            token_hash=_hash(token),
            language=language,
            calendar=calendar,
        )
        db.add(row)
        action = "calendar.feed_created"
    else:
        row.token_hash = _hash(token)
        row.language = language
        row.last_fetched_at = None
        row.created_at = datetime.now(timezone.utc)
        action = "calendar.feed_replaced"
    db.flush()
    audit.record(db, audit.actor_from(request, membership=membership), row, action, entity_type="calendar_feed_tokens")
    db.commit()
    db.refresh(row)
    return CalendarFeedCreated(url=_feed_url(token), created_at=row.created_at)


@router.post("/me/calendar/feed/revoke", response_model=CalendarSettings)
def revoke_my_feed(
    request: Request,
    calendar: FeedCalendar = Query(default="choice"),
    db: Session = Depends(get_db),
    membership: Membership = Depends(current_membership),
):
    row = _own_feed(db, membership, calendar)
    if row is not None:
        audit.record(
            db, audit.actor_from(request, membership=membership), row, "calendar.feed_revoked",
            entity_type="calendar_feed_tokens",
        )
        db.delete(row)
        db.commit()
    return read_my_calendar(db=db, membership=membership)


# ─── One project ────────────────────────────────────────────────────────────


def _project_sync(db: Session, membership: Membership, project_id) -> ProjectCalendarSync:
    scope = scope_service.load(db, membership)
    mode, categories = scope.overrides.get(project_id, (scope_service.MODE_FOLLOW, []))
    events = [
        e for e in feed.collect(db, membership, language=i18n.current_language())
        if e.project_id == project_id
    ]
    return ProjectCalendarSync(
        project_id=project_id,
        mode=mode,
        categories=scope_service.clean(categories, scope.allowed) if mode == "only" else [],
        available=scope.allowed,
        global_categories=scope.global_categories,
        effective=scope.categories_for(project_id),
        preview=feed.counts(events),
    )


@router.get("/projects/{project_id}/calendar-sync", response_model=ProjectCalendarSync)
def read_project_sync(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.view")),
):
    project = _project_or_404(db, membership, project_id)
    return _project_sync(db, membership, project.id)


@router.put("/projects/{project_id}/calendar-sync", response_model=ProjectCalendarSync)
def write_project_sync(
    project_id: uuid.UUID,
    body: ProjectCalendarSyncWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.view")),
):
    project = _project_or_404(db, membership, project_id)
    allowed = scope_service.available(db, membership)
    row = (
        scoped(db.query(CalendarProjectOverride), membership)
        .filter(
            CalendarProjectOverride.user_id == membership.user.id,
            CalendarProjectOverride.project_id == project.id,
        )
        .first()
    )
    before = {"mode": row.mode, "categories": list(row.categories)} if row else {"mode": "follow", "categories": []}
    actor = audit.actor_from(request, membership=membership)
    if body.mode == "follow":
        if row is not None:
            audit.record(db, actor, row, "calendar.project_choice_changed", before=before, after={"mode": "follow", "categories": []})
            db.delete(row)
    else:
        chosen = scope_service.clean(body.categories, allowed) if body.mode == "only" else []
        if body.mode == "only" and not chosen:
            _unprocessable(
                "Choose at least one category for this project, or choose “Nothing from this project”."
            )
        if row is None:
            row = CalendarProjectOverride(
                company_id=membership.company_id, user_id=membership.user.id, project_id=project.id,
                mode=body.mode, categories=chosen,
            )
            db.add(row)
            db.flush()
        else:
            row.mode = body.mode
            row.categories = chosen
        audit.record(
            db, actor, row, "calendar.project_choice_changed",
            before=before, after={"mode": body.mode, "categories": chosen},
        )
    db.commit()
    return _project_sync(db, membership, project.id)


# ─── The feed ───────────────────────────────────────────────────────────────


def _feed_not_found():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


@router.get("/calendar/feed/{token}.ics", include_in_schema=False)
def read_feed(token: str, request: Request, db: Session = Depends(get_db)):
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")
    row = db.query(CalendarFeedToken).filter(CalendarFeedToken.token_hash == _hash(token)).first()
    if row is None:
        allowed, _ = redis_service.check_rate_limit(ip, "calendar_feed_miss", _MISS_LIMIT, _MISS_WINDOW)
        if not allowed:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many requests.")
        _feed_not_found()
    membership = feed.membership_for(db, row.user_id, row.company_id)
    if membership is None:
        _feed_not_found()
    today = date.today()
    events = feed.collect(db, membership, language=row.language, today=today, calendar=row.calendar)
    body = feed.render_feed(events, language=row.language, today=today)
    now = datetime.now(timezone.utc)
    if row.last_fetched_at is None or now - row.last_fetched_at > _TOUCH_AFTER:
        row.last_fetched_at = now
        db.commit()
    etag = '"' + hashlib.sha256(body.encode("utf-8")).hexdigest()[:32] + '"'
    headers = {
        "ETag": etag,
        "Cache-Control": "private, max-age=0, must-revalidate",
        "X-Robots-Tag": "noindex, nofollow",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return Response(content=body, media_type="text/calendar; charset=utf-8", headers=headers)
