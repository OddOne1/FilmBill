"""The document engine's rules, on the pure renderer (D1 part 1).

Everything here runs the real `billing/documents` package on plain dicts and
reads the HTML it returns with a real HTML parser. No database, no network:
the renderer has neither, which is the point of it (SCOPE §7.3).
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

import pytest

from apps.api.billing.documents import (
    Asset,
    LayoutRefused,
    footer_html,
    is_flowing,
    normalise_layout,
    plan,
    render,
    render_document,
    resolve_theme,
    sample_data,
    sanitize_rich_text,
    titles,
)
from apps.api.services.document_fonts import bundled_fonts

from .document_helpers import block, full_row_page, layout, remote_references

ASSET = "0b9b4c1e-7a51-4d2e-9a40-3c2f0b8a1d11"
OTHER_ASSET = "5d2f3e4a-1111-4222-8333-944455556666"
PNG = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="
)


def problems(the_layout: dict) -> list[str]:
    return plan(normalise_layout(the_layout)).messages()


def widths(the_layout: dict) -> dict[str, float]:
    result = plan(normalise_layout(the_layout))
    assert result.ok, result.messages()
    return result.widths


def html_of(the_layout: dict, *, theme=None, size=5, assets=None) -> str:
    return render(the_layout, theme, sample_data(the_layout, size), assets or {}, bundled_fonts())


class _Tree(HTMLParser):
    """Rows and the blocks in them, with their classes and styles."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows: list[dict] = []
        self.sections: list[dict] = []
        self.tags: list[tuple[str, dict]] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        classes = (attrs.get("class") or "").split()
        if tag == "div" and "row" in classes:
            self.rows.append({"classes": classes, "id": attrs.get("data-row-id"), "blocks": []})
        if tag == "section":
            entry = {"classes": classes, "id": attrs.get("data-block-id"), "style": attrs.get("style") or ""}
            self.sections.append(entry)
            if self.rows:
                self.rows[-1]["blocks"].append(entry)


def tree(html: str) -> _Tree:
    parsed = _Tree()
    parsed.feed(html)
    return parsed


# ── the golden structure ────────────────────────────────────────────────────


def test_a_three_row_sheet_has_the_rows_blocks_and_widths_it_was_given():
    """A4 portrait, 12 mm side margins: the rows are 186 mm. Row 1 holds two
    fixed headers of 8 and 4 columns with the 4 mm gap between them, so the
    columns share 182 mm: 121.333 and 60.667 mm. Row 2 is the contacts table
    alone (flowing, full width), row 3 a free text block alone."""
    sheet = layout(
        [block("header", "h1", width={"unit": "cols", "value": 8}), block("header", "h2", width={"unit": "cols", "value": 4})],
        [block("contacts_table", "ct")],
        [block("free_text", "ft")],
    )
    parsed = tree(html_of(sheet, size=5))

    assert [r["id"] for r in parsed.rows] == ["r1", "r2", "r3"]
    assert [len(r["blocks"]) for r in parsed.rows] == [2, 1, 1]
    assert "is-fixed" in parsed.rows[0]["classes"]
    assert "is-flowing" in parsed.rows[1]["classes"] and "is-flowing" in parsed.rows[2]["classes"]
    first, second = parsed.rows[0]["blocks"]
    assert "flex:0 0 121.333mm" in first["style"] and "width:121.333mm" in first["style"]
    assert "flex:0 0 60.667mm" in second["style"]
    assert "gap:4.000mm" in [a.get("style") for t, a in parsed.tags if t == "div" and "row" in (a.get("class") or "")][0]
    table = parsed.rows[1]["blocks"][0]
    assert table["id"] == "ct" and "width:100%" in table["style"]
    # Five sample people: three on site, one offsite, one talent. One thead;
    # each group's heading travels with its first person (3 keep bodies) and
    # the two remaining on-site people follow in a body of their own.
    assert sum(1 for t, _ in parsed.tags if t == "thead") == 1
    bodies = [a.get("class") for t, a in parsed.tags if t == "tbody"]
    assert bodies == ["ct-keep", None, "ct-keep", "ct-keep"]
    groups = [a for t, a in parsed.tags if t == "tr" and a.get("class") == "ct-group"]
    assert len(groups) == 3
    data_rows = [a for t, a in parsed.tags if t == "tr" and not a.get("class")]
    assert len(data_rows) == 1 + 5  # the header row and five people


