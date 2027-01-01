"""The call sheet's own blocks (C1): crew table, key times, schedule,
locations, hotels, emergency and a custom table.

Each is one more entry in the D1 registry (`blocks.BLOCK_TYPES`), with
settings and their checks, sample data for the Design editor's preview, an
automatic title and a render function that emits only self-contained HTML.

**The data is the resolver's** (`services/callsheet_service.py`): by the time
a block is rendered, everything a person hid is already GONE from its data
(decision 5) — a hidden phone is not in the dict, so it cannot be printed,
not even in a hidden element. A renderer only sees `phone_hidden: true` and
prints the block's "hidden" text in its place.

A missing time is `None` and prints **TBD** (decision 4). The generated words
come from `callsheet.labels` in the sheet's language (`data["language"]`).
"""

from __future__ import annotations

import re
from html import escape
from typing import Any

from . import sample
from .blocks import BlockType, _long, _style_check, _text
from .callsheet.labels import label, time_or_tbd
from .callsheet.standard import key_time_rows
from .model import MAX_TEXT, SAFE_ID, UUID_TEXT

TIME_TEXT = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_TABLE_ROWS = 300
MAX_KEY_TIMES = 30
MAX_PICKS = 100


def _lang(data: dict) -> str:
    return data.get("language") or "en"


def _time_ok(value: Any) -> bool:
    return value is None or (isinstance(value, str) and (value == "" or bool(TIME_TEXT.match(value))))


def _day_check(settings: dict, label_text: str) -> list[str]:
    day = settings.get("day")
    if day is not None and not (isinstance(day, str) and ISO_DATE.match(day)):
        return [f"{label_text} is bound to the day “{day}”, which is not a date. Choose one of the sheet's days."]
    return []


def _rows_check(rows: Any, label_text: str, what: str, limit: int) -> tuple[list[dict], list[str]]:
    if not isinstance(rows, list):
        return [], [f"The {what} of {label_text} are not readable. Add them again."]
    if len(rows) > limit:
        return [], [f"{label_text} has {len(rows)} {what}; the limit is {limit}. Remove some."]
    out, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or not SAFE_ID.match(str(row.get("id") or "")):
            return [], [f"One of the {what} of {label_text} is not readable. Remove it and add it again."]
        if row["id"] in seen:
            return [], [f"Two of the {what} of {label_text} have the same id. Remove one and add it again."]
        seen.add(row["id"])
        out.append(row)
    return out, []


def _cell(value: Any) -> str:
    return escape(_text(value))


# ── crew table (flowing) ────────────────────────────────────────────────────

CREW_COLUMNS = ("name", "position", "group", "call", "wrap", "phone", "email", "hotel")
CREW_DETAIL_COLUMNS = ("phone", "email")
CREW_COLUMN_LABELS = {key: f"col_{key}" for key in CREW_COLUMNS}
CREW_HIDDEN_BY_DEFAULT = ("group", "hotel")
BINDS = ("day", "all")


def _crew_defaults() -> dict:
    return {
        "bind": "day",
        "day": None,
        "columns": [
            {"key": key, "title": "", "visible": key not in CREW_HIDDEN_BY_DEFAULT, "hide": False}
            for key in CREW_COLUMNS
        ],
        "group_headings": True,
        "hidden_text": "",
        "manual_rows": [],
        "contact_picks": [],
        "body_style": "p2",
        "head_style": "p3",
        "title_style": "h3",
    }


