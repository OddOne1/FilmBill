"""The sheet-mode rules: widths, rule R1, containers and depth (D163).

`plan(layout)` reads a normalised layout and answers two things at once —
the width in mm of every block, and every reason the layout cannot be saved
— because both come from the same walk and must never disagree.

**Rule R1.** A row holds either one or more FIXED blocks, or exactly one
FLOWING block across the full row. Two growing blocks side by side would
each split across pages on their own and the second page would be a puzzle;
it is not offered. R1 applies again inside every flow container.

**Containers.** A ``flow`` container lays its children out in rows, with the
same width units and R1 inside it; it is fixed if everything inside it is
fixed and FLOWING if anything inside it grows (and then R1 puts it alone in
its row). A ``free`` container is a frame of a fixed size in mm whose
children sit at ``x, y, w, h`` mm; it is always fixed, so it may only hold
fixed blocks, and a child outside the frame is refused rather than clipped.
At most three levels: the page row, a container's content, a container inside
a container.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import (
    GRID_COLUMNS,
    MAX_BLOCKS,
    MAX_DEPTH,
    MAX_ROWS,
    MIN_BOTTOM_MARGIN_WITH_PAGE_NUMBERS_MM,
    MIN_FILL_MM,
    ORIENTATIONS,
    OUTLINE_MM,
    PAGE_SIZES,
    SAFE_ID,
    block_label,
    container_mode,
    is_container,
    page_geometry,
)
from .registry import BLOCK_TYPES

#: Widths are compared to a twentieth of a millimetre; below that a row is
#: "exactly full", which is what a person typing 85 + 85 on a 170 mm row means.
TOLERANCE_MM = 0.05
WIDTH_LIMITS = {"cols": (1, GRID_COLUMNS), "mm": (5, 500), "percent": (1, 100)}
SPACING_LIMITS = (0.0, 30.0)
FREE_HEIGHT_LIMITS = (5.0, 400.0)


@dataclass(frozen=True)
class Problem:
    block_id: str | None
    message: str


@dataclass
class Plan:
    widths: dict[str, float] = field(default_factory=dict)
    flowing: dict[str, bool] = field(default_factory=dict)
    levels: dict[str, int] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    content_width_mm: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.problems

    def messages(self) -> list[str]:
        return [p.message for p in self.problems]


def is_flowing(block: dict) -> bool:
    """Whether the block grows with its content (and may split across pages)."""
    if is_container(block):
        if container_mode(block) == "free":
            return False
        return any(is_flowing(child) for row in block.get("rows") or [] for child in row.get("blocks") or [])
    kind = BLOCK_TYPES.get(block.get("type"))
    return bool(kind and kind.flowing)


def _mm(value: float) -> str:
    text = f"{value:.1f}"
    return text[:-2] if text.endswith(".0") else text


def _free_name(block: dict) -> str:
    """How a sentence names a free container: "the free container “Header
    frame”" when it has a title, else just "the free container" (never "the
    free container the container block")."""
    title = (block.get("title") or {}).get("text")
    if isinstance(title, str) and title.strip():
        return f"the free container {block_label(block)}"
    return "the free container"


def _names(blocks: list[dict]) -> str:
    labels = [block_label(b) for b in blocks]
    if len(labels) <= 1:
        return "".join(labels)
    return ", ".join(labels[:-1]) + " and " + labels[-1]


