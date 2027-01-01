"""The letter blocks: each prints one part of a quote, invoice or credit note.

Every block reads the document's snapshot (`print_data`) through a
`LetterContext` and returns an HTML fragment; none computes money (rule 2).
The markup is exactly what the fixed quote template printed before letter
mode existed (D229): `tests/test_letter_mode.py` pins the default layout to
the old pages byte for byte.

A block that has nothing to print returns "" — an invoice without a
correction has no correction block's text, a quote without a QR has no QR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from html import escape
from typing import Any, Callable, Optional

from ..quote import labels as L
from ..quote.render import (
    FORM_B,
    INFO_GAP_MM,
    INFO_ROW_MM,
    INFO_SENDER_MM,
    PAGE,
    QuoteAssets,
    _lines,
    _meta_rows,
    _mm,
    _qr_data_uri,
    _rows,
    _text,
    _totals,
)
from ..theme import ResolvedTheme
from .logo import cropped
from .model import UNPRICED, item_columns


@dataclass
class LetterContext:
    data: dict[str, Any]
    theme: ResolvedTheme
    assets: QuoteAssets
    lang: str
    kind: str
    billing: dict[str, Any]
    #: The settings of the block being printed (`model.block_settings`).
    settings: dict[str, Any] = field(default_factory=dict)
    #: The totals are set apart, so the items table closes with its own line.
    separate_totals: bool = False

    @classmethod
    def of(cls, data: dict[str, Any], theme: ResolvedTheme, assets: Optional[QuoteAssets]) -> "LetterContext":
        return cls(
            data=data,
            theme=theme,
            assets=assets or QuoteAssets(),
            lang=L.language_of(data.get("language")),
            kind=data.get("type") or "quote",
            billing=(data.get("totals") or {}).get("billing") or {},
        )

    @property
    def title(self) -> str:
        """The document's heading, also the HTML `<title>`: the kind of
        document and its number."""
        kind = self.kind if self.kind in ("quote", "invoice", "credit_note", "purchase_order", "order_confirmation", "overtime_sheet", *UNPRICED) else "quote"
        if self.kind == "letter":
            return self.data.get("subject") or ""
        if self.kind == "dunning_letter":
            word = L.label(f"reminder_title_{(self.data.get('reminder') or {}).get('level') or 1}", self.lang)
        else:
            word = L.label(kind, self.lang)
        if self.kind == "invoice" and self.billing.get("kind") in ("advance", "partial", "final"):
            word = L.label(self.billing["kind"], self.lang)
        return f"{word} {self.data['number']}" if self.data.get("number") else word


@dataclass(frozen=True)
class LetterBlock:
    type: str
    label: str
    #: `head` is the letterhead with the window, `body` flows, `footer` is
    #: printed by Gotenberg on every page.
    zone: str
    render: Callable[[LetterContext], str]


def _letterhead(ctx: LetterContext) -> str:
    data, lang = ctx.data, ctx.lang
    company = data.get("company") or {}
    recipient = data.get("recipient") or {}
    # The layout's own picture if it has one, else the company's logo.
    source = ctx.assets.layout_images.get(ctx.settings.get("logo_asset_id")) or ctx.assets.logo_data_uri
    logo = ""
    if source and source.startswith("data:image/"):
        stretch = ' style="object-fit:fill"' if ctx.settings.get("logo_fit") == "stretch" else ""
        logo = f'<img class="logo" src="{escape(cropped(source, ctx.settings), quote=True)}" alt=""{stretch}>'
    city = " ".join(x for x in (company.get("zip"), company.get("city")) if x)
    return_line = " · ".join(x for x in (company.get("name"), company.get("street"), city) if x)
    sender = _lines([company.get("street"), city, company.get("phone"), company.get("email")])
    meta = "".join(
        f"<tr><th>{escape(key)}</th><td>{escape(value)}</td></tr>" for key, value in _meta_rows(data, lang)
    )
    sender_block = (
        f'<div class="sender"><strong>{escape(company.get("name") or "")}</strong>'
        + (f"<br>{sender}" if sender else "")
        + "</div>"
    )
    if data.get("head_style") == "compact":
        # No envelope window: the addresses move up under the logo's height,
        # and everything flows, so a long address pushes the title down.
        return (
            '<div class="head compact">'
            + logo
            + sender_block
            + '<div class="cols">'
            + f'<div class="recipient">{_lines(recipient.get("lines") or [])}</div>'
            + f'<table class="meta"><tbody>{meta}</tbody></table>'
            + "</div></div>"
        )
    # The information block is placed absolutely, so it cannot push the title
    # down by itself: give the head the height the block needs. A document
    # with a due date, a quote reference, a service period, a contact and a
    # customer VAT ID has nine rows, which ran into the title (found by
    # rendering an invoice, I1).
    rows_count = len(_meta_rows(data, lang))
    info_bottom = (FORM_B["info_top"] - PAGE.top_mm) + INFO_SENDER_MM + rows_count * INFO_ROW_MM + INFO_GAP_MM
    base_height = FORM_B["address_top"] + FORM_B["address_height"] - PAGE.top_mm
    head_style = f' style="height:{_mm(info_bottom)}"' if info_bottom > base_height else ""
    return (
        f'<div class="head"{head_style}>'
        + logo
        + '<div class="address">'
        + f'<div class="return-line"><span>{escape(return_line)}</span></div>'
        + f'<div class="recipient">{_lines(recipient.get("lines") or [])}</div>'
        + "</div>"
        + '<div class="info">'
        + sender_block
        + f'<table class="meta"><tbody>{meta}</tbody></table>'
        + "</div></div>"
    )


def _document_title(ctx: LetterContext) -> str:
    subtitle = ctx.data.get("title") or ""
    settings = ctx.settings
    # The size is the heading's; the project name under it keeps its own and
    # follows the alignment.
    align = f"text-align:{settings['align']}" if "align" in settings else ""
    size = f"font-size:{settings['size_pt']}pt" if "size_pt" in settings else ""
    return f'<div class="title"{_style(size, align)}>{escape(ctx.title)}</div>' + (
        f'<div class="subtitle"{_style(align)}>{escape(subtitle)}</div>' if subtitle else ""
    )


def _style(*rules: str) -> str:
    """A `style` attribute for the rules that are set; nothing at all without
    any, so the standard page's markup stays byte for byte."""
    joined = ";".join(rule for rule in rules if rule)
    return f' style="{joined}"' if joined else ""


