"""The shape of an email layout and the rules a saved one must keep (DD4).

An email layout is JSON::

    {"schema_version": 1, "kind": "email",
     "blocks": [{"id": "b1", "type": "logo", "settings": {}}, ...]}

The blocks are stacked in the order they are listed: no grid and no free
positions, because mail programs cannot keep them. `message` is what the
person wrote in the send window, so a layout without it would drop their
words; `footer` prints the company's legal details, which [Likely] an
Austrian company's business mail must carry (§ 14 UGB; not reviewed by the
Steuerberater). Both are required. One layout serves German and English, so a
block with its own words stores them once per language.

Every message names whose problem it is and what to do (rule 17f).
"""

from __future__ import annotations

import re
import uuid
from typing import Any

SCHEMA_VERSION = 1
KIND = "email"
#: The mails that can have a layout. A `reminder` is a payment reminder for an
#: invoice and `crew` is every mail that carries a person's crew link (asked,
#: reminded, booked, not needed); each shares one layout, its words differ already.
DOC_TYPES = ("quote", "invoice", "credit_note", "reminder", "call_sheet", "crew", "purchase_order",
             "order_confirmation", "delivery_note", "equipment_list", "letter")
#: A button address that stands for the link of the person the mail goes to.
PERSONAL_LINK = "{link}"
LANGUAGES = ("de", "en")

BLOCK_LABELS = {
    "logo": "Logo",
    "message": "Message",
    "summary": "Document summary",
    "button": "Button",
    "text": "Free text",
    "signature": "Signature",
    "image": "Picture",
    "divider": "Divider",
    "footer": "Company details",
}
BLOCK_TYPES = tuple(BLOCK_LABELS)
REQUIRED = ("message", "footer")
#: At most one of each of these in a mail.
SINGLE = ("logo", "message", "summary", "signature", "footer")
MAX_BLOCKS = 20

ALIGNMENTS = ("left", "center", "right")
BUTTON_COLOURS = ("accent", "primary")
#: Width in pixels of the 600 px mail: lowest and highest that can be chosen.
LOGO_WIDTH = (60, 320)
IMAGE_WIDTH = (60, 536)
DEFAULT_LOGO_WIDTH = 180
MAX_TEXT = 2000
MAX_LABEL = 80
MAX_URL = 500

_URL = re.compile(r"^(https?://[^\s<>\"']+|mailto:[^\s<>\"']+@[^\s<>\"']+)$", re.IGNORECASE)


def safe_url(value: Any) -> str:
    """`value` when it is a web or mail address a mail may link to, else ""."""
    url = str(value or "").strip()
    if url == PERSONAL_LINK:
        return url
    return url if len(url) <= MAX_URL and _URL.match(url) else ""


def _width(value: Any, bounds: tuple[int, int]) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return min(max(value, bounds[0]), bounds[1])


def _asset(value: Any) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError):
        return None


def block_settings(block: dict) -> dict:
    """Only the settings the renderer reads for this type of block."""
    kind = block.get("type")
    given = block.get("settings") if isinstance(block.get("settings"), dict) else {}
    out: dict[str, Any] = {}

    def align():
        if given.get("align") in ALIGNMENTS:
            out["align"] = given["align"]

    def words(key: str, limit: int):
        value = str(given.get(key) or "").replace("\r\n", "\n").strip()
        if value:
            out[key] = value[:limit]

    if kind == "logo" or kind == "image":
        align()
        width = _width(given.get("width"), LOGO_WIDTH if kind == "logo" else IMAGE_WIDTH)
        if width is not None:
            out["width"] = width
        if _asset(given.get("asset_id")):
            out["asset_id"] = _asset(given.get("asset_id"))
    elif kind == "button":
        align()
        for language in LANGUAGES:
            words(f"label_{language}", MAX_LABEL)
        url = str(given.get("url") or "").strip()
        if url:
            out["url"] = url[:MAX_URL]
        if given.get("colour") in BUTTON_COLOURS:
            out["colour"] = given["colour"]
    elif kind == "text":
        align()
        for language in LANGUAGES:
            words(f"text_{language}", MAX_TEXT)
    elif kind == "footer":
        if given.get("show_bank") is False:
            out["show_bank"] = False
    return out


def content(blocks: list) -> dict:
    """What is stored."""
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": KIND,
        "blocks": [
            {"id": str(b.get("id") or ""), "type": b.get("type"), "settings": block_settings(b)} for b in blocks or []
        ],
    }


def default_blocks() -> list[dict]:
    """What a new email layout starts with."""
    return [
        {"id": "logo", "type": "logo", "settings": {"align": "left", "width": DEFAULT_LOGO_WIDTH}},
        {"id": "message", "type": "message", "settings": {}},
        {"id": "summary", "type": "summary", "settings": {}},
        {"id": "footer", "type": "footer", "settings": {}},
    ]


def asset_ids(blocks: list) -> list[str]:
    """The uploaded pictures these blocks name, in order, each once."""
    seen: dict[str, None] = {}
    for block in blocks or []:
        if isinstance(block, dict) and block.get("type") in ("logo", "image"):
            value = _asset((block.get("settings") or {}).get("asset_id"))
            if value:
                seen[value] = None
    return list(seen)


def layout_problems(layout: Any) -> list[str]:
    """Plain sentences for everything wrong with `layout`; empty when it is fine."""
    if not isinstance(layout, dict) or layout.get("kind") != KIND:
        return ["This layout is not an email layout. Make a new email layout in Settings, Design."]
    blocks = layout.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        return ["The email layout has no blocks. Add at least the message and the company details."]
    problems: list[str] = []
    if len(blocks) > MAX_BLOCKS:
        problems.append(f"The email layout has more than {MAX_BLOCKS} blocks. Remove some.")
    seen: dict[str, int] = {}
    ids: set[str] = set()
    for index, block in enumerate(blocks):
        if not isinstance(block, dict) or block.get("type") not in BLOCK_LABELS:
            problems.append(f"Block {index + 1} is not a block FilmBill knows. Remove it.")
            continue
        kind = block["type"]
        name = BLOCK_LABELS[kind]
        if not block.get("id") or block["id"] in ids:
            problems.append(f"The {name} block has no unique id. Save the layout again in the designer.")
        ids.add(str(block.get("id")))
        seen[kind] = seen.get(kind, 0) + 1
        if seen[kind] == 2 and kind in SINGLE:
            problems.append(f"The email layout has the {name} block twice. A mail has only one.")
        settings = block.get("settings") or {}
        if kind == "button":
            if not (settings.get("label_de") or settings.get("label_en")):
                problems.append("The button has no label. Write what the button says.")
            if not safe_url(settings.get("url")):
                problems.append("The button has no web address. Enter one that starts with https:// or mailto:, or {link}.")
        elif kind == "text" and not (settings.get("text_de") or settings.get("text_en")):
            problems.append("A free text block is empty. Write its text or remove it.")
        elif kind == "image" and not settings.get("asset_id"):
            problems.append("A picture block has no picture. Choose one or remove the block.")
    if not seen.get("message"):
        problems.append("The email layout has no message block. Without it, what you write when sending would be left out.")
    if not seen.get("footer"):
        problems.append("The email layout has no company details. Add that block, because business mail must carry them.")
    return problems