class _Walker:
    def __init__(self, plan: Plan, page: dict):
        self.plan = plan
        self.page = page
        self.seen: set[str] = set()
        self.count = 0

    def problem(self, block: dict | None, message: str) -> None:
        self.plan.problems.append(Problem((block or {}).get("id"), message))

    # ── one row ────────────────────────────────────────────────────────────

    def row(self, blocks: list[dict], width: float, gap: float, level: int, where: str) -> None:
        if not blocks:
            return
        for block in blocks:
            self.identify(block, level)
        growing = [b for b in blocks if is_flowing(b)]
        if growing and len(blocks) > 1:
            others = [b for b in blocks if b not in growing]
            if len(growing) > 1:
                self.problem(
                    growing[1],
                    f"{_names(growing)} grow with their content, so each needs a row of its own across "
                    f"the full width. Move {block_label(growing[1])} to another row.",
                )
            else:
                self.problem(
                    growing[0],
                    f"{block_label(growing[0])} grows with its content, so it needs a row of its own "
                    f"across the full width. Move {_names(others)} to another row.",
                )
            # One refusal per row: the row is wrong as a whole, and "too
            # wide" on top of it would send the person after the wrong fix.
            # Each block is drawn an equal share so the editor can show it.
            share = (width - gap * (len(blocks) - 1)) / len(blocks)
            for block in blocks:
                self.place(block, max(share, 0.0), level)
            return
        if growing and len(blocks) == 1:
            self.place(blocks[0], width, level)
            return

        available = width - gap * (len(blocks) - 1)
        fixed_total = 0.0
        fills: list[dict] = []
        sizes: dict[int, float] = {}
        for index, block in enumerate(blocks):
            size = self.declared_width(block, available)
            if size is None:
                fills.append(block)
            else:
                sizes[index] = size
                fixed_total += size
        if fixed_total > available + TOLERANCE_MM:
            over = fixed_total - available
            culprit = blocks[max(sizes)] if sizes else blocks[-1]
            self.problem(
                culprit,
                f"The row with {_names(blocks)} is {_mm(over)} mm too wide for the {_mm(available)} mm "
                f"it has {where}. Make {block_label(culprit)} narrower.",
            )
        share = (available - fixed_total) / len(fills) if fills else 0.0
        if fills and share < MIN_FILL_MM:
            self.problem(
                fills[0],
                f"{block_label(fills[0])} is set to fill the rest of its row, but the other blocks leave "
                f"{_mm(max(share, 0.0))} mm. Make another block in the row narrower.",
            )
        for index, block in enumerate(blocks):
            self.place(block, sizes.get(index, max(share, 0.0)), level)

    def declared_width(self, block: dict, available: float) -> float | None:
        width = block.get("width") or {}
        unit = width.get("unit")
        if is_container(block) and container_mode(block) == "free":
            if unit != "mm":
                self.problem(
                    block,
                    f"{block_label(block)} is a free container, so its width is a fixed size in mm. "
                    f"Set its width in mm.",
                )
                return None
        if unit == "fill":
            return None
        if unit not in WIDTH_LIMITS:
            self.problem(block, f"{block_label(block)} has the width unit “{unit}”. Choose columns, mm, percent or fill.")
            return None
        low, high = WIDTH_LIMITS[unit]
        value = width.get("value")
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = None
        if number is None or number < low or number > high or (unit == "cols" and number != int(number)):
            words = {"cols": "columns (1–12)", "mm": "mm (5–500)", "percent": "percent (1–100)"}[unit]
            self.problem(block, f"{block_label(block)} has the width {value!r}. Enter a number of {words}.")
            return None
        if unit == "cols":
            return available * number / GRID_COLUMNS
        if unit == "percent":
            return available * number / 100.0
        return number

    # ── one block ──────────────────────────────────────────────────────────

    def identify(self, block: dict, level: int) -> None:
        block_id = block.get("id")
        if not isinstance(block_id, str) or not SAFE_ID.match(block_id):
            self.problem(block, f"{block_label(block)} has no usable id. Remove it and add it again.")
        elif block_id in self.seen:
            self.problem(block, f"Two blocks share the id “{block_id}”. Remove one and add it again.")
        else:
            self.seen.add(block_id)
        self.count += 1
        self.plan.levels[block.get("id") or ""] = level
        self.plan.flowing[block.get("id") or ""] = is_flowing(block)
        kind = BLOCK_TYPES.get(block.get("type"))
        if kind is None:
            self.problem(
                block,
                f"This layout has a block of the kind “{block.get('type')}”, which FilmBill does not know. "
                f"Remove it.",
            )
            return
        for message in kind.problems(block.get("settings") or {}, block_label(block)):
            # A block's label starts lower case ("the crew table block") so it
            # reads inside a sentence; a sentence that STARTS with it starts
            # with a capital (C1 — the B1.2 message rule).
            self.problem(block, message[:1].upper() + message[1:])

    def place(self, block: dict, width: float, level: int) -> None:
        self.plan.widths[block.get("id") or ""] = round(width, 3)
        if is_container(block):
            self.container(block, width, None, level)

    def container(self, block: dict, width: float, height: float | None, level: int) -> None:
        settings = block.get("settings") or {}
        children = (block.get("items") if container_mode(block) == "free" else None) or [
            child for row in block.get("rows") or [] for child in row.get("blocks") or []
        ]
        if children and level + 1 > MAX_DEPTH:
            child = children[0]
            self.problem(
                child,
                f"{block_label(child)} sits {level + 1} levels deep, inside {block_label(block)}. A layout "
                f"allows three levels: the page row, a container, and one container inside it. Move "
                f"{block_label(child)} up a level.",
            )
            # Still identified, so ids and counts stay honest.
            for c in children:
                self.identify(c, level + 1)
            return
        for key in ("gap_mm", "padding_mm"):
            value = settings.get(key, 0)
            if not isinstance(value, (int, float)) or not (SPACING_LIMITS[0] <= value <= SPACING_LIMITS[1]):
                self.problem(block, f"{block_label(block)} has a {key[:-3]} of {value!r}. Enter 0–30 mm.")
        padding = float(settings.get("padding_mm") or 0)
        outline = OUTLINE_MM * 2 if (block.get("style") or {}).get("outline") else 0.0
        if container_mode(block) == "free":
            self.free(block, width, height, level, padding, outline)
            return
        inner = width - 2 * padding - outline
        gap = float(settings.get("gap_mm") or 0)
        for row in block.get("rows") or []:
            self.row(row.get("blocks") or [], inner, gap, level + 1, f"inside {block_label(block)}")

    def free(self, block: dict, width: float, height: float | None, level: int, padding: float, outline: float) -> None:
        settings = block.get("settings") or {}
        if height is None:
            height = settings.get("height_mm")
            if not isinstance(height, (int, float)) or not (FREE_HEIGHT_LIMITS[0] <= height <= FREE_HEIGHT_LIMITS[1]):
                self.problem(block, f"{block_label(block)} needs a height of 5–400 mm. Enter its height.")
                return
        inner_w = width - 2 * padding - outline
        inner_h = float(height) - 2 * padding - outline
        for child in block.get("items") or []:
            self.identify(child, level + 1)
            if is_flowing(child):
                self.problem(
                    child,
                    f"{block_label(child)} grows with its content and cannot go inside {_free_name(block)}, "
                    f"whose size is fixed. Put it in a row of its own instead.",
                )
            frame = child.get("frame")
            if not frame:
                self.problem(child, f"{block_label(child)} has no position inside {block_label(block)}. Place it again.")
                continue
            x, y, w, h = (float(frame.get(k, 0)) for k in ("x", "y", "w", "h"))
            if w <= 0 or h <= 0:
                self.problem(child, f"{block_label(child)} has no size inside {block_label(block)}. Give it a width and a height.")
                continue
            sides = {
                "on the left": -x,
                "at the top": -y,
                "on the right": x + w - inner_w,
                "at the bottom": y + h - inner_h,
            }
            for side, over in sides.items():
                if over > TOLERANCE_MM:
                    self.problem(
                        child,
                        f"{block_label(child)} sticks out of {_free_name(block)} by "
                        f"{_mm(over)} mm {side}. Move it or make it smaller.",
                    )
                    break
            self.plan.widths[child.get("id") or ""] = round(w, 3)
            if is_container(child):
                self.container(child, w, h if container_mode(child) == "free" else None, level + 1)


