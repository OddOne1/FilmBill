"""The one renderer: layout + theme + data + assets + fonts → one HTML page.

SCOPE §7.3 and D165. The editor's preview shows this string in a sandboxed
iframe and the PDF is this string sent to Gotenberg; there is no second
renderer, in the browser or anywhere else, that could drift from it.

**Self-contained** (D168): inline CSS, fonts as ``@font-face`` data URIs,
images as ``data:`` URIs the caller resolved. Nothing in the output names a
host, so the Chromium that prints it has nothing to fetch — and Gotenberg is
also told to refuse anything but the page itself and ``data:``.

**Pagination** (D164), for Chromium's print layout:

* a FIXED block, and a row of fixed blocks, is ``break-inside: avoid`` — it
  moves to the next page whole;
* a FLOWING block splits: a table's ``thead`` repeats on every page
  (``display: table-header-group``), a row never splits, and a group heading
  travels with the first person under it;
* a free container is fixed and its frame never splits.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from html import escape
from typing import Any

from . import titles
from .fonts import FONT_FAMILIES, font_stack
from .layout import plan
from .model import (
    OUTLINE_MM,
    PageGeometry,
    container_mode,
    is_container,
    normalise_layout,
    page_geometry,
    walk,
)
from .registry import BLOCK_TYPES
from .theme import TEXT_STYLES, ResolvedTheme, resolve_theme


@dataclass(frozen=True)
class Asset:
    """An image the caller has already loaded and checked belongs here."""

    data_uri: str
    alt: str = ""
    width: int | None = None
    height: int | None = None


class LayoutRefused(ValueError):
    """The layout breaks a rule; `problems` are the sentences."""

    def __init__(self, problems: list[str]):
        super().__init__(" ".join(problems))
        self.problems = problems


@dataclass
class Rendered:
    html: str
    footer_html: str | None
    geometry: PageGeometry
    warnings: list[str] = field(default_factory=list)


@dataclass
class _Ctx:
    theme: ResolvedTheme
    assets: dict[str, Any]
    data: dict[str, dict]
    widths: dict[str, float]
    flowing: dict[str, bool]

    def warn(self, message: str) -> None:
        self.theme.warnings.append(message)


ALIGN_X = {"start": "flex-start", "center": "center", "end": "flex-end", "space-between": "space-between"}
ALIGN_Y = {"top": "flex-start", "middle": "center", "bottom": "flex-end"}


def sample_data(layout: dict, size: int) -> dict[str, dict]:
    """Each block's sample data, by block id (the editor's preview)."""
    layout = normalise_layout(layout)
    out: dict[str, dict] = {}
    for block, _level, _parent in walk(layout["rows"]):
        kind = BLOCK_TYPES.get(block.get("type"))
        if kind and block.get("id"):
            out[block["id"]] = kind.sample(block.get("settings") or {}, size)
    return out


def _f(value: float) -> str:
    return f"{value:.3f}mm"


def _block_vars(ctx: _Ctx, block: dict) -> tuple[str, list[str]]:
    style = block.get("style") or {}
    label = "A block"
    from .model import block_label

    label = block_label(block)[:1].upper() + block_label(block)[1:]
    css = []
    classes = []
    outline = ctx.theme.colour(style.get("outline_color"), what=f"{label}'s outline", fallback=None) or ctx.theme.palette["border"]
    if style.get("outline"):
        css.append(f"border:{OUTLINE_MM}mm solid {outline}")
        classes.append("has-outline")
    background = ctx.theme.colour(style.get("background"), what=f"{label}'s background", fallback=None)
    if background:
        css.append(f"background:{background}")
    head = ctx.theme.colour(style.get("header_background"), what=f"{label}'s header background", fallback=None)
    css.append(f"--blk-head-bg:{head or ctx.theme.palette['header_background']}")
    css.append(f"--blk-line:{ctx.theme.palette['border']}")
    font = ctx.theme.colour(style.get("font_color"), what=f"{label}'s font colour", fallback=None)
    if font:
        css.append(f"--blk-fg:{font}")
        classes.append("has-fg")
    return ";".join(css), classes


def _block(ctx: _Ctx, block: dict, *, frame: dict | None = None) -> str:
    kind = BLOCK_TYPES[block["type"]]
    block_id = block["id"]
    data = ctx.data.get(block_id) or {}
    title = titles.effective(block.get("title") or {}, kind.auto_title(data))
    flowing = ctx.flowing.get(block_id, False)
    width = ctx.widths.get(block_id, 0.0)
    vars_css, extra = _block_vars(ctx, block)
    classes = ["blk", f"blk-{block['type']}", "is-flowing" if flowing else "is-fixed", *extra]
    if frame is not None:
        box = (
            f"position:absolute;left:{_f(frame['x'])};top:{_f(frame['y'])};"
            f"width:{_f(frame['w'])};height:{_f(frame['h'])};overflow:hidden"
        )
    elif flowing:
        box = "width:100%"
    else:
        box = f"width:{_f(width)};flex:0 0 {_f(width)}"
    free = is_container(block) and container_mode(block) == "free"
    if free and frame is None:
        box += f";height:{_f(float(block['settings'].get('height_mm') or 30))}"
    title_html = ""
    if title and not kind.draws_own_title and not free:
        style_name, _ = ctx.theme.style(
            (block.get("settings") or {}).get("title_style", "h3"), what="A block title", fallback="h3"
        )
        title_html = f'<div class="blk-title ts-{style_name}">{escape(title)}</div>'
    if is_container(block):
        body = _container_body(ctx, block, frame)
    else:
        body = kind.render(ctx, block, data, title)
    if is_container(block):
        classes.append(f"ctr-{container_mode(block)}")
    return (
        f'<section class="{" ".join(classes)}" data-block-id="{escape(block_id, quote=True)}" '
        f'style="{box};{vars_css}">{title_html}{body}</section>'
    )


def _row(ctx: _Ctx, row: dict, gap: float, *, css_class: str, extra_style: str = "") -> str:
    blocks = row.get("blocks") or []
    if not blocks:
        return ""
    flowing = any(ctx.flowing.get(b["id"], False) for b in blocks)
    kind = "is-flowing" if flowing else "is-fixed"
    row_id = row.get("id") or ""
    style = "" if flowing else f"gap:{_f(gap)}{extra_style}"
    return (
        f'<div class="{css_class} {kind}" data-row-id="{escape(str(row_id), quote=True)}" style="{style}">'
        + "".join(_block(ctx, b) for b in blocks)
        + "</div>"
    )


def _container_body(ctx: _Ctx, block: dict, frame: dict | None) -> str:
    settings = block.get("settings") or {}
    padding = float(settings.get("padding_mm") or 0)
    if container_mode(block) == "free":
        outline = OUTLINE_MM * 2 if (block.get("style") or {}).get("outline") else 0.0
        width = frame["w"] if frame else ctx.widths.get(block["id"], 0.0)
        height = frame["h"] if frame else float(settings.get("height_mm") or 30)
        inner = (
            f'<div class="ctr-frame" style="position:relative;margin:{_f(padding)};'
            f'width:{_f(width - 2 * padding - outline)};height:{_f(height - 2 * padding - outline)}">'
        )
        return inner + "".join(_block(ctx, child, frame=child.get("frame")) for child in block.get("items") or []) + "</div>"
    gap = float(settings.get("gap_mm") or 0)
    align = f";justify-content:{ALIGN_X.get(settings.get('align_x'), 'flex-start')};align-items:{ALIGN_Y.get(settings.get('align_y'), 'flex-start')}"
    rows = "".join(
        _row(ctx, row, gap, css_class="crow", extra_style=align) for row in block.get("rows") or []
    )
    return f'<div class="ctr-body" style="padding:{_f(padding)};--ctr-gap:{_f(gap)}">{rows}</div>'


def _font_faces(theme: ResolvedTheme, fonts: dict[str, bytes]) -> str:
    used = []
    for name in TEXT_STYLES:
        family = theme.styles[name]["family"]
        if family not in used:
            used.append(family)
    faces = []
    for family_id in used:
        family = FONT_FAMILIES[family_id]
        payload = (fonts or {}).get(family_id)
        if not payload:
            theme.warnings.append(
                f"The font {family.label} could not be loaded, so a standard {family.category} font is used. "
                f"Tell your administrator."
            )
            continue
        encoded = base64.b64encode(payload).decode("ascii")
        faces.append(
            f'@font-face{{font-family:"{family.css_family}";src:url(data:font/woff2;base64,{encoded}) format("woff2");'
            f"font-weight:{family.weight_min} {family.weight_max};font-style:normal;font-display:block}}"
        )
    return "".join(faces)


def _text_styles(theme: ResolvedTheme) -> str:
    out = []
    for name in TEXT_STYLES:
        s = theme.styles[name]
        rule = (
            f"font-family:{font_stack(s['family'])};font-size:{s['size_pt']:g}pt;font-weight:{s['weight']};"
            f"line-height:{s['line_height']:g};color:{s['color_hex']};"
            f"text-transform:{'uppercase' if s['uppercase'] else 'none'};margin:0"
        )
        selectors = [f".ts-{name}"]
        if name in ("h1", "h2", "h3"):
            selectors.append(f".ft {name}")
        out.append(f"{','.join(selectors)}{{{rule}}}")
    return "".join(out)


def _css(theme: ResolvedTheme, fonts: dict[str, bytes], geometry: PageGeometry, page: dict) -> str:
    p = theme.palette
    body = theme.styles["p1"]
    row_gap = float(page.get("row_gap_mm") or 0)
    return (
        _font_faces(theme, fonts)
        + "*{box-sizing:border-box}"
        + f"html,body{{margin:0;padding:0;background:{p['page_background']};-webkit-print-color-adjust:exact;print-color-adjust:exact}}"
        + f"body{{font-family:{font_stack(body['family'])};font-size:{body['size_pt']:g}pt;color:{p['text']}}}"
        + f".sheet{{width:{_f(geometry.content_width_mm)};background:{p['page_background']}}}"
        + "@media screen{html{background:#E5E7EB}"
        + f".sheet{{width:{_f(geometry.width_mm)};min-height:{_f(geometry.height_mm)};margin:6mm auto;"
        + f"padding:{_f(geometry.top_mm)} {_f(geometry.right_mm)} {_f(geometry.bottom_mm)} {_f(geometry.left_mm)};"
        + "box-shadow:0 1px 4px rgba(0,0,0,.18)}}"
        + "@media print{.sheet{width:auto;margin:0;padding:0;box-shadow:none}}"
        + _text_styles(theme)
        # Rows: fixed rows are flex rows that move whole; a flowing row is a
        # plain block so Chromium can split it.
        + f".row,.crow{{display:flex;flex-wrap:nowrap;align-items:flex-start;margin:0 0 {_f(row_gap)} 0}}"
        + ".crow{margin:0 0 var(--ctr-gap) 0}.crow:last-child,.row:last-child{margin-bottom:0}"
        + ".row.is-flowing,.crow.is-flowing{display:block}"
        + ".is-fixed{break-inside:avoid;page-break-inside:avoid}"
        + ".blk{min-width:0;padding:2.5mm;-webkit-box-decoration-break:clone;box-decoration-break:clone}"
        + ".blk-container{padding:0}.blk-container>.blk-title{margin:0 0 1.5mm}"
        + ".blk-title{margin:-2.5mm -2.5mm 2mm;padding:1.4mm 2.5mm;background:var(--blk-head-bg);break-after:avoid;page-break-after:avoid}"
        + ".blk.has-fg,.blk.has-fg *{color:var(--blk-fg)!important}"
        + ".ctr-free{overflow:hidden}"
        # The header.
        + ".hdr{display:flex;align-items:center;gap:4mm}.hdr-slot{flex:1 1 0;min-width:0}"
        + ".hdr-middle{flex:2 1 0;text-align:center}.hdr-right{text-align:right}"
        + ".hdr-logo{display:inline-block;max-width:100%;object-fit:contain}.hdr-middle .hdr-logo{display:block;margin:0 auto 1.5mm}"
        + ".hdr-subtitle{margin-top:1mm}"
        + ".hdr-contacts{list-style:none;margin:2.5mm 0 0;padding:0;display:flex;flex-wrap:wrap;justify-content:center;gap:1mm 6mm}"
        # Free text.
        + ".ft p,.ft ul,.ft ol{margin:0 0 1.5mm}.ft ul,.ft ol{padding-left:5mm}.ft li{margin:0}"
        + ".ft h1,.ft h2,.ft h3{margin:2mm 0 1mm;break-after:avoid;page-break-after:avoid}"
        + ".ft :first-child{margin-top:0}"
        + f".ft a{{color:{p['accent']}}}"
        + ".ft-img{display:inline-block;max-width:100%;vertical-align:middle;break-inside:avoid;object-fit:contain}"
        + ".ft-img-s{max-height:20mm}.ft-img-m{max-height:40mm}.ft-img-l{max-height:70mm}"
        # The contacts table.
        + ".ct{width:100%;border-collapse:collapse}"
        + ".ct thead{display:table-header-group}"
        + ".ct tr{break-inside:avoid;page-break-inside:avoid}"
        + ".ct tbody.ct-keep{break-inside:avoid;page-break-inside:avoid}"
        + ".ct th{background:var(--blk-head-bg);text-align:left;padding:1mm 1.5mm}"
        + ".ct td{padding:0.8mm 1.5mm;border-bottom:0.2mm solid var(--blk-line);vertical-align:top}"
        + ".ct tr.ct-group td{padding-top:2mm;border-bottom:0.3mm solid var(--blk-line)}"
        + f".ct td.ct-hidden{{color:{p['muted']};font-style:italic}}"
        # C1: the call sheet's blocks.
        + ".ct td.ct-time{white-space:nowrap}"
        + f".ct-tbd,.kt-tbd,.sc-tbd{{color:{p['muted']}}}"
        + f".ct-via{{color:{p['muted']}}}"
        + f".ct-tentative{{font-style:italic;color:{p['muted']}}}"
        + ".kt,.em-numbers{width:100%;border-collapse:collapse}"
        + ".kt td,.em-numbers td{padding:0.6mm 1mm;border-bottom:0.2mm solid var(--blk-line)}"
        + ".kt td.kt-time,.em-numbers td.em-number{text-align:right;white-space:nowrap}"
        + ".sc,.cu{width:100%;border-collapse:collapse;table-layout:auto}"
        + ".sc thead,.cu thead{display:table-header-group}"
        + ".sc tr,.cu tr{break-inside:avoid;page-break-inside:avoid}"
        + ".sc th,.cu th{background:var(--blk-head-bg);text-align:left;padding:1mm 1.5mm}"
        + ".sc td,.cu td{padding:0.8mm 1.5mm;border-bottom:0.2mm solid var(--blk-line);vertical-align:top}"
        + ".sc td.sc-time{white-space:nowrap;width:14mm}"
        + ".lc{display:flex;gap:3mm;align-items:flex-start;padding:1.5mm 0;border-bottom:0.2mm solid var(--blk-line);break-inside:avoid;page-break-inside:avoid}"
        + ".lc:last-child{border-bottom:0}.lc-text{flex:1 1 auto;min-width:0;overflow-wrap:anywhere}"
        + ".lc-name{font-weight:600}"
        + f".lc-days,.lc-link{{color:{p['muted']}}}"
        + f".lc-link a{{color:{p['accent']}}}"
        + ".lc-qr{flex:0 0 22mm;width:22mm;height:22mm;image-rendering:pixelated}"
        + ".ht-guests{margin:1mm 0 0;padding-left:4mm}"
        + ".em-hospitals{margin-top:2mm}.em-head{font-weight:600;margin-bottom:1mm}"
        + ".em-hospital{padding:1mm 0;border-top:0.2mm solid var(--blk-line);break-inside:avoid}"
        + f".em-unverified{{font-weight:700;color:{p['primary']};text-transform:uppercase}}"
        + f".em-verified{{color:{p['muted']}}}"
        # C2: weather.
        + ".wx-place{font-weight:600;margin-bottom:1mm}"
        + ".wx{width:100%;border-collapse:collapse}"
        + ".wx+.wx{margin-top:1.5mm}"
        + ".wx th{background:var(--blk-head-bg);text-align:left;padding:0.8mm 1mm}"
        + ".wx td{padding:0.6mm 1mm;border-bottom:0.2mm solid var(--blk-line);vertical-align:top}"
        + ".wx td.wx-first{white-space:nowrap}"
        + f".wx-note,.wx-foot{{color:{p['muted']}}}"
        + ".wx-foot{margin-top:1mm;font-size:85%}"
        + ".screen-note{display:none}"
        + "@media screen{.screen-note{display:block;margin:0 0 3mm;padding:1mm 2mm;border:0.3mm dashed #9CA3AF;"
        + "color:#6B7280;font:600 8pt sans-serif;letter-spacing:0.08em;text-align:center}}"
    )


def footer_html(
    page: dict,
    theme: ResolvedTheme | None = None,
    *,
    note: str | None = None,
    page_words: tuple[str, str] = ("Page", "of"),
) -> str | None:
    """Gotenberg's footer page: "Page x of y", self-contained like the sheet.

    C1: `note` goes before the page numbers ("DRAFT", "Revision 2 · released
    …") and is printed even when the layout has no page numbers; `page_words`
    are the two words around the numbers, in the sheet's language."""
    numbers = bool(page.get("page_numbers"))
    if not numbers and not note:
        return None
    geometry = page_geometry(page)
    colour = (theme.palette["muted"] if theme else "#6B7280")
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><style>"
        f"html,body{{margin:0;padding:0;width:100%}}body{{font-family:sans-serif;font-size:7pt;color:{colour};"
        "-webkit-print-color-adjust:exact}"
        # Chromium lays the footer page out at the paper's full width, so
        # the page's side margins are repeated here as padding.
        f".f{{display:block;width:100%;box-sizing:border-box;padding:0 {_f(geometry.right_mm)} 0 {_f(geometry.left_mm)};"
        "text-align:right}"
        "</style></head><body><div class=\"f\">"
        + (escape(note) + (" · " if numbers else "") if note else "")
        + (
            f"{escape(page_words[0])} <span class=\"pageNumber\"></span> {escape(page_words[1])} "
            "<span class=\"totalPages\"></span>"
            if numbers
            else ""
        )
        + "</div></body></html>"
    )


