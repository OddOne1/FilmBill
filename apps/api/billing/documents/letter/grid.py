"""Free placement of the blocks above and below the items table (DD2).

A block may carry ``place = {"x", "y", "w", "h"}``: column, row, width and
height on a grid of 12 columns across the text width and rows of 5 mm. The
items table has no place of its own: it splits the page into the zone above
it and the zone below it, each with its own grid, because a table of unknown
length cannot be boxed in. The letterhead (the address window) and the footer
are fixed.

`h` is the room the designer reserves, not a limit: a text longer than that
makes its rows taller and everything below moves down, so nothing is ever cut
off or printed over something else.
"""

from __future__ import annotations

from typing import Any

COLUMNS = 12
ROW_MM = 5
MAX_Y = 199
MAX_H = 60

#: Blocks whose place is decided by the page, not by the designer.
FIXED = ("letterhead", "items_table", "footer_columns")

#: Added to the page's stylesheet only when a layout places blocks, so a
#: layout without places prints exactly the page it always did.
CSS = (
    f".grid{{display:grid;grid-template-columns:repeat({COLUMNS},minmax(0,1fr));"
    f"grid-auto-rows:minmax({ROW_MM}mm,auto)}}"
    ".grid>div{min-width:0;break-inside:avoid;page-break-inside:avoid}"
    ".grid>div>*:first-child{margin-top:0}"
    ".grid>.short{padding-right:3mm}"
)


def zones(blocks: list[dict]) -> tuple[list[dict], list[dict]]:
    """The movable blocks above the items table and below it, in list order.
    Without an items table everything counts as above it."""
    above: list[dict] = []
    below: list[dict] = []
    seen_table = False
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "items_table":
            seen_table = True
        elif block.get("type") not in FIXED:
            (below if seen_table else above).append(block)
    return above, below


def valid_place(place: Any) -> bool:
    if not isinstance(place, dict):
        return False
    values = [place.get(key) for key in ("x", "y", "w", "h")]
    if not all(type(value) is int for value in values):
        return False
    x, y, w, h = values
    return 0 <= x < COLUMNS and 1 <= w <= COLUMNS - x and 0 <= y <= MAX_Y and 1 <= h <= MAX_H


def overlap(a: dict, b: dict) -> bool:
    return (
        a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]
    )


def problems(blocks: list[dict], labels: dict[str, str]) -> list[str]:
    found: list[str] = []
    for block in blocks:
        if not isinstance(block, dict) or block.get("place") is None:
            continue
        kind = block.get("type")
        if kind in FIXED:
            found.append(f"The {labels.get(kind, kind)} block has a fixed place and cannot be moved.")
        elif not valid_place(block["place"]):
            found.append(f"The {labels.get(kind, kind)} block sits outside the page. Move it back onto the page.")
    for zone in zones(blocks):
        placed = [b for b in zone if valid_place(b.get("place"))]
        if placed and any(b.get("place") is None for b in zone):
            found.append("Some blocks have a position and others do not. Save the layout again in the designer.")
        for index, first in enumerate(placed):
            for second in placed[index + 1:]:
                if overlap(first["place"], second["place"]):
                    found.append(
                        f"The {labels.get(first.get('type'), '')} block and the "
                        f"{labels.get(second.get('type'), '')} block overlap. Move one of them."
                    )
    return found


def is_placed(zone: list[dict]) -> bool:
    return bool(zone) and all(valid_place(block.get("place")) for block in zone)


def render_zone(printed: list[tuple[dict, str]]) -> str:
    """One grid from (block, markup) pairs.

    A block with nothing to print (no correction note on a quote) takes no
    room: rows that only such blocks occupied are removed, while the gaps the
    designer left stay."""
    def rows(place: dict) -> range:
        return range(place["y"], place["y"] + place["h"])

    shown = {y for block, markup in printed if markup for y in rows(block["place"])}
    dropped = {y for block, markup in printed if not markup for y in rows(block["place"])} - shown
    cells = []
    # Reading order: top to bottom, then left to right.
    for block, markup in sorted(printed, key=lambda pair: (pair[0]["place"]["y"], pair[0]["place"]["x"])):
        if not markup:
            continue
        place = block["place"]
        top = place["y"] - sum(1 for y in dropped if y < place["y"])
        height = place["h"] - sum(1 for y in rows(place) if y in dropped)
        short = ' class="short"' if place["x"] + place["w"] < COLUMNS else ""
        cells.append(
            f'<div{short} style="grid-column:{place["x"] + 1}/span {place["w"]};'
            f'grid-row:{top + 1}/span {height}">{markup}</div>'
        )
    return f'<div class="grid">{"".join(cells)}</div>' if cells else ""