def test_the_flowing_and_fixed_marks_carry_the_page_break_rules():
    """A fixed block moves to the next page whole; a flowing one splits with
    its header row repeating and no row cut in half."""
    html = html_of(layout([block("header", "h")], [block("contacts_table", "ct")]))
    style = re.search(r"<style>(.*?)</style>", html, re.S).group(1)
    assert ".is-fixed{break-inside:avoid;page-break-inside:avoid}" in style
    assert ".ct thead{display:table-header-group}" in style
    assert ".ct tr{break-inside:avoid" in style
    assert ".ct tbody.ct-keep{break-inside:avoid" in style
    sections = {s["id"]: s for s in tree(html).sections}
    assert "is-fixed" in sections["h"]["classes"] and "is-flowing" not in sections["h"]["classes"]
    assert "is-flowing" in sections["ct"]["classes"] and "is-fixed" not in sections["ct"]["classes"]


def test_the_same_input_renders_the_same_page():
    """The preview and the PDF are the same string only if rendering is
    deterministic: no clock, no random id."""
    sheet = layout([block("header", "h")], [block("contacts_table", "ct")])
    assert html_of(sheet, size=10) == html_of(sheet, size=10)


def test_the_sample_size_is_the_number_of_people_in_the_table():
    for size in (5, 10, 25, 40):
        data = sample_data(layout([block("contacts_table", "ct")]), size)
        assert sum(len(g["rows"]) for g in data["ct"]["groups"]) == size


# ── widths ──────────────────────────────────────────────────────────────────


def test_mm_percent_and_fill_share_a_170_mm_row():
    """No gap: 40 mm, 50 % of 170 = 85 mm, and fill takes the 45 mm left."""
    sheet = layout(
        [
            block("header", "a", width={"unit": "mm", "value": 40}),
            block("header", "b", width={"unit": "percent", "value": 50}),
            block("header", "c", width={"unit": "fill"}),
        ],
        page=full_row_page(170, column_gap_mm=0),
    )
    assert widths(sheet) == {"a": 40.0, "b": 85.0, "c": 45.0}


def test_the_gap_comes_off_before_percent_and_fill_are_worked_out():
    """With 4 mm gaps two of them leave 162 mm: 40, 50 % = 81, fill = 41."""
    sheet = layout(
        [
            block("header", "a", width={"unit": "mm", "value": 40}),
            block("header", "b", width={"unit": "percent", "value": 50}),
            block("header", "c", width={"unit": "fill"}),
        ],
        page=full_row_page(170, column_gap_mm=4),
    )
    assert widths(sheet) == {"a": 40.0, "b": 81.0, "c": 41.0}


def test_columns_and_two_fills_share_what_is_left_equally():
    """3 columns of 170 = 42.5 mm; two fill blocks share 127.5 mm."""
    sheet = layout(
        [
            block("header", "a", width={"unit": "cols", "value": 3}),
            block("header", "b", width={"unit": "fill"}),
            block("header", "c", width={"unit": "fill"}),
        ],
        page=full_row_page(170, column_gap_mm=0),
    )
    assert widths(sheet) == {"a": 42.5, "b": 63.75, "c": 63.75}


def test_an_over_wide_row_is_refused_naming_the_block_and_by_how_much():
    sheet = layout(
        [
            block("header", "a", width={"unit": "mm", "value": 100}, title={"text": "Logo strip", "source": "manual"}),
            block("header", "b", width={"unit": "percent", "value": 80}, title={"text": "Day info", "source": "manual"}),
        ],
        page=full_row_page(170, column_gap_mm=0),
    )
    # 100 + 136 = 236 mm on a 170 mm row: 66 mm too wide.
    assert problems(sheet) == [
        "The row with “Logo strip” and “Day info” is 66 mm too wide for the 170 mm it has on the page. "
        "Make “Day info” narrower."
    ]
    with pytest.raises(LayoutRefused):
        html_of(sheet)


