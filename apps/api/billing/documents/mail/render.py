"""An email layout turned into the mail that is sent (DD4).

Mail programs are not browsers: the page is a 600 px column built from tables
with every style written on the element, the theme's font is named first with
a web-safe one behind it, and pictures travel inside the message (`cid:`
references), so nothing is fetched from the internet and nothing is tracked.
The plain-text part is built from the same blocks.

Pure: no database, no storage. `inline_data=True` writes each picture into the
page as a `data:` URI for the designer's preview; the HTML is otherwise the
HTML that is sent.
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass, field
from html import escape
from typing import Optional

from PIL import Image

from ..fonts import DEFAULT_FONT, FONT_FAMILIES
from ..quote import labels as L
from ..quote.render import footer_columns
from ..theme import ResolvedTheme, resolve_theme
from .model import DEFAULT_LOGO_WIDTH, IMAGE_WIDTH, PERSONAL_LINK, safe_url

COLUMN_PX = 600
PADDING_PX = 32
#: A block that has no words in the language of the mail. Whole sentences, so
#: that the message catalogue can translate them.
_NO_WORDS = {
    ("button", "de"): "The button has no German label, so it is left out of German mails.",
    ("button", "en"): "The button has no English label, so it is left out of English mails.",
    ("text", "de"): "A free text block has no German text, so it is left out of German mails.",
    ("text", "en"): "A free text block has no English text, so it is left out of English mails.",
}
#: Gmail cuts off a message whose HTML is larger than this.
CLIP_BYTES = 102_000

_FALLBACK = {
    "sans": "Arial, Helvetica, sans-serif",
    "serif": "Georgia, 'Times New Roman', serif",
    "mono": "'Courier New', Courier, monospace",
}


@dataclass(frozen=True)
class Picture:
    """A picture the caller has loaded and checked belongs to this company."""

    data: bytes
    content_type: str
    alt: str = ""


@dataclass(frozen=True)
class InlineImage:
    """A picture that travels inside the message, referred to as `cid:…`."""

    cid: str
    data: bytes
    content_type: str


@dataclass
class RenderedMail:
    html: str
    text: str
    images: list[InlineImage] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _prepared(picture: Picture, width: int) -> tuple[bytes, str, int, int]:
    """`(bytes, type, shown width, shown height)`: at most `width` wide on the
    page, stored at up to twice that for sharp screens. WebP is rewritten as
    PNG, because Outlook does not show it."""
    with Image.open(io.BytesIO(picture.data)) as image:
        natural_w, natural_h = image.size
        shown_w = max(1, min(width, natural_w))
        shown_h = max(1, round(natural_h * shown_w / natural_w))
        store_w = min(natural_w, shown_w * 2)
        if store_w == natural_w and picture.content_type in ("image/png", "image/jpeg"):
            return picture.data, picture.content_type, shown_w, shown_h
        resized = image.resize((store_w, max(1, round(natural_h * store_w / natural_w))), Image.LANCZOS) \
            if store_w != natural_w else image.copy()
    out = io.BytesIO()
    if picture.content_type == "image/jpeg":
        resized.convert("RGB").save(out, format="JPEG", quality=88)
        return out.getvalue(), "image/jpeg", shown_w, shown_h
    resized.convert("RGBA").save(out, format="PNG")
    return out.getvalue(), "image/png", shown_w, shown_h


def _on(colour: str) -> str:
    """Black or white, whichever reads better on `colour`."""
    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return "#000000" if (r * 299 + g * 587 + b * 114) / 1000 > 150 else "#FFFFFF"


class _Mail:
    def __init__(self, theme: ResolvedTheme, data: dict, pictures: dict, inline_data: bool):
        self.theme = theme
        self.data = data
        self.lang = L.language_of(data.get("language"))
        self.pictures = pictures
        self.inline_data = inline_data
        self.images: dict[tuple[str, int], tuple[str, str, int, int]] = {}
        self.inline: list[InlineImage] = []
        self.warnings: list[str] = []
        self.rows: list[str] = []
        self.text: list[str] = []

    # ── styles ──────────────────────────────────────────────────────────

    def font(self, style: dict) -> str:
        family = FONT_FAMILIES.get(self.theme.fonts.get(style["font"])) or FONT_FAMILIES[DEFAULT_FONT]
        return f"'{family.label}', {_FALLBACK.get(family.category, _FALLBACK['sans'])}"

    def css(self, name: str, *, colour: Optional[str] = None, extra: str = "") -> str:
        style = self.theme.styles[name]
        # Screens need larger type than paper: 10 pt on a page is 14 px here.
        size = max(11, round(style["size_pt"] * 1.4))
        upper = "text-transform:uppercase;letter-spacing:0.04em;" if style.get("uppercase") else ""
        return (
            f"font-family:{self.font(style)};font-size:{size}px;line-height:{style['line_height']};"
            f"font-weight:{style['weight']};color:{colour or style.get('color_hex') or self.theme.palette['text']};"
            f"{upper}{extra}"
        )

    def paragraphs(self, text: str, name: str, align: str = "left") -> str:
        css = self.css(name, extra=f"margin:0 0 12px 0;text-align:{align};")
        parts = [p.strip("\n") for p in text.replace("\r\n", "\n").split("\n\n")]
        return "".join(f'<p style="{css}">{escape(p).replace(chr(10), "<br>")}</p>' for p in parts if p.strip())

    def row(self, inner: str, *, align: str = "left", pad: str = "8px") -> None:
        self.rows.append(
            f'<tr><td class="fb-pad" align="{align}" style="padding:{pad} {PADDING_PX}px;text-align:{align};">{inner}</td></tr>'
        )

    # ── blocks ──────────────────────────────────────────────────────────

    def picture(self, key: str, width: int, align: str) -> bool:
        picture = self.pictures.get(key)
        if picture is None:
            return False
        if (key, width) not in self.images:
            try:
                data, kind, shown_w, shown_h = _prepared(picture, width)
            except (OSError, ValueError, Image.DecompressionBombError):
                return False
            if self.inline_data:
                src = f"data:{kind};base64,{base64.b64encode(data).decode('ascii')}"
            else:
                cid = f"image{len(self.inline) + 1}@filmbill"
                self.inline.append(InlineImage(cid, data, kind))
                src = f"cid:{cid}"
            self.images[(key, width)] = (src, picture.alt, shown_w, shown_h)
        src, alt, shown_w, shown_h = self.images[(key, width)]
        margin = {"left": "0 auto 0 0", "center": "0 auto", "right": "0 0 0 auto"}[align]
        self.row(
            f'<img src="{src}" width="{shown_w}" height="{shown_h}" alt="{escape(alt, quote=True)}" '
            f'style="display:block;margin:{margin};border:0;max-width:100%;height:auto;">',
            align=align,
        )
        return True

    def logo(self, settings: dict) -> None:
        key = settings.get("asset_id") or "logo"
        if not self.picture(key, settings.get("width", DEFAULT_LOGO_WIDTH), settings.get("align", "left")):
            self.warnings.append(
                "Your company has no logo to show, so the mail goes without it. Upload one in Settings, Branding."
                if key == "logo"
                else "The logo picture of this email layout was removed. Choose another one."
            )

    def image(self, settings: dict) -> None:
        key = settings.get("asset_id")
        if not key or not self.picture(key, settings.get("width", IMAGE_WIDTH[1]), settings.get("align", "left")):
            self.warnings.append("A picture block has no picture, so nothing is shown there. Choose one.")

    def message(self, settings: dict) -> None:
        message = str(self.data.get("message") or "").strip()
        self.row(self.paragraphs(message, "p1"), pad="12px")
        self.text.append(message)

    def summary(self, settings: dict) -> None:
        """The box with the facts: a document's number, dates and amount, or
        what the caller hands over in `data["summary"]` (call sheet, crew)."""
        given = self.data.get("summary")
        if given is not None:
            self._facts(given["title"], list(given["rows"]), bold_last=False)
            return
        data, lang = self.data, self.lang
        kind = data.get("doc_type") or "quote"
        # A reminder is about an invoice, and shows what of it is still open.
        of_invoice = kind in ("invoice", "reminder")
        title = L.label("invoice" if of_invoice else kind, lang)
        if data.get("number"):
            title = f"{title} {data['number']}"
        rows: list[tuple[str, str]] = []
        if data.get("date"):
            rows.append((L.label("date", lang), L.fmt_date(data["date"], lang)))
        if kind == "quote" and data.get("valid_until"):
            rows.append((L.label("valid_until", lang), L.fmt_date(data["valid_until"], lang)))
        if of_invoice and data.get("due_date"):
            rows.append((L.label("due_date", lang), L.fmt_date(data["due_date"], lang)))
        if data.get("amount") is not None:
            amount = L.fmt_money(data["amount"], data.get("currency") or "EUR", lang)
            # An order with a line that names no tax code states its net only.
            suffix = "_net" if data.get("net_only") else ""
            rows.append((L.label(f"mail_amount_{kind}{suffix}", lang), amount))
        self._facts(title, rows, bold_last=data.get("amount") is not None)

    def _facts(self, title: str, rows: list[tuple[str, str]], *, bold_last: bool) -> None:
        cells = "".join(
            f'<tr><td style="{self.css("p2", extra="padding:3px 12px 3px 0;")}">{escape(name)}</td>'
            f'<td align="right" style="{self.css("p2", extra="padding:3px 0;text-align:right;")}">'
            f"{'<strong>' if bold_last and index == len(rows) - 1 else ''}{escape(value)}"
            f"{'</strong>' if bold_last and index == len(rows) - 1 else ''}</td></tr>"
            for index, (name, value) in enumerate(rows)
        )
        self.row(
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            f'style="border:1px solid {self.theme.palette["border"]};border-radius:6px;border-collapse:separate;">'
            f'<tr><td style="padding:14px 16px;">'
            f'<div style="{self.css("h2", extra="margin:0 0 8px 0;")}">{escape(title)}</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{cells}</table>'
            f"</td></tr></table>"
        )
        self.text.append("\n".join([title, *(f"{name}: {value}" for name, value in rows)]))

    def button(self, settings: dict) -> None:
        label = settings.get(f"label_{self.lang}") or ""
        url = safe_url(settings.get("url"))
        personal = url == PERSONAL_LINK
        if personal:
            url = safe_url(self.data.get("link"))
        if not label:
            self.warnings.append(_NO_WORDS[("button", self.lang)])
            return
        if not url:
            self.warnings.append(
                "This kind of email has no personal link, so the button with {link} is left out."
                if personal
                else "The button has no web address yet, so it is not shown."
            )
            return
        colour = self.theme.palette[settings.get("colour", "accent")]
        align = settings.get("align", "left")
        self.row(
            f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="{align}">'
            f'<tr><td bgcolor="{colour}" style="border-radius:6px;background:{colour};">'
            f'<a href="{escape(url, quote=True)}" style="'
            f'{self.css("p1", colour=_on(colour), extra="display:inline-block;padding:11px 22px;text-decoration:none;font-weight:700;")}">'
            f"{escape(label)}</a></td></tr></table>",
            align=align,
        )
        self.text.append(f"{label}: {url}")

    def free_text(self, settings: dict) -> None:
        text = settings.get(f"text_{self.lang}") or ""
        if not text:
            self.warnings.append(_NO_WORDS[("text", self.lang)])
            return
        for key, value in (self.data.get("values") or {}).items():
            text = text.replace("{" + key + "}", value or "")
        self.row(self.paragraphs(text, "p1", settings.get("align", "left")))
        self.text.append(text)

    def signature(self, settings: dict) -> None:
        company = self.data.get("company") or {}
        lines = [
            line for line in (
                self.data.get("sender_name"), company.get("name"), company.get("phone"),
                company.get("email"), company.get("website"),
            ) if line
        ]
        if not lines:
            return
        first, rest = lines[0], lines[1:]
        css = self.css("p2", extra="margin:0;")
        self.row(
            f'<p style="{css}"><strong>{escape(first)}</strong>'
            + "".join(f"<br>{escape(line)}" for line in rest)
            + "</p>"
        )
        self.text.append("\n".join(lines))

    def divider(self, settings: dict) -> None:
        self.row(
            f'<div style="border-top:1px solid {self.theme.palette["border"]};font-size:0;line-height:0;">&nbsp;</div>'
        )

    def footer(self, settings: dict) -> None:
        first, legal, bank = footer_columns(self.data.get("company") or {}, self.lang)
        # Bank details belong on mails about money; crew and call sheet mails leave them out.
        money = self.data.get("doc_type") not in (
            "call_sheet", "crew", "purchase_order", "delivery_note", "equipment_list", "letter",
        )
        groups = [group for group in (first, legal, bank if money and settings.get("show_bank", True) else []) if group]
        if not groups:
            return
        css = self.css("caption", extra="margin:0 0 6px 0;text-align:center;")
        inner = "".join(f'<p style="{css}">{" · ".join(escape(str(x)) for x in group)}</p>' for group in groups)
        self.row(
            f'<div style="border-top:1px solid {self.theme.palette["border"]};padding-top:12px;">{inner}</div>',
            align="center", pad="16px",
        )
        self.text.append("-- \n" + "\n".join(" · ".join(str(x) for x in group) for group in groups))


_RENDERERS = {
    "logo": _Mail.logo,
    "message": _Mail.message,
    "summary": _Mail.summary,
    "button": _Mail.button,
    "text": _Mail.free_text,
    "signature": _Mail.signature,
    "image": _Mail.image,
    "divider": _Mail.divider,
    "footer": _Mail.footer,
}


def render_mail(
    layout: dict, data: dict, theme: dict | None, pictures: dict[str, Picture], *, inline_data: bool = False
) -> RenderedMail:
    """The mail for `layout`. A block that cannot be shown is left out with a
    warning; refusing a layout is the save's job (`model.layout_problems`).

    `data` holds `language`, `doc_type`, `subject`, `message` (what the sender
    wrote), `number`, `date`, `due_date`, `valid_until`, `amount` (the stored
    gross, or what a reminder says is open; never computed here), `currency`, `company` (a `company_block`),
    `sender_name` and `values` (the words free texts may use in braces). Mails
    that are not about a document give `summary` (`title`, `rows`) instead, and
    `link` when the person has their own page."""
    resolved = resolve_theme(theme)
    mail = _Mail(resolved, data, pictures, inline_data)
    for block in layout.get("blocks") or []:
        renderer = _RENDERERS.get(block.get("type"))
        if renderer is not None:
            renderer(mail, block.get("settings") or {})
    outer = resolved.palette["header_background"]
    page = resolved.palette["page_background"]
    html = (
        f'<!doctype html><html lang="{mail.lang}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light">'
        f"<title>{escape(str(data.get('subject') or ''))}</title>"
        "<style>@media (max-width:620px){.fb-card{width:100%!important}"
        ".fb-pad{padding-left:16px!important;padding-right:16px!important}}</style></head>"
        f'<body style="margin:0;padding:0;background:{outer};">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{outer}">'
        '<tr><td align="center" style="padding:24px 8px;">'
        f'<table role="presentation" class="fb-card" width="{COLUMN_PX}" cellpadding="0" cellspacing="0" border="0" '
        f'bgcolor="{page}" style="width:{COLUMN_PX}px;max-width:100%;background:{page};border-radius:8px;">'
        '<tr><td style="font-size:0;line-height:0;height:16px;">&nbsp;</td></tr>'
        + "".join(mail.rows)
        + '<tr><td style="font-size:0;line-height:0;height:16px;">&nbsp;</td></tr>'
        "</table></td></tr></table></body></html>"
    )
    warnings = [*resolved.warnings, *mail.warnings]
    if len(html.encode("utf-8")) > CLIP_BYTES:
        warnings.append("This mail is so long that Gmail cuts off its end. Shorten the message or the free texts.")
    return RenderedMail(html=html, text="\n\n".join(mail.text) + "\n", images=mail.inline, warnings=list(dict.fromkeys(warnings)))
