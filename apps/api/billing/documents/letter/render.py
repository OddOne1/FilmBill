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
from ..quote.render import PAGE, QuoteAssets, _css, footer_html
from ..render import LayoutRefused, Rendered
from ..theme import resolve_theme
from .blocks import BLOCKS, LABELS, LetterContext
from .model import layout_problems


def render_letter(
    layout: dict,
    data: dict[str, Any],
    theme: Optional[dict],
    fonts: Optional[dict[str, bytes]],
    assets: Optional[QuoteAssets] = None,
) -> Rendered:
    """The page, its footer page, its geometry and any warnings.

    Raises `LayoutRefused` for a layout that breaks a rule (a missing
    required block, an unknown block): a refused layout is never printed
    half-right, and an invoice never loses what the law requires."""
    doc_type = data.get("type") or "quote"
    problems = layout_problems(layout, doc_type, LABELS)
    if problems:
        raise LayoutRefused(problems)
    resolved = resolve_theme(theme)
    ctx = LetterContext.of(data, resolved, assets)
    head = ""
    body: list[str] = []
    for block in layout["blocks"]:
        kind = BLOCKS[block["type"]]
        if kind.zone == "head":
            head = kind.render(ctx)
        elif kind.zone == "body":
            body.append(kind.render(ctx))
    has_footer = any(block["type"] == "footer_columns" for block in layout["blocks"])
    watermark = (
        f'<div class="watermark">{escape(L.label("draft_watermark", ctx.lang))}</div>' if data.get("draft") else ""
    )
    html = (
        f'<!doctype html>\n<html lang="{ctx.lang}"><head><meta charset="utf-8"><title>{escape(ctx.title)}</title>'
        f"<style>{_css(resolved, fonts or {})}</style></head><body>{watermark}"
        f'<div class="page">{head}<div class="body">{"".join(body)}</div></div></body></html>'
    )
    return Rendered(
        html=html,
        footer_html=footer_html(data, resolved) if has_footer else None,
        geometry=PAGE,
        warnings=list(dict.fromkeys(resolved.warnings)),
    )
