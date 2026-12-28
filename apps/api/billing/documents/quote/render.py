"""The quote's fixed default layout (Q1): resolved data → one HTML page.

**One renderer** (D165): the preview iframe shows this string and the PDF is
this string sent to Gotenberg. Pure, like the rest of `billing/documents`:
the service resolves every value, the engine has already computed every
number, and this module only lays them out and formats them through
`labels.py`. It computes no money.

**Built on D1's pieces**, so the layout designer (P4, letter mode) can
replace this template later without touching the data: the theme's palette
and text styles (`resolve_theme`), the bundled fonts as ``@font-face`` data
URIs, the Branding logo as a ``data:`` URI, the footer page Gotenberg prints
on every page. Nothing in the output names a host (D168): a test runs D1's
self-containment check over it.

**The reference layout** (`docs/reference/invoice-layout-mathias-v1.png`,
SCOPE §7.1b): logo top right; recipient address block left, in the window of
a DIN 5008 Form B envelope; sender and document data right; a centred title;
the items table (name · description / serial · amount · days · price ·
discount · VAT · sum) with group rows bold and underlined and their sums;
totals (sum of positions · discount · net · VAT per rate · gross); the
validity and payment block; a three-column footer (company · legal · bank).

**DIN 5008 Form B** [Likely — measured from the Wikimedia Commons drawing
"DIN 5008 Form B.svg" (DIN 5008:2011), to be checked on a real print]: the
address field is 85 × 45 mm at 20 mm from the left and 45 mm from the top,
of which the top 17.7 mm is the additional-information zone (the return
line sits at its foot) and the address itself starts at 62.7 mm; the
information block is 75 mm wide at 125 mm from the left, 50 mm from the top;
the text runs from 25 mm to 190 mm (left margin 25, right 20).

**Page breaks** (D164): the table's header row repeats on every page
(``thead`` as a header group), a row never splits, and the fixed blocks —
the totals, the validity/payment block, the closing text — are
``break-inside: avoid``.

**Typed text** (intro, closing, payment terms, names) is escaped and printed
as typed with its line breaks; no markup a person types reaches the page.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from decimal import Decimal
from html import escape
from typing import Any, Optional

from ..fonts import FONT_FAMILIES, font_stack
from ..model import PageGeometry
from ..render import Rendered
from ..theme import ResolvedTheme, resolve_theme
from . import labels as L

#: The page box Gotenberg is given, in mm. Content coordinates below are
#: relative to the top-left of the content box (page − margins).
PAGE = PageGeometry(width_mm=210.0, height_mm=297.0, top_mm=10.0, right_mm=20.0, bottom_mm=30.0, left_mm=20.0)

#: DIN 5008 Form B, in mm from the PAGE's top-left corner (see docstring).
FORM_B = {
    "address_left": 20.0,
    "address_top": 45.0,
    "address_width": 85.0,
    "address_height": 45.0,
    "zone_height": 17.7,
    "info_left": 125.0,
    "info_top": 50.0,
    "info_width": 75.0,
    "text_left": 25.0,
}


#: What the information block (sender, then one row per fact) needs, in mm,
#: measured from a rendered page; used to give the letterhead its height.
INFO_SENDER_MM = 17.0
INFO_ROW_MM = 3.4
INFO_GAP_MM = 6.0


def _mm(value: float) -> str:
    return f"{value:.2f}mm"


def _text(value: Optional[str]) -> str:
    """Typed text, escaped, line breaks kept."""
    if not value:
        return ""
    return "<br>".join(escape(line) for line in str(value).strip().splitlines())


@dataclass(frozen=True)
class QuoteAssets:
    logo_data_uri: Optional[str] = None
    #: Pictures a layout uses instead of the logo, by asset id.
    layout_images: dict[str, str] = field(default_factory=dict)


def _font_faces(theme: ResolvedTheme, fonts: dict[str, bytes]) -> str:
    used: list[str] = []
    for style in theme.styles.values():
        if style["family"] not in used:
            used.append(style["family"])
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


def _css(theme: ResolvedTheme, fonts: dict[str, bytes]) -> str:
    p = theme.palette
    body = theme.styles["p2"]
    head = theme.styles["h1"]
    b = FORM_B
    content_w = PAGE.content_width_mm
    return (
        _font_faces(theme, fonts)
        + "*{box-sizing:border-box}"
        + "html,body{margin:0;padding:0;background:#FFFFFF;-webkit-print-color-adjust:exact;print-color-adjust:exact}"
        + f"body{{font-family:{font_stack(body['family'])};font-size:9pt;line-height:1.35;color:{p['text']}}}"
        + f".page{{width:{_mm(content_w)};position:relative}}"
        + "@media screen{html{background:#E5E7EB}"
        + f".page{{width:{_mm(PAGE.width_mm)};min-height:{_mm(PAGE.height_mm)};margin:6mm auto;background:#FFFFFF;"
        + f"padding:{_mm(PAGE.top_mm)} {_mm(PAGE.right_mm)} {_mm(PAGE.bottom_mm)} {_mm(PAGE.left_mm)};"
        + "box-shadow:0 1px 4px rgba(0,0,0,.18)}}"
        # The letterhead: a fixed-height box holding the absolutely placed
        # logo, address field and information block. Coordinates are page
        # coordinates minus the page margins.
        + f".head{{position:relative;height:{_mm(b['address_top'] + b['address_height'] - PAGE.top_mm)};"
        + "break-inside:avoid;page-break-inside:avoid}"
        + f".logo{{position:absolute;right:0;top:{_mm(2)};width:{_mm(60)};height:{_mm(25)};object-fit:contain;object-position:right top}}"
        + f".address{{position:absolute;left:{_mm(b['address_left'] - PAGE.left_mm)};top:{_mm(b['address_top'] - PAGE.top_mm)};"
        + f"width:{_mm(b['address_width'])};height:{_mm(b['address_height'])};"
        + f"padding-left:{_mm(b['text_left'] - b['address_left'])};overflow:hidden}}"
        + f".return-line{{height:{_mm(b['zone_height'])};display:flex;align-items:flex-end;font-size:6.5pt;"
        + f"color:{p['muted']};white-space:nowrap;overflow:hidden}}"
        + ".return-line span{border-bottom:0.2mm solid currentColor;padding-bottom:0.5mm}"
        + ".recipient{padding-top:1.5mm;font-size:10pt;line-height:1.3}"
        + f".info{{position:absolute;left:{_mm(b['info_left'] - PAGE.left_mm)};top:{_mm(b['info_top'] - PAGE.top_mm)};"
        # Form B's block is 75 mm wide; it is cut at the right text edge.
        + f"width:{_mm(min(b['info_width'], PAGE.width_mm - PAGE.right_mm - b['info_left']))}}}"
        + ".sender{margin-bottom:2.5mm;font-size:8pt;line-height:1.3}"
        + ".sender strong{font-size:8.5pt}"
        + ".meta{border-collapse:collapse;font-size:8pt;width:100%}"
        + f".meta th{{text-align:left;font-weight:400;color:{p['muted']};padding:0 2mm 0 0;white-space:nowrap;vertical-align:top}}"
        + ".meta td{padding:0;text-align:right;vertical-align:top}"
        # The body column starts at the DIN text edge (25 mm).
        + f".body{{padding-left:{_mm(b['text_left'] - PAGE.left_mm)}}}"
        + f".title{{text-align:center;margin:8mm 0 1mm;font-family:{font_stack(head['family'])};font-size:15pt;"
        + f"font-weight:700;color:{p['primary']}}}"
        + f".subtitle{{text-align:center;margin:0 0 5mm;color:{p['muted']};font-size:9pt}}"
        + ".intro{margin:0 0 5mm}"
        + ".correction{margin:0 0 4mm;font-size:9pt}"
        + ".items{width:100%;border-collapse:collapse;font-size:8.5pt}"
        + ".items thead{display:table-header-group}"
        + ".items tr{break-inside:avoid;page-break-inside:avoid}"
        + f".items th{{text-align:left;font-weight:600;font-size:7.5pt;text-transform:uppercase;letter-spacing:0.02em;"
        + f"padding:1.2mm 1mm;border-bottom:0.35mm solid {p['text']}}}"
        + f".items td{{padding:1mm;vertical-align:top;border-bottom:0.2mm solid {p['border']}}}"
        + ".items .num{text-align:right;white-space:nowrap}"
        + ".items tr.group td{padding-top:2.5mm;font-weight:700}"
        + ".items tr.group .gtitle{text-decoration:underline;font-size:9.5pt}"
        + ".items tr.group.depth-1 .gtitle{font-size:8.5pt}"
        + f".items .desc{{color:{p['muted']}}}"
        + ".items .serial{font-style:italic}"
        + ".items tr.line.depth-1 td.name{padding-left:3mm}"
        + ".items tr.line.depth-2 td.name{padding-left:6mm}"
        + ".items tr.adjustment td{font-style:italic}"
        + ".items tr.adjustment.depth-1 td.name{padding-left:3mm}"
        + ".totals{width:100%;border-collapse:collapse;margin-top:3mm;break-inside:avoid;page-break-inside:avoid}"
        + f".totals td{{padding:0.9mm 1mm;border-bottom:0.2mm solid {p['border']}}}"
        + ".totals td.amount{text-align:right;white-space:nowrap;width:35mm}"
        + f".totals tr.net td,.totals tr.gross td{{font-weight:700}}"
        + f".totals tr.gross td{{border-top:0.35mm solid {p['text']};border-bottom:0.6mm double {p['text']}}}"
        + ".notes{margin-top:3mm;font-size:8pt;break-inside:avoid;page-break-inside:avoid}"
        + ".block{margin-top:5mm;break-inside:avoid;page-break-inside:avoid}"
        + ".block h3{margin:0 0 1mm;font-size:9pt;font-weight:700}"
        + ".payqr{display:flex;align-items:center;gap:4mm;margin-top:4mm;break-inside:avoid}"
        + ".payqr img{flex:0 0 28mm;width:28mm;height:28mm;image-rendering:pixelated}"
        + ".payqr span{font-size:8pt;color:#555}"
        + ".contact{margin-top:6mm;break-inside:avoid;page-break-inside:avoid}"
        # The watermark: fixed, so Chromium repeats it on every printed page.
        + ".watermark{position:fixed;left:0;right:0;top:45%;text-align:center;transform:rotate(-35deg);"
        + "font-size:54pt;font-weight:800;color:rgba(220,38,38,0.13);letter-spacing:0.05em;pointer-events:none;"
        + "z-index:0;white-space:nowrap}"
    )


def _meta_rows(data: dict, lang: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    kind = data.get("type") or "quote"
    if data.get("number"):
        number = data["number"]
        if int(data.get("version") or 1) > 1:
            number = f"{number} · {L.label('version', lang, n=str(data['version']))}"
        number_key = {
            "invoice": "number_invoice", "credit_note": "number_credit_note", "purchase_order": "number_purchase_order",
            "delivery_note": "number_delivery_note", "order_confirmation": "number_order_confirmation",
            "dunning_letter": "number_invoice",
        }.get(kind, "number")
        rows.append((L.label(number_key, lang), number))
    if data.get("document_date"):
        rows.append((L.label("date", lang), L.fmt_date(data["document_date"], lang)))
    if data.get("valid_until") and kind == "quote":
        rows.append((L.label("valid_until", lang), L.fmt_date(data["valid_until"], lang)))
    if data.get("due_date") and kind == "invoice":
        rows.append((L.label("due_date", lang), L.fmt_date(data["due_date"], lang)))
    corrects = data.get("corrects") or {}
    if kind == "credit_note" and corrects.get("number"):
        rows.append((L.label("corrects", lang), str(corrects["number"])))
    quote_ref = data.get("quote_ref") or {}
    if kind in ("invoice", "order_confirmation") and quote_ref.get("number"):
        rows.append((L.label("quote_ref", lang), str(quote_ref["number"])))
    if kind == "overtime_sheet" and data.get("invoice_ref"):
        rows.append((L.label("col_invoice", lang), str(data["invoice_ref"])))
    period = data.get("service_period") or []
    if len(period) == 2 and period[0]:
        start, end = L.fmt_date(period[0], lang), L.fmt_date(period[1] or period[0], lang)
        rows.append((L.label("service_period", lang), start if start == end else f"{start} – {end}"))
    for key in ("customer_no", "project", "reference", "contact"):
        if data.get(key):
            rows.append((L.label(key, lang), str(data[key])))
    vat_id = (data.get("recipient") or {}).get("vat_id")
    if vat_id:
        # A purchase order's address window holds the supplier, not a customer.
        rows.append((L.label("supplier_vat_id" if kind == "purchase_order" else "vat_id", lang), str(vat_id)))
    return rows


def _discount(discount: Optional[dict], currency: str, lang: str) -> str:
    if not discount or not discount.get("value"):
        return ""
    if Decimal(str(discount["value"])) == 0:
        return ""
    if discount.get("mode") == "amount":
        return L.fmt_money(discount["value"], currency, lang)
    return L.fmt_percent(discount["value"], lang)


def _period(row: dict, lang: str) -> str:
    value = row.get("period_value")
    if value is None:
        return ""
    unit = row.get("period_unit") or "day"
    number = Decimal(str(value))
    text = L.fmt_number(number, lang)
    return text if unit == "day" else f"{text} {L.unit_label(unit, number, lang)}"


#: The items table between its name and its sum column, as the standard page has it.
ITEM_COLUMNS = ("description", "amount", "days", "price", "discount", "vat")


def _rows(data: dict, lang: str, columns: tuple[str, ...] = ITEM_COLUMNS, *, priced: bool = True) -> str:
    # The group and adjustment rows span everything but the sum.
    span = len(columns) + 1
    currency = data.get("currency") or "EUR"
    out = []
    for row in data.get("rows") or []:
        depth = int(row.get("depth") or 0)
        kind = row.get("type")
        if kind == "group" and not priced:
            out.append(
                f'<tr class="group depth-{depth}"><td class="name" colspan="{span}"><span class="gtitle">'
                f"{escape(row.get('title') or '')}</span></td></tr>"
            )
        elif kind == "group":
            description = f'<div class="desc">{_text(row.get("description"))}</div>' if row.get("description") else ""
            out.append(
                f'<tr class="group depth-{depth}"><td class="name" colspan="{span}"><span class="gtitle">'
                f"{escape(row.get('title') or '')}</span>{description}</td>"
                f'<td class="num">{L.fmt_money(row["sum"], currency, lang)}</td></tr>'
            )
        elif kind == "adjustment":
            out.append(
                f'<tr class="adjustment depth-{depth}"><td class="name" colspan="{span}">{escape(row.get("label") or "")}</td>'
                f'<td class="num">{L.fmt_money(row["amount"], currency, lang)}</td></tr>'
            )
        elif kind == "group_row":
            cells = {
                "description": f'<td class="desc">{_text(row.get("description"))}</td>',
                "amount": f'<td class="num">{L.fmt_number(row["quantity"], lang)}</td>',
                "days": f'<td class="num">{_period(row, lang)}</td>',
                "price": f'<td class="num">{L.fmt_money(row["price"], currency, lang)}</td>',
                "discount": '<td class="num"></td>',
                "vat": f'<td class="num">{L.fmt_percent(row["vat_rate"], lang) if row.get("vat_rate") is not None else ""}</td>',
            }
            out.append(
                f'<tr class="line depth-{depth}"><td class="name"><strong>{escape(row.get("title") or "")}</strong></td>'
                + "".join(cells[c] for c in columns)
                + f'<td class="num">{L.fmt_money(row["sum"], currency, lang)}</td></tr>'
            )
        else:
            parts = []
            if row.get("description"):
                parts.append(f'<div class="desc">{_text(row["description"])}</div>')
            if row.get("serial"):
                parts.append(f'<div class="serial">{_text(row["serial"])}</div>')
            factor = row.get("factor")
            factor_note = ""
            if factor is not None and Decimal(str(factor)) != 1:
                factor_note = f'<div class="desc">{escape(L.label("factor", lang, f=L.fmt_number(factor, lang)))}</div>'
                parts.append(factor_note)
            discount = _discount(row.get("discount"), currency, lang)
            # With the price printed, a factor or discount whose column is
            # hidden goes under the name, so the sum can still be followed.
            under_name = ""
            if "price" in columns:
                if "description" not in columns:
                    under_name += factor_note
                if "discount" not in columns and discount:
                    under_name += f'<div class="desc">{escape(L.label("col_discount", lang))} {discount}</div>'
            cells = {
                "description": f'<td>{"".join(parts)}</td>',
                # A purchase order line carries its own unit ("3 pcs"); a quote's unit is the period's.
                "amount": '<td class="num">'
                + " ".join(x for x in (L.fmt_number(row["quantity"], lang), escape(str(row.get("order_unit") or ""))) if x)
                + "</td>",
                "days": f'<td class="num">{_period(row, lang)}</td>',
                "price": f'<td class="num">{L.fmt_money(row["unit_price"], currency, lang)}</td>' if priced else "",
                "discount": f'<td class="num">{discount}</td>',
                "vat": f'<td class="num">{L.fmt_percent(row["vat_rate"], lang) if row.get("vat_rate") is not None else ""}</td>',
            }
            out.append(
                f'<tr class="line depth-{depth}"><td class="name">{escape(row.get("name") or "")}{under_name}</td>'
                + "".join(cells[c] for c in columns)
                + (f'<td class="num">{L.fmt_money(row["sum"], currency, lang)}</td></tr>' if priced else "</tr>")
            )
    return "".join(out)


def _negated(value: str) -> str:
    """`123.40` → `-123.40`; zero stays `0.00`. A deduction is printed as a minus."""
    from decimal import Decimal

    number = Decimal(value)
    return format(-number if number != 0 else abs(number), "f")


def _total_rows(totals: dict, lang: str, money, *, positions: bool = True) -> list[str]:
    """The rows of one totals table: positions and adjustments (when asked
    for), net, VAT per rate, gross."""
    rows = []
    if positions:
        rows.append(f'<tr class="positions"><td>{L.label("sum_positions", lang)}</td><td class="amount">{money(totals["sum_positions"])}</td></tr>')
        for adjustment in totals.get("adjustments") or []:
            rows.append(
                f'<tr class="adjustment"><td>{escape(adjustment["label"])}</td>'
                f'<td class="amount">{money(adjustment["amount"])}</td></tr>'
            )
    rows.append(f'<tr class="net"><td>{L.label("net", lang)}</td><td class="amount">{money(totals["net"])}</td></tr>')
    for vat in totals.get("vat") or []:
        text = L.label("vat_line", lang, rate=L.fmt_percent(vat["rate"], lang) if vat.get("rate") is not None else "", base=money(vat["net"]))
        rows.append(f'<tr class="vat"><td>{escape(text)}</td><td class="amount">{money(vat["vat"])}</td></tr>')
    # A purchase order without tax codes states the net only; the note under it says so.
    if totals.get("gross") is not None:
        rows.append(f'<tr class="gross"><td>{L.label("gross", lang)}</td><td class="amount">{money(totals["gross"])}</td></tr>')
    return rows


def _totals(data: dict, lang: str) -> str:
    totals = data.get("totals") or {}
    currency = data.get("currency") or "EUR"
    money = lambda v: L.fmt_money(v, currency, lang)  # noqa: E731
    billing = totals.get("billing")
    if not billing:
        # An order has no adjustments, so "sum of positions" would repeat the net.
        rows = _total_rows(totals, lang, money, positions=data.get("type") != "purchase_order")
        return f'<table class="totals"><tbody>{"".join(rows)}</tbody></table>'
    # P3: an invoice of a billing plan prints the whole service first, then
    # what THIS document bills — a share, or the balance after the earlier
    # invoices — so the customer can see both and how they relate.
    service = totals.get("service_total") or totals
    out = [
        f'<div class="block"><h3>{escape(L.label("service_total", lang))}</h3></div>',
        f'<table class="totals"><tbody>{"".join(_total_rows(service, lang, money))}</tbody></table>',
    ]
    if billing.get("deductions"):
        head = (
            f'<tr><th>{escape(L.label("col_invoice", lang))}</th><th class="num">{escape(L.label("col_net", lang))}</th>'
            f'<th class="num">{escape(L.label("col_vat_amount", lang))}</th><th class="num">{escape(L.label("col_gross", lang))}</th></tr>'
        )
        body = []
        for deduction in billing["deductions"]:
            when = L.label("dated", lang, date=L.fmt_date(deduction["date"], lang)) if deduction.get("date") else ""
            for row in deduction.get("rows") or []:
                rate = f" ({L.fmt_percent(row['rate'], lang)})" if row.get("rate") is not None else ""
                body.append(
                    f'<tr><td>{escape((deduction.get("number") or "") + " " + when)}{escape(rate)}</td>'
                    f'<td class="amount">{money(_negated(row["net"]))}</td>'
                    f'<td class="amount">{money(_negated(row["vat"]))}</td>'
                    f'<td class="amount">{money(_negated(row["gross"]))}</td></tr>'
                )
        out.append(f'<div class="block"><h3>{escape(L.label("less_previous", lang))}</h3></div>')
        out.append(f'<table class="totals deductions"><thead>{head}</thead><tbody>{"".join(body)}</tbody></table>')
        caption = L.label("balance_due", lang)
    elif data.get("type") == "credit_note":
        caption = L.label("this_credit_note", lang)
    elif billing.get("amount") is not None:
        caption = L.label("this_invoice_amount", lang, amount=money(billing["amount"]))
    else:
        caption = L.label("this_invoice", lang, share=L.fmt_number(billing.get("share") or "0", lang))
    out.append(f'<div class="block"><h3>{escape(caption)}</h3></div>')
    out.append(f'<table class="totals"><tbody>{"".join(_total_rows(totals, lang, money, positions=False))}</tbody></table>')
    return "".join(out)


def _qr_data_uri(payload: str) -> str:
    """The payment code as a PNG data URI: nothing remote, nothing to fetch (D168)."""
    import base64
    import io

    import qrcode
    from qrcode.constants import ERROR_CORRECT_M

    code = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=6, border=2)
    code.add_data(payload)
    code.make(fit=True)
    buffer = io.BytesIO()
    code.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _lines(lines: list[Optional[str]]) -> str:
    return "<br>".join(escape(str(line)) for line in lines if line)


def footer_columns(company: dict, lang: str) -> tuple[list[str], list[str], list[str]]:
    """The footer's three columns. A missing field is left out, never "None"."""
    c = company or {}
    city = " ".join(x for x in (c.get("zip"), c.get("city")) if x)
    first = [c.get("name"), c.get("street"), city, c.get("phone"), c.get("email"), c.get("website")]
    legal = []
    if c.get("legal_form") and c.get("name") and c["legal_form"] not in c["name"]:
        legal.append(c["legal_form"])
    if c.get("vat_id"):
        legal.append(f"{L.label('vat_id_own', lang)}: {c['vat_id']}")
    if c.get("tax_number"):
        legal.append(f"{L.label('tax_number', lang)}: {c['tax_number']}")
    if c.get("register_number"):
        legal.append(f"{L.label('register', lang)}: {c['register_number']}")
    if c.get("register_court"):
        legal.append(f"{L.label('court', lang)}: {c['register_court']}")
    if c.get("managing_directors"):
        legal.append(f"{L.label('directors', lang)}: {c['managing_directors']}")
    bank = []
    account = c.get("bank") or {}
    if account.get("iban"):
        bank = [account.get("bank_name"), f"{L.label('iban', lang)}: {account['iban']}"]
        if account.get("bic"):
            bank.append(f"{L.label('bic', lang)}: {account['bic']}")
    return [x for x in first if x], [x for x in legal if x], [x for x in bank if x]


