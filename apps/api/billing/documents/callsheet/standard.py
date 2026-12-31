"""The "Standard call sheet" layout (C1).

What a new call sheet starts from when the company has no sheet layout of
its own: a **header**, **general remarks**, then **one section per selected
day** — a flow container titled with the date, holding the day's key times,
its weather, its crew table and its schedule — then **locations**, **hotels**,
**emergency** and **notes**.

Deterministic: the same days and options give the same rows, ids included,
so a golden test can count it and two sheets made from it compare equal.
The settings written here are only the ones the standard sheet decides (the
day each block is bound to, the default key-time rows, which label a text
block's automatic title takes); everything else is the block type's default,
filled by `normalise_layout` when the layout is checked and stored.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable, Optional

from .labels import label, language_of

#: The key-time rows a day starts with: id, label key, bound source.
DEFAULT_KEY_TIMES: tuple[tuple[str, str, Optional[str]], ...] = (
    ("crew_call", "kt_crew_call", "call"),
    ("camera_ready", "kt_camera_ready", None),
    ("lunch", "kt_lunch", None),
    ("wrap", "kt_wrap", "wrap"),
)


def _style(outline: bool = True) -> dict:
    return {"outline": outline, "outline_color": None, "background": None, "header_background": None, "font_color": None}


def _block(block_type: str, block_id: str, settings: dict, *, outline: bool = True) -> dict[str, Any]:
    return {
        "id": block_id,
        "type": block_type,
        "width": {"unit": "cols", "value": 12},
        "title": {"text": "", "source": "auto"},
        "style": _style(outline),
        "settings": settings,
    }


def _row(row_id: str, *blocks: dict) -> dict:
    return {"id": row_id, "blocks": list(blocks)}


def key_time_rows() -> list[dict]:
    return [
        {"id": row_id, "label": "", "label_key": key, "source": source, "time": None}
        for row_id, key, source in DEFAULT_KEY_TIMES
    ]


def day_section(day: date) -> dict:
    """One day: a flow container (title = the date, automatic) holding the
    key times, the weather, the crew table bound to that day and the schedule."""
    iso = day.isoformat()
    container = _block(
        "container",
        f"day-{iso}",
        {"mode": "flow", "gap_mm": 3.0, "padding_mm": 0.0, "align_x": "start", "align_y": "top", "day": iso},
        outline=False,
    )
    container["rows"] = [
        _row(f"r-kt-{iso}", _block("key_times", f"kt-{iso}", {"day": iso, "rows": key_time_rows()})),
        _row(f"r-weather-{iso}", _block("weather", f"weather-{iso}", {"day": iso})),
        _row(f"r-crew-{iso}", _block("crew_table", f"crew-{iso}", {"bind": "day", "day": iso})),
        _row(f"r-sched-{iso}", _block("schedule", f"sched-{iso}", {"day": iso, "rows": []})),
    ]
    return container


def standard_layout(days: Iterable[date], options: Optional[dict] = None) -> list[dict]:
    """The rows (D1 sheet schema) of the standard call sheet for `days`.

    `options`: `language` (`en`/`de`, for the one text the sheet starts with,
    the general remarks).
    """
    options = options or {}
    language = language_of(options.get("language"))
    ordered = sorted(set(days))
    rows: list[dict] = [
        _row(
            "r-header",
            _block(
                "header",
                "header",
                {
                    "logo": {"source": "branding", "asset_id": None},
                    "subtitle": {"text": "", "source": "auto"},
                    "contacts": [],
                    "crew_contacts": [],
                },
            ),
        ),
        _row(
            "r-remarks",
            _block(
                "free_text",
                "remarks",
                {"html": f"<p>{label('remarks_default', language)}</p>", "title_key": "block_remarks"},
            ),
        ),
    ]
    for day in ordered:
        rows.append(_row(f"r-day-{day.isoformat()}", day_section(day)))
    rows += [
        _row("r-locations", _block("locations", "locations", {})),
        _row("r-hotels", _block("hotels", "hotels", {})),
        _row("r-emergency", _block("emergency", "emergency", {})),
        _row("r-notes", _block("free_text", "notes", {"html": "", "title_key": "block_notes"})),
    ]
    return rows