def render_document(
    layout: dict,
    theme: dict | None,
    data: dict[str, dict] | None,
    assets: dict[str, Any] | None,
    fonts: dict[str, bytes] | None,
    *,
    footer_note: str | None = None,
    page_words: tuple[str, str] = ("Page", "of"),
    screen_note: str | None = None,
) -> Rendered:
    """The page, its footer page, its geometry and any warnings.

    C1: `footer_note` and `page_words` go to the footer page (`footer_html`);
    `screen_note` is a line at the top of the sheet that shows on screen only
    (the editor's "DRAFT"), never in print.

    Raises `LayoutRefused` for a layout that breaks a rule: a refused layout
    is never printed half-right.
    """
    layout = normalise_layout(layout)
    result = plan(layout)
    if not result.ok:
        raise LayoutRefused(result.messages())
    resolved = resolve_theme(theme)
    ctx = _Ctx(
        theme=resolved,
        assets=dict(assets or {}),
        data=dict(data or {}),
        widths=result.widths,
        flowing=result.flowing,
    )
    page = layout["page"]
    geometry = page_geometry(page)
    gap = float(page.get("column_gap_mm") or 0)
    rows = "".join(_row(ctx, row, gap, css_class="row") for row in layout["rows"])
    css = _css(resolved, fonts or {}, geometry, page)
    note = f'<div class="screen-note">{escape(screen_note)}</div>' if screen_note else ""
    html = (
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\"><title>FilmBill sheet</title>"
        f"<style>{css}</style></head><body><div class=\"sheet\">{note}{rows}</div></body></html>"
    )
    warnings = list(dict.fromkeys(resolved.warnings))
    footer = footer_html(page, resolved, note=footer_note, page_words=page_words)
    return Rendered(html=html, footer_html=footer, geometry=geometry, warnings=warnings)


def render(layout: dict, theme: dict | None, data: dict | None, assets: dict | None, fonts: dict | None) -> str:
    """The standalone HTML page. SCOPE §7.3's one renderer."""
    return render_document(layout, theme, data, assets, fonts).html