def test_a_width_outside_its_unit_is_refused():
    sheet = layout([block("header", "a", width={"unit": "cols", "value": 13}, title={"text": "Top", "source": "manual"})])
    assert problems(sheet) == ["“Top” has the width 13. Enter a number of columns (1–12)."]


# ── rule R1 ─────────────────────────────────────────────────────────────────


def test_a_flowing_block_beside_a_fixed_block_is_refused():
    sheet = layout(
        [
            block("contacts_table", "ct", title={"text": "Crew list", "source": "manual"}),
            block("header", "h", title={"text": "Header", "source": "manual"}),
        ]
    )
    assert problems(sheet) == [
        "“Crew list” grows with its content, so it needs a row of its own across the full width. "
        "Move “Header” to another row."
    ]


def test_two_fixed_blocks_share_a_row():
    sheet = layout([block("header", "a", width={"unit": "cols", "value": 6}), block("header", "b", width={"unit": "cols", "value": 6})])
    assert problems(sheet) == []


def test_one_flowing_block_takes_the_full_row_whatever_its_width_says():
    sheet = layout([block("free_text", "ft", width={"unit": "cols", "value": 4})])
    assert problems(sheet) == []
    assert widths(sheet)["ft"] == 186.0


# ── nesting ─────────────────────────────────────────────────────────────────


def _flow(block_id: str, *rows: list[dict], **changes) -> dict:
    container = block("container", block_id, **changes)
    container["rows"] = [{"id": f"{block_id}-r{n}", "blocks": list(r)} for n, r in enumerate(rows)]
    return container


def _free(block_id: str, width: float, height: float, *items: dict, **changes) -> dict:
    container = block("container", block_id, mode="free", width={"unit": "mm", "value": width}, **changes)
    container["settings"]["height_mm"] = height
    container["items"] = list(items)
    return container


def _at(item: dict, x: float, y: float, w: float, h: float) -> dict:
    item["frame"] = {"x": x, "y": y, "w": w, "h": h}
    return item


def test_three_levels_are_accepted_and_a_fourth_is_refused():
    three = layout([_flow("outer", [_flow("inner", [block("header", "leaf")])])])
    assert problems(three) == []
    assert plan(normalise_layout(three)).levels == {"outer": 1, "inner": 2, "leaf": 3}

    four = layout(
        [
            _flow(
                "outer",
                [_flow("inner", [_flow("third", [block("header", "leaf", title={"text": "Logo", "source": "manual"})], title={"text": "Group", "source": "manual"})])],
            )
        ]
    )
    assert problems(four) == [
        "“Logo” sits 4 levels deep, inside “Group”. A layout allows three levels: the page row, a "
        "container, and one container inside it. Move “Logo” up a level."
    ]


def test_a_flow_container_with_a_flowing_child_is_flowing_and_must_be_alone():
    container = _flow("group", [block("free_text", "ft")], title={"text": "Notes group", "source": "manual"})
    assert is_flowing(normalise_layout(layout([container]))["rows"][0]["blocks"][0]) is True
    assert problems(layout([container])) == []
    beside = layout([container, block("header", "h", title={"text": "Header", "source": "manual"})])
    assert problems(beside) == [
        "“Notes group” grows with its content, so it needs a row of its own across the full width. "
        "Move “Header” to another row."
    ]


def test_a_flow_container_of_fixed_blocks_is_fixed():
    container = _flow("group", [block("header", "a", width={"unit": "cols", "value": 6})])
    assert is_flowing(normalise_layout(layout([container]))["rows"][0]["blocks"][0]) is False


def test_rule_r1_applies_inside_a_flow_container():
    container = _flow(
        "group",
        [block("free_text", "ft", title={"text": "Safety", "source": "manual"}), block("header", "h", title={"text": "Logo", "source": "manual"})],
    )
    assert problems(layout([container])) == [
        "“Safety” grows with its content, so it needs a row of its own across the full width. Move “Logo” to another row."
    ]


