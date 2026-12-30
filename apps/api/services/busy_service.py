"""When a person is busy in their own calendar (CAL3): read it, keep the days, flag clashes.

What this is for: a planner books Felix for 12 March and FilmBill says "Felix
has another entry in their calendar on 12 March". It is a warning, never a
block (D133), and it carries no title, no place and no guests: the calendar is
read, the **days** are kept (`external_busy`), everything else is dropped in
memory.

Rules, each one a person-facing promise (design `docs/design/calendar-sync.md`
section 4):

* Entries marked *free* (`TRANSP:TRANSPARENT`) and cancelled ones never count.
* Entries FilmBill itself wrote (`UID` ends `@filmbill`) never count, or every
  booking would clash with itself the moment the person's calendar also receives
  FilmBill's push.
* All-day entries and tentative entries count when the person's switches say so
  (both on by default). The switches are applied when the days are read, so
  changing one changes the warnings at once, without another trip to the calendar.
* A recurring entry counts on each of its days inside the window, minus the
  days taken out of it and the days replaced by an edited copy.
* Days are the company's: a 23:30 entry in another zone lands on the day it
  lands on in the company's time zone.
* A calendar that cannot be read keeps the days it had and says why on the
  connection; a calendar the person switches off loses its days.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable, Iterable, Optional
from zoneinfo import ZoneInfo

from dateutil import rrule as dateutil_rrule
from icalendar import Calendar
from sqlalchemy.orm import Session

from ..models.calendar_sync import CalendarConnection, ExternalBusy
from ..models.company import Company
from . import redis_service
from .caldav_client import Auth, CalDavClient, CalDavError
from .secrets_service import decrypt_secret

logger = logging.getLogger(__name__)

#: How far ahead the busy days reach (design: about 120 days; a season is longer).
AHEAD_DAYS = 180
#: A little behind, so a booking that already started still shows.
BEHIND_DAYS = 3
#: One recurring entry is cut off here; a daily stand-up for six months is 180.
MAX_INSTANCES = 800
#: What a run stores for one calendar at most (a shared calendar can hold thousands).
MAX_ROWS = 4000
_LOCK_SECONDS = 300
OWN_UID_SUFFIX = "@filmbill"


@dataclass(frozen=True)
class Stretch:
    """Consecutive busy days, first and last inclusive."""

    start: date
    end: date
    all_day: bool
    tentative: bool


def _zone(name: Optional[str]) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except Exception:  # noqa: BLE001 - an unknown zone name must not stop the read
        return ZoneInfo("UTC")


def _value(component, name: str):
    node = component.get(name)
    return None if node is None else getattr(node, "dt", node)


def _local(moment: datetime, zone: ZoneInfo) -> datetime:
    """A timed value in the company's zone; a floating one is taken as already there."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=zone)
    return moment.astimezone(zone)


def _length(component, start, all_day: bool) -> timedelta:
    end = _value(component, "DTEND")
    if end is not None:
        if all_day and isinstance(end, datetime):
            end = end.date()
        if not all_day and not isinstance(end, datetime):
            return timedelta(0)
        return end - start
    duration = _value(component, "DURATION")
    if isinstance(duration, timedelta):
        return duration
    # RFC 5545: an all-day entry without an end lasts that day; a timed one has no length.
    return timedelta(days=1) if all_day else timedelta(0)


def _days_of(start, length: timedelta, all_day: bool, zone: ZoneInfo) -> Optional[tuple[date, date]]:
    """First and last day (inclusive) an entry covers in the company's zone."""
    if all_day:
        first = start if not isinstance(start, datetime) else start.date()
        last = first + timedelta(days=max(length.days, 1) - 1)
        return first, last
    begin = _local(start, zone)
    finish = begin + length
    last = finish.date()
    # Ending exactly at midnight does not touch the next day.
    if length > timedelta(0) and finish.time() == time(0, 0):
        last = last - timedelta(days=1)
    return begin.date(), max(last, begin.date())


def _excluded(component) -> set:
    """The instants named by EXDATE, as comparable values."""
    out: set = set()
    raw = component.get("EXDATE")
    if raw is None:
        return out
    for group in raw if isinstance(raw, list) else [raw]:
        for item in getattr(group, "dts", []):
            out.add(item.dt)
    return out


def _key(value, zone: ZoneInfo):
    """A value that compares equal for the same moment (or the same all-day date)."""
    if isinstance(value, datetime):
        return _local(value, zone)
    return value


def _instances(component, start, all_day: bool, window: tuple[date, date], zone: ZoneInfo) -> list:
    """The starts of one entry inside the window: just its own start, or its repeats."""
    first, last = window
    if component.get("RRULE") is None:
        return [start]
    try:
        text = component["RRULE"].to_ical().decode()
        if all_day:
            seed = datetime.combine(start, time(0, 0))
            lower, upper = datetime.combine(first, time(0, 0)), datetime.combine(last + timedelta(days=1), time(0, 0))
        else:
            # Repeated in the entry's own zone, so a meeting set in New York keeps its New York hour
            # when clocks change at different dates; a floating entry is repeated in the company's.
            seed = start if start.tzinfo is not None else start.replace(tzinfo=zone)
            lower = datetime.combine(first, time(0, 0), tzinfo=zone)
            upper = datetime.combine(last + timedelta(days=1), time(0, 0), tzinfo=zone)
        rule = dateutil_rrule.rrulestr(text, dtstart=seed)
        found = []
        for moment in rule.xafter(lower - timedelta(days=1), count=MAX_INSTANCES, inc=True):
            if moment >= upper:
                break
            found.append(moment.date() if all_day else moment)
        return found
    except Exception:  # noqa: BLE001 - a rule we cannot read still counts on its own first day
        logger.info("busy: an entry's repeat rule could not be read; only its first day counts")
        return [start]


