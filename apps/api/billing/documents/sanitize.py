"""The rich-text allow-list (D168). Security, not tidying.

Free text is typed or pasted by a person and then printed by a headless
Chromium that sits on a network with the API, Redis and the database. Any
URL it is allowed to fetch is a request made from inside that network — a
remote ``<img>`` is the classic way to make a renderer read a cloud metadata
address or an internal service. So the rule is an allow-list, and the only
image there is is our own asset reference:

* tags ``p br strong em u ul ol li h1 h2 h3 a``, and ``img`` ONLY as
  ``<img data-asset-id="…">`` — the server swaps that for a ``data:`` URI of
  an asset of the same company before rendering; every other ``img`` is
  removed, a ``data:`` one included (it would be an image nobody uploaded);
* ``a`` keeps ``href`` only for ``http``, ``https`` and ``mailto``, and gets
  ``rel="noopener noreferrer"``; a link is never fetched while printing;
* no ``style``, no ``class``, no event handlers; ``script`` and ``style``
  are removed WITH their content; ``iframe``, ``object``, ``link``, ``form``,
  ``svg`` and everything else not listed are removed (their text kept).

`nh3` (the Rust `ammonia` sanitiser) does the parsing. Parsing HTML with
regular expressions is how sanitisers get bypassed; the one regex below runs
on nh3's OUTPUT, which is well-formed and has every attribute double-quoted.
"""

from __future__ import annotations

import re

import nh3

from .model import UUID_TEXT

ALLOWED_TAGS = frozenset({"p", "br", "strong", "em", "u", "ul", "ol", "li", "h1", "h2", "h3", "a", "img"})
ALLOWED_ATTRIBUTES = {"a": {"href"}, "img": {"data-asset-id", "data-size"}}
URL_SCHEMES = frozenset({"http", "https", "mailto"})
#: Removed together with everything inside them.
REMOVED_WITH_CONTENT = frozenset({"script", "style", "template", "noscript", "title", "textarea", "xmp", "iframe", "object", "svg", "math"})

IMAGE_SIZES = ("s", "m", "l")
MAX_IMAGES = 12

_IMG = re.compile(r"<img\b([^>]*)>")
_ATTR = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)="([^"]*)"')
_LEGACY = ((re.compile(r"<(/?)b(?=[\s>/])", re.I), r"<\1strong"), (re.compile(r"<(/?)i(?=[\s>/])", re.I), r"<\1em"))


def _keep_image(match: re.Match) -> str:
    attrs = dict(_ATTR.findall(match.group(1)))
    asset_id = attrs.get("data-asset-id", "").lower()
    if not UUID_TEXT.match(asset_id):
        return ""
    size = attrs.get("data-size")
    size_attr = f' data-size="{size}"' if size in IMAGE_SIZES else ""
    return f'<img data-asset-id="{asset_id}"{size_attr}>'


def sanitize_rich_text(html: str | None) -> str:
    """The stored and rendered form of a free-text block's content."""
    if not html:
        return ""
    text = str(html)
    # Word and browsers paste <b>/<i>; keep their meaning rather than drop it.
    for pattern, replacement in _LEGACY:
        text = pattern.sub(replacement, text)
    cleaned = nh3.clean(
        text,
        tags=set(ALLOWED_TAGS),
        clean_content_tags=set(REMOVED_WITH_CONTENT),
        attributes={tag: set(names) for tag, names in ALLOWED_ATTRIBUTES.items()},
        url_schemes=set(URL_SCHEMES),
        link_rel="noopener noreferrer",
        strip_comments=True,
    )
    cleaned = _IMG.sub(_keep_image, cleaned)
    # Past the cap, later images are dropped rather than the whole text.
    count = 0

    def _cap(match: re.Match) -> str:
        nonlocal count
        count += 1
        return match.group(0) if count <= MAX_IMAGES else ""

    return _IMG.sub(_cap, cleaned)


def asset_ids_in(html: str | None) -> list[str]:
    """The asset ids a sanitised text refers to, in order, without repeats."""
    seen: list[str] = []
    for match in _IMG.finditer(html or ""):
        asset_id = dict(_ATTR.findall(match.group(1))).get("data-asset-id")
        if asset_id and asset_id not in seen:
            seen.append(asset_id)
    return seen


def resolve_images(html: str, assets: dict, on_missing) -> str:
    """Swap each asset reference for its `data:` URI; drop unknown ones.

    `assets` maps an asset id to an object with `data_uri` and `alt`; an id
    that is not in it (another company's, or removed) loses its image and
    `on_missing(asset_id)` is told.
    """
    from html import escape

    def _swap(match: re.Match) -> str:
        attrs = dict(_ATTR.findall(match.group(1)))
        asset_id = attrs.get("data-asset-id")
        asset = assets.get(asset_id) if asset_id else None
        if asset is None or not str(getattr(asset, "data_uri", "")).startswith("data:image/"):
            on_missing(asset_id)
            return ""
        size = attrs.get("data-size") if attrs.get("data-size") in IMAGE_SIZES else "m"
        return (
            f'<img class="ft-img ft-img-{size}" src="{escape(asset.data_uri, quote=True)}" '
            f'alt="{escape(getattr(asset, "alt", "") or "", quote=True)}">'
        )

    return _IMG.sub(_swap, html)
