"""Keeping a call sheet's forecast fresh (C2).

**The editor asks, nothing else does** (Mathias, 2026-12-30): the forecast is
fetched only through `refresh`, which the call sheet editor calls while it is
open. No scheduled job, and resolving, previewing and releasing only read what
is stored on the sheet, so the released PDF shows what was on the screen.

A position is asked again only when its forecast is older than
`STALE_AFTER`. The request to the weather server is made with **no database
transaction held**.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session

from ..billing.documents.callsheet import weather
from ..models.call_sheet import CallSheet
from . import weather_client

STALE_AFTER = timedelta(minutes=30)


@dataclass(frozen=True)
class Refresh:
    configured: bool
    #: A newer forecast was stored: what the sheet shows may have changed.
    updated: bool = False
    #: The weather server did not answer for at least one position.
    failed: bool = False


def _stale(place: Optional[dict], now: datetime) -> bool:
    if not place or not place.get("fetched_at"):
        return True
    return now - datetime.fromisoformat(place["fetched_at"]) >= STALE_AFTER


def refresh(
    db: Session,
    sheet_row: CallSheet,
    *,
    wanted: Callable[[Session, CallSheet], tuple[dict[str, tuple], set[str]]],
    now: Optional[datetime] = None,
    fetch: Optional[Callable] = None,
) -> Refresh:
    """`wanted` gives the positions the sheet prints weather for
    (`{place key: (latitude, longitude)}`) and the dates it prints. Commits."""
    if not weather_client.configured():
        return Refresh(configured=False)
    now = now or datetime.now(timezone.utc)
    sheet_id, company_id = sheet_row.id, sheet_row.company_id
    places, dates = wanted(db, sheet_row)
    stored = (sheet_row.weather or {}).get("places") or {}
    due = {key: position for key, position in places.items() if _stale(stored.get(key), now)}
    db.commit()  # release the transaction before the network
    if not due:
        return Refresh(configured=True)
    fetch = fetch or weather_client.forecast
    answers: dict[str, dict] = {}
    failed = False
    for key, (latitude, longitude) in due.items():
        try:
            answers[key] = fetch(latitude, longitude)
        except weather_client.WeatherUnavailable:
            failed = True
    if not answers:
        return Refresh(configured=True, failed=failed)
    query = db.query(CallSheet).filter(CallSheet.id == sheet_id, CallSheet.company_id == company_id)
    row = query.with_for_update().one_or_none()
    if row is None:  # deleted while the server was answering
        return Refresh(configured=True, failed=failed)
    kept = dict((row.weather or {}).get("places") or {})
    for key, answer in answers.items():
        kept[key] = weather.merge_place(kept.get(key), answer, keep=dates, fetched_at=now)
    # Positions the sheet no longer prints are dropped.
    kept = {key: value for key, value in kept.items() if key in places}
    # `updated_at` is set to itself: a forecast arriving is not an edit.
    query.update({CallSheet.weather: {"places": kept}, CallSheet.updated_at: CallSheet.updated_at}, synchronize_session=False)
    db.commit()
    return Refresh(configured=True, updated=True, failed=failed)


def date_keys(days: list[date], outlook: int) -> set[str]:
    return {(day + timedelta(days=extra)).isoformat() for day in days for extra in range(outlook + 1)}
