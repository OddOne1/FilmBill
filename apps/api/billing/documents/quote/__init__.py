"""The quote's fixed default layout (Q1). Pure: no database, no network."""

from .labels import (
    LABELS,
    fmt_date,
    fmt_money,
    fmt_number,
    fmt_percent,
    label,
    language_of,
)
from .render import FORM_B, PAGE, QuoteAssets, footer_columns, footer_html, render_quote

__all__ = [
    "FORM_B",
    "LABELS",
    "PAGE",
    "QuoteAssets",
    "fmt_date",
    "fmt_money",
    "fmt_number",
    "fmt_percent",
    "footer_columns",
    "footer_html",
    "label",
    "language_of",
    "render_quote",
]