def _correction_note(ctx: LetterContext) -> str:
    corrects = ctx.data.get("corrects") or {}
    if ctx.kind != "credit_note" or not corrects.get("number"):
        return ""
    text = L.label("correction_line", ctx.lang, number=corrects["number"], date=L.fmt_date(corrects.get("date"), ctx.lang))
    out = f'<div class="correction"><strong>{escape(text)}</strong>'
    if corrects.get("reason"):
        out += f"<br>{_text(L.label('credit_reason', ctx.lang, reason=corrects['reason']))}"
    return out + "</div>"


def _billing_line(ctx: LetterContext) -> str:
    billing, lang, data = ctx.billing, ctx.lang, ctx.data
    quote_number = (data.get("quote_ref") or {}).get("number") or ""
    plan_line = ""
    if billing.get("kind") in ("advance", "partial") and billing.get("amount") is not None:
        plan_line = L.label(
            "billing_line_amount", lang, label=billing.get("label") or "",
            amount=L.fmt_money(billing["amount"], data.get("currency") or "EUR", lang), quote=quote_number,
        )
    elif billing.get("kind") in ("advance", "partial"):
        plan_line = L.label("billing_line_share", lang, label=billing.get("label") or "", share=L.fmt_number(billing.get("share") or "0", lang), quote=quote_number)
    elif billing.get("kind") == "final":
        plan_line = L.label("billing_line_final", lang, label=billing.get("label") or "", quote=quote_number)
    return f'<div class="block"><p><strong>{escape(plan_line)}</strong></p></div>' if plan_line else ""