def test_a_flowing_block_inside_a_free_container_is_refused():
    frame = _free(
        "frame",
        170,
        40,
        _at(block("contacts_table", "ct", title={"text": "Crew list", "source": "manual"}), 0, 0, 100, 30),
        title={"text": "Header frame", "source": "manual"},
    )
    assert problems(layout([frame])) == [
        "“Crew list” grows with its content and cannot go inside the free container “Header frame”, "
        "whose size is fixed. Put it in a row of its own instead."
    ]


def test_an_untitled_free_container_is_named_plainly_in_the_sentence():
    # Seen in the browser (D1): "cannot go inside the free container the
    # container block" — a label of a label. An untitled frame is just "the
    # free container".
    frame = _free("frame", 170, 40, _at(block("contacts_table", "ct"), 0, 0, 100, 30))
    frame["title"] = {"text": "", "source": "auto"}
    assert problems(layout([frame])) == [
        "“Contacts” grows with its content and cannot go inside the free container, "
        "whose size is fixed. Put it in a row of its own instead."
    ]


def test_a_child_sticking_out_of_a_free_container_is_refused_not_clipped():
    frame = _free(
        "frame",
        170,
        40,
        _at(block("header", "logo", title={"text": "Logo", "source": "manual"}), 150, 5, 24, 20),
        title={"text": "Header frame", "source": "manual"},
    )
    # The frame has no outline by default, so its inside is 170 mm: 150 + 24 = 174.
    assert problems(layout([frame])) == [
        "“Logo” sticks out of the free container “Header frame” by 4 mm on the right. Move it or make it smaller."
    ]


def test_a_free_container_places_its_children_exactly():
    frame = _free("frame", 170, 40, _at(block("header", "logo"), 12.5, 4, 40, 20))
    html = html_of(layout([frame]))
    sections = {s["id"]: s for s in tree(html).sections}
    assert "is-fixed" in sections["frame"]["classes"] and "height:40.000mm" in sections["frame"]["style"]
    assert "position:absolute;left:12.500mm;top:4.000mm;width:40.000mm;height:20.000mm" in sections["logo"]["style"]


def test_a_free_container_needs_a_width_in_mm():
    frame = _free("frame", 170, 40, title={"text": "Frame", "source": "manual"})
    frame["width"] = {"unit": "cols", "value": 6}
    assert problems(layout([frame])) == ["“Frame” is a free container, so its width is a fixed size in mm. Set its width in mm."]


# ── titles ──────────────────────────────────────────────────────────────────


def test_a_manual_title_is_never_overwritten_by_a_refresh_and_reset_restores_it():
    automatic = {"text": "Contacts", "source": "auto"}
    assert titles.refreshed(automatic, "Crew") == {"text": "Crew", "source": "auto"}
    mine = titles.edited(automatic, "Crew list")
    assert mine == {"text": "Crew list", "source": "manual"}
    assert titles.refreshed(mine, "Contacts (updated)") == {"text": "Crew list", "source": "manual"}
    assert titles.reset(mine, "Contacts") == {"text": "Contacts", "source": "auto"}


def test_the_rendered_title_is_the_data_s_until_somebody_edits_it():
    auto = html_of(layout([block("contacts_table", "ct", title={"text": "stale", "source": "auto"})]))
    assert ">Contacts</div>" in auto and "stale" not in auto
    manual = html_of(layout([block("contacts_table", "ct", title={"text": "Crew list", "source": "manual"})]))
    assert ">Crew list</div>" in manual and ">Contacts</div>" not in manual


# ── the theme ───────────────────────────────────────────────────────────────


def test_a_style_name_resolves_to_its_font_size_and_colour():
    theme = resolve_theme(
        {
            "palette": {"accent": "#E4002B"},
            "fonts": {"heading": "lora", "body": "dm-sans"},
            "text_styles": {"h1": {"size_pt": 22, "color": "accent"}, "p1": {"size_pt": 10}},
        }
    )
    assert theme.warnings == []
    assert theme.styles["h1"]["family"] == "lora" and theme.styles["h1"]["size_pt"] == 22
    assert theme.styles["h1"]["color_hex"] == "#E4002B"
    html = html_of(layout([block("header", "h")]), theme={"palette": {"accent": "#E4002B"}, "fonts": {"heading": "lora"}, "text_styles": {"h1": {"size_pt": 22, "color": "accent"}}})
    assert '.ts-h1,.ft h1{font-family:"FB Lora", serif;font-size:22pt;font-weight:700' in html
    assert "color:#E4002B" in html
    # Only the families in use are embedded: Lora for headings, DM Sans for body.
    assert html.count("@font-face") == 2 and '"FB JetBrains Mono"' not in html