def _crew_check(settings: dict, label_text: str) -> list[str]:
    out: list[str] = []
    if settings.get("bind") not in BINDS:
        out.append(f"{label_text} lists “{settings.get('bind')}”. Choose one day or all days of the sheet.")
    out += _day_check(settings, label_text)
    columns = settings.get("columns")
    if not isinstance(columns, list) or not columns:
        return out + [f"{label_text} has no columns. Add the columns it should show."]
    keys = []
    for column in columns:
        if not isinstance(column, dict) or column.get("key") not in CREW_COLUMNS:
            out.append(f"{label_text} has a column FilmBill does not know. Remove it.")
            continue
        if column["key"] in keys:
            out.append(f"{label_text} shows the column {label(CREW_COLUMN_LABELS[column['key']], 'en')} twice. Remove one.")
        keys.append(column["key"])
        out += _long(column.get("title"), label_text, "column title")
    if not any(isinstance(c, dict) and c.get("visible") for c in columns):
        out.append(f"{label_text} hides every column. Show at least one.")
    out += _long(settings.get("hidden_text"), label_text, "text for hidden details")
    rows, problems = _rows_check(settings.get("manual_rows"), label_text, "typed rows", MAX_TABLE_ROWS)
    out += problems
    for row in rows:
        for key in ("name", "position", "group", "phone", "email", "hotel"):
            out += _long(row.get(key), label_text, f"typed row's {key}")
        for key in ("call", "wrap"):
            if not _time_ok(row.get(key)):
                out.append(f"A typed row of {label_text} has the {key} time “{row.get(key)}”. Enter it like 07:30, or leave it empty for TBD.")
    picks, problems = _rows_check(settings.get("contact_picks"), label_text, "added contacts", MAX_PICKS)
    out += problems
    for pick in picks:
        if not UUID_TEXT.match(str(pick.get("party_id") or "")):
            out.append(f"An added contact of {label_text} is not a contact. Remove it and pick the contact again.")
        for key in ("position", "group", "via"):
            out += _long(pick.get(key), label_text, f"added contact's {key}")
    return out + _style_check(settings, ("body_style", "head_style", "title_style"), label_text)


def _crew_sample(settings: dict, size: int) -> dict:
    groups = []
    index = 0
    for group in sample.contacts(size):
        rows = []
        for person in group["rows"]:
            rows.append(
                {
                    "key": f"sample-{index}",
                    "kind": "crew",
                    "name": person["name"],
                    "position": person["position"],
                    "group": group["name"],
                    "call": None if index % 7 == 6 else f"{7 + index % 3:02d}:{(index * 15) % 60:02d}",
                    "wrap": None if index % 5 == 4 else "19:00",
                    "phone": None if person["hide_details"] else person["phone"],
                    "email": None if person["hide_details"] else person["email"],
                    "phone_hidden": person["hide_details"],
                    "email_hidden": person["hide_details"],
                    "hotel": "Hotel Post" if index % 2 else None,
                    "tentative": index % 9 == 8,
                }
            )
            index += 1
        groups.append({"name": group["name"], "rows": rows})
    return {"title": label("block_crew", "en"), "language": "en", "groups": groups}


def _crew_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    lang = _lang(data)
    body, _ = ctx.theme.style(settings.get("body_style"), what="A crew table")
    head, _ = ctx.theme.style(settings.get("head_style"), what="A crew table's header row")
    columns = [
        c for c in settings.get("columns") or [] if isinstance(c, dict) and c.get("visible") and c.get("key") in CREW_COLUMNS
    ]
    hidden_text = _text(settings.get("hidden_text")).strip() or label("hidden_details", lang)
    head_cells = "".join(
        f'<th class="ts-{head} ct-{c["key"]}">{escape(_text(c.get("title")).strip() or label(CREW_COLUMN_LABELS[c["key"]], lang))}</th>'
        for c in columns
    )
    span = max(len(columns), 1)

    def cell(row: dict, column: dict) -> str:
        key = column["key"]
        if key in CREW_DETAIL_COLUMNS and (row.get(f"{key}_hidden") or column.get("hide")):
            return f'<td class="ct-hidden">{escape(hidden_text)}</td>'
        if key in ("call", "wrap"):
            value = row.get(key)
            css = "ct-time" if value else "ct-time ct-tbd"
            return f'<td class="{css}">{escape(time_or_tbd(value, lang))}</td>'
        if key == "name":
            text = _cell(row.get("name"))
            if row.get("via"):
                text += f' <span class="ct-via">({escape(label("via", lang, text=_text(row.get("via"))))})</span>'
            if row.get("tentative"):
                text += f' <span class="ct-tentative">{escape(label("tentative", lang))}</span>'
            return f"<td>{text}</td>"
        return f"<td>{_cell(row.get(key))}</td>"

    def tr(row: dict) -> str:
        css = ' class="ct-tentative-row"' if row.get("tentative") else ""
        return f"<tr{css}>" + "".join(cell(row, c) for c in columns) + "</tr>"

    groups = data.get("groups") or []
    bodies: list[str] = []
    if settings.get("group_headings"):
        for group in groups:
            rows = group.get("rows") or []
            if not rows:
                continue
            heading = f'<tr class="ct-group"><td colspan="{span}" class="ts-{head}">{_cell(group.get("name"))}</td></tr>'
            bodies.append(f'<tbody class="ct-keep">{heading}{tr(rows[0])}</tbody>')
            if len(rows) > 1:
                bodies.append("<tbody>" + "".join(tr(r) for r in rows[1:]) + "</tbody>")
    else:
        rows = [r for g in groups for r in g.get("rows") or []]
        bodies.append("<tbody>" + "".join(tr(r) for r in rows) + "</tbody>")
    return f'<table class="ct ts-{body}"><thead><tr>{head_cells}</tr></thead>{"".join(bodies)}</table>'


