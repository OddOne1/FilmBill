"""Connected calendars (CAL2): where FilmBill pushes a person's entries.

* `GET /me/calendar/connections` — the person's own connected calendars.
* `POST /me/calendar/connections/google/start` — the Google sign-in address.
* `GET /calendar/oauth/google/callback` — where Google sends the browser back.
  Has no login of its own (the browser comes from Google); the signed `state`
  names the person and company that started it, and a connection is only ever
  made for them. Hidden from the schema.
* `POST /me/calendar/connections/{id}/sync` — push now.
* `DELETE /me/calendar/connections/{id}` — disconnect, optionally taking
  FilmBill's entries out of that calendar.

Everything under `/me` is the signed-in person's own: the person comes from the
login, a connection of someone else is a 404.
"""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..core import i18n
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, current_membership, require
from ..models.calendar_sync import CalendarConnection, CalendarEventLink, ExternalBusy
from ..schemas.calendar_sync import (
    CalendarBusyIn,
    CalendarImportEntry,
    CalendarImportList,
    CalendarConnectionOut,
    CalendarConnections,
    CaldavCalendar,
    CaldavConnectIn,
    CaldavDiscovered,
    CaldavDiscoverIn,
    CaldavPasswordIn,
    GoogleStart,
    SyncQueued,
)
from ..services import audit, busy_service, calendar_import_service
from ..services import calendar_feed_service as feed
from ..services import calendar_push_service  # noqa: F401 - importing it installs the commit listener (see below)
from ..services import caldav_discovery, google_oauth, redis_service
from ..services.permissions import scoped
from ..services.secrets_service import decrypt_secret, encrypt_secret

router = APIRouter(tags=["calendar"])

# `calendar_push_service` listens for commits on every database session in this
# process. A listener that nothing imports never listens, so the API imports it
# here and the workers import it in `tasks/calendar_tasks.py`;
# `tests/test_calendar_push.py` starts fresh processes to prove both.

NOT_SET_UP = (
    "Connecting Google is not set up on this server yet. "
    "Ask your administrator to add the Google client in the server settings."
)


