"""A letter layout + the document's data → one HTML page and its footer page.

The same single renderer rule as the sheet (D165): the preview shows this
string, the PDF is this string sent to Gotenberg. The page's CSS is the
quote template's (`quote.render._css`), so a default layout prints the page
the fixed template always printed.
"""

from __future__ import annotations

from html import escape
from typing import Any, Optional

from ..quote import labels as L
from ..quote.render import PAGE, QuoteAssets, _css, footer_html, footer_on_page
from ..render import LayoutRefused, Rendered
from ..theme import resolve_theme
from . import grid
from .blocks import BLOCKS, LABELS, LetterContext
from .model import block_settings, layout_problems


def render_letter(
    layout: dict,
    data: dict[str, Any],
    theme: Optional[dict],
    fonts: Optional[dict[str, bytes]],
    assets: Optional[QuoteAssets] = None,
    on_screen: bool = False,
) -> Rendered:
    """The page, its footer page, its geometry and any warnings.

    `on_screen` also draws the footer on the page itself, for a preview that
    is looked at as HTML and never sent to Gotenberg.

    Raises `LayoutRefused` for a layout that breaks a rule (a missing
    required block, an unknown block): a refused layout is never printed
    half-right, and an invoice never loses what the law requires."""
    doc_type = data.get("type") or "quote"
    problems = layout_problems(layout, doc_type, LABELS)
    if problems:
        raise LayoutRefused(problems)
    resolved = resolve_theme(theme)
    ctx = LetterContext.of(data, resolved, assets)
    ctx.separate_totals = any(block_settings(b).get("separate") for b in layout["blocks"])
    head = ""
    printed: dict[str, str] = {}
    for block in layout["blocks"]:
        kind = BLOCKS[block["type"]]
        ctx.settings = block_settings(block)
        if kind.zone == "head":
            head = kind.render(ctx)
        elif kind.zone == "body":
            printed[block["type"]] = kind.render(ctx)
    markup, grid_css = _body(layout["blocks"], printed)
    apart_css = _apart_css(resolved.palette["text"]) if ctx.separate_totals else ""
    head_css = _COMPACT_CSS if data.get("head_style") == "compact" else ""
    has_footer = any(block["type"] == "footer_columns" for block in layout["blocks"])
    watermark = (
        f'<div class="watermark">{escape(L.label("draft_watermark", ctx.lang))}</div>' if data.get("draft") else ""
    )
    html = (
        f'<!doctype html>\n<html lang="{ctx.lang}"><head><meta charset="utf-8"><title>{escape(ctx.title)}</title>'
        f"<style>{_css(resolved, fonts or {})}{grid_css}{apart_css}{head_css}</style></head><body>{watermark}"
        f'<div class="page">{head}<div class="body">{markup}</div>'
        f'{footer_on_page(data, resolved) if on_screen and has_footer else ""}</div></body></html>'
    )
    return Rendered(
        html=html,
        footer_html=footer_html(data, resolved) if has_footer else None,
        geometry=PAGE,
        warnings=list(dict.fromkeys(resolved.warnings)),
    )


#: The compact head: the sender top left beside the logo (which is 25 mm high),
#: then the recipient and the document's facts side by side. Both start at the
#: text edge, 25 mm from the paper's left.
_COMPACT_CSS = (
    ".head.compact{height:auto;padding-left:5mm}"
    ".head.compact .sender{min-height:30mm;max-width:95mm;padding-top:2mm;margin:0}"
    ".head.compact .cols{display:flex;justify-content:space-between;align-items:flex-start;gap:8mm}"
    ".head.compact .recipient{flex:1 1 0;min-width:0}"
    ".head.compact .meta{flex:0 0 70mm;width:70mm}"
)


def _apart_css(line: str) -> str:
    """The items table ends on a line, then a gap, then the totals begin on
    one, so it reads where each starts and ends. Only added when asked for."""
    return (
        f".items.closed tbody tr:last-child td{{border-bottom:0.35mm solid {line}}}"
        ".apart{margin-top:8mm}"
        f".apart .totals{{margin-top:0;border-top:0.35mm solid {line}}}"
        ".apart .block+.totals{margin-top:1mm}"
    )


def _body(blocks: list[dict], printed: dict[str, str]) -> tuple[str, str]:
    """The body's markup, and the extra stylesheet it needs (none unless a
    zone places its blocks)."""
    above, below = grid.zones(blocks)
    parts: list[str] = []
    css = ""
    for zone, table in ((above, True), (below, False)):
        if grid.is_placed(zone):
            parts.append(grid.render_zone([(b, printed[b["type"]]) for b in zone]))
            css = grid.CSS
        else:
            parts.extend(printed[b["type"]] for b in zone)
        if table and "items_table" in printed:
            parts.append(printed["items_table"])
    return "".join(parts), css