# ── key times (fixed) ───────────────────────────────────────────────────────

KEY_TIME_SOURCES = (None, "call", "wrap")


def _key_times_defaults() -> dict:
    return {"day": None, "rows": key_time_rows(), "label_style": "p2", "time_style": "p1", "title_style": "h3"}


def _key_times_check(settings: dict, label_text: str) -> list[str]:
    out = _day_check(settings, label_text)
    rows, problems = _rows_check(settings.get("rows"), label_text, "times", MAX_KEY_TIMES)
    out += problems
    for row in rows:
        if row.get("source") not in KEY_TIME_SOURCES:
            out.append(f"A time of {label_text} is bound to “{row.get('source')}”. Bind it to the day's call or wrap, or to nothing.")
        if not _time_ok(row.get("time")):
            out.append(f"A time of {label_text} is “{row.get('time')}”. Enter it like 07:30, or leave it empty for TBD.")
        out += _long(row.get("label"), label_text, "time's label")
    return out + _style_check(settings, ("label_style", "time_style", "title_style"), label_text)


def _key_times_sample(settings: dict, size: int) -> dict:
    times = {"call": "07:00", "wrap": "19:00"}
    rows = []
    for row in settings.get("rows") or []:
        if not isinstance(row, dict):
            continue
        value = times.get(row.get("source")) if row.get("source") else (row.get("time") or None)
        rows.append({"id": row.get("id"), "label": _text(row.get("label")) or label(row.get("label_key") or "", "en"), "time": value})
    return {"title": label("block_key_times", "en"), "language": "en", "rows": rows}


def _key_times_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    lang = _lang(data)
    label_style, _ = ctx.theme.style(settings.get("label_style"), what="A key times block")
    time_style, _ = ctx.theme.style(settings.get("time_style"), what="A key times block")
    lines = []
    for row in data.get("rows") or []:
        value = row.get("time")
        css = "kt-time" if value else "kt-time kt-tbd"
        lines.append(
            f'<tr><td class="kt-label ts-{label_style}">{_cell(row.get("label"))}</td>'
            f'<td class="{css} ts-{time_style}">{escape(time_or_tbd(value, lang))}</td></tr>'
        )
    return f'<table class="kt"><tbody>{"".join(lines)}</tbody></table>'


# ── weather (fixed) ─────────────────────────────────────────────────────────

WEATHER_COLUMNS = (("sky", "wx_sky"), ("temp", "wx_temp"), ("rain", "wx_rain"), ("wind", "wx_wind"))
WEATHER_SUN = (("sunrise", "wx_sunrise"), ("sunset", "wx_sunset"))


def _weather_defaults() -> dict:
    return {"day": None, "head_style": "p3", "body_style": "p2", "title_style": "h3"}


def _weather_check(settings: dict, label_text: str) -> list[str]:
    return _day_check(settings, label_text) + _style_check(settings, ("head_style", "body_style", "title_style"), label_text)


def _weather_sample(settings: dict, size: int) -> dict:
    return {
        "title": label("block_weather", "en"), "language": "en", "show": ["sky", "temp", "rain", "wind", "sun"],
        "location": "Studio Wien", "as_of": "14 July 2026, 09:00", "source": "Open-Meteo.com (CC BY 4.0)",
        "lines": [
            {"key": "2026-07-14", "date": "Tue 14 Jul", "sky": "Partly cloudy", "temp": "17 to 27 °C",
             "rain": "20 % · 0.4 mm", "wind": "14 km/h, gusts 32 km/h", "sunrise": "05:08", "sunset": "20:54", "note": ""},
        ],
        "hours": [
            {"time": "07:00", "sky": "Clear", "temp": "18 °C", "rain": "0 %", "wind": "6 km/h"},
            {"time": "10:00", "sky": "Partly cloudy", "temp": "23 °C", "rain": "10 %", "wind": "11 km/h"},
        ],
    }


