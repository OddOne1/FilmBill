"""The call sheet's blocks in the pure engine (C1 part 2).

D1's two guarantees, run over every new block type: the page fetches
nothing (`remote_references`, the HTML-parser scan of D1), and hostile text
in any field the resolver hands in — a name, a place, a note, a link — comes
out as text. Then each block's own rules: TBD for a missing time, the
"not verified" mark, hidden details printed as the hidden text, settings
checked with a sentence.
"""

from __future__ import annotations

import pytest

from apps.api.billing.documents import BLOCK_TYPES, new_block, normalise_layout, plan, render_document, sample_data
from apps.api.billing.documents.sheet_blocks import SHEET_BLOCK_TYPES
from apps.api.services.document_fonts import bundled_fonts

from .document_helpers import layout, remote_references
from .test_documents_engine import HOSTILE

NEW_TYPES = sorted(SHEET_BLOCK_TYPES)
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def _render(rows, data=None):
    sheet = normalise_layout(layout(*rows))
    result = plan(sheet)
    assert result.ok, result.messages()
    return render_document(sheet, None, data if data is not None else sample_data(sheet, 10), {}, bundled_fonts())


def test_the_registry_has_the_call_sheet_blocks():
    assert NEW_TYPES == ["crew_table", "custom_table", "emergency", "hotels", "key_times", "locations", "schedule", "weather"]
    assert all(t in BLOCK_TYPES for t in NEW_TYPES)
    assert {t: BLOCK_TYPES[t].flowing for t in NEW_TYPES} == {
        "crew_table": True,
        "custom_table": True,
        "emergency": False,
        "hotels": True,
        "key_times": False,
        "locations": True,
        "schedule": True,
        "weather": False,
    }


@pytest.mark.parametrize("block_type", NEW_TYPES)
def test_every_new_block_renders_self_contained_with_its_sample(block_type):
    block = new_block(block_type, "b")
    html = _render([[block]]).html
    assert remote_references(html) == []
    assert f'data-block-id="b"' in html


def _hostile_data(text: str) -> dict:
    row = {"key": "p", "name": text, "position": text, "group": text, "call": None, "wrap": "19:00", "phone": text, "email": text, "hotel": text, "via": text}
    return {
        "crew_table": {"title": text, "language": "en", "groups": [{"name": text, "rows": [row]}]},
        "key_times": {"title": text, "rows": [{"id": "a", "label": text, "time": None}]},
        "schedule": {"title": text, "rows": [{"id": "s", "time": None, "activity": text, "place": text, "notes": text}]},
        "locations": {
            "title": text,
            "entries": [
                {
                    "key": "l", "name": text, "address": text, "coordinates": text, "access_notes": text,
                    "contact": text, "days": [text], "map_links": [{"label": text, "url": "javascript:alert(1)"}],
                    "qr": "http://evil.example/x.png",
                }
            ],
        },
        "hotels": {
            "title": text,
            "entries": [{"key": "h", "name": text, "address": text, "phone": text, "route_links": [{"label": text, "url": "//evil.example/"}], "guests": [{"name": text, "check_in": text, "check_out": text}]}],
        },
        "emergency": {
            "title": text,
            "numbers": [{"key": "police", "label": text, "number": text}],
            "hospitals": [{"key": "x", "name": text, "address": text, "phone": text, "verified": True, "verified_text": text}],
        },
        "custom_table": {"title": text},
        "weather": {
            "title": text, "show": ["sky", "temp", "rain", "wind", "sun"], "location": text, "as_of": text, "source": text,
            "lines": [{"key": "d", "date": text, "sky": text, "temp": text, "rain": text, "wind": text, "sunrise": text, "sunset": text, "note": text}],
            "hours": [{"time": text, "sky": text, "temp": text, "rain": text, "wind": text}],
        },
    }


@pytest.mark.parametrize("name", sorted(HOSTILE))
@pytest.mark.parametrize("block_type", NEW_TYPES)
def test_hostile_text_in_any_field_cannot_make_the_page_fetch_anything(block_type, name):
    hostile = HOSTILE[name]
    block = new_block(block_type, "b")
    block["title"] = {"text": hostile, "source": "manual"}
    if block_type == "custom_table":
        block["settings"]["columns"][0]["title"] = hostile
        block["settings"]["rows"] = [{"id": "r1", "cells": {"c1": hostile, "c2": "after"}}]
    html = _render([[block]], {"b": _hostile_data(hostile)[block_type]}).html
    assert remote_references(html) == []


