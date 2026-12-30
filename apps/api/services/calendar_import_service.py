"""Import from a calendar (CAL4): the upcoming entries of a person's connected calendars, to pick one from.

The list is read **live** from each calendar when the person opens it. Titles
are shown because the person needs them to choose; **nothing is stored** (not in
the busy table, not in a log), and FilmBill creates nothing by itself: picking an
entry only fills in the normal "new project" form, which the person still saves.
FilmBill's own entries (UID ends `@filmbill`) are left out, or the list would
offer a person their own projects back.

A calendar that cannot be read does not hide the others: it is named in
`problems` with a sentence, so the person knows the list is not whole.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session

from ..models.calendar_sync import CalendarConnection
from . import busy_service
from .caldav_client import Auth, CalDavClient, CalDavError

#: How far ahead the list reaches; a project is planned months out, not years.
AHEAD_DAYS = 120
#: Enough to choose from; a busy calendar's far end is not what a person is looking for.
MAX_ENTRIES = 200


@dataclass
class ImportEntry:
    key: str
    connection_id: uuid.UUID
    calendar: str
    title: str
    start_date: date
    end_date: date
    all_day: bool
    starts_at: str
    ends_at: str
    location: str


@dataclass
class ImportList:
    entries: list[ImportEntry] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    calendars: int = 0


def _name(connection: CalendarConnection) -> str:
    return connection.label or connection.account


def list_upcoming(
    db: Session,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    client_factory: Callable[[Auth], CalDavClient] = busy_service._default_client,
    today: Optional[date] = None,
) -> ImportList:
    from .calendar_push_service import _auth_for
    from .secrets_service import decrypt_secret

    today = today or date.today()
    zone = busy_service._company_zone(db, company_id)
    rows = (
        db.query(CalendarConnection)
        .filter(CalendarConnection.company_id == company_id, CalendarConnection.user_id == user_id)
        .order_by(CalendarConnection.created_at)
        .all()
    )
    out = ImportList(calendars=len(rows))
    first = datetime.combine(today, time(0, 0), tzinfo=timezone.utc) - timedelta(days=1)
    last = datetime.combine(today + timedelta(days=AHEAD_DAYS + 1), time(0, 0), tzinfo=timezone.utc)
    for connection in rows:
        name = _name(connection)
        if connection.status == "needs_reconnect":
            out.problems.append(f"The calendar “{name}” needs to be connected again, so its entries are not listed.")
            continue
        secret = decrypt_secret(connection.secret_enc)
        if secret is None:
            out.problems.append(f"FilmBill can no longer read the saved sign-in for “{name}”. Connect it again.")
            continue
        try:
            client = client_factory(_auth_for(connection, secret))
            try:
                texts = client.events_between(connection.calendar_url, first, last)
            finally:
                client.close()
        except CalDavError:
            out.problems.append(f"The calendar “{name}” could not be read just now, so its entries are not listed.")
            continue
        for occurrence in busy_service.occurrences(
            texts, today=today, zone=zone, ahead_days=AHEAD_DAYS, behind_days=0
        ):
            if occurrence.end < today:
                continue
            out.entries.append(
                ImportEntry(
                    key=f"{connection.id}:{occurrence.uid}:{occurrence.start.isoformat()}",
                    connection_id=connection.id,
                    calendar=name,
                    title=occurrence.title,
                    start_date=occurrence.start,
                    end_date=occurrence.end,
                    all_day=occurrence.all_day,
                    starts_at=occurrence.starts_at,
                    ends_at=occurrence.ends_at,
                    location=occurrence.location,
                )
            )
    out.entries.sort(key=lambda e: (e.start_date, e.starts_at, e.title))
    del out.entries[MAX_ENTRIES:]
    return out