def test_an_unknown_token_falls_back_and_is_reported_never_a_blank_page():
    sheet = layout(
        [block("header", "h", style={"outline": True, "outline_color": None, "background": "brand-pink", "header_background": None, "font_color": None})]
    )
    result = render_document(
        sheet,
        {"text_styles": {"h1": {"color": "nope"}}, "fonts": {"body": "comic-sans"}},
        sample_data(sheet, 5),
        {},
        bundled_fonts(),
    )
    assert "Call sheet" in result.html  # the page is there
    assert any("“nope”" in w and "shown in Text instead" in w for w in result.warnings)
    assert any("“brand-pink”" in w for w in result.warnings)
    assert any("“comic-sans”" in w for w in result.warnings)


def test_a_block_overrides_exactly_four_colours():
    sheet = layout(
        [
            block(
                "header",
                "h",
                style={
                    "outline": True,
                    "outline_color": "accent",
                    "background": "#FFF7ED",
                    "header_background": "#123456",
                    "font_color": "#654321",
                    "font_size": "40pt",
                },
            )
        ]
    )
    section = {s["id"]: s for s in tree(html_of(sheet)).sections}["h"]
    assert "border:0.3mm solid #2563EB" in section["style"]
    assert "background:#FFF7ED" in section["style"]
    assert "--blk-head-bg:#123456" in section["style"] and "--blk-fg:#654321" in section["style"]
    assert "40pt" not in section["style"]


# ── self-contained output ───────────────────────────────────────────────────

HOSTILE = {
    "cloud metadata image": '<img src="http://169.254.169.254/latest/meta-data/">',
    "internal api image": '<img src="http://filmbill-v2-api:8000/health">',
    "stylesheet link": '<link rel="stylesheet" href="https://evil.example/x.css">',
    "style import": "<style>@import url(https://evil.example/x.css);</style>",
    "inline style url": '<div style="background:url(http://evil.example/x.png)">text</div>',
    "script": "<script>fetch('http://evil.example/')</script>",
    "onerror": '<img src="x" onerror="fetch(\'http://evil.example/\')"><p onclick="x()">hi</p>',
    "javascript link": '<a href="javascript:alert(1)">click</a>',
    "svg external": '<svg><image href="http://evil.example/x.png"/><use href="http://evil.example/#a"/></svg>',
    "foreign data image": f'<img src="{PNG}">',
    "iframe": '<iframe src="http://evil.example/"></iframe>',
    "protocol-relative": '<img src="//evil.example/x.png">',
    "file url": '<img src="file:///etc/passwd">',
}


@pytest.mark.parametrize("name", sorted(HOSTILE))
def test_hostile_input_cannot_make_the_page_fetch_anything(name):
    hostile = HOSTILE[name]
    sheet = layout(
        [block("header", "h", title={"text": hostile, "source": "manual"})],
        [block("contacts_table", "ct", title={"text": hostile, "source": "manual"})],
        [block("free_text", "ft", settings={"html": f"<p>before</p>{hostile}<p>after</p>", "body_style": "p1", "title_style": "h3"})],
    )
    html = html_of(sheet)
    assert remote_references(html) == []
    assert "before" in html and "after" in html  # the text around it survived


def test_every_block_type_renders_self_contained_with_images_and_fonts():
    """Our own images and the fonts are data: URIs; nothing else loads."""
    header = block("header", "h")
    header["settings"]["logo"] = {"source": "asset", "asset_id": ASSET}
    header["settings"]["second_logo"] = {"source": "asset", "asset_id": ASSET}
    text = block("free_text", "ft")
    text["settings"]["html"] = f'<p>Map: <img data-asset-id="{ASSET}" data-size="s"> <a href="https://maps.example/x">link</a></p>'
    frame = _free("frame", 170, 40, _at(block("header", "inner"), 0, 0, 60, 30))
    sheet = layout([header], [block("contacts_table", "ct")], [text], [_flow("group", [block("header", "g")])], [frame])
    html = html_of(sheet, assets={ASSET: Asset(data_uri=PNG, alt="Map")})
    assert remote_references(html) == []
    assert html.count(f'src="{PNG}"') == 3  # two logos and the inline image
    assert "data:font/woff2;base64," in html
    assert '<a href="https://maps.example/x" rel="noopener noreferrer">link</a>' in html