def test_a_map_link_that_is_not_http_is_printed_as_text_never_as_a_link():
    block = new_block("locations", "b")
    html = _render([[block]], {"b": _hostile_data("x")["locations"]}).html
    assert 'href="javascript' not in html
    assert "javascript:alert(1)" in html  # printed, escaped, inert
    assert '<img class="lc-qr"' not in html  # a QR that is not a data: PNG is left out


def test_a_crew_row_prints_tbd_tentative_via_and_hidden_details():
    block = new_block("crew_table", "b")
    for column in block["settings"]["columns"]:
        column["visible"] = True
    data = {
        "language": "de",
        "groups": [
            {
                "name": "Kamera",
                "rows": [
                    {"key": "a", "name": "Ben Huber", "call": None, "wrap": "19:00", "phone_hidden": True, "email": "b@example.com", "tentative": True, "via": "Agentur"}
                ],
            }
        ],
    }
    html = _render([[block]], {"b": data}).html
    assert '<td class="ct-time ct-tbd">TBD</td>' in html
    assert '<span class="ct-tentative">vorläufig</span>' in html
    assert '<span class="ct-via">(über Agentur)</span>' in html
    assert '<td class="ct-hidden">Über das Produktionsbüro</td>' in html
    assert ">Telefon<" in html and ">Abteilung<" in html


def test_the_emergency_block_marks_an_unverified_hospital_in_words():
    block = new_block("emergency", "b")
    data = {"language": "de", "numbers": [{"key": "police", "label": "Polizei", "number": None}], "hospitals": [{"name": "AKH", "verified": False}]}
    html = _render([[block]], {"b": data}).html
    assert '<div class="em-unverified">nicht geprüft</div>' in html
    assert '<td class="em-number">—</td>' in html  # no number: a dash, never a guess


def test_a_custom_table_has_the_columns_and_widths_it_was_given():
    block = new_block("custom_table", "b")
    block["settings"]["columns"] = [
        {"id": "f", "title": "Flight", "width": {"unit": "cols", "value": 3}},
        {"id": "t", "title": "Time", "width": {"unit": "mm", "value": 20}},
        {"id": "n", "title": "Who", "width": {"unit": "fill", "value": None}},
    ]
    block["settings"]["rows"] = [{"id": "r1", "cells": {"f": "OS 123", "t": "TBD", "n": "Anna"}}]
    html = _render([[block]], {"b": {}}).html
    assert '<col style="width:25.000%"><col style="width:20.000mm"><col style="">' in html
    assert "<td>OS 123</td><td>TBD</td><td>Anna</td>" in html


@pytest.mark.parametrize(
    "block_type, settings, sentence",
    [
        ("key_times", {"rows": [{"id": "a", "label": "x", "source": None, "time": "25:00"}]}, "A time of the key times block is “25:00”. Enter it like 07:30, or leave it empty for TBD."),
        ("schedule", {"rows": [{"id": "a", "time": "7.30"}]}, "A schedule row of the schedule block has the time “7.30”. Enter it like 07:30, or leave it empty for TBD."),
        ("crew_table", {"bind": "week"}, "The crew table block lists “week”. Choose one day or all days of the sheet."),
        ("crew_table", {"day": "Tuesday"}, "The crew table block is bound to the day “Tuesday”, which is not a date. Choose one of the sheet's days."),
        ("custom_table", {"columns": []}, "The table block has no columns. Add at least one."),
        ("key_times", {"rows": [{"id": "a"}, {"id": "a"}]}, "Two of the times of the key times block have the same id. Remove one and add it again."),
    ],
)
def test_settings_are_checked_with_a_sentence(block_type, settings, sentence):
    block = new_block(block_type, "b")
    block["settings"].update(settings)
    block["title"] = {"text": "", "source": "auto"}
    result = plan(normalise_layout(layout([block])))
    assert sentence in result.messages()