def _weather_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    lang = _lang(data)
    head, _ = ctx.theme.style(settings.get("head_style"), what="A weather block's header row")
    body, _ = ctx.theme.style(settings.get("body_style"), what="A weather block")
    show = data.get("show") or []
    columns = [(key, name) for key, name in WEATHER_COLUMNS if key in show]
    day_columns = columns + (list(WEATHER_SUN) if "sun" in show else [])

    def table(first_head: str, first_key: str, wanted: list, rows: list, css: str) -> str:
        heads = "".join(f'<th class="ts-{head}">{escape(label(name, lang))}</th>' for _key, name in wanted)
        lines = []
        for row in rows:
            cells = "".join(f"<td>{_cell(row.get(key))}</td>" for key, _name in wanted)
            lines.append(f'<tr><td class="wx-first">{_cell(row.get(first_key))}</td>{cells}</tr>')
            if row.get("note"):
                lines.append(f'<tr><td class="wx-note" colspan="{len(wanted) + 1}">{_cell(row.get("note"))}</td></tr>')
        return (
            f'<table class="wx {css}"><thead><tr><th class="ts-{head}">{escape(first_head)}</th>{heads}</tr></thead>'
            f'<tbody>{"".join(lines)}</tbody></table>'
        )

    parts = []
    if data.get("location"):
        parts.append(f'<div class="wx-place">{_cell(data.get("location"))}</div>')
    if data.get("lines"):
        parts.append(table("", "date", day_columns, data["lines"], "wx-days"))
    if data.get("hours") and columns:
        parts.append(table(label("col_time", lang), "time", columns, data["hours"], "wx-hours"))
    foot = []
    if data.get("as_of"):
        foot.append(label("wx_as_of", lang, when=_text(data.get("as_of"))))
    if data.get("source"):
        foot.append(label("wx_source", lang, source=_text(data.get("source"))))
    if foot:
        parts.append(f'<div class="wx-foot">{escape(" · ".join(foot))}</div>')
    return f'<div class="ts-{body}">{"".join(parts)}</div>'


# ── schedule (flowing) ──────────────────────────────────────────────────────

SCHEDULE_COLUMNS = ("time", "activity", "place", "notes")


def _schedule_defaults() -> dict:
    return {
        "day": None,
        "rows": [],
        "titles": {key: "" for key in SCHEDULE_COLUMNS},
        "body_style": "p2",
        "head_style": "p3",
        "title_style": "h3",
    }


def _schedule_check(settings: dict, label_text: str) -> list[str]:
    out = _day_check(settings, label_text)
    rows, problems = _rows_check(settings.get("rows"), label_text, "schedule rows", MAX_TABLE_ROWS)
    out += problems
    for row in rows:
        if not _time_ok(row.get("time")):
            out.append(f"A schedule row of {label_text} has the time “{row.get('time')}”. Enter it like 07:30, or leave it empty for TBD.")
        for key in ("activity", "place", "notes"):
            out += _long(row.get(key), label_text, f"schedule row's {key}")
        location = row.get("location_id")
        if location is not None and not UUID_TEXT.match(str(location)):
            out.append(f"A schedule row of {label_text} names a place that is not a location. Pick the place again.")
    titles = settings.get("titles")
    if not isinstance(titles, dict):
        out.append(f"The column titles of {label_text} are not readable. Type them again.")
    else:
        for value in titles.values():
            out += _long(value, label_text, "column title")
    return out + _style_check(settings, ("body_style", "head_style", "title_style"), label_text)


def _schedule_sample(settings: dict, size: int) -> dict:
    rows = [
        {"id": "s1", "time": "07:00", "activity": "Crew call, breakfast", "place": "Base camp", "notes": "All"},
        {"id": "s2", "time": "08:00", "activity": "Scene 12 — interior kitchen", "place": "Studio Wien", "notes": "Cast 1, 2"},
        {"id": "s3", "time": "12:30", "activity": "Lunch", "place": "Base camp", "notes": ""},
        {"id": "s4", "time": None, "activity": "Drone shots, weather permitting", "place": "Rooftop", "notes": "Drone team"},
    ]
    return {"title": label("block_schedule", "en"), "language": "en", "rows": rows}


