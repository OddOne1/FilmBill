"""The default letter layouts, in code, one per document type.

They are the fixed template the quote has always used (D229, SCOPE §7.1b)
written as a layout: a company with no layout of its own gets exactly this
page. Changing the order of a list here changes every document that has not
been designed, so the golden pages in `tests/documents_golden` must change
with it, on purpose.
"""

from __future__ import annotations

import copy

from .model import DEFAULT_PRESET, KIND, SCHEMA_VERSION

_BODY = (
    "document_title", "correction_note", "billing_line", "intro_text", "items_table", "totals", "legal_notes",
    "payment_block", "closing_text", "signature",
)


#: A purchase order has nothing to correct or bill; the notes under the totals carry "net of VAT".
_ORDER_BODY = ("document_title", "intro_text", "items_table", "totals", "legal_notes", "payment_block", "closing_text")


#: A delivery note is signed by both sides; an equipment list is only a list.
_DELIVERY_BODY = ("document_title", "intro_text", "items_table", "closing_text", "signature")
_LIST_BODY = ("document_title", "intro_text", "items_table", "closing_text")
#: An order confirmation corrects nothing and bills nothing; both sides may sign it.
_CONFIRM_BODY = (
    "document_title", "intro_text", "items_table", "totals", "legal_notes", "payment_block", "closing_text", "signature",
)
_BODIES = {
    "purchase_order": _ORDER_BODY, "delivery_note": _DELIVERY_BODY, "equipment_list": _LIST_BODY,
    "order_confirmation": _CONFIRM_BODY,
    "overtime_sheet": ("document_title", "intro_text", "items_table", "totals", "closing_text", "signature"),
    "letter": ("document_title", "intro_text", "closing_text", "signature"),
    "dunning_letter": (
        "document_title", "intro_text", "items_table", "totals", "payment_block", "closing_text", "signature",
    ),
}


def _settings(doc_type: str, kind: str) -> dict:
    if kind == "totals":
        return {"separate": True}
    # A letter's subject line starts where its text does.
    if doc_type == "letter" and kind == "document_title":
        return {"align": "left", "size_pt": 12}
    return {}


def default_layout(doc_type: str) -> dict:
    """The built-in layout for `doc_type`. A fresh copy each call."""
    kinds = ("letterhead", *_BODIES.get(doc_type, _BODY), "footer_columns")
    return copy.deepcopy(
        {
            "schema_version": SCHEMA_VERSION,
            "kind": KIND,
            "page": {"preset": DEFAULT_PRESET},
            "blocks": [
                # The totals stand apart from the items table (Mathias, 2026-12-23).
                {"id": f"d-{kind}", "type": kind, "settings": _settings(doc_type, kind)}
                for kind in kinds
            ],
        }
    )
