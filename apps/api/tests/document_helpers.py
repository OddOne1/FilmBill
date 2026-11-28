"""Shared helpers for the document engine's tests (D1).

`remote_references(html)` is the self-containment check. It reads the page
with a real HTML parser rather than grepping it, because base64 font and
image data legitimately contain `//` and could contain `http`, and because
the text of a title is never fetched by anybody — what matters is the MARKUP:
tags, attributes and CSS, which is where a renderer would fetch from.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

from apps.api.billing.documents import new_block

#: Tags that load something, or could make the page load something.
LOADING_TAGS = {"link", "script", "iframe", "object", "embed", "base", "frame", "frameset", "video", "audio", "source", "track", "portal"}
_DATA_URL = re.compile(r"url\(\s*(['\"]?)data:[^)]*\)", re.I)
_CSS_DANGER = re.compile(r"url\(|@import|https?:|file:|//", re.I)


class _Scan(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list[str] = []
        self.in_style = False

    def css(self, text: str, where: str) -> None:
        stripped = _DATA_URL.sub("", text)
        for match in _CSS_DANGER.finditer(stripped):
            self.found.append(f"{where}: {match.group(0)!r} near {stripped[max(0, match.start() - 30):match.end() + 30]!r}")

    def handle_starttag(self, tag, attrs):
        if tag in LOADING_TAGS:
            self.found.append(f"<{tag}>")
        if tag == "meta" and any(k == "http-equiv" for k, _ in attrs):
            self.found.append("<meta http-equiv>")
        if tag == "style":
            self.in_style = True
        for name, value in attrs:
            value = value or ""
            if tag == "a" and name == "href":
                # A link is navigation: nothing fetches it while printing
                # (D168). Its scheme is the sanitiser's business, tested there.
                continue
            if name in ("src", "srcset", "poster", "data", "action", "formaction", "background"):
                if not value.startswith("data:image/"):
                    self.found.append(f"<{tag} {name}={value[:60]!r}>")
                continue
            if name == "style":
                self.css(value, f"<{tag} style>")
                continue
            lowered = value.lower()
            if any(token in lowered for token in ("http:", "https:", "file:", "//")):
                self.found.append(f"<{tag} {name}={value[:60]!r}>")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            self.css(data, "<style>")


def remote_references(html: str) -> list[str]:
    """Every place in the markup that could make Chromium fetch something."""
    scan = _Scan()
    scan.feed(html)
    scan.close()
    return scan.found


def block(block_type: str, block_id: str, *, mode: str = "flow", **changes) -> dict:
    out = new_block(block_type, block_id, mode=mode)
    out.update(changes)
    return out


def layout(*rows: list[dict], page: dict | None = None) -> dict:
    return {"page": page or {}, "rows": [{"id": f"r{n + 1}", "blocks": list(r)} for n, r in enumerate(rows)]}


def full_row_page(content_width_mm: float, **extra) -> dict:
    """An A4 portrait page whose rows are `content_width_mm` wide."""
    side = (210.0 - content_width_mm) / 2
    page = {"margins_mm": {"top": 12, "right": side, "bottom": 14, "left": side}}
    page.update(extra)
    return page