def _schedule_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    lang = _lang(data)
    body, _ = ctx.theme.style(settings.get("body_style"), what="A schedule")
    head, _ = ctx.theme.style(settings.get("head_style"), what="A schedule's header row")
    titles = settings.get("titles") if isinstance(settings.get("titles"), dict) else {}
    head_cells = "".join(
        f'<th class="ts-{head} sc-{key}">{escape(_text(titles.get(key)).strip() or label("col_" + key, lang))}</th>'
        for key in SCHEDULE_COLUMNS
    )
    lines = []
    for row in data.get("rows") or []:
        value = row.get("time")
        css = "sc-time" if value else "sc-time sc-tbd"
        lines.append(
            f'<tr><td class="{css}">{escape(time_or_tbd(value, lang))}</td>'
            f"<td>{_cell(row.get('activity'))}</td><td>{_cell(row.get('place'))}</td><td>{_cell(row.get('notes'))}</td></tr>"
        )
    return f'<table class="sc ts-{body}"><thead><tr>{head_cells}</tr></thead><tbody>{"".join(lines)}</tbody></table>'


# ── locations (flowing) ─────────────────────────────────────────────────────


def _locations_defaults() -> dict:
    return {
        "show_qr": True,
        "show_map_link": True,
        "show_coordinates": True,
        "name_style": "p1",
        "body_style": "p2",
        "title_style": "h3",
    }


def _flags_check(settings: dict, keys: tuple[str, ...], label_text: str) -> list[str]:
    return [
        f"{label_text} has a setting “{key}” that is not on or off. Switch it again."
        for key in keys
        if not isinstance(settings.get(key), bool)
    ]


def _locations_check(settings: dict, label_text: str) -> list[str]:
    out = _flags_check(settings, ("show_qr", "show_map_link", "show_coordinates"), label_text)
    return out + _style_check(settings, ("name_style", "body_style", "title_style"), label_text)


def _locations_sample(settings: dict, size: int) -> dict:
    return {
        "title": label("block_locations", "en"),
        "language": "en",
        "entries": [
            {
                "key": "sample-location",
                "name": "Studio Wien",
                "address": "Spitalgasse 23, 1090 Wien, AT",
                "coordinates": "48.2082, 16.3738",
                "map_link": "https://maps.google.com/?q=48.2082,16.3738",
                "map_links": [
                    {"provider": "google", "label": "Google Maps", "url": "https://maps.google.com/?q=48.2082,16.3738"},
                    {"provider": "osm", "label": "OpenStreetMap", "url": "https://osm.org/go/0JrJIKEJf-?m"},
                ],
                "qr": None,
                "access_notes": "Gate B, parking in the courtyard.",
                "contact": "Front desk, +43 1 234 567",
                "days": ["Tue 14 Jul"],
            }
        ],
    }


def _link(url: Any, text: str | None = None) -> str:
    """A printed link: the address as text (readable on paper) inside an
    `<a>` (clickable in the PDF). Only http(s) is ever made a link."""
    value = _text(url)
    if not value.startswith(("https://", "http://")):
        return escape(value)
    return f'<a href="{escape(value, quote=True)}" rel="noopener noreferrer">{escape(text or value)}</a>'


def _locations_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    lang = _lang(data)
    name_style, _ = ctx.theme.style(settings.get("name_style"), what="A locations block")
    body, _ = ctx.theme.style(settings.get("body_style"), what="A locations block")
    entries = []
    for entry in data.get("entries") or []:
        lines = [f'<div class="lc-name ts-{name_style}">{_cell(entry.get("name"))}</div>']
        if entry.get("days"):
            lines.append(f'<div class="lc-days">{escape(", ".join(_text(d) for d in entry["days"]))}</div>')
        if entry.get("address"):
            lines.append(f"<div>{_cell(entry.get('address'))}</div>")
        if settings.get("show_coordinates") and entry.get("coordinates"):
            lines.append(f"<div>{escape(label('coordinates', lang))}: {_cell(entry.get('coordinates'))}</div>")
        if entry.get("access_notes"):
            lines.append(f"<div>{escape(label('access', lang))}: {_cell(entry.get('access_notes'))}</div>")
        if entry.get("contact"):
            lines.append(f"<div>{escape(label('contact', lang))}: {_cell(entry.get('contact'))}</div>")
        if settings.get("show_map_link"):
            # The short address stays readable on paper, without the scheme.
            for item in entry.get("map_links") or []:
                url = _text(item.get("url"))
                lines.append(
                    f'<div class="lc-link">{_cell(item.get("label"))}: {_link(url, url.removeprefix("https://"))}</div>'
                )
        qr = _text(entry.get("qr"))
        qr_html = ""
        if settings.get("show_qr") and qr.startswith("data:image/png;base64,"):
            qr_html = f'<img class="lc-qr" src="{escape(qr, quote=True)}" alt="{escape(label("map", lang), quote=True)}">'
        entries.append(f'<div class="lc"><div class="lc-text">{"".join(lines)}</div>{qr_html}</div>')
    return f'<div class="lcs ts-{body}">{"".join(entries)}</div>'