def footer_html(data: dict, theme: ResolvedTheme) -> str:
    """Gotenberg's footer page: the three columns and "Seite x von y"."""
    lang = L.language_of(data.get("language"))
    company, legal, bank = footer_columns(data.get("company") or {}, lang)
    note = f"{escape(L.label('draft', lang))} · " if data.get("draft") else ""
    col = lambda rows, align: f'<div class="c" style="text-align:{align}">{_lines(rows)}</div>'  # noqa: E731
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><style>"
        f"html,body{{margin:0;padding:0;width:100%}}body{{font-family:sans-serif;font-size:6.5pt;line-height:1.3;"
        f"color:{theme.palette['muted']};-webkit-print-color-adjust:exact}}"
        f".f{{width:100%;box-sizing:border-box;padding:0 {_mm(PAGE.right_mm)} 0 {_mm(FORM_B['text_left'])}}}"
        f".cols{{display:flex;justify-content:space-between;gap:4mm;border-top:0.2mm solid {theme.palette['border']};padding-top:1.5mm}}"
        ".c{flex:1 1 0}.p{text-align:right;margin-top:1mm}"
        "</style></head><body><div class=\"f\"><div class=\"cols\">"
        + col(company, "left")
        + col(legal, "center")
        + col(bank, "right")
        + "</div><div class=\"p\">"
        + note
        + f"{escape(L.label('page', lang))} <span class=\"pageNumber\"></span> {escape(L.label('of', lang))} "
        "<span class=\"totalPages\"></span></div></div></body></html>"
    )