def _own(db: Session, membership: Membership, connection_id) -> CalendarConnection:
    row = (
        scoped(db.query(CalendarConnection), membership)
        .filter(CalendarConnection.id == connection_id, CalendarConnection.user_id == membership.user.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    return row


def _out(db: Session, rows: list[CalendarConnection]) -> list[CalendarConnectionOut]:
    counts = dict(
        db.query(CalendarEventLink.connection_id, func.count(CalendarEventLink.id))
        .filter(CalendarEventLink.connection_id.in_([r.id for r in rows]))
        .group_by(CalendarEventLink.connection_id)
        .all()
    ) if rows else {}
    stretches = dict(
        db.query(ExternalBusy.connection_id, func.count(ExternalBusy.id))
        .filter(ExternalBusy.connection_id.in_([r.id for r in rows]))
        .group_by(ExternalBusy.connection_id)
        .all()
    ) if rows else {}
    return [
        CalendarConnectionOut(
            id=r.id, provider=r.provider, account=r.account, label=r.label, status=r.status, last_error=r.last_error,
            last_synced_at=r.last_synced_at, entries=int(counts.get(r.id, 0)),
            use_for_busy=r.use_for_busy, all_day_busy=r.all_day_busy, tentative_busy=r.tentative_busy,
            busy_synced_at=r.busy_synced_at, busy_error=r.busy_error, busy_entries=int(stretches.get(r.id, 0)),
        )
        for r in rows
    ]


@router.get("/me/calendar/connections", response_model=CalendarConnections)
def list_my_connections(
    db: Session = Depends(get_db), membership: Membership = Depends(current_membership)
):
    rows = (
        scoped(db.query(CalendarConnection), membership)
        .filter(CalendarConnection.user_id == membership.user.id)
        .order_by(CalendarConnection.created_at)
        .all()
    )
    return CalendarConnections(
        connections=_out(db, rows),
        google_available=google_oauth.configured(),
        google_redirect_uri=google_oauth.redirect_uri(),
    )


@router.post("/me/calendar/connections/google/start", response_model=GoogleStart)
def start_google(membership: Membership = Depends(current_membership)):
    if not google_oauth.configured():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NOT_SET_UP)
    language = feed.normal_language(i18n.current_language())
    state = google_oauth.make_state(membership.user.id, membership.company_id, language)
    return GoogleStart(url=google_oauth.authorize_url(state))


def _back(**query: str) -> RedirectResponse:
    base = (settings.public_url or settings.frontend_url).rstrip("/")
    return RedirectResponse(f"{base}/settings/calendars?{urlencode(query)}", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/calendar/oauth/google/callback", include_in_schema=False)
def google_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    if not google_oauth.configured():
        return _back(calendar_error="not_set_up")
    started = google_oauth.read_state(state or "")
    if started is None:
        return _back(calendar_error="expired")
    if error or not code:
        return _back(calendar_error="denied")
    membership = feed.membership_for(db, started.user_id, started.company_id)
    if membership is None:
        return _back(calendar_error="expired")
    from ..services.caldav_client import CalDavError

    try:
        got = google_oauth.exchange_code(code)
    except CalDavError:
        return _back(calendar_error="refused")

    url = google_oauth.calendar_url(got.email)
    row = (
        scoped(db.query(CalendarConnection), membership)
        .filter(CalendarConnection.user_id == membership.user.id, CalendarConnection.calendar_url == url)
        .first()
    )
    action = "calendar.connection_added"
    if row is None:
        row = CalendarConnection(
            company_id=membership.company_id, user_id=membership.user.id, provider="google",
            account=got.email, calendar_url=url, secret_enc=encrypt_secret(got.refresh_token),
            language=started.language, use_for_busy=True,
        )
        db.add(row)
        db.flush()
    else:
        action = "calendar.connection_renewed"
        row.secret_enc = encrypt_secret(got.refresh_token)
        row.status, row.last_error = "active", None
    google_oauth.remember_access_token(row.id, got.access_token, got.expires_in)
    audit.record(
        db, audit.actor_from(request, membership=membership), row, action,
        after={"provider": "google", "account": got.email},
    )
    db.commit()
    _queue_sync(str(row.id))
    return _back(calendar_connected="google")


def _queue_sync(connection_id: str) -> bool:
    from ..tasks.calendar_tasks import sync_connection_task

    try:
        sync_connection_task.apply_async(args=[connection_id], countdown=1)
        return True
    except Exception:  # noqa: BLE001 - the five-minute run picks it up
        return False


@router.post("/me/calendar/connections/{connection_id}/sync", response_model=SyncQueued, status_code=202)
def sync_now(
    connection_id: str,
    db: Session = Depends(get_db),
    membership: Membership = Depends(current_membership),
):
    row = _own(db, membership, connection_id)
    if row.status == "needs_reconnect":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This calendar needs to be connected again before FilmBill can update it.",
        )
    return SyncQueued(queued=_queue_sync(str(row.id)))


#: Reading somebody's calendar over the network on every request: thirty looks in ten minutes is plenty.
_IMPORT_LIMIT = 30
_IMPORT_WINDOW = 600


@router.get("/me/calendar/import", response_model=CalendarImportList)
def import_list(
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("projects.edit")),
):
    """The upcoming entries of the person's own connected calendars, to bring one into a new project (CAL4).

    Read live; titles are shown and nothing is stored. Needs the right to add a project.
    """
    allowed, _ = redis_service.check_rate_limit(str(membership.user.id), "calendar_import", _IMPORT_LIMIT, _IMPORT_WINDOW)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many tries. Wait a few minutes and try again."
        )
    found = calendar_import_service.list_upcoming(db, membership.company_id, membership.user.id)
    return CalendarImportList(
        entries=[CalendarImportEntry(**vars(entry)) for entry in found.entries],
        problems=found.problems,
        calendars=found.calendars,
    )


@router.patch("/me/calendar/connections/{connection_id}", response_model=CalendarConnectionOut)
def choose_busy(
    connection_id: str,
    body: CalendarBusyIn,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(current_membership),
):
    """Whether FilmBill reads when this person is busy in this calendar, and what counts as busy (CAL3)."""
    row = _own(db, membership, connection_id)
    before = {"use_for_busy": row.use_for_busy, "all_day_busy": row.all_day_busy, "tentative_busy": row.tentative_busy}
    for name in before:
        value = getattr(body, name)
        if value is not None:
            setattr(row, name, value)
    after = {"use_for_busy": row.use_for_busy, "all_day_busy": row.all_day_busy, "tentative_busy": row.tentative_busy}
    if after != before:
        audit.record(
            db, audit.actor_from(request, membership=membership), row, "calendar.busy_changed",
            before=before, after=after,
        )
    switched_on = after["use_for_busy"] and not before["use_for_busy"]
    if before["use_for_busy"] and not after["use_for_busy"]:
        busy_service.forget(db, row)
    db.commit()
    if switched_on:
        _queue_sync(str(row.id))
    return _out(db, [row])[0]