# ── hotels (flowing) ────────────────────────────────────────────────────────


def _hotels_defaults() -> dict:
    return {"show_guests": True, "show_route": True, "name_style": "p1", "body_style": "p2", "title_style": "h3"}


def _hotels_check(settings: dict, label_text: str) -> list[str]:
    out = _flags_check(settings, ("show_guests", "show_route"), label_text)
    return out + _style_check(settings, ("name_style", "body_style", "title_style"), label_text)


def _hotels_sample(settings: dict, size: int) -> dict:
    guests = [
        {"key": f"g{i}", "name": person["name"], "check_in": "Mon 13 Jul", "check_out": "Thu 16 Jul"}
        for i, person in enumerate(r for g in sample.contacts(min(size, 10)) for r in g["rows"][:2])
    ]
    return {
        "title": label("block_hotels", "en"),
        "language": "en",
        "entries": [
            {
                "key": "sample-hotel",
                "name": "Hotel Post",
                "address": "Hauptplatz 1, 8010 Graz, AT",
                "phone": "+43 316 123 456",
                "route_links": [
                    {"provider": "google", "label": "Google Maps", "url": "https://maps.google.com/?saddr=Hotel&daddr=Set"},
                    {"provider": "osm", "label": "OpenStreetMap", "url": "https://osm.org/directions?from=Hotel&to=Set"},
                ],
                "guests": guests,
            }
        ],
    }


def _hotels_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    lang = _lang(data)
    name_style, _ = ctx.theme.style(settings.get("name_style"), what="A hotels block")
    body, _ = ctx.theme.style(settings.get("body_style"), what="A hotels block")
    entries = []
    for entry in data.get("entries") or []:
        lines = [f'<div class="lc-name ts-{name_style}">{_cell(entry.get("name"))}</div>']
        for key in ("address", "phone"):
            if entry.get(key):
                lines.append(f"<div>{_cell(entry.get(key))}</div>")
        routes = entry.get("route_links") or []
        if settings.get("show_route") and routes:
            # A directions address is long, so the map's name is the link.
            links = " · ".join(_link(item.get("url"), _text(item.get("label"))) for item in routes)
            lines.append(f'<div class="lc-link">{escape(label("route", lang))}: {links}</div>')
        guests = entry.get("guests") or []
        if settings.get("show_guests") and guests:
            items = "".join(
                f"<li>{_cell(g.get('name'))} · "
                f"{escape(label('check_in_out', lang, check_in=_text(g.get('check_in')), check_out=_text(g.get('check_out'))))}</li>"
                for g in guests
            )
            lines.append(f'<ul class="ht-guests">{items}</ul>')
        entries.append(f'<div class="lc"><div class="lc-text">{"".join(lines)}</div></div>')
    return f'<div class="lcs ts-{body}">{"".join(entries)}</div>'


# ── emergency (fixed) ───────────────────────────────────────────────────────


def _emergency_defaults() -> dict:
    return {"show_hospitals": True, "name_style": "p1", "body_style": "p2", "title_style": "h3"}


def _emergency_check(settings: dict, label_text: str) -> list[str]:
    out = _flags_check(settings, ("show_hospitals",), label_text)
    return out + _style_check(settings, ("name_style", "body_style", "title_style"), label_text)


def _emergency_sample(settings: dict, size: int) -> dict:
    return {
        "title": label("block_emergency", "en"),
        "language": "en",
        "numbers": [
            {"key": "police", "label": "Police", "number": "133"},
            {"key": "fire", "label": "Fire brigade", "number": "122"},
            {"key": "ambulance", "label": "Ambulance", "number": "144"},
            {"key": "general", "label": "Emergency (EU)", "number": "112"},
            {"key": "on_site", "label": "On-location emergency contact", "number": None},
        ],
        "hospitals": [
            {
                "key": "sample-hospital",
                "name": "AKH Wien",
                "address": "Währinger Gürtel 18–20, 1090 Wien, AT",
                "phone": "+43 1 40400",
                "verified": False,
                "verified_text": None,
            }
        ],
    }


