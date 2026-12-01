"""The block registry and the starter blocks (D1).

Each block type declares whether it is FIXED (never splits; moves to the next
page whole) or FLOWING (grows with its data and splits across pages), its
settings with their defaults and checks, its sample data and how it renders.
The registry is a dict on purpose: weather, map, safety, the call sheet's own
blocks (C1) and one day "plugs" are each one more entry, not a new mechanism.

`container` is in the registry too, but its body is drawn by the renderer,
because a container's content is rows of blocks again.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from html import escape
from typing import Any, Callable

from . import sample
from .model import MAX_TEXT, UUID_TEXT
from .sanitize import MAX_IMAGES, asset_ids_in, resolve_images, sanitize_rich_text
from .theme import TEXT_STYLES


@dataclass(frozen=True)
class BlockType:
    type: str
    label: str
    description: str
    #: True for a block that grows with its data. A container answers from
    #: its content instead (`layout.is_flowing`).
    flowing: bool
    defaults: Callable[[], dict]
    check: Callable[[dict, str], list[str]]
    sample: Callable[[dict, int], dict]
    auto_title: Callable[[dict], str]
    render: Callable[..., str] | None
    default_width: dict
    default_outline: bool = True
    #: The header prints its title itself, as the sheet's main heading.
    draws_own_title: bool = False

    def complete_settings(self, given: dict) -> dict:
        settings = self.defaults()
        for key, value in (given or {}).items():
            if key in settings:
                settings[key] = value
        return settings

    def problems(self, settings: dict, label: str) -> list[str]:
        return self.check(settings, label)


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _style_check(settings: dict, keys: tuple[str, ...], label: str) -> list[str]:
    out = []
    for key in keys:
        if settings.get(key) not in TEXT_STYLES:
            out.append(f"{label} uses the text style “{settings.get(key)}”. Choose H1–H3, P1–P3 or Caption.")
    return out


def _long(value: Any, label: str, what: str) -> list[str]:
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return [f"The {what} of {label} is {len(value)} characters long; the limit is {MAX_TEXT}. Shorten it."]
    return []


# ── header (fixed) ──────────────────────────────────────────────────────────

LOGO_SOURCES = ("branding", "asset", "none")
POSITIONS = ("left", "center", "right")


def _header_defaults() -> dict:
    return {
        "logo": {"source": "branding", "asset_id": None},
        "logo_position": "left",
        "second_logo": {"source": "none", "asset_id": None},
        "second_logo_position": "right",
        "logo_height_mm": 14,
        "subtitle": {"text": "", "source": "auto"},
        "contacts": copy.deepcopy(sample.HEADER_CONTACTS),
        # C1: main contacts picked from the strip's crew — `{party_id,
        # hidden, hide_phone}`. Resolved by the call sheet service; a layout
        # in the Design editor has none and prints `contacts` above.
        "crew_contacts": [],
        "title_style": "h1",
        "subtitle_style": "p1",
        "contact_style": "p2",
    }


def _logo_problems(logo: Any, label: str, which: str, allow_branding: bool) -> list[str]:
    if not isinstance(logo, dict) or logo.get("source") not in LOGO_SOURCES:
        return [f"The {which} of {label} has no usable source. Choose the company logo, an uploaded image or none."]
    if logo["source"] == "branding" and not allow_branding:
        return [f"The {which} of {label} cannot be the company logo. Upload an image for it instead."]
    if logo["source"] == "asset" and not UUID_TEXT.match(str(logo.get("asset_id") or "")):
        return [f"The {which} of {label} has no image chosen. Choose an uploaded image."]
    return []


def _header_check(settings: dict, label: str) -> list[str]:
    out = _logo_problems(settings.get("logo"), label, "logo", True)
    out += _logo_problems(settings.get("second_logo"), label, "second logo", False)
    for key in ("logo_position", "second_logo_position"):
        if settings.get(key) not in POSITIONS:
            out.append(f"{label} places a logo “{settings.get(key)}”. Choose left, centre or right.")
    height = settings.get("logo_height_mm")
    if not isinstance(height, (int, float)) or not (5 <= height <= 60):
        out.append(f"{label} has a logo height of {height!r}. Enter 5–60 mm.")
    contacts = settings.get("contacts")
    if not isinstance(contacts, list) or len(contacts) > 8:
        out.append(f"{label} can show up to eight main contacts. Remove some.")
    else:
        for contact in contacts:
            if not isinstance(contact, dict):
                out.append(f"A main contact of {label} is not readable. Remove it and add it again.")
                break
            for key in ("name", "role", "phone"):
                out += _long(contact.get(key), label, f"main contact's {key}")
    crew = settings.get("crew_contacts")
    if not isinstance(crew, list) or len(crew) > 8:
        out.append(f"{label} can show up to eight main contacts from the crew. Remove some.")
    else:
        for pick in crew:
            if not isinstance(pick, dict) or not UUID_TEXT.match(str(pick.get("party_id") or "")):
                out.append(f"A main contact of {label} is not a crew member. Remove it and pick the person again.")
                break
    subtitle = settings.get("subtitle")
    if not isinstance(subtitle, dict):
        out.append(f"The subtitle of {label} is not readable. Type it again.")
    else:
        out += _long(subtitle.get("text"), label, "subtitle")
    return out + _style_check(settings, ("title_style", "subtitle_style", "contact_style"), label)


def _header_assets(settings: dict) -> list[str]:
    ids = []
    for key in ("logo", "second_logo"):
        logo = settings.get(key) or {}
        if logo.get("source") == "asset" and logo.get("asset_id"):
            ids.append(str(logo["asset_id"]))
    return ids


def _logo_html(ctx, logo: dict, height_mm: float, position: str) -> str:
    source = (logo or {}).get("source")
    if source == "none" or not source:
        return ""
    key = "branding" if source == "branding" else str(logo.get("asset_id") or "")
    asset = ctx.assets.get(key)
    if asset is None or not str(getattr(asset, "data_uri", "")).startswith("data:image/"):
        if source == "branding":
            ctx.warn("Your company has no logo yet, so the header shows none. Add one under Branding or upload an image.")
        else:
            ctx.warn("A logo in the header is an image that is no longer available. Choose another image.")
        return ""
    return (
        f'<img class="hdr-logo hdr-logo-{position}" style="height:{height_mm:.1f}mm" '
        f'src="{escape(asset.data_uri, quote=True)}" alt="{escape(getattr(asset, "alt", "") or "", quote=True)}">'
    )


def _header_render(ctx, block: dict, data: dict, title: str) -> str:
    from . import titles

    settings = block["settings"]
    height = float(settings.get("logo_height_mm") or 14)
    slots: dict[str, list[str]] = {"left": [], "center": [], "right": []}
    for key, pos_key in (("logo", "logo_position"), ("second_logo", "second_logo_position")):
        position = settings.get(pos_key) if settings.get(pos_key) in POSITIONS else "left"
        html = _logo_html(ctx, settings.get(key) or {}, height, position)
        if html:
            slots[position].append(html)
    t_name, _ = ctx.theme.style(settings.get("title_style"), what="The header title")
    s_name, _ = ctx.theme.style(settings.get("subtitle_style"), what="The header subtitle")
    c_name, _ = ctx.theme.style(settings.get("contact_style"), what="The header contacts")
    subtitle = titles.effective(settings.get("subtitle") or {}, data.get("subtitle"))
    middle = "".join(slots["center"])
    if title:
        middle += f'<div class="hdr-title ts-{t_name}">{escape(title)}</div>'
    if subtitle:
        middle += f'<div class="hdr-subtitle ts-{s_name}">{escape(subtitle)}</div>'
    people = []
    # C1: a call sheet's resolver hands the contacts in, hidden ones already
    # removed and hidden phones already absent; a Design layout prints its own.
    listed = data["contacts"] if isinstance(data.get("contacts"), list) else settings.get("contacts") or []
    for contact in listed:
        if not isinstance(contact, dict) or contact.get("hidden"):
            continue
        name = _text(contact.get("name")).strip()
        if not name:
            continue
        role = _text(contact.get("role")).strip()
        phone = _text(contact.get("phone")).strip()
        text = escape(name) + (f" ({escape(role)})" if role else "") + (f", {escape(phone)}" if phone else "")
        people.append(f'<li class="hdr-contact">{text}</li>')
    contacts = f'<ul class="hdr-contacts ts-{c_name}">{"".join(people)}</ul>' if people else ""
    return (
        '<div class="hdr">'
        f'<div class="hdr-slot hdr-left">{"".join(slots["left"])}</div>'
        f'<div class="hdr-slot hdr-middle">{middle}</div>'
        f'<div class="hdr-slot hdr-right">{"".join(slots["right"])}</div>'
        "</div>"
        f"{contacts}"
    )


# ── free text (flowing) ─────────────────────────────────────────────────────


def _free_text_defaults() -> dict:
    # `title_key` (C1): which generated word a call sheet's resolver gives the
    # block as its automatic title ("Notes", "General remarks"); None = Notes.
    return {"html": "<p>Add the day's notes here.</p>", "body_style": "p1", "title_style": "h3", "title_key": None}


def _free_text_check(settings: dict, label: str) -> list[str]:
    from .model import MAX_HTML

    html = settings.get("html")
    out: list[str] = []
    if not isinstance(html, str):
        out.append(f"The text of {label} is not readable. Type it again.")
    elif len(html) > MAX_HTML:
        out.append(f"The text of {label} is {len(html)} characters long; the limit is {MAX_HTML}. Shorten it.")
    elif len(asset_ids_in(sanitize_rich_text(html))) > MAX_IMAGES:
        out.append(f"{label} holds more than {MAX_IMAGES} images. Remove some.")
    if settings.get("title_key") not in (None, "block_notes", "block_remarks"):
        out.append(f"{label} has an automatic title FilmBill does not know. Reset its title.")
    return out + _style_check(settings, ("body_style", "title_style"), label)


def _free_text_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    body, _ = ctx.theme.style(settings.get("body_style"), what="A free text block")
    html = sanitize_rich_text(settings.get("html"))
    html = resolve_images(
        html,
        ctx.assets,
        lambda _id: ctx.warn("A free text block shows an image that is no longer available; it is left out."),
    )
    return f'<div class="ft ts-{body}">{html}</div>'


# ── contacts table (flowing) ────────────────────────────────────────────────

CONTACT_COLUMNS = ("name", "position", "phone", "email", "department")
DETAIL_COLUMNS = ("phone", "email")
COLUMN_TITLES = {
    "name": "Name",
    "position": "Position",
    "phone": "Phone",
    "email": "Email",
    "department": "Department",
}


def _contacts_defaults() -> dict:
    return {
        "columns": [
            {"key": key, "title": COLUMN_TITLES[key], "visible": key != "department", "hide_details": False}
            for key in CONTACT_COLUMNS
        ],
        "group_headings": True,
        "hidden_text": "Via production office",
        "body_style": "p2",
        "head_style": "p3",
        "title_style": "h3",
    }


def _contacts_check(settings: dict, label: str) -> list[str]:
    out: list[str] = []
    columns = settings.get("columns")
    if not isinstance(columns, list) or not columns:
        return [f"{label} has no columns. Add the columns it should show."]
    keys = []
    for column in columns:
        if not isinstance(column, dict) or column.get("key") not in CONTACT_COLUMNS:
            out.append(f"{label} has a column FilmBill does not know. Remove it.")
            continue
        if column["key"] in keys:
            out.append(f"{label} shows the column {COLUMN_TITLES[column['key']]} twice. Remove one.")
        keys.append(column["key"])
        out += _long(column.get("title"), label, "column title")
    if not any(isinstance(c, dict) and c.get("visible") for c in columns):
        out.append(f"{label} hides every column. Show at least one.")
    out += _long(settings.get("hidden_text"), label, "text for hidden details")
    return out + _style_check(settings, ("body_style", "head_style", "title_style"), label)


def _contacts_render(ctx, block: dict, data: dict, title: str) -> str:
    settings = block["settings"]
    body, _ = ctx.theme.style(settings.get("body_style"), what="A contacts table")
    head, _ = ctx.theme.style(settings.get("head_style"), what="A contacts table's header row")
    columns = [c for c in settings.get("columns") or [] if isinstance(c, dict) and c.get("visible") and c.get("key") in CONTACT_COLUMNS]
    hidden_text = _text(settings.get("hidden_text")) or "—"
    head_cells = "".join(
        f'<th class="ts-{head}">{escape(_text(c.get("title")) or COLUMN_TITLES[c["key"]])}</th>' for c in columns
    )
    span = max(len(columns), 1)

    def cells(row: dict) -> str:
        out = []
        for column in columns:
            key = column["key"]
            hidden = key in DETAIL_COLUMNS and (row.get("hide_details") or column.get("hide_details"))
            value = hidden_text if hidden else _text(row.get(key))
            css = ' class="ct-hidden"' if hidden else ""
            out.append(f"<td{css}>{escape(value)}</td>")
        return "".join(out)

    groups = data.get("groups") or []
    bodies: list[str] = []
    if settings.get("group_headings"):
        for group in groups:
            rows = group.get("rows") or []
            if not rows:
                continue
            heading = f'<tr class="ct-group"><td colspan="{span}" class="ts-{head}">{escape(_text(group.get("name")))}</td></tr>'
            # The heading and the first row travel together: a group heading
            # alone at the foot of a page is a heading for nothing.
            bodies.append(f'<tbody class="ct-keep">{heading}<tr>{cells(rows[0])}</tr></tbody>')
            if len(rows) > 1:
                bodies.append("<tbody>" + "".join(f"<tr>{cells(r)}</tr>" for r in rows[1:]) + "</tbody>")
    else:
        rows = [r for g in groups for r in g.get("rows") or []]
        bodies.append("<tbody>" + "".join(f"<tr>{cells(r)}</tr>" for r in rows) + "</tbody>")
    return f'<table class="ct ts-{body}"><thead><tr>{head_cells}</tr></thead>{"".join(bodies)}</table>'


# ── container ───────────────────────────────────────────────────────────────

CONTAINER_MODES = ("flow", "free")
ALIGN_X = ("start", "center", "end", "space-between")
ALIGN_Y = ("top", "middle", "bottom")


def _container_defaults() -> dict:
    return {
        "mode": "flow",
        "gap_mm": 3.0,
        "padding_mm": 0.0,
        "align_x": "start",
        "align_y": "top",
        "height_mm": 30.0,
        "title_style": "h3",
        # C1: a call sheet's day section is a flow container bound to a day;
        # its automatic title is that date in the sheet's language.
        "day": None,
    }


def _container_check(settings: dict, label: str) -> list[str]:
    out = []
    if settings.get("mode") not in CONTAINER_MODES:
        out.append(f"{label} has the mode “{settings.get('mode')}”. Choose flow or free.")
    if settings.get("align_x") not in ALIGN_X:
        out.append(f"{label} aligns its blocks “{settings.get('align_x')}”. Choose start, centre, end or spread.")
    if settings.get("align_y") not in ALIGN_Y:
        out.append(f"{label} aligns its blocks “{settings.get('align_y')}”. Choose top, middle or bottom.")
    day = settings.get("day")
    if day is not None and not (isinstance(day, str) and len(day) == 10 and day[4] == "-" and day[7] == "-"):
        out.append(f"{label} is bound to the day “{day}”, which is not a date. Choose one of the sheet's days.")
    return out + _style_check(settings, ("title_style",), label)


BLOCK_TYPES: dict[str, BlockType] = {
    "header": BlockType(
        type="header",
        label="Header",
        description="Logos, the title, a subtitle and the main contacts. Never splits across pages.",
        flowing=False,
        defaults=_header_defaults,
        check=_header_check,
        sample=lambda settings, size: sample.header_data(),
        auto_title=lambda data: data.get("title") or "",
        render=_header_render,
        default_width={"unit": "cols", "value": 12},
        draws_own_title=True,
    ),
    "free_text": BlockType(
        type="free_text",
        label="Free text",
        description="Formatted text with small images. Grows with its text and splits across pages.",
        flowing=True,
        defaults=_free_text_defaults,
        check=_free_text_check,
        sample=lambda settings, size: {"title": "Notes"},
        auto_title=lambda data: data.get("title") or "",
        render=_free_text_render,
        default_width={"unit": "cols", "value": 12},
    ),
    "contacts_table": BlockType(
        type="contacts_table",
        label="Contacts table",
        description="People with their position and details, in groups. Grows with the list; its header row repeats on every page.",
        flowing=True,
        defaults=_contacts_defaults,
        check=_contacts_check,
        sample=lambda settings, size: {"title": "Contacts", "groups": sample.contacts(size)},
        auto_title=lambda data: data.get("title") or "",
        render=_contacts_render,
        default_width={"unit": "cols", "value": 12},
    ),
    "container": BlockType(
        type="container",
        label="Container",
        description="Holds other blocks. Flow: in rows. Free: placed exactly inside a frame of fixed size.",
        flowing=False,
        defaults=_container_defaults,
        check=_container_check,
        sample=lambda settings, size: {"title": ""},
        auto_title=lambda data: data.get("title") or "",
        render=None,
        default_width={"unit": "cols", "value": 12},
        default_outline=False,
    ),
}


# C1: the call sheet's own blocks, one registry entry each.
from .sheet_blocks import SHEET_BLOCK_TYPES  # noqa: E402 - needs the names above

BLOCK_TYPES.update(SHEET_BLOCK_TYPES)


def assets_used(block: dict) -> list[str]:
    """The uploaded asset ids one block refers to (not its children)."""
    settings = block.get("settings") or {}
    if block.get("type") == "header":
        return _header_assets(settings)
    if block.get("type") == "free_text":
        return asset_ids_in(sanitize_rich_text(settings.get("html")))
    return []


def new_block(block_type: str, block_id: str, *, mode: str = "flow") -> dict:
    """A block as the editor's palette adds it: every default in place."""
    kind = BLOCK_TYPES[block_type]
    settings = kind.defaults()
    width = dict(kind.default_width)
    if block_type == "container":
        settings["mode"] = mode
        if mode == "free":
            width = {"unit": "mm", "value": 80}
    block: dict[str, Any] = {
        "id": block_id,
        "type": block_type,
        "width": width,
        "title": {"text": kind.auto_title(kind.sample(settings, 5)), "source": "auto"},
        "style": {
            "outline": kind.default_outline,
            "outline_color": None,
            "background": None,
            "header_background": None,
            "font_color": None,
        },
        "settings": settings,
    }
    if block_type == "container":
        if mode == "free":
            block["items"] = []
        else:
            block["rows"] = []
    return block