def _intro_text(ctx: LetterContext) -> str:
    text = ctx.data.get("intro_text")
    return f'<div class="intro">{_text(text)}</div>' if text else ""


def _reminder_table(ctx: LetterContext) -> str:
    """A reminder letter's table: the one invoice, what has been settled and what is open."""
    lang, reminder = ctx.lang, ctx.data.get("reminder") or {}
    currency = ctx.data.get("currency") or "EUR"
    money = lambda v: L.fmt_money(v or "0", currency, lang)  # noqa: E731
    columns = "".join(
        f'<th class="{cls}">{escape(L.label(key, lang))}</th>'
        for key, cls in (
            ("col_invoice", ""), ("col_invoice_date", "num"), ("col_due_date", "num"),
            ("col_invoice_amount", "num"), ("col_settled", "num"), ("col_open", "num"),
        )
    )
    cells = "".join(
        f'<td class="{cls}">{escape(value)}</td>'
        for value, cls in (
            (str(ctx.data.get("number") or ""), "name"),
            (L.fmt_date(reminder.get("invoice_date"), lang), "num"),
            (L.fmt_date(reminder.get("due_date"), lang), "num"),
            (money(reminder.get("gross")), "num"),
            (money(reminder.get("settled")), "num"),
            (money(reminder.get("open")), "num"),
        )
    )
    closed = " closed" if ctx.separate_totals else ""
    return f'<table class="items{closed}"><thead><tr>{columns}</tr></thead><tbody><tr class="line">{cells}</tr></tbody></table>'


def _quantity(group: dict, lang: str) -> str:
    number = L.fmt_number(group["hours"], lang)
    if group.get("kind") != "day":
        return f"{number} h"
    return f'{number} {L.unit_label("day", Decimal(group["hours"]), lang)}'


def _overtime_table(ctx: LetterContext) -> str:
    """An overtime sheet's table: per person and surcharge the days, then what they come to."""
    lang, currency = ctx.lang, ctx.data.get("currency") or "EUR"
    money = lambda v: L.fmt_money(v or "0", currency, lang)  # noqa: E731
    groups = (ctx.data.get("overtime") or {}).get("groups") or []
    # A sheet with surcharges on normal hours cannot call that column "Overtime".
    surcharges = any(group.get("kind", "overtime") != "overtime" for group in groups)
    columns = "".join(
        f'<th class="{cls}">{escape(L.label(key, lang))}</th>'
        for key, cls in (
            ("col_date", ""), ("col_day_kind", ""), ("col_worked", "num"), ("col_hours" if surcharges else "col_overtime", "num"),
            ("col_surcharge", "num"), ("col_hourly", "num"), ("col_sum", "num"),
        )
    )
    rows = []
    for group in groups:
        what = L.label("ot_" + group.get("kind", "overtime"), lang) if surcharges else None
        who = " · ".join(part for part in (group.get("person"), group.get("role"), what) if part)
        rows.append(f'<tr class="group depth-0"><td class="name" colspan="7"><span class="gtitle">{escape(who)}</span></td></tr>')
        for day in group.get("days") or []:
            rows.append(
                f'<tr class="line depth-1"><td class="name">{escape(L.fmt_date(day["date"], lang))}</td>'
                f'<td>{escape(L.label("day_" + day["kind"], lang))}</td>'
                f'<td class="num">{escape(day["worked"])}</td><td class="num">{escape(day["overtime"])}</td>'
                '<td class="num"></td><td class="num"></td><td class="num"></td></tr>'
            )
        rows.append(
            f'<tr class="adjustment depth-1"><td class="name" colspan="3">{escape(L.label("subtotal", lang))}</td>'
            f'<td class="num">{escape(_quantity(group, lang))}</td>'
            f'<td class="num">{escape(L.fmt_percent(group["percent"], lang))}</td>'
            f'<td class="num">{money(group["price"])}</td><td class="num">{money(group["amount"])}</td></tr>'
        )
    closed = " closed" if ctx.separate_totals else ""
    return f'<table class="items{closed}"><thead><tr>{columns}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def _items_table(ctx: LetterContext) -> str:
    if ctx.kind == "dunning_letter":
        return _reminder_table(ctx)
    if ctx.kind == "overtime_sheet":
        return _overtime_table(ctx)
    lang = ctx.lang
    shown = item_columns(ctx.settings, ctx.kind)
    priced = ctx.kind not in UNPRICED
    # On a gear page the description column says on which days, or holds a note; never a serial number.
    headings = {"equipment_list": {"description": "col_dates"}, "delivery_note": {"description": "col_note"}}.get(ctx.kind, {})
    columns = "".join(
        f'<th class="{cls}">{escape(L.label(key, lang))}</th>'
        for key, cls in (
            ("col_name", ""),
            *((headings.get(c, f"col_{c}"), "" if c == "description" else "num") for c in shown),
            *((("col_sum", "num"),) if priced else ()),
        )
    )
    closed = " closed" if ctx.separate_totals else ""
    return f'<table class="items{closed}"><thead><tr>{columns}</tr></thead><tbody>{_rows(ctx.data, lang, shown, priced=priced)}</tbody></table>'


