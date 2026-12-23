"""Placing blocks on the letter page's grid (DD2, free placement).

The engine is pure, so these run the real renderer. That a longer text moves
the blocks below it down, instead of running over them, is a fact about layout
no string can show: `test_documents_gotenberg.py` prints it to a real PDF.
"""

from __future__ import annotations

import copy
import re

import pytest

from apps.api.billing.documents import LayoutRefused
from apps.api.billing.documents.letter import BLOCK_LABELS, default_layout, layout_problems, render_letter
from apps.api.billing.documents.letter.sample import sample_document

COMPANY = {"name": "YON Studio OG"}


def _data(language="de", **changes):
    data = sample_document("quote", language, COMPANY)
    data.update({"intro_text": "Guten Tag,", "closing_text": "Mit freundlichen Grüßen", **changes})
    return data


def _layout(places: dict[str, tuple[int, int, int, int]], drop=()):
    """The standard quote page with these blocks placed (x, y, w, h)."""
    layout = copy.deepcopy(default_layout("quote"))
    layout["blocks"] = [b for b in layout["blocks"] if b["type"] not in drop]
    for block in layout["blocks"]:
        if block["type"] in places:
            x, y, w, h = places[block["type"]]
            block["place"] = {"x": x, "y": y, "w": w, "h": h}
    return layout


ABOVE = {"document_title": (0, 0, 12, 2), "correction_note": (0, 2, 12, 2), "billing_line": (0, 4, 12, 1),
         "intro_text": (0, 5, 12, 3)}
BELOW = {"totals": (6, 0, 6, 6), "legal_notes": (0, 0, 6, 3), "payment_block": (0, 3, 6, 3),
         "closing_text": (0, 7, 8, 2), "signature": (8, 7, 4, 2)}


def _render(layout, data=None):
    return render_letter(layout, data or _data(), None, {}).html


def _cells(html: str) -> list[tuple[int, int, int, int]]:
    """(column, span, row, height) of every grid cell, in page order."""
    found = re.findall(r"grid-column:(\d+)/span (\d+);grid-row:(\d+)/span (\d+)", html)
    return [tuple(int(v) for v in cell) for cell in found]


def test_a_layout_without_places_has_no_grid_at_all():
    html = _render(default_layout("quote"))
    assert 'class="grid"' not in html and "grid-template-columns" not in html


def test_blocks_land_on_the_columns_and_rows_they_were_given():
    html = _render(_layout(BELOW), _data(legal_notes=["Hinweis."]))
    cells = _cells(html)
    assert (7, 6, 1, 6) in cells  # totals, the right half
    assert (1, 6, 1, 3) in cells  # legal notes beside it
    # Reading order: top row first, left to right.
    assert html.index('class="notes"') < html.index('class="totals"') < html.index("block closing")


def test_the_table_stays_between_the_two_zones():
    html = _render(_layout({**ABOVE, **BELOW}))
    first, table, second = html.index('class="grid"'), html.index('class="items"'), html.rindex('class="grid"')
    assert first < table < second


def test_a_block_with_nothing_to_print_leaves_no_hole_but_the_designed_gaps_stay():
    # A quote has no correction note and this one no billing line: their rows
    # close up, so the introduction moves from row 6 to row 3.
    cells = _cells(_render(_layout(ABOVE)))
    assert [row for _, _, row, _ in cells] == [1, 3]
    # A gap the designer left (rows 3-6 empty) is kept; the two empty blocks'
    # own rows still close up.
    gap = _layout({"document_title": (0, 0, 12, 2), "correction_note": (0, 6, 12, 1), "billing_line": (0, 7, 12, 1),
                   "intro_text": (0, 8, 12, 2)})
    assert [row for _, _, row, _ in _cells(_render(gap))] == [1, 7]


@pytest.mark.parametrize(
    "places, sentence",
    [
        ({**BELOW, "signature": (6, 0, 6, 2)}, "overlap"),
        ({**BELOW, "signature": (8, 7, 6, 2)}, "outside the page"),
        ({**BELOW, "signature": (-1, 7, 4, 2)}, "outside the page"),
        ({"totals": (6, 0, 6, 6)}, "others do not"),
        ({**BELOW, "letterhead": (0, 0, 12, 4)}, "fixed place"),
        ({**BELOW, "items_table": (0, 0, 6, 4)}, "fixed place"),
    ],
)
def test_a_placement_that_cannot_be_printed_is_refused_with_a_sentence(places, sentence):
    layout = _layout(places)
    assert any(sentence in p for p in layout_problems(layout, "quote", BLOCK_LABELS))
    with pytest.raises(LayoutRefused):
        render_letter(layout, _data(), None, {})


def test_the_same_spot_above_and_below_the_table_is_not_an_overlap():
    assert layout_problems(_layout({**ABOVE, **BELOW}), "quote", BLOCK_LABELS) == []