def test_the_check_finds_a_link_tag_so_it_can_fail():
    """The scanner above is the subject of every self-containment test; it
    must be able to say no."""
    assert remote_references('<html><head><link rel="stylesheet" href="x.css"></head></html>') == ["<link>"]
    assert remote_references('<p style="background:url(http://x/y.png)"></p>')
    assert remote_references("<style>@import 'x.css';</style>")
    assert remote_references('<img src="https://x/y.png">')
    assert remote_references(f'<img src="{PNG}">') == []


def test_an_image_of_another_company_or_removed_is_left_out_and_reported():
    text = block("free_text", "ft")
    text["settings"]["html"] = f'<p>x<img data-asset-id="{OTHER_ASSET}"></p>'
    result = render_document(layout([text]), None, {}, {ASSET: Asset(data_uri=PNG)}, bundled_fonts())
    assert "<img" not in result.html
    assert result.warnings == ["A free text block shows an image that is no longer available; it is left out."]


def test_the_footer_page_is_self_contained_and_numbers_the_pages():
    page = normalise_layout({"page": {"page_numbers": True}})["page"]
    footer = footer_html(page)
    assert '<span class="pageNumber"></span> of <span class="totalPages"></span>' in footer
    assert remote_references(footer) == []
    assert footer_html(normalise_layout({"page": {"page_numbers": False}})["page"]) is None


def test_page_numbers_need_room_in_the_bottom_margin():
    sheet = {"page": {"page_numbers": True, "margins_mm": {"bottom": 6}}, "rows": []}
    assert problems(sheet) == [
        "Page numbers are printed in the bottom margin, which is 6 mm. Make it at least 10 mm or switch page numbers off."
    ]


# ── the sanitiser ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "dirty, clean",
    [
        ('<img src="http://169.254.169.254/">', ""),
        ('<img src="http://filmbill-v2-api:8000/">', ""),
        ('<link rel=stylesheet href="https://evil.example/x.css">', ""),
        ("<style>@import url(https://evil.example/x.css);</style>", ""),
        ('<div style="background:url(http://evil.example/x)">text</div>', "text"),
        ("<script>alert(1)</script><p>ok</p>", "<p>ok</p>"),
        ('<img src=x onerror="fetch(1)"><p onclick="x()">hi</p>', "<p>hi</p>"),
        ('<a href="javascript:alert(1)">x</a>', '<a rel="noopener noreferrer">x</a>'),
        ('<svg><image href="http://evil.example/x.png"/></svg><p>a</p>', "<p>a</p>"),
        (f'<img src="{PNG}">', ""),
        ('<iframe src="http://evil.example/"></iframe>', ""),
        ('<form action="http://evil.example/"><p>f</p></form>', "<p>f</p>"),
        ('<object data="http://evil.example/x"></object>', ""),
        (
            f'<img data-asset-id="{ASSET}" data-size="s" src="http://evil.example/" onload="x()">',
            f'<img data-asset-id="{ASSET}" data-size="s">',
        ),
        ('<img data-asset-id="not-a-uuid">', ""),
        ("<b>bold</b> <i>it</i> <u>u</u>", "<strong>bold</strong> <em>it</em> <u>u</u>"),
        ('<h1>A</h1><h4>B</h4><ul><li>c</li></ul>', "<h1>A</h1>B<ul><li>c</li></ul>"),
        ('<a href="mailto:ops@example.com">mail</a>', '<a href="mailto:ops@example.com" rel="noopener noreferrer">mail</a>'),
    ],
)
def test_the_sanitiser_keeps_only_the_allow_list(dirty, clean):
    assert sanitize_rich_text(dirty) == clean
