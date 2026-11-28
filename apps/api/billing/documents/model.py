"""The shapes the document engine works on: pages, widths, colours (D1).

Plain dicts in, plain dicts out. A layout is JSON that lives in a database
column and travels through the API unchanged, so the engine reads the dict
itself rather than a parallel set of classes that would have to be kept in
step with it. `normalise_layout` fills every default once, at the edge, so the
validator and the renderer never have to guess what a missing key meant.

**Sheet mode** (D162): a page is a stack of ROWS; a row holds BLOCKS side by
side. A block's width is one of four units:

* ``cols n`` — n twelfths of the space the row has for blocks (1–12);
* ``mm n`` — an exact width;
* ``percent n`` — that share of the space (1–100);
* ``fill`` — whatever the other blocks leave, shared equally between the
  fill blocks of the row.

"The space the row has for blocks" is the row's width minus the gaps between
its blocks, so twelve columns are always exactly the row and two blocks of six
columns are exactly half each, whatever the gap is.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any

SCHEMA_VERSION = 1

#: Width × height in mm, portrait.
PAGE_SIZES: dict[str, tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "Letter": (215.9, 279.4),
}
ORIENTATIONS = ("portrait", "landscape")

WIDTH_UNITS = ("cols", "mm", "percent", "fill")
GRID_COLUMNS = 12

#: The deepest a block may sit: the page row is level 1, a container's
#: content level 2, a container inside a container level 3 (D163).
MAX_DEPTH = 3

#: Guards on what one layout may hold, so a preview request is bounded work.
MAX_ROWS = 120
MAX_BLOCKS = 300
MAX_TEXT = 500
MAX_HTML = 50_000

MIN_FILL_MM = 5.0
#: A block's outline, in mm, both sides of the box.
OUTLINE_MM = 0.3

#: The page numbers are drawn inside the bottom margin, so it must be tall
#: enough to hold them.
MIN_BOTTOM_MARGIN_WITH_PAGE_NUMBERS_MM = 10.0

SAMPLE_SIZES = (5, 10, 25, 40)

HEX_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
#: Block and row ids are made by the editor; they only have to be unique and
#: harmless inside an HTML attribute.
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
UUID_TEXT = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

DEFAULT_PAGE: dict[str, Any] = {
    "size": "A4",
    "orientation": "portrait",
    "margins_mm": {"top": 12.0, "right": 12.0, "bottom": 14.0, "left": 12.0},
    "page_numbers": True,
    "column_gap_mm": 4.0,
    "row_gap_mm": 4.0,
}

#: The four colours a block may override, and nothing else (D166).
STYLE_COLOUR_KEYS = ("outline_color", "background", "header_background", "font_color")
DEFAULT_BLOCK_STYLE: dict[str, Any] = {
    "outline": True,
    "outline_color": None,
    "background": None,
    "header_background": None,
    "font_color": None,
}


@dataclass(frozen=True)
class PageGeometry:
    width_mm: float
    height_mm: float
    top_mm: float
    right_mm: float
    bottom_mm: float
    left_mm: float

    @property
    def content_width_mm(self) -> float:
        return round(self.width_mm - self.left_mm - self.right_mm, 3)


def page_geometry(page: dict) -> PageGeometry:
    width, height = PAGE_SIZES.get(page.get("size"), PAGE_SIZES["A4"])
    if page.get("orientation") == "landscape":
        width, height = height, width
    margins = page.get("margins_mm") or {}
    return PageGeometry(
        width_mm=width,
        height_mm=height,
        top_mm=float(margins.get("top", 12)),
        right_mm=float(margins.get("right", 12)),
        bottom_mm=float(margins.get("bottom", 14)),
        left_mm=float(margins.get("left", 12)),
    )


def block_label(block: dict) -> str:
    """How a sentence names a block: its title if it has one, else its kind."""
    title = (block.get("title") or {}).get("text")
    if isinstance(title, str) and title.strip():
        return f"“{title.strip()[:60]}”"
    from .registry import BLOCK_TYPES  # local: the registry imports this module

    kind = BLOCK_TYPES.get(block.get("type"))
    return f"the {kind.label.lower()} block" if kind else "a block"


def is_container(block: dict) -> bool:
    return block.get("type") == "container"


def container_mode(block: dict) -> str:
    return (block.get("settings") or {}).get("mode") or "flow"


def children_of(block: dict) -> list[dict]:
    """Every direct child of a container, in reading order."""
    if not is_container(block):
        return []
    if container_mode(block) == "free":
        return list(block.get("items") or [])
    out: list[dict] = []
    for row in block.get("rows") or []:
        out.extend(row.get("blocks") or [])
    return out


def walk(rows: list[dict], level: int = 1):
    """`(block, level, parent)` for every block, depth first."""
    for row in rows:
        for block in row.get("blocks") or []:
            yield from _walk_block(block, level, None)


def _walk_block(block: dict, level: int, parent: dict | None):
    yield block, level, parent
    for child in children_of(block):
        yield from _walk_block(child, level + 1, block)


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalise_page(page: dict | None) -> dict:
    page = copy.deepcopy(page or {})
    out = copy.deepcopy(DEFAULT_PAGE)
    for key in ("size", "orientation", "page_numbers"):
        if key in page and page[key] is not None:
            out[key] = page[key]
    for key in ("column_gap_mm", "row_gap_mm"):
        if key in page and page[key] is not None:
            out[key] = _number(page[key], out[key])
    margins = page.get("margins_mm") or {}
    for side in ("top", "right", "bottom", "left"):
        if side in margins and margins[side] is not None:
            out["margins_mm"][side] = _number(margins[side], out["margins_mm"][side])
    return out


def normalise_block(block: dict) -> dict:
    """Defaults filled; unknown keys dropped. Settings are the block type's
    business and are completed by its own defaults."""
    from .registry import BLOCK_TYPES

    block = copy.deepcopy(block or {})
    kind = BLOCK_TYPES.get(block.get("type"))
    width = block.get("width") or {}
    title = block.get("title") or {}
    style = dict(DEFAULT_BLOCK_STYLE)
    style.update({k: v for k, v in (block.get("style") or {}).items() if k in DEFAULT_BLOCK_STYLE})
    out: dict[str, Any] = {
        "id": block.get("id"),
        "type": block.get("type"),
        "width": {"unit": width.get("unit") or "cols", "value": width.get("value", GRID_COLUMNS)},
        "title": {
            "text": title.get("text") if isinstance(title.get("text"), str) else "",
            "source": title.get("source") if title.get("source") in ("auto", "manual") else "auto",
        },
        "style": style,
        "settings": kind.complete_settings(block.get("settings") or {}) if kind else dict(block.get("settings") or {}),
    }
    if out["width"]["unit"] == "fill":
        out["width"]["value"] = None
    if "frame" in block:
        frame = block.get("frame") or {}
        out["frame"] = {k: _number(frame.get(k), 0.0) for k in ("x", "y", "w", "h")}
    if out["type"] == "container":
        if container_mode(out) == "free":
            out["items"] = [normalise_block(child) for child in block.get("items") or []]
        else:
            out["rows"] = [normalise_row(row) for row in block.get("rows") or []]
    return out


def normalise_row(row: dict) -> dict:
    return {
        "id": (row or {}).get("id"),
        "blocks": [normalise_block(b) for b in (row or {}).get("blocks") or []],
    }


def normalise_layout(layout: dict) -> dict:
    """`{schema_version, page, rows}` with every default present."""
    layout = layout or {}
    return {
        "schema_version": SCHEMA_VERSION,
        "page": normalise_page(layout.get("page")),
        "rows": [normalise_row(r) for r in layout.get("rows") or []],
    }
