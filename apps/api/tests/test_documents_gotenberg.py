"""Page breaks in a REAL PDF, from a real Gotenberg (D1).

The HTML's break rules are only claims until Chromium prints them, so these
send the renderer's page through `services/pdf_service.py` to the Gotenberg
at `GOTENBERG_URL` and read the PDF back with pypdf.

**Skip locally, FAIL in CI** — the same rule as the real database
(`conftest._no_postgres`): CI starts Gotenberg with the compose files' flags
(see `.github/workflows/ci.yml`, "Start Gotenberg"), so a missing one there is
a misconfiguration, and a page-break test that skipped is a check nobody ran.
"""

from __future__ import annotations

import io
import os

import pytest
import requests
from pypdf import PdfReader

from apps.api.billing.documents import render_document, sample_data
from apps.api.config import settings
from apps.api.services.document_fonts import bundled_fonts
from apps.api.services.document_pdf import pdf_from_rendered

from .document_helpers import block, layout


@pytest.fixture(scope="module")
def gotenberg():
    url = settings.gotenberg_url.rstrip("/")
    try:
        healthy = requests.get(f"{url}/health", timeout=5).status_code == 200
    except requests.RequestException:
        healthy = False
    if not healthy:
        reason = f"no Gotenberg answers at {url}/health."
        if os.environ.get("CI"):
            pytest.fail(
                f"This test needs a real Gotenberg and {reason} In CI that is a misconfiguration: "
                "the workflow starts one before the tests. A page-break test that SKIPS is a check "
                "nobody performed (CLAUDE.md, the harness rule)."
            )
        pytest.skip(reason)
    return url


def _pages(the_layout: dict, size: int) -> list[str]:
    rendered = render_document(the_layout, None, sample_data(the_layout, size), {}, bundled_fonts())
    pdf = pdf_from_rendered(rendered)
    assert pdf.startswith(b"%PDF-")
    return [page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages]


def _page_of(pages: list[str], text: str) -> list[int]:
    return [n + 1 for n, page in enumerate(pages) if text in page]


def test_forty_people_run_onto_page_two_with_the_header_row_repeated(gotenberg):
    sheet = layout([block("header", "h")], [block("contacts_table", "ct")])
    pages = _pages(sheet, 40)

    assert len(pages) > 1
    # The table's header row, uppercase by the P3 style, on every page the
    # table reaches — page 2 included.
    assert "NAME POSITION PHONE EMAIL" in pages[0]
    assert "NAME POSITION PHONE EMAIL" in pages[1]
    # The header block is whole on page 1 and nowhere else.
    assert _page_of(pages, "Call sheet") == [1]
    assert _page_of(pages, "Shooting day 3 of 5") == [1]
    assert "Page 2 of" in pages[1]


def test_a_free_container_is_never_split_across_a_page_break(gotenberg):
    """A 170 × 100 mm frame with a marker at its top and its bottom, after a
    table whose length moves it towards the page end. In every variant both
    markers are on one page; and in at least one the frame did not fit and
    went to page 2 whole while the table ended on page 1 — the case the rule
    is about, so the test cannot pass by never meeting it."""
    moved = False
    for size in (5, 10, 25):
        top = block("header", "top")
        top["title"] = {"text": "TOPMARK", "source": "manual"}
        top["settings"]["contacts"] = []
        top["frame"] = {"x": 0, "y": 0, "w": 80, "h": 20}
        bottom = block("header", "bottom")
        bottom["title"] = {"text": "BOTTOMMARK", "source": "manual"}
        bottom["settings"]["contacts"] = []
        bottom["frame"] = {"x": 0, "y": 78, "w": 80, "h": 20}
        frame = block("container", "frame", mode="free", width={"unit": "mm", "value": 170})
        frame["settings"]["height_mm"] = 100
        frame["items"] = [top, bottom]
        sheet = layout([block("header", "h")], [block("contacts_table", "ct")], [frame])
        pages = _pages(sheet, size)

        top_pages, bottom_pages = _page_of(pages, "TOPMARK"), _page_of(pages, "BOTTOMMARK")
        assert len(top_pages) == 1 and top_pages == bottom_pages, (size, top_pages, bottom_pages)
        last_person = sample_data(sheet, size)["ct"]["groups"][-1]["rows"][-1]["name"]
        if top_pages == [2] and _page_of(pages, last_person) == [1]:
            moved = True
    assert moved, "no variant pushed the frame to the next page; the break rule was never exercised"