def _emergency_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    lang = _lang(data)
    name_style, _ = ctx.theme.style(settings.get("name_style"), what="An emergency block")
    body, _ = ctx.theme.style(settings.get("body_style"), what="An emergency block")
    numbers = "".join(
        f'<tr><td class="em-label">{_cell(n.get("label"))}</td>'
        f'<td class="em-number">{_cell(n.get("number")) or "—"}</td></tr>'
        for n in data.get("numbers") or []
    )
    parts = [f'<table class="em-numbers"><tbody>{numbers}</tbody></table>']
    hospitals = data.get("hospitals") or []
    if settings.get("show_hospitals") and hospitals:
        items = []
        for hospital in hospitals:
            lines = [f'<div class="lc-name ts-{name_style}">{_cell(hospital.get("name"))}</div>']
            for key in ("address", "phone"):
                if hospital.get(key):
                    lines.append(f"<div>{_cell(hospital.get(key))}</div>")
            if hospital.get("verified"):
                lines.append(f'<div class="em-verified">{_cell(hospital.get("verified_text"))}</div>')
            else:
                # Decision 8: an unverified hospital is never printed as if it
                # were checked — the mark is in the text, not a colour.
                lines.append(f'<div class="em-unverified">{escape(label("not_verified", lang))}</div>')
            items.append(f'<div class="em-hospital">{"".join(lines)}</div>')
        parts.append(f'<div class="em-hospitals"><div class="em-head">{escape(label("hospitals", lang))}</div>{"".join(items)}</div>')
    return f'<div class="em ts-{body}">{"".join(parts)}</div>'


# ── custom table (flowing) ──────────────────────────────────────────────────

CUSTOM_WIDTH_UNITS = ("cols", "mm", "percent", "fill")
MAX_CUSTOM_COLUMNS = 12


def _custom_defaults() -> dict:
    return {
        "columns": [
            {"id": "c1", "title": "Column 1", "width": {"unit": "fill", "value": None}},
            {"id": "c2", "title": "Column 2", "width": {"unit": "fill", "value": None}},
        ],
        "rows": [],
        "body_style": "p2",
        "head_style": "p3",
        "title_style": "h3",
    }


def _custom_check(settings: dict, label_text: str) -> list[str]:
    columns, out = _rows_check(settings.get("columns"), label_text, "columns", MAX_CUSTOM_COLUMNS)
    if not out and not columns:
        out.append(f"{label_text} has no columns. Add at least one.")
    for column in columns:
        out += _long(column.get("title"), label_text, "column title")
        width = column.get("width") or {}
        unit = width.get("unit")
        if unit not in CUSTOM_WIDTH_UNITS:
            out.append(f"A column of {label_text} has the width unit “{unit}”. Use columns, mm, percent or fill.")
        elif unit != "fill" and not (isinstance(width.get("value"), (int, float)) and 0 < width["value"] <= 500):
            out.append(f"A column of {label_text} has the width {width.get('value')!r}. Enter a positive number.")
    rows, problems = _rows_check(settings.get("rows"), label_text, "rows", MAX_TABLE_ROWS)
    out += problems
    for row in rows:
        cells = row.get("cells")
        if not isinstance(cells, dict):
            out.append(f"A row of {label_text} is not readable. Remove it and add it again.")
            break
        for value in cells.values():
            if not isinstance(value, str) or len(value) > MAX_TEXT:
                out.append(f"A cell of {label_text} is too long or not text; the limit is {MAX_TEXT} characters. Shorten it.")
                break
    return out + _style_check(settings, ("body_style", "head_style", "title_style"), label_text)


def _width_css(width: dict) -> str:
    unit, value = width.get("unit"), width.get("value")
    if unit == "cols" and isinstance(value, (int, float)):
        return f"width:{min(value, 12) / 12 * 100:.3f}%"
    if unit == "percent" and isinstance(value, (int, float)):
        return f"width:{min(value, 100):.3f}%"
    if unit == "mm" and isinstance(value, (int, float)):
        return f"width:{value:.3f}mm"
    return ""


