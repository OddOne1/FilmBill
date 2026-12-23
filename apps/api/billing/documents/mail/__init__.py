"""Email layouts: the designed mail a quote, invoice or credit note is sent with."""

from .model import (
    BLOCK_LABELS,
    BLOCK_TYPES,
    DOC_TYPES,
    KIND,
    LANGUAGES,
    REQUIRED,
    SCHEMA_VERSION,
    asset_ids,
    block_settings,
    content,
    default_blocks,
    layout_problems,
)
from .render import InlineImage, Picture, RenderedMail, render_mail

__all__ = [
    "BLOCK_LABELS", "BLOCK_TYPES", "DOC_TYPES", "KIND", "LANGUAGES", "REQUIRED", "SCHEMA_VERSION",
    "InlineImage", "Picture", "RenderedMail", "asset_ids", "block_settings", "content", "default_blocks",
    "layout_problems", "render_mail",
]
