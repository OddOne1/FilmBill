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


def _day_of(block: dict) -> Optional[str]:
    if block.get("type") != "container":
        return None
    return (block.get("settings") or {}).get("day") or None


def _ids(rows: list) -> set[str]:
    out: set[str] = set()
    for row in rows or []:
        out.add(str(row.get("id")))
        for block in row.get("blocks") or []:
            out.add(str(block.get("id")))
            out |= _ids(block.get("rows"))
            out |= {str(item.get("id")) for item in block.get("items") or []}
    return out


def _blank_copy(block: dict, old: str, new: str, taken: set[str]) -> dict:
    """`block` for another day: the same arrangement, nothing typed for the old one."""

    def renamed(value: Any) -> str:
        base = str(value)
        base = base.replace(old, new) if old in base else f"{base}-{new}"
        candidate, n = base[:64], 1
        while candidate in taken:
            n += 1
            candidate = f"{base[:60]}-{n}"
        taken.add(candidate)
        return candidate

    copied = {**block, "id": renamed(block.get("id"))}
    settings = dict(block.get("settings") or {})
    if settings.get("day") == old:
        settings["day"] = new
    kind = block.get("type")
    if kind in ("schedule", "custom_table"):
        settings["rows"] = []
    if kind == "crew_table":
        settings["manual_rows"] = []
        settings["contact_picks"] = []
    if kind == "key_times":
        settings["rows"] = [{**r, "time": None} for r in settings.get("rows") or []]
    copied["settings"] = settings
    for key in ("rows", "items"):
        if block.get(key) is None:
            continue
        if key == "rows":
            copied["rows"] = [
                {**r, "id": renamed(r.get("id")), "blocks": [_blank_copy(b, old, new, taken) for b in r.get("blocks") or []]}
                for r in block["rows"]
            ]
        else:
            copied["items"] = [_blank_copy(b, old, new, taken) for b in block["items"]]
    return copied


def add_day_sections(rows: list, new_days: Iterable[str]) -> list:
    """`rows` with a section for each of `new_days` (ISO dates) that has none.

    A sheet's day sections are the page's containers bound to a day. A new one
    is a blank copy of the section of the nearest earlier day (else the first),
    put in date order. A layout without day sections stays as it is. Nothing
    that is already there changes or moves.
    """
    out = list(rows or [])
    taken = _ids(out)
    for new in sorted(set(new_days)):
        sections = [(i, _day_of(b), b) for i, row in enumerate(out) for b in row.get("blocks") or [] if _day_of(b)]
        if not sections or any(day == new for _, day, _ in sections):
            continue
        earlier = [s for s in sections if s[1] < new]
        _, old, template = max(earlier, key=lambda s: s[1]) if earlier else min(sections, key=lambda s: s[1])
        later = [i for i, day, _ in sections if day > new]
        index = min(later) if later else max(i for i, _, _ in sections) + 1
        row_id, n = f"r-day-{new}", 1
        while row_id in taken:
            n += 1
            row_id = f"r-day-{new}-{n}"
        taken.add(row_id)
        out.insert(index, {"id": row_id, "blocks": [_blank_copy(template, old, new, taken)]})
    return out
