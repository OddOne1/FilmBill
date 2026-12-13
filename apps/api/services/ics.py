"""A small RFC 5545 writer for the calendar feed (CAL1).

Only what the feed needs: one `VCALENDAR` of `VEVENT`s with all-day or timed
(UTC) starts. Hand-written on purpose — it is about sixty lines, it needs no
dependency, and the tests read its output back with a second, independent
parser (`icalendar`), so a mistake here is not marked right by the code that
made it.

Three details calendars get wrong, and so does a casual writer:

* **text is escaped** (`\\`, `;`, `,` and line breaks) and **lines are folded
  at 75 octets** — in octets, not characters, so an umlaut never sits across
  a fold;
* **an all-day event's end is the day after its last day** (`DTEND` is
  exclusive);
* **a timed event is written in UTC** (`...Z`). A `TZID` would need a
  `VTIMEZONE` block, and a wrong one shifts every event by an hour twice a
  year; the calendar shows UTC times in the person's own zone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Union

PRODID = "-//YON Studio OG//FilmBill//EN"
#: Suffix of every UID. A calendar importer drops events carrying it, so a
#: feed subscribed in the very calendar FilmBill reads busy times from never
#: collides with itself (design: loop prevention).
UID_SUFFIX = "@filmbill"


@dataclass
class IcsEvent:
    uid: str
    summary: str
    #: A `date` makes an all-day event, a timezone-aware `datetime` a timed one.
    start: Union[date, datetime]
    #: Last day (inclusive) for an all-day event; the end instant for a timed one.
    end: Union[date, datetime]
    description: Optional[str] = None
    location: Optional[str] = None
    url: Optional[str] = None
    #: `CONFIRMED` or `TENTATIVE`.
    status: str = "CONFIRMED"
    #: Not an ICS field: the category the event came from, for the counts.
    category: str = field(default="", compare=False)
    #: Not an ICS field either: the project, for the per-project preview.
    project_id: Optional[object] = field(default=None, compare=False)


def escape_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def fold(line: str) -> str:
    """Fold at 75 octets; a continuation line starts with one space."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts: list[str] = []
    current = b""
    limit = 75
    for char in line:
        encoded = char.encode("utf-8")
        if len(current) + len(encoded) > limit:
            parts.append(current.decode("utf-8"))
            current = b""
            limit = 74  # the leading space of the continuation takes one octet
        current += encoded
    parts.append(current.decode("utf-8"))
    return "\r\n ".join(parts)


def _utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def render(
    events: list[IcsEvent], *, name: str, stamp: datetime, refresh_minutes: int = 15, feed: bool = True
) -> str:
    """`feed=False` writes the calendar object a CalDAV server stores for one entry:
    no name and no refresh hints, which belong to a subscribed feed only."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
    ]
    if feed:
        lines += [
            f"X-WR-CALNAME:{escape_text(name)}",
            f"REFRESH-INTERVAL;VALUE=DURATION:PT{refresh_minutes}M",
            f"X-PUBLISHED-TTL:PT{refresh_minutes}M",
        ]
    for event in events:
        lines += ["BEGIN:VEVENT", f"UID:{event.uid}", f"DTSTAMP:{_utc(stamp)}"]
        if isinstance(event.start, datetime):
            lines += [f"DTSTART:{_utc(event.start)}", f"DTEND:{_utc(event.end)}"]  # type: ignore[arg-type]
        else:
            last = event.end if isinstance(event.end, date) else event.end.date()
            lines += [
                f"DTSTART;VALUE=DATE:{event.start:%Y%m%d}",
                f"DTEND;VALUE=DATE:{last + timedelta(days=1):%Y%m%d}",
            ]
        lines.append(f"SUMMARY:{escape_text(event.summary)}")
        if event.description:
            lines.append(f"DESCRIPTION:{escape_text(event.description)}")
        if event.location:
            lines.append(f"LOCATION:{escape_text(event.location)}")
        if event.url:
            lines.append(f"URL:{event.url}")
        lines += [f"STATUS:{event.status}", "TRANSP:OPAQUE", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n"