def footer_on_page(data: dict, theme: ResolvedTheme) -> str:
    """The footer's three columns at the bottom of the on-screen page.

    Only for a preview: in the PDF, Gotenberg prints `footer_html` on every
    page, so the on-screen page would otherwise show no footer at all."""
    columns = footer_columns(data.get("company") or {}, L.language_of(data.get("language")))
    cells = "".join(
        f'<div style="flex:1 1 0;text-align:{align}">{_lines(rows)}</div>'
        for rows, align in zip(columns, ("left", "center", "right"))
    )
    return (
        f'<div class="screen-footer" style="position:absolute;left:{_mm(FORM_B["text_left"])};'
        f'right:{_mm(PAGE.right_mm)};bottom:5mm;display:flex;justify-content:space-between;gap:4mm;'
        f'border-top:0.2mm solid {theme.palette["border"]};padding-top:1.5mm;font-family:sans-serif;'
        f'font-size:6.5pt;line-height:1.3;color:{theme.palette["muted"]}">{cells}</div>'
    )


def render_quote(
    data: dict[str, Any],
    theme: dict | None,
    fonts: dict[str, bytes] | None,
    assets: QuoteAssets | None = None,
    layout: dict | None = None,
) -> Rendered:
    """The page of a quote, invoice or credit note, its footer page and its
    geometry. Computes nothing.

    DD1: this is now letter mode. Without a `layout` the built-in default for
    the document's type is used, which prints the page this module's
    template always printed (pinned byte for byte by the golden pages in
    `tests/documents_golden`); a company's own layout comes in as `layout`."""
    from ..letter import default_layout, render_letter

    kind = data.get("type") or "quote"
    return render_letter(layout or default_layout(kind), data, theme, fonts, assets)
