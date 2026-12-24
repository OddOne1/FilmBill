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


def default_layout(doc_type: str) -> dict:
    """The built-in layout for `doc_type`. A fresh copy each call."""
    kinds = ("letterhead", *(_ORDER_BODY if doc_type == "purchase_order" else _BODY), "footer_columns")
    return copy.deepcopy(
        {
            "schema_version": SCHEMA_VERSION,
            "kind": KIND,
            "page": {"preset": DEFAULT_PRESET},
            "blocks": [
                # The totals stand apart from the items table (Mathias, 2026-12-23).
                {"id": f"d-{kind}", "type": kind, "settings": {"separate": True} if kind == "totals" else {}}
                for kind in kinds
            ],
        }
    )
