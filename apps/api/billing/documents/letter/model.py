"""The shape of a letter layout and the rules a saved one must keep.

A letter layout is JSON::

    {"schema_version": 1, "kind": "letter", "page": {"preset": "din5008_b"},
     "blocks": [{"id": "b1", "type": "letterhead", "settings": {}}, ...]}

The blocks are in print order; a block above or below the items table may
also carry a `place` on a grid (`grid.py`). `letterhead` is first and carries the
envelope window (the page preset decides where); the footer block is printed
by Gotenberg on every page, wherever it stands in the list.

**Locked blocks (D170).** What a document must carry by law cannot be
removed from a layout: `REQUIRED` names, per document type, the blocks that
must be present. The rule is checked on every save and again at finalize, so
a layout saved before a rule tightened cannot print an invalid invoice.
[Guessing] The invoice set follows what SCOPE §7.1b lists as required
additions and has not been reviewed by the Steuerberater (SCOPE §17).

Every message names whose problem it is and what to do (rule 17f).
"""

from __future__ import annotations

import uuid
from typing import Any

from . import grid

SCHEMA_VERSION = 1
KIND = "letter"

#: Envelope presets. Only DIN 5008 Form B exists: it is the window the quote
#: has always used (D229); the others (SCOPE §7.1) come with the designer.
PRESETS = ("din5008_b",)
DEFAULT_PRESET = "din5008_b"

DOC_TYPES = (
    "quote", "invoice", "credit_note", "purchase_order", "delivery_note", "equipment_list", "order_confirmation",
    "dunning_letter",
    "overtime_sheet",
    "letter",
)
#: Pages that state no money: no sum column, no totals.
UNPRICED = ("delivery_note", "equipment_list")
LANGUAGES = ("de", "en")

DOC_NAMES = {"quote": "quote", "invoice": "invoice", "credit_note": "credit note", "purchase_order": "purchase order",
             "delivery_note": "delivery note", "equipment_list": "equipment list",
             "order_confirmation": "order confirmation",
             "dunning_letter": "reminder letter", "overtime_sheet": "overtime sheet",
             "letter": "letter"}

#: Blocks a layout for this document type cannot do without.
REQUIRED: dict[str, tuple[str, ...]] = {
    "quote": ("letterhead", "document_title", "items_table", "totals"),
    "purchase_order": ("letterhead", "document_title", "items_table", "totals"),
    "delivery_note": ("letterhead", "document_title", "items_table"),
    "equipment_list": ("letterhead", "document_title", "items_table"),
    "order_confirmation": ("letterhead", "document_title", "items_table", "totals"),
    "dunning_letter": ("letterhead", "document_title", "items_table", "payment_block"),
    "overtime_sheet": ("letterhead", "document_title", "items_table", "totals"),
    "letter": ("letterhead", "document_title", "intro_text"),
    "invoice": (
        "letterhead", "document_title", "items_table", "totals", "legal_notes", "payment_block", "footer_columns",
    ),
    "credit_note": (
        "letterhead", "document_title", "correction_note", "items_table", "totals", "legal_notes", "footer_columns",
    ),
}

MAX_BLOCKS = 40

#: What can be set on a block. Left out, the title is 15 pt and centred, the
#: totals stand directly under the items table, the logo is scaled to fit and
#: every column shows. The standard page (`default.py`) sets the totals apart.
TITLE_SIZE_PT = (8, 36)
ALIGNMENTS = ("left", "center", "right")

#: How the logo fills its box of fixed size, and how much of the image can be
#: cut off per side, in percent (two opposite sides: 90 together). Left out:
#: scaled to fit, nothing cut off.
LOGO_FITS = ("contain", "stretch")
CROP_MAX = 90
CROP_KEYS = ("logo_crop_left", "logo_crop_top", "logo_crop_right", "logo_crop_bottom")

#: The item columns that can be hidden or reordered, in the standard page's
#: order. The name is always first and the sum always last.
ITEM_COLUMNS = ("description", "amount", "days", "price", "discount", "vat")

#: Columns a document prints even when the layout hides them: an invoice and a
#: credit note have to show how much, how long and at which VAT rate.
#: [Guessing] Not reviewed by the Steuerberater (SCOPE §17).
LOCKED_COLUMNS: dict[str, tuple[str, ...]] = {
    "quote": (),
    "purchase_order": ("amount", "price"),
    "delivery_note": ("amount",),
    "equipment_list": ("amount",),
    "order_confirmation": (),
    # Its table states one invoice, so none of the line columns exist.
    "dunning_letter": ITEM_COLUMNS,
    "overtime_sheet": ITEM_COLUMNS,
    "letter": ITEM_COLUMNS,
    "invoice": ("amount", "days", "vat"),
    "credit_note": ("amount", "days", "vat"),
}