@dataclass(frozen=True)
class Occurrence:
    """One entry on one stretch of days, with what the import list needs and the busy rules ignore."""

    uid: str
    start: date
    end: date
    all_day: bool
    tentative: bool
    free: bool
    title: str
    location: str
    #: Local start and end time of a timed entry, in the company's zone ("09:00"); empty for all-day.
    starts_at: str = ""
    ends_at: str = ""


def occurrences(
    texts: Iterable[str],
    *,
    today: date,
    zone: ZoneInfo,
    ahead_days: int = AHEAD_DAYS,
    behind_days: int = BEHIND_DAYS,
) -> list[Occurrence]:
    """Every occurrence of every entry in the window, FilmBill's own and cancelled ones left out.

    Pure: no database, no network. `read_days` keeps the days of it, the import list keeps the titles.
    """
    window = (today - timedelta(days=behind_days), today + timedelta(days=ahead_days))
    found: list[Occurrence] = []
    for text in texts:
        try:
            calendar = Calendar.from_ical(text)
        except Exception:  # noqa: BLE001 - one unreadable entry must not hide the others
            continue
        events = [c for c in calendar.walk() if c.name == "VEVENT"]
        # An edited copy of one repeat names the repeat it replaces; that repeat is skipped.
        replaced: dict[str, set] = {}
        for event in events:
            if event.get("RECURRENCE-ID") is not None:
                replaced.setdefault(str(event.get("UID")), set()).add(_key(_value(event, "RECURRENCE-ID"), zone))
        for event in events:
            uid = str(event.get("UID") or "")
            if uid.endswith(OWN_UID_SUFFIX):
                continue
            if str(event.get("STATUS") or "").upper() == "CANCELLED":
                continue
            start = _value(event, "DTSTART")
            if start is None:
                continue
            free = str(event.get("TRANSP") or "").upper() == "TRANSPARENT"
            all_day = not isinstance(start, datetime)
            length = _length(event, start, all_day)
            tentative = str(event.get("STATUS") or "").upper() == "TENTATIVE"
            title, location = str(event.get("SUMMARY") or "").strip(), str(event.get("LOCATION") or "").strip()
            skip = {_key(item, zone) for item in _excluded(event)}
            if event.get("RECURRENCE-ID") is None:
                skip |= replaced.get(uid, set())
            for instance in _instances(event, start, all_day, window, zone):
                if _key(instance, zone) in skip:
                    continue
                days = _days_of(instance, length, all_day, zone)
                if days is None or days[1] < window[0] or days[0] > window[1]:
                    continue
                starts_at = ends_at = ""
                if not all_day:
                    begin = _local(instance, zone)
                    starts_at, ends_at = begin.strftime("%H:%M"), (begin + length).strftime("%H:%M")
                found.append(
                    Occurrence(uid, days[0], days[1], all_day, tentative, free, title, location, starts_at, ends_at)
                )
    return found


def read_days(
    texts: Iterable[str],
    *,
    today: date,
    zone: ZoneInfo,
    ahead_days: int = AHEAD_DAYS,
    behind_days: int = BEHIND_DAYS,
) -> list[Stretch]:
    """The busy days in a list of iCalendar texts. Pure: no database, no network."""
    found = [
        Stretch(o.start, o.end, o.all_day, o.tentative)
        for o in occurrences(texts, today=today, zone=zone, ahead_days=ahead_days, behind_days=behind_days)
        if not o.free
    ]
    return found[:MAX_ROWS]


# ─── Keeping the days ───────────────────────────────────────────────────────


def _company_zone(db: Session, company_id: uuid.UUID) -> ZoneInfo:
    return _zone(db.query(Company.timezone).filter(Company.id == company_id).scalar())


def _default_client(auth: Auth) -> CalDavClient:
    return CalDavClient(auth)


ClientFactory = Callable[[Auth], CalDavClient]


@dataclass
class Outcome:
    ran: bool = True
    days: int = 0
    error: Optional[str] = None


def _store(db: Session, connection: CalendarConnection, stretches: list[Stretch]) -> None:
    db.query(ExternalBusy).filter(ExternalBusy.connection_id == connection.id).delete(synchronize_session=False)
    for stretch in stretches:
        db.add(
            ExternalBusy(
                company_id=connection.company_id,
                connection_id=connection.id,
                start_date=stretch.start,
                end_date=stretch.end,
                all_day=stretch.all_day,
                tentative=stretch.tentative,
            )
        )