def _totals_block(ctx: LetterContext) -> str:
    if ctx.kind in UNPRICED:
        return ""
    if ctx.kind == "dunning_letter":
        amount = L.fmt_money((ctx.data.get("reminder") or {}).get("open") or "0", ctx.data.get("currency") or "EUR", ctx.lang)
        totals = (
            f'<table class="totals"><tbody><tr class="gross"><td>{escape(L.label("open_amount", ctx.lang))}</td>'
            f'<td class="amount">{amount}</td></tr></tbody></table>'
        )
    elif ctx.kind == "overtime_sheet":
        amount = L.fmt_money((ctx.data.get("overtime") or {}).get("total") or "0", ctx.data.get("currency") or "EUR", ctx.lang)
        totals = (
            f'<table class="totals"><tbody><tr class="gross"><td>{escape(L.label("net", ctx.lang))}</td>'
            f'<td class="amount">{amount}</td></tr></tbody></table>'
        )
    else:
        totals = _totals(ctx.data, ctx.lang)
    return f'<div class="apart">{totals}</div>' if ctx.separate_totals else totals


def _legal_notes(ctx: LetterContext) -> str:
    # The company's own note follows the notes the law requires, never replaces them.
    own = [ctx.data["notes_text"]] if ctx.data.get("notes_text") else []
    notes = "".join(f"<p>{_text(note)}</p>" for note in [*(ctx.data.get("legal_notes") or []), *own])
    return f'<div class="notes">{notes}</div>' if notes else ""


def _order_terms(ctx: LetterContext) -> str:
    """A purchase order's delivery, payment terms and note to the supplier."""
    parts = "".join(
        f"<h3>{escape(L.label(label, ctx.lang))}</h3><p>{_text(ctx.data[key])}</p>"
        for label, key in (("delivery", "delivery_note"), ("payment_terms", "payment_terms"), ("supplier_note", "supplier_note"))
        if ctx.data.get(key)
    )
    return f'<div class="block validity">{parts}</div>' if parts else ""


