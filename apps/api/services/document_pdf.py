"""A rendered sheet to PDF: the renderer's page, unchanged, through Gotenberg.

The one bridge between `billing/documents` (which knows the page size and the
margins in mm) and `pdf_service` (which speaks Gotenberg's inches). It sends
`rendered.html` exactly as it is: the preview and the PDF are the same string
(D165), so nothing here may re-render, rewrite or "fix" it.
"""

from __future__ import annotations

from ..billing.documents import Rendered
from .pdf_service import render_html_to_pdf

MM_PER_INCH = 25.4


def pdf_from_rendered(rendered: Rendered) -> bytes:
    g = rendered.geometry
    inch = lambda mm: round(mm / MM_PER_INCH, 4)  # noqa: E731
    return render_html_to_pdf(
        rendered.html,
        paper_width_inches=inch(g.width_mm),
        paper_height_inches=inch(g.height_mm),
        margins_inches=(inch(g.top_mm), inch(g.right_mm), inch(g.bottom_mm), inch(g.left_mm)),
        footer_html=rendered.footer_html,
    )
