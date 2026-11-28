"""The document design engine (D1): blocks on a page, a theme, one renderer.

Pure, like `billing/calc`: no database, no web framework, no network. The
services load the layout, the theme, the company's images and the bundled
font files and pass them in; this package decides what the page is.

Sheet mode only so far (call sheets, D162). Letter mode — §7.1's free grid
with an address window and a flow region, for quotes and invoices — uses this
same engine and is built with the documents phase; a layout's `kind` already
has room for it.
"""

from .blocks import BLOCK_TYPES, BlockType, assets_used, new_block
from .fonts import DEFAULT_FONT, FONT_FAMILIES, FontFamily, font_stack
from .layout import Plan, Problem, is_flowing, plan
from .model import (
    MAX_DEPTH,
    PAGE_SIZES,
    SAMPLE_SIZES,
    SCHEMA_VERSION,
    PageGeometry,
    normalise_layout,
    page_geometry,
    walk,
)
from .render import Asset, LayoutRefused, Rendered, footer_html, render, render_document, sample_data
from .sanitize import asset_ids_in, sanitize_rich_text
from .theme import (
    DEFAULT_PALETTE,
    DEFAULT_TEXT_STYLES,
    PALETTE_TOKENS,
    TEXT_STYLES,
    ResolvedTheme,
    default_theme,
    resolve_theme,
    theme_problems,
)
from . import titles

__all__ = [
    "BLOCK_TYPES",
    "BlockType",
    "assets_used",
    "new_block",
    "DEFAULT_FONT",
    "FONT_FAMILIES",
    "FontFamily",
    "font_stack",
    "Plan",
    "Problem",
    "is_flowing",
    "plan",
    "MAX_DEPTH",
    "PAGE_SIZES",
    "SAMPLE_SIZES",
    "SCHEMA_VERSION",
    "PageGeometry",
    "normalise_layout",
    "page_geometry",
    "walk",
    "Asset",
    "LayoutRefused",
    "Rendered",
    "footer_html",
    "render",
    "render_document",
    "sample_data",
    "asset_ids_in",
    "sanitize_rich_text",
    "DEFAULT_PALETTE",
    "DEFAULT_TEXT_STYLES",
    "PALETTE_TOKENS",
    "TEXT_STYLES",
    "ResolvedTheme",
    "default_theme",
    "resolve_theme",
    "theme_problems",
    "titles",
]
