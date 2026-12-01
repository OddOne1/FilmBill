"""Whose call time a person has on a day (C1).

The order is the one the crew screens already use (B2c-1,
`CrewAssignmentDay`): **the person's own call on that day, else the day's,
else the strip's default, else nothing**. Nothing is `None`, and `None` is
printed as **TBD** — never a blank and never a guess (decision 4). The same
for wrap.

Pure: it reads attributes or keys off whatever it is handed (a model row, a
dict, a plain object), so a test needs no database.
"""

from __future__ import annotations

from datetime import time
from typing import Any, Optional


def _get(source: Any, name: str) -> Optional[time]:
    if source is None:
        return None
    if isinstance(source, dict):
        value = source.get(name)
    else:
        value = getattr(source, name, None)
    return value if isinstance(value, time) else None


def resolve_call(assignment_day: Any, project_day: Any, strip: Any) -> Optional[time]:
    """The person's own call, else the day's, else the strip's default."""
    for value in (
        _get(assignment_day, "call_time"),
        _get(project_day, "call_time"),
        _get(strip, "default_call_time"),
    ):
        if value is not None:
            return value
    return None


def resolve_wrap(assignment_day: Any, project_day: Any, strip: Any) -> Optional[time]:
    """The person's own wrap, else the day's, else the strip's default."""
    for value in (
        _get(assignment_day, "wrap_time"),
        _get(project_day, "wrap_time"),
        _get(strip, "default_wrap_time"),
    ):
        if value is not None:
            return value
    return None


def day_call(project_day: Any, strip: Any) -> Optional[time]:
    """The day's general call: the day's own, else the strip's default."""
    return resolve_call(None, project_day, strip)


def day_wrap(project_day: Any, strip: Any) -> Optional[time]:
    return resolve_wrap(None, project_day, strip)