def forget(db: Session, connection: CalendarConnection) -> None:
    db.query(ExternalBusy).filter(ExternalBusy.connection_id == connection.id).delete(synchronize_session=False)
    connection.busy_synced_at = None
    connection.busy_error = None


def refresh_connection(
    db: Session,
    connection: CalendarConnection,
    *,
    client_factory: ClientFactory = _default_client,
    today: Optional[date] = None,
    auth_for: Optional[Callable[[CalendarConnection, str], Auth]] = None,
) -> Outcome:
    """Read one calendar and replace its busy days. Commits; never raises for a calendar problem."""
    if not connection.use_for_busy:
        if connection.busy_synced_at is not None or connection.busy_error:
            forget(db, connection)
            db.commit()
        return Outcome(ran=False)
    key = f"calendar:busy:{connection.id}"
    try:
        got = redis_service.get_redis().set(key, "1", nx=True, ex=_LOCK_SECONDS)
    except Exception:  # noqa: BLE001 - Redis down must not stop the read, only the locking
        got = True
    if not got:
        return Outcome(ran=False)
    try:
        return _read(db, connection, client_factory, today or date.today(), auth_for)
    finally:
        try:
            redis_service.get_redis().delete(key)
        except Exception:  # noqa: BLE001
            pass


def _read(db, connection, client_factory, today: date, auth_for) -> Outcome:
    from .calendar_push_service import _auth_for  # the push already knows how each provider signs in

    secret = decrypt_secret(connection.secret_enc)
    if secret is None:
        connection.busy_error = "FilmBill can no longer read the saved sign-in for this calendar. Connect it again."
        db.commit()
        return Outcome(error=connection.busy_error)
    zone = _company_zone(db, connection.company_id)
    first = datetime.combine(today - timedelta(days=BEHIND_DAYS), time(0, 0), tzinfo=timezone.utc)
    last = datetime.combine(today + timedelta(days=AHEAD_DAYS + 1), time(0, 0), tzinfo=timezone.utc)
    try:
        client = client_factory((auth_for or _auth_for)(connection, secret))
        try:
            texts = client.events_between(connection.calendar_url, first, last)
        finally:
            client.close()
    except CalDavError as exc:
        # The days it had stay: a calendar that is briefly out of reach is not a free calendar.
        connection.busy_error = _say(connection, exc)
        db.commit()
        return Outcome(error=connection.busy_error)
    stretches = read_days(texts, today=today, zone=zone)
    _store(db, connection, stretches)
    connection.busy_synced_at = datetime.now(timezone.utc)
    connection.busy_error = None
    db.commit()
    return Outcome(days=len(stretches))


def _say(connection: CalendarConnection, exc: CalDavError) -> str:
    if exc.kind == "auth":
        return "The calendar no longer accepts this sign-in, so FilmBill cannot see when you are busy. Connect it again."
    if exc.kind == "blocked":
        return "FilmBill may not read this calendar's address. Ask whoever runs FilmBill to check it."
    return "The calendar could not be read just now. FilmBill keeps what it saw last and tries again soon."


def refresh_all(db: Session, **kwargs) -> int:
    """Every calendar that is read for busy days; how many ran."""
    ran = 0
    ids = [
        row[0]
        for row in db.query(CalendarConnection.id)
        .filter(CalendarConnection.use_for_busy.is_(True), CalendarConnection.status != "needs_reconnect")
        .all()
    ]
    for connection_id in ids:
        connection = db.get(CalendarConnection, connection_id)
        if connection is None:
            continue
        if refresh_connection(db, connection, **kwargs).ran:
            ran += 1
    return ran


# ─── Asking ─────────────────────────────────────────────────────────────────


def busy_days(
    db: Session, company_id: uuid.UUID, party_ids: Iterable[uuid.UUID], start: date, end: date
) -> dict[uuid.UUID, set[date]]:
    """`party id → days in [start, end] the person is busy in their own calendar`.

    Only a person whose login is linked to that contact, who connected a calendar
    and switched the reading on has any. Their two switches decide what counts.
    """
    from ..models.party import Party

    ids = list(set(party_ids))
    out: dict[uuid.UUID, set[date]] = {pid: set() for pid in ids}
    if not ids:
        return out
    rows = (
        db.query(Party.id, ExternalBusy, CalendarConnection)
        .join(CalendarConnection, CalendarConnection.user_id == Party.user_id)
        .join(ExternalBusy, ExternalBusy.connection_id == CalendarConnection.id)
        .filter(
            Party.company_id == company_id,
            Party.id.in_(ids),
            Party.user_id.isnot(None),
            CalendarConnection.company_id == company_id,
            CalendarConnection.use_for_busy.is_(True),
            ExternalBusy.company_id == company_id,
            ExternalBusy.start_date <= end,
            ExternalBusy.end_date >= start,
        )
        .all()
    )
    for party_id, busy, connection in rows:
        if busy.all_day and not connection.all_day_busy:
            continue
        if busy.tentative and not connection.tentative_busy:
            continue
        day = max(busy.start_date, start)
        while day <= min(busy.end_date, end):
            out[party_id].add(day)
            day += timedelta(days=1)
    return out