def _payment_block(ctx: LetterContext) -> str:
    data, lang, kind = ctx.data, ctx.lang, ctx.kind
    if kind == "purchase_order":
        return _order_terms(ctx)
    if kind in UNPRICED:
        return ""
    validity = (
        f"<p>{escape(L.label('validity', lang, date=L.fmt_date(data['valid_until'], lang)))}</p>"
        if data.get("valid_until") and kind == "quote"
        else ""
    )
    if kind == "dunning_letter":
        pay_by = L.fmt_date((data.get("reminder") or {}).get("pay_by"), lang)
        validity = f"<p>{escape(L.label('payment_due', lang, date=pay_by, number=data.get('number') or ''))}</p>"
    if kind == "invoice":
        # The payment request: the due date and the number to quote.
        due = L.fmt_date(data["due_date"], lang) if data.get("due_date") else ""
        if due and data.get("number"):
            validity = f"<p>{escape(L.label('payment_due', lang, date=due, number=data['number']))}</p>"
        elif due:
            validity = f"<p>{escape(L.label('payment_due_no_number', lang, date=due))}</p>"
        elif data.get("number"):
            validity = f"<p>{escape(L.label('payment_ref_only', lang, number=data['number']))}</p>"
    qr_html = ""
    if kind == "invoice" and data.get("payment_qr"):
        qr_html = (
            '<div class="payqr">'
            f'<img src="{_qr_data_uri(data["payment_qr"])}" alt="EPC QR">'
            f'<span>{escape(L.label("epc_caption", lang))}</span></div>'
        )
    payment = (
        f"<h3>{escape(L.label('payment_terms', lang))}</h3><p>{_text(data['payment_terms'])}</p>"
        if data.get("payment_terms")
        else ""
    )
    return f'<div class="block validity">{validity}{payment}{qr_html}</div>' if validity or payment or qr_html else ""


def _closing_text(ctx: LetterContext) -> str:
    text = ctx.data.get("closing_text")
    return f'<div class="block closing">{_text(text)}</div>' if text else ""


def _signature(ctx: LetterContext) -> str:
    text = ctx.data.get("signature")
    named = f'<div class="contact">{escape(text)}</div>' if text else ""
    if ctx.kind != "delivery_note":
        return named
    # Both sides sign on paper: who handed over and who took it.
    boxes = "".join(
        '<div style="flex:1;border-top:0.3mm solid;padding-top:1mm;font-size:8pt">'
        f"{escape(L.label(key, ctx.lang))}</div>"
        for key in ("handed_over", "received_by")
    )
    return named + f'<div style="display:flex;gap:14mm;margin-top:18mm;break-inside:avoid">{boxes}</div>'


def _custom_text(ctx: LetterContext) -> str:
    text = ctx.data.get("extra_text")
    return f'<div class="block own">{_text(text)}</div>' if text else ""


def _footer_marker(ctx: LetterContext) -> str:
    # Printed by Gotenberg's footer page on every page, not in the flow.
    return ""


def _blocks(*items: LetterBlock) -> dict[str, LetterBlock]:
    return {item.type: item for item in items}


#: The registry. Open: a later block (a free text, a line, a second image) is
#: one more entry and a `required` decision in `model.REQUIRED`.
BLOCKS: dict[str, LetterBlock] = _blocks(
    LetterBlock("letterhead", "Letterhead and address window", "head", _letterhead),
    LetterBlock("document_title", "Title", "body", _document_title),
    LetterBlock("correction_note", "Correction note", "body", _correction_note),
    LetterBlock("billing_line", "Billing line", "body", _billing_line),
    LetterBlock("intro_text", "Introduction", "body", _intro_text),
    LetterBlock("items_table", "Items table", "body", _items_table),
    LetterBlock("totals", "Totals", "body", _totals_block),
    LetterBlock("legal_notes", "Legal notes", "body", _legal_notes),
    LetterBlock("payment_block", "Payment information", "body", _payment_block),
    LetterBlock("closing_text", "Closing text", "body", _closing_text),
    LetterBlock("signature", "Signature", "body", _signature),
    LetterBlock("custom_text", "Own text", "body", _custom_text),
    LetterBlock("footer_columns", "Footer (company, legal, bank)", "footer", _footer_marker),
)

LABELS = {block.type: block.label for block in BLOCKS.values()}
