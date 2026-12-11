"""HTML → PDF through Gotenberg.

The only renderer in FilmBill (SCOPE §7.3): a document's layout JSON becomes
backend Jinja HTML, this turns that HTML into the PDF, and the in-app preview
shows the same HTML in an iframe. There is deliberately no second, in-process
renderer that could drift away from it.

P0a uses exactly one call site — the `/health/pdf` smoke endpoint — so that a
broken or unreachable Gotenberg is found by a deployment check rather than by
a customer's invoice failing to render.
"""

from __future__ import annotations

import logging

import requests

from ..config import settings

logger = logging.getLogger(__name__)


class PdfRenderError(RuntimeError):
    """Gotenberg could not be reached, or refused to render.

    Raised rather than returning None so a caller cannot mistake a failed
    render for an empty document and store or send it.
    """


def render_html_to_pdf(
    html: str,
    *,
    paper_width_inches: float = 8.27,   # A4
    paper_height_inches: float = 11.69,
    margin_inches: float = 0.4,
    print_background: bool = True,
    timeout_seconds: int | None = None,
    margins_inches: tuple[float, float, float, float] | None = None,
    header_html: str | None = None,
    footer_html: str | None = None,
) -> bytes:
    """Render a standalone HTML page to PDF bytes via Gotenberg's Chromium route.

    The HTML must be self-contained: Gotenberg runs in its own container on
    the internal network with no route back to this API, so a `<link>` or
    `<img src>` pointing at FilmBill resolves to nothing. Inline the CSS and
    embed images as data: URIs.

    D1 adds three optional arguments, each defaulting to what the one older
    call site (`/health/pdf`) has always sent:

    * `margins_inches` — `(top, right, bottom, left)`, overriding the single
      `margin_inches` for a layout with its own margins;
    * `header_html` / `footer_html` — Gotenberg's header and footer pages
      (sent as `header.html` / `footer.html`; Chromium fills
      `<span class="pageNumber">` and `<span class="totalPages">`). They are
      printed inside the top and bottom margins and must be as
      self-contained as the page.
    """
    url = f"{settings.gotenberg_url.rstrip('/')}/forms/chromium/convert/html"
    timeout = timeout_seconds if timeout_seconds is not None else settings.gotenberg_timeout_seconds

    # Gotenberg identifies the entry point by the FILENAME "index.html", not
    # by the form field name. Sending it as anything else is a 400 whose
    # message does not say so.
    files = [("files", ("index.html", html.encode("utf-8"), "text/html"))]
    if header_html is not None:
        files.append(("files", ("header.html", header_html.encode("utf-8"), "text/html")))
    if footer_html is not None:
        files.append(("files", ("footer.html", footer_html.encode("utf-8"), "text/html")))
    top, right, bottom, left = margins_inches or (margin_inches,) * 4
    data = {
        "paperWidth": str(paper_width_inches),
        "paperHeight": str(paper_height_inches),
        "marginTop": str(top),
        "marginBottom": str(bottom),
        "marginLeft": str(left),
        "marginRight": str(right),
        "printBackground": "true" if print_background else "false",
    }

    try:
        response = requests.post(url, files=files, data=data, timeout=timeout)
    except requests.RequestException as exc:
        logger.error("Gotenberg request to %s failed: %s", url, exc)
        raise PdfRenderError(f"Could not reach Gotenberg at {url}: {exc}") from exc

    if response.status_code != 200:
        # Gotenberg puts the real reason in the body; the status alone is
        # not enough to act on.
        detail = response.text.strip()[:500]
        logger.error("Gotenberg returned %s: %s", response.status_code, detail)
        raise PdfRenderError(f"Gotenberg returned {response.status_code}: {detail}")

    if not response.content.startswith(b"%PDF-"):
        # A 200 that is not a PDF means something proxied or rewrote the
        # response; storing it would produce a file no reader can open.
        raise PdfRenderError("Gotenberg returned a 200 that is not a PDF")

    return response.content


#: What Gotenberg calls the standard EN 16931 profile of Factur-X / ZUGFeRD.
FACTURX_LEVEL_EN16931 = "EN 16931"


def embed_factur_x(pdf: bytes, xml: bytes, *, level: str = FACTURX_LEVEL_EN16931, timeout_seconds: int | None = None) -> bytes:
    """Embed `xml` in a PDF/A-3 as `factur-x.xml`, with the XMP metadata
    Factur-X and ZUGFeRD readers look for. Gotenberg's own route does it
    (`/forms/pdfengines/factur-x`): the attachment, its relationship and the
    metadata are written by the tool the Factur-X profile was built for.

    `pdf` must already be PDF/A-3 (`services/pdfa.py`): this adds the
    attachment and the metadata, it does not convert. Raises `PdfRenderError` rather than returning the
    PDF without the XML, because a caller that stored that would believe it
    had archived an e-invoice.
    """
    url = f"{settings.gotenberg_url.rstrip('/')}/forms/pdfengines/factur-x"
    timeout = timeout_seconds if timeout_seconds is not None else settings.gotenberg_timeout_seconds
    files = [
        ("files", ("document.pdf", pdf, "application/pdf")),
        ("facturxXml", ("factur-x.xml", xml, "application/xml")),
    ]
    data = {"facturxConformanceLevel": level, "facturxVersion": "1.0"}
    try:
        response = requests.post(url, files=files, data=data, timeout=timeout)
    except requests.RequestException as exc:
        logger.error("Gotenberg request to %s failed: %s", url, exc)
        raise PdfRenderError(f"Could not reach Gotenberg at {url}: {exc}") from exc
    if response.status_code != 200:
        detail = response.text.strip()[:500]
        logger.error("Gotenberg returned %s: %s", response.status_code, detail)
        raise PdfRenderError(f"Gotenberg returned {response.status_code}: {detail}")
    if not response.content.startswith(b"%PDF-"):
        raise PdfRenderError("Gotenberg returned a 200 that is not a PDF")
    return response.content