def _custom_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    body, _ = ctx.theme.style(settings.get("body_style"), what="A table")
    head, _ = ctx.theme.style(settings.get("head_style"), what="A table's header row")
    columns = [c for c in settings.get("columns") or [] if isinstance(c, dict)]
    cols = "".join(f'<col style="{_width_css(c.get("width") or {})}">' for c in columns)
    head_cells = "".join(f'<th class="ts-{head}">{_cell(c.get("title"))}</th>' for c in columns)
    lines = []
    for row in settings.get("rows") or []:
        cells = row.get("cells") if isinstance(row, dict) and isinstance(row.get("cells"), dict) else {}
        lines.append("<tr>" + "".join(f"<td>{_cell(cells.get(c.get('id')))}</td>" for c in columns) + "</tr>")
    return (
        f'<table class="cu ts-{body}"><colgroup>{cols}</colgroup><thead><tr>{head_cells}</tr></thead>'
        f'<tbody>{"".join(lines)}</tbody></table>'
    )


SHEET_BLOCK_TYPES: dict[str, BlockType] = {
    "crew_table": BlockType(
        type="crew_table",
        label="Crew table",
        description="The crew of one day or of all the sheet's days, from the strip: call, wrap, contacts, in groups. Grows; its header row repeats.",
        flowing=True,
        defaults=_crew_defaults,
        check=_crew_check,
        sample=_crew_sample,
        auto_title=lambda data: data.get("title") or "",
        render=_crew_render,
        default_width={"unit": "cols", "value": 12},
    ),
    "key_times": BlockType(
        type="key_times",
        label="Key times",
        description="Labels and times for one day — crew call, camera ready, lunch, wrap. Never splits.",
        flowing=False,
        defaults=_key_times_defaults,
        check=_key_times_check,
        sample=_key_times_sample,
        auto_title=lambda data: data.get("title") or "",
        render=_key_times_render,
        default_width={"unit": "cols", "value": 6},
    ),
    "weather": BlockType(
        type="weather",
        label="Weather",
        description="The forecast and sunrise and sunset at one day's shooting location. Never splits.",
        flowing=False,
        defaults=_weather_defaults,
        check=_weather_check,
        sample=_weather_sample,
        auto_title=lambda data: data.get("title") or "",
        render=_weather_render,
        default_width={"unit": "cols", "value": 12},
    ),
    "schedule": BlockType(
        type="schedule",
        label="Schedule",
        description="Timed rows for one day: time, activity, place, people. Grows; its header row repeats.",
        flowing=True,
        defaults=_schedule_defaults,
        check=_schedule_check,
        sample=_schedule_sample,
        auto_title=lambda data: data.get("title") or "",
        render=_schedule_render,
        default_width={"unit": "cols", "value": 12},
    ),
    "locations": BlockType(
        type="locations",
        label="Locations",
        description="Every shooting location of the sheet's days, with address, map link and QR code. Grows.",
        flowing=True,
        defaults=_locations_defaults,
        check=_locations_check,
        sample=_locations_sample,
        auto_title=lambda data: data.get("title") or "",
        render=_locations_render,
        default_width={"unit": "cols", "value": 12},
    ),
    "hotels": BlockType(
        type="hotels",
        label="Hotels",
        description="Hotels with guests on the sheet's days, their dates and a route to the set. Grows.",
        flowing=True,
        defaults=_hotels_defaults,
        check=_hotels_check,
        sample=_hotels_sample,
        auto_title=lambda data: data.get("title") or "",
        render=_hotels_render,
        default_width={"unit": "cols", "value": 12},
    ),
    "emergency": BlockType(
        type="emergency",
        label="Emergency",
        description="Emergency numbers and the project's hospitals, each marked verified or not. Never splits.",
        flowing=False,
        defaults=_emergency_defaults,
        check=_emergency_check,
        sample=_emergency_sample,
        auto_title=lambda data: data.get("title") or "",
        render=_emergency_render,
        default_width={"unit": "cols", "value": 12},
    ),
    "custom_table": BlockType(
        type="custom_table",
        label="Table",
        description="Your own columns and rows — flights, transport, anything. Paste from a spreadsheet. Grows.",
        flowing=True,
        defaults=_custom_defaults,
        check=_custom_check,
        sample=lambda settings, size: {"title": label("block_table", "en"), "language": "en"},
        auto_title=lambda data: data.get("title") or "",
        render=_custom_render,
        default_width={"unit": "cols", "value": 12},
    ),
}
