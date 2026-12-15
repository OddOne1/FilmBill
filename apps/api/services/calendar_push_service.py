"""Pushing a person's entries into their connected calendars (CAL2).

FilmBill is the source of truth for what it writes: every run works out the
entries the person's choice allows (`calendar_feed_service.collect`, the same
resolver the ICS feed uses), compares them with what was written last time
(`calendar_event_links`), and then writes what is new or changed and deletes
what is gone. Nothing is written twice and nothing is guessed.

When it runs
------------
* **After a change, within seconds.** A listener on the database session notes
  which companies a commit touched (`TRACKED`); if one of them has a connected
  calendar, one debounced task is queued (`request_push`). Several changes in a
  row become one run.
* **Every five minutes** for every connection (`run_all`): picks up what the
  listener cannot see (a delete done by the database, the passing of time) and
  retries what failed.

What it will not do
-------------------
* Delete an entry only because it grew old: an entry past the window is
  forgotten (its link is dropped), not removed from the person's calendar.
* Touch anything FilmBill did not write: it only ever addresses its own UIDs.
* Stop at the first bad entry: one the calendar refuses is counted and skipped.
  A refusal of the sign-in (`auth`) or a busy server (`transient`) ends the run
  and is shown to the person, in words, on the connection.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from ..models.calendar_sync import CalendarConnection, CalendarEventLink
from . import calendar_feed_service as feed
from . import google_oauth, redis_service
from .caldav_client import Auth, CalDavClient, CalDavError
from .ics import IcsEvent, render
from .secrets_service import decrypt_secret

logger = logging.getLogger(__name__)

#: Seconds a change waits before the run starts, so a burst becomes one run.
PUSH_DELAY = 3
#: Operations per run; a longer list continues in the next run.
MAX_OPS = 300
_LOCK_SECONDS = 600
_PENDING_SECONDS = 120
_COMMIT_EVERY = 25


@dataclass
class Result:
    created: int = 0
    updated: int = 0
    deleted: int = 0
    skipped: int = 0
    #: Work left for the next run (the run hit `MAX_OPS`).
    remaining: int = 0
    status: str = "active"
    error: Optional[str] = None
    ran: bool = True


# ─── What to write ──────────────────────────────────────────────────────────


def event_hash(item: IcsEvent) -> str:
    """Hash of what the calendar would show. DTSTAMP is not part of it, or every
    entry would look changed every day."""
    parts = [
        item.uid, item.summary, repr(item.start), repr(item.end), item.description or "",
        item.location or "", item.url or "", item.status,
    ]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def ends_on(item: IcsEvent) -> date:
    last = item.end
    return last.date() if isinstance(last, datetime) else last


def render_one(item: IcsEvent, stamp: datetime) -> str:
    return render([item], name="", stamp=stamp, feed=False)


# ─── One connection ─────────────────────────────────────────────────────────

ClientFactory = Callable[[Auth], CalDavClient]


def _default_client(auth: Auth) -> CalDavClient:
    return CalDavClient(auth)


def _auth_for(connection: CalendarConnection, secret: str, *, force: bool = False) -> Auth:
    if connection.provider == "google":
        return Auth(bearer=google_oauth.access_token(connection.id, secret, force=force))
    return Auth(username=connection.account, password=secret)


def _fail(connection: CalendarConnection, status: str, message: str) -> Result:
    connection.status = status
    connection.last_error = message[:500]
    return Result(status=status, error=message)


def sync_connection(
    db: Session,
    connection: CalendarConnection,
    *,
    client_factory: ClientFactory = _default_client,
    today: Optional[date] = None,
    max_ops: int = MAX_OPS,
) -> Result:
    """One run for one calendar. Commits its own progress; never raises for a provider problem."""
    lock_key = f"calendar:sync:{connection.id}"
    try:
        got = redis_service.get_redis().set(lock_key, "1", nx=True, ex=_LOCK_SECONDS)
    except Exception:  # noqa: BLE001 - Redis down must not stop the push, only the locking
        got = True
    if not got:
        return Result(ran=False)
    try:
        return _run(db, connection, client_factory, today or date.today(), max_ops)
    finally:
        try:
            redis_service.get_redis().delete(lock_key)
        except Exception:  # noqa: BLE001
            pass


def _run(db, connection, client_factory, today, max_ops) -> Result:
    secret = decrypt_secret(connection.secret_enc)
    if secret is None:
        result = _fail(
            connection,
            "needs_reconnect",
            "FilmBill can no longer read the saved sign-in for this calendar. Connect it again.",
        )
        db.commit()
        return result

    membership = feed.membership_for(db, connection.user_id, connection.company_id)
    # Lost access (or an archived company): nothing may stay in the calendar.
    desired: dict[str, IcsEvent] = {}
    note: Optional[str] = None
    if membership is None:
        note = "You no longer have access to this company, so its entries were removed from this calendar."
    else:
        desired = {item.uid: item for item in feed.collect(db, membership, language=connection.language, today=today)}

    links = {l.uid: l for l in db.query(CalendarEventLink).filter(CalendarEventLink.connection_id == connection.id)}
    window_start = today - timedelta(days=feed.PAST_DAYS)
    stamp = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)

    puts = [
        item for uid, item in desired.items()
        if uid not in links or links[uid].content_hash != event_hash(item)
    ]
    gone = [l for uid, l in links.items() if uid not in desired]
    # Aged out of the window: forget, do not delete from the person's calendar.
    for link in [l for l in gone if l.ends_on < window_start]:
        db.delete(link)
    deletes = [l for l in gone if l.ends_on >= window_start]

    result = Result()
    budget = max_ops
    refreshed = False
    pending_commits = 0
    if not puts and not deletes:
        # Nothing to write, but a connection the provider has dropped should still say so.
        try:
            _probe(connection, secret, client_factory)
        except CalDavError as exc:
            _record_failure(connection, exc, result)
            db.commit()
            return result
        _finish(connection, result, note)
        db.commit()
        return result
    try:
        client = client_factory(_auth_for(connection, secret))
    except CalDavError as exc:
        _record_failure(connection, exc, result)
        db.commit()
        return result

    def step(action: Callable[[], None]) -> Optional[bool]:
        """Run one write. True: done. None: this entry was refused, go on without it.
        False: the run ends here (the failure is already recorded)."""
        nonlocal refreshed, client
        while True:
            try:
                action()
                return True
            except CalDavError as exc:
                if exc.kind == "auth" and connection.provider == "google" and not refreshed:
                    refreshed = True
                    try:
                        client.close()
                        client = client_factory(_auth_for(connection, secret, force=True))
                    except CalDavError as again:
                        _record_failure(connection, again, result)
                        return False
                    continue
                if exc.kind == "permanent":
                    result.skipped += 1
                    return None
                _record_failure(connection, exc, result)
                return False

    try:
        ok = True
        for item in puts:
            if budget <= 0:
                result.remaining += 1
                continue
            existed = item.uid in links
            body = render_one(item, stamp)
            done = step(lambda: client.put(connection.calendar_url, item.uid, body))
            if done is False:
                ok = False
                break
            budget -= 1
            if done is None:
                continue
            if existed:
                link = links[item.uid]
                link.content_hash, link.ends_on = event_hash(item), ends_on(item)
                link.pushed_at = datetime.now(timezone.utc)
                result.updated += 1
            else:
                db.add(CalendarEventLink(
                    connection_id=connection.id, uid=item.uid, content_hash=event_hash(item), ends_on=ends_on(item)
                ))
                result.created += 1
            pending_commits += 1
            if pending_commits >= _COMMIT_EVERY:
                db.commit()
                pending_commits = 0
        if ok:
            for link in deletes:
                if budget <= 0:
                    result.remaining += 1
                    continue
                done = step(lambda: client.delete(connection.calendar_url, link.uid))
                if done is False:
                    ok = False
                    break
                budget -= 1
                if done is None:
                    continue
                db.delete(link)
                result.deleted += 1
                pending_commits += 1
                if pending_commits >= _COMMIT_EVERY:
                    db.commit()
                    pending_commits = 0
    finally:
        client.close()

    if ok:
        _finish(connection, result, note)
    db.commit()
    return result


def _finish(connection: CalendarConnection, result: Result, note: Optional[str]) -> None:
    connection.status = "active"
    connection.last_synced_at = datetime.now(timezone.utc)
    if result.skipped:
        connection.last_error = (
            f"{result.skipped} entries were refused by the calendar and left out."
            if result.skipped != 1 else "1 entry was refused by the calendar and left out."
        )
    else:
        connection.last_error = note
    result.error = connection.last_error


def _probe(connection: CalendarConnection, secret: str, client_factory: ClientFactory) -> None:
    """Does the calendar still accept us? A refused request about one entry is not an answer."""
    for force in (False, True):
        try:
            with client_factory(_auth_for(connection, secret, force=force)) as probe:
                probe.check(connection.calendar_url)
            return
        except CalDavError as exc:
            if exc.kind == "permanent":
                return
            # A cached Google token may simply have been cancelled: once with a fresh one.
            if exc.kind == "auth" and connection.provider == "google" and not force:
                continue
            raise


def _record_failure(connection: CalendarConnection, exc: CalDavError, result: Result) -> None:
    if exc.kind == "auth":
        if connection.provider == "google":
            google_oauth.forget_access_token(connection.id)
        _fail(connection, "needs_reconnect", _reconnect_message(connection))
        result.status = "needs_reconnect"
    else:
        _fail(connection, "error", "The calendar could not be updated just now. FilmBill will try again shortly.")
        result.status = "error"
    result.error = connection.last_error


def _reconnect_message(connection: CalendarConnection) -> str:
    if connection.provider == "google":
        return "Google no longer accepts this connection. Disconnect it and connect Google again."
    return "The calendar no longer accepts this sign-in. Check the password and connect it again."


# ─── Removing what was written ──────────────────────────────────────────────


def remove_written(
    connection: CalendarConnection, uids: list[str], *, client_factory: ClientFactory = _default_client
) -> int:
    """Delete these entries from the calendar, best effort. Returns how many went."""
    secret = decrypt_secret(connection.secret_enc)
    if secret is None:
        return 0
    try:
        client = client_factory(_auth_for(connection, secret))
    except CalDavError:
        return 0
    removed = 0
    try:
        for uid in uids:
            try:
                client.delete(connection.calendar_url, uid)
                removed += 1
            except CalDavError as exc:
                if exc.kind != "permanent":
                    break
    finally:
        client.close()
    return removed


# ─── Many connections ───────────────────────────────────────────────────────


def sync_company(db: Session, company_id: uuid.UUID, **kwargs) -> list[Result]:
    rows = (
        db.query(CalendarConnection)
        .filter(CalendarConnection.company_id == company_id, CalendarConnection.status != "needs_reconnect")
        .all()
    )
    return [sync_connection(db, row, **kwargs) for row in rows]


def run_all(db: Session, **kwargs) -> int:
    ids = [r.id for r in db.query(CalendarConnection.id).filter(CalendarConnection.status != "needs_reconnect")]
    done = 0
    for connection_id in ids:
        row = db.get(CalendarConnection, connection_id)
        if row is not None:
            sync_connection(db, row, **kwargs)
            done += 1
    return done


# ─── Noticing changes ───────────────────────────────────────────────────────

_KEY = "calendar_push_companies"
_tracked: Optional[tuple[type, ...]] = None


def tracked() -> tuple[type, ...]:
    """Everything that can change what the calendar would show, for any person."""
    global _tracked
    if _tracked is None:
        from ..models.calendar_sync import CalendarProjectOverride, CalendarSyncPrefs
        from ..models.company import CompanyMembership
        from ..models.crew import CrewAssignment, CrewAssignmentDay
        from ..models.document import Document
        from ..models.gear import GearBooking, GearBookingDay
        from ..models.location import Location
        from ..models.party import Party
        from ..models.project import Project, ProjectBlock, ProjectDay, ProjectStop

        _tracked = (
            Project, ProjectStop, ProjectBlock, ProjectDay, CrewAssignment, CrewAssignmentDay,
            GearBooking, GearBookingDay,
            Document, Location, Party, CompanyMembership, CalendarSyncPrefs, CalendarProjectOverride,
        )
    return _tracked


def _has_connections(company_id) -> bool:
    from ..database import engine

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT 1 FROM calendar_connections WHERE company_id = :c AND status <> 'needs_reconnect' LIMIT 1"),
            {"c": company_id},
        ).first()
    return row is not None


def _enqueue(company_id: str) -> None:
    from ..tasks.calendar_tasks import sync_company_task

    try:
        sync_company_task.apply_async(args=[company_id], countdown=PUSH_DELAY)
    except Exception:  # noqa: BLE001 - never a reason to fail the commit that got us here
        logger.warning("could not queue the calendar push for %s", company_id, exc_info=True)


def request_push(company_id) -> bool:
    """Queue one debounced run for a company. True if a run was queued now."""
    try:
        if not _has_connections(company_id):
            return False
        first = redis_service.get_redis().set(f"calendar:pending:{company_id}", "1", nx=True, ex=_PENDING_SECONDS)
        if not first:
            return False
    except Exception:  # noqa: BLE001
        logger.warning("calendar push check failed", exc_info=True)
        return False
    _background(_enqueue, str(company_id))
    return True


def _background(function: Callable[..., None], *args) -> None:
    """In a thread: a slow broker must not hold up the request that committed."""
    threading.Thread(target=function, args=args, daemon=True).start()


def clear_pending(company_id) -> None:
    try:
        redis_service.get_redis().delete(f"calendar:pending:{company_id}")
    except Exception:  # noqa: BLE001
        pass


@event.listens_for(Session, "after_flush")
def _note_changes(session: Session, _context) -> None:
    kinds = tracked()
    touched = None
    for group in (session.new, session.dirty, session.deleted):
        for obj in group:
            if isinstance(obj, kinds):
                company_id = getattr(obj, "company_id", None)
                if company_id is not None:
                    touched = touched if touched is not None else session.info.setdefault(_KEY, set())
                    touched.add(company_id)


@event.listens_for(Session, "after_commit")
def _announce_changes(session: Session) -> None:
    for company_id in session.info.pop(_KEY, ()):
        request_push(company_id)


@event.listens_for(Session, "after_rollback")
def _forget_changes(session: Session) -> None:
    session.info.pop(_KEY, None)