def plan(layout: dict) -> Plan:
    """Widths and problems for a NORMALISED layout (`model.normalise_layout`)."""
    page = layout.get("page") or {}
    geometry = page_geometry(page)
    result = Plan(content_width_mm=geometry.content_width_mm)
    walker = _Walker(result, page)

    if page.get("size") not in PAGE_SIZES:
        walker.problem(None, f"The page size “{page.get('size')}” is not offered. Choose A4 or Letter.")
    if page.get("orientation") not in ORIENTATIONS:
        walker.problem(None, f"The orientation “{page.get('orientation')}” is not offered. Choose portrait or landscape.")
    for side in ("top", "right", "bottom", "left"):
        value = getattr(geometry, f"{side}_mm")
        if value < 0 or value > 60:
            walker.problem(None, f"The {side} margin is {_mm(value)} mm. Enter 0–60 mm.")
    if page.get("page_numbers") and geometry.bottom_mm < MIN_BOTTOM_MARGIN_WITH_PAGE_NUMBERS_MM:
        walker.problem(
            None,
            f"Page numbers are printed in the bottom margin, which is {_mm(geometry.bottom_mm)} mm. "
            f"Make it at least {_mm(MIN_BOTTOM_MARGIN_WITH_PAGE_NUMBERS_MM)} mm or switch page numbers off.",
        )
    for key in ("column_gap_mm", "row_gap_mm"):
        value = page.get(key)
        if not isinstance(value, (int, float)) or not (SPACING_LIMITS[0] <= value <= SPACING_LIMITS[1]):
            walker.problem(None, f"The page's {key[:-3].replace('_', ' ')} is {value!r}. Enter 0–30 mm.")

    rows = layout.get("rows") or []
    if len(rows) > MAX_ROWS:
        walker.problem(None, f"This layout has {len(rows)} rows; the limit is {MAX_ROWS}. Remove some rows.")
        return result
    gap = float(page.get("column_gap_mm") or 0)
    for row in rows:
        walker.row(row.get("blocks") or [], geometry.content_width_mm, gap, 1, "on the page")
    if walker.count > MAX_BLOCKS:
        walker.problem(None, f"This layout has {walker.count} blocks; the limit is {MAX_BLOCKS}. Remove some blocks.")
    return result