@router.delete("/me/calendar/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(
    connection_id: str,
    request: Request,
    remove_events: bool = Query(default=True),
    db: Session = Depends(get_db),
    membership: Membership = Depends(current_membership),
):
    row = _own(db, membership, connection_id)
    uids = [
        uid for (uid,) in db.query(CalendarEventLink.uid).filter(CalendarEventLink.connection_id == row.id)
    ] if remove_events else []
    snapshot = {
        "connection_id": str(row.id), "provider": row.provider, "account": row.account,
        "calendar_url": row.calendar_url, "secret_enc": row.secret_enc, "uids": uids,
    }
    audit.record(
        db, audit.actor_from(request, membership=membership), row, "calendar.connection_removed",
        before={"provider": row.provider, "account": row.account}, after={"removed_entries": remove_events},
    )
    db.delete(row)
    db.commit()
    from ..tasks.calendar_tasks import cleanup_task

    try:
        cleanup_task.apply_async(args=[snapshot])
    except Exception:  # noqa: BLE001 - the connection is gone either way
        pass
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─── A CalDAV calendar: iCloud, Nextcloud and the rest (CAL2b) ──────────────

#: Looking for calendars is somebody else's server being asked for a password:
#: twenty tries in ten minutes per person is plenty for typing it right.
_DISCOVER_LIMIT = 20
_DISCOVER_WINDOW = 600


def _unprocessable(detail: str):
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


@router.post("/me/calendar/connections/caldav/discover", response_model=CaldavDiscovered)
def discover_caldav(body: CaldavDiscoverIn, membership: Membership = Depends(current_membership)):
    allowed, _ = redis_service.check_rate_limit(str(membership.user.id), "caldav_discover", _DISCOVER_LIMIT, _DISCOVER_WINDOW)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many tries. Wait a few minutes and try again."
        )
    try:
        found = caldav_discovery.discover(body.server_url, body.username.strip(), body.password)
    except caldav_discovery.DiscoveryError as exc:
        _unprocessable(str(exc))
    return CaldavDiscovered(calendars=[CaldavCalendar(name=f.name, url=f.url) for f in found])


@router.post("/me/calendar/connections/caldav", response_model=CalendarConnectionOut, status_code=status.HTTP_201_CREATED)
def connect_caldav(
    body: CaldavConnectIn,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(current_membership),
):
    from ..services.caldav_client import Auth, CalDavClient, CalDavError

    username = body.username.strip()
    url = body.calendar_url.strip()
    try:
        with CalDavClient(Auth(username=username, password=body.password)) as client:
            client.check(url)
    except CalDavError as exc:
        _unprocessable(
            "The calendar server did not accept this user name and password."
            if exc.kind == "auth"
            else str(exc)
            if exc.kind == "blocked"
            else "The calendar could not be reached. Check the address and try again."
        )
    url = url if url.endswith("/") else url + "/"
    row = (
        scoped(db.query(CalendarConnection), membership)
        .filter(CalendarConnection.user_id == membership.user.id, CalendarConnection.calendar_url == url)
        .first()
    )
    action = "calendar.connection_added"
    if row is None:
        row = CalendarConnection(
            company_id=membership.company_id, user_id=membership.user.id, provider="caldav", account=username,
            calendar_url=url, secret_enc=encrypt_secret(body.password), label=(body.name or "").strip() or None,
            language=feed.normal_language(i18n.current_language()), use_for_busy=True,
        )
        db.add(row)
        db.flush()
    else:
        action = "calendar.connection_renewed"
        row.account, row.secret_enc = username, encrypt_secret(body.password)
        row.label = (body.name or "").strip() or row.label
        row.status, row.last_error = "active", None
    audit.record(
        db, audit.actor_from(request, membership=membership), row, action,
        after={"provider": "caldav", "account": username, "calendar": row.label},
    )
    db.commit()
    _queue_sync(str(row.id))
    return _out(db, [row])[0]


@router.post("/me/calendar/connections/{connection_id}/credentials", response_model=CalendarConnectionOut)
def renew_credentials(
    connection_id: str,
    body: CaldavPasswordIn,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(current_membership),
):
    """A new password for a CalDAV calendar whose sign-in stopped working."""
    from ..services.caldav_client import Auth, CalDavClient, CalDavError

    row = _own(db, membership, connection_id)
    if row.provider != "caldav":
        _unprocessable("Google calendars are connected again through Google, not with a password.")
    try:
        with CalDavClient(Auth(username=row.account, password=body.password)) as client:
            client.check(row.calendar_url)
    except CalDavError as exc:
        _unprocessable(
            "The calendar server did not accept this password."
            if exc.kind == "auth"
            else str(exc)
            if exc.kind == "blocked"
            else "The calendar could not be reached. Try again in a minute."
        )
    row.secret_enc = encrypt_secret(body.password)
    row.status, row.last_error = "active", None
    audit.record(
        db, audit.actor_from(request, membership=membership), row, "calendar.connection_renewed",
        after={"provider": "caldav", "account": row.account},
    )
    db.commit()
    _queue_sync(str(row.id))
    return _out(db, [row])[0]