def block_settings(block: dict) -> dict:
    """The settings of `block` that the renderer reads, and only valid ones.
    The letterhead (its logo), the title, the totals and the items table have some."""
    raw = block.get("settings")
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    if block.get("type") == "letterhead":
        if raw.get("logo_fit") == "stretch":
            out["logo_fit"] = "stretch"
        for key in CROP_KEYS:
            if type(raw.get(key)) is int and 1 <= raw[key] <= CROP_MAX:
                out[key] = raw[key]
        if raw.get("logo_asset_id"):
            try:
                out["logo_asset_id"] = str(uuid.UUID(str(raw["logo_asset_id"])))
            except ValueError:
                pass
    elif block.get("type") == "document_title":
        size = raw.get("size_pt")
        if type(size) is int and TITLE_SIZE_PT[0] <= size <= TITLE_SIZE_PT[1]:
            out["size_pt"] = size
        if raw.get("align") in ALIGNMENTS:
            out["align"] = raw["align"]
    elif block.get("type") == "totals" and raw.get("separate") is True:
        out["separate"] = True
    elif block.get("type") == "items_table":
        for key in ("column_order", "hidden_columns"):
            value = raw.get(key)
            if isinstance(value, list):
                known = [c for c in value if c in ITEM_COLUMNS]
                if known:
                    out[key] = list(dict.fromkeys(known))
    return out


def logo_asset_id(layout: dict) -> str | None:
    """The image this layout prints in the logo box instead of the main logo."""
    for block in layout.get("blocks") or []:
        found = block_settings(block).get("logo_asset_id")
        if found:
            return found
    return None


#: Columns a document of this type has nothing to put in.
ABSENT_COLUMNS: dict[str, tuple[str, ...]] = {
    "purchase_order": ("description", "days", "discount"),
    **{kind: ("days", "price", "discount", "vat") for kind in UNPRICED},
}


#: Blocks that would print nothing on a page of this type, so the designer does not offer them.
ABSENT_BLOCKS: dict[str, tuple[str, ...]] = {
    "order_confirmation": ("correction_note", "billing_line"),
    "dunning_letter": ("correction_note", "billing_line", "legal_notes"),
    "overtime_sheet": ("correction_note", "billing_line", "legal_notes", "payment_block"),
    "letter": ("correction_note", "billing_line", "items_table", "totals", "legal_notes", "payment_block"),
    "delivery_note": ("correction_note", "billing_line", "totals", "legal_notes", "payment_block", "custom_text"),
    "equipment_list": (
        "correction_note", "billing_line", "totals", "legal_notes", "payment_block", "custom_text", "signature",
    ),
}


def item_columns(settings: dict, doc_type: str) -> tuple[str, ...]:
    """The columns between name and sum that this document prints, in order.
    A column the saved order does not name keeps its standard place at the end."""
    order = list(dict.fromkeys([*settings.get("column_order", []), *ITEM_COLUMNS]))
    hidden = set(settings.get("hidden_columns", [])) - set(LOCKED_COLUMNS.get(doc_type, ()))
    absent = ABSENT_COLUMNS.get(doc_type, ())
    return tuple(c for c in order if c not in hidden and c not in absent)


def required_blocks(doc_type: str) -> tuple[str, ...]:
    return REQUIRED.get(doc_type, REQUIRED["quote"])


def layout_problems(layout: Any, doc_type: str | None, labels: dict[str, str]) -> list[str]:
    """Plain sentences for everything wrong with `layout`; empty when it is fine.

    `doc_type=None` checks only the layout's own shape (a layout is saved
    before it is assigned); with a type, the locked blocks are checked too.

    `labels` maps a block type to the name a person sees (the registry's
    labels), passed in so this module stays free of the blocks themselves."""
    if not isinstance(layout, dict):
        return ["The layout is not readable. Open it in the designer and save it again."]
    problems: list[str] = []
    if layout.get("kind") != KIND:
        problems.append("This layout is not a letter layout, so it cannot be used for a quote, invoice or credit note.")
    page = layout.get("page") if isinstance(layout.get("page"), dict) else {}
    if page.get("preset") not in PRESETS:
        problems.append("The layout's envelope window is not one FilmBill knows. Choose DIN 5008 Form B.")
    blocks = layout.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        return problems + ["The layout has no blocks. Add at least the letterhead and the items table."]
    if len(blocks) > MAX_BLOCKS:
        problems.append(f"The layout has more than {MAX_BLOCKS} blocks. Remove some.")
    seen: dict[str, int] = {}
    ids: set[str] = set()
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or block.get("type") not in labels:
            problems.append(f"Block {index + 1} is not a block FilmBill knows. Remove it.")
            continue
        kind = block["type"]
        name = labels[kind]
        if not block.get("id") or block["id"] in ids:
            problems.append(f"The {name} block has no unique id. Save the layout again in the designer.")
        ids.add(str(block.get("id")))
        seen[kind] = seen.get(kind, 0) + 1
        if seen[kind] == 2:
            problems.append(f"The layout has the {name} block twice. A letter has only one.")
        if not isinstance(block.get("settings", {}), dict):
            problems.append(f"The {name} block's settings are not readable. Reset the block.")
    first = blocks[0].get("type") if isinstance(blocks[0], dict) else None
    if first != "letterhead" and seen.get("letterhead"):
        problems.append("The letterhead has to be the first block, because it holds the address window.")
    problems.extend(grid.problems(blocks, labels))
    if doc_type is None:
        return problems
    doc = DOC_NAMES.get(doc_type, doc_type)
    for kind in required_blocks(doc_type):
        if not seen.get(kind):
            what = (
                "It prints something the law requires on an invoice or credit note, so it cannot be removed."
                if doc_type in ("invoice", "credit_note") and kind not in ("letterhead", "items_table", "totals", "document_title")
                else "The document cannot be printed without it."
            )
            problems.append(f"The layout for a {doc} is missing the {labels[kind]} block. {what}")
    return problems
