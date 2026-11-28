"""Themes: named colours, two font roles and seven named text styles (D166).

A block never carries a raw size or a font. It names a text style (``h1`` …
``caption``) and the theme decides what that style is; a block may override
exactly four colours (outline, background, header background, font colour)
and nothing else. Otherwise every sheet becomes a pile of one-off exceptions
that no theme change can reach.

**Never a blank page.** Anything the theme cannot resolve — a colour token it
does not have, a font that is not bundled, a style name nobody defined —
falls back to something sensible and is REPORTED as a warning sentence, so a
typo in a theme makes a slightly wrong sheet, never an empty one.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .fonts import DEFAULT_FONT, FONT_FAMILIES
from .model import HEX_COLOUR

PALETTE_TOKENS: tuple[str, ...] = (
    "primary",
    "accent",
    "text",
    "muted",
    "border",
    "header_background",
    "header_text",
    "page_background",
)
PALETTE_LABELS = {
    "primary": "Primary",
    "accent": "Accent",
    "text": "Text",
    "muted": "Muted",
    "border": "Border",
    "header_background": "Header background",
    "header_text": "Header text",
    "page_background": "Page background",
}

FONT_ROLES = ("heading", "body")
TEXT_STYLES: tuple[str, ...] = ("h1", "h2", "h3", "p1", "p2", "p3", "caption")
TEXT_STYLE_LABELS = {
    "h1": "H1",
    "h2": "H2",
    "h3": "H3",
    "p1": "P1",
    "p2": "P2",
    "p3": "P3",
    "caption": "Caption",
}

DEFAULT_PALETTE: dict[str, str] = {
    "primary": "#111827",
    "accent": "#2563EB",
    "text": "#111827",
    "muted": "#6B7280",
    "border": "#D1D5DB",
    "header_background": "#F3F4F6",
    "header_text": "#111827",
    "page_background": "#FFFFFF",
}

DEFAULT_FONTS: dict[str, str] = {"heading": DEFAULT_FONT, "body": DEFAULT_FONT}


def _style(font: str, size: float, weight: int, line: float, colour: str, upper: bool = False) -> dict:
    return {
        "font": font,
        "size_pt": size,
        "weight": weight,
        "line_height": line,
        "color": colour,
        "uppercase": upper,
    }


DEFAULT_TEXT_STYLES: dict[str, dict] = {
    "h1": _style("heading", 18, 700, 1.2, "primary"),
    "h2": _style("heading", 13, 700, 1.25, "primary"),
    "h3": _style("heading", 10, 700, 1.3, "header_text", upper=True),
    "p1": _style("body", 10, 400, 1.4, "text"),
    "p2": _style("body", 9, 400, 1.35, "text"),
    "p3": _style("body", 8, 600, 1.3, "header_text", upper=True),
    "caption": _style("body", 7, 400, 1.3, "muted"),
}

SIZE_RANGE = (5.0, 48.0)
LINE_HEIGHT_RANGE = (0.8, 3.0)
WEIGHTS = (100, 200, 300, 400, 500, 600, 700, 800, 900)


def default_theme() -> dict:
    return {
        "palette": dict(DEFAULT_PALETTE),
        "fonts": dict(DEFAULT_FONTS),
        "text_styles": copy.deepcopy(DEFAULT_TEXT_STYLES),
    }


@dataclass
class ResolvedTheme:
    palette: dict[str, str]
    fonts: dict[str, str]
    styles: dict[str, dict]
    warnings: list[str] = field(default_factory=list)

    def colour(self, value: Any, *, what: str, fallback: str | None = "text") -> str | None:
        """A hex for a palette token or a hex; `fallback`'s colour (reported)
        for anything else. `None`/empty means "no override" and is silent."""
        if value is None or value == "":
            return None
        if isinstance(value, str) and HEX_COLOUR.match(value):
            return value.upper()
        if isinstance(value, str) and value in self.palette:
            return self.palette[value]
        if fallback is None:
            self.warnings.append(
                f"{what} uses the colour “{value}”, which this theme does not have. "
                f"It is shown without that colour; pick one from the theme."
            )
            return None
        self.warnings.append(
            f"{what} uses the colour “{value}”, which this theme does not have. "
            f"It is shown in {PALETTE_LABELS[fallback]} instead; pick one from the theme."
        )
        return self.palette[fallback]

    def style(self, name: Any, *, what: str, fallback: str = "p1") -> tuple[str, dict]:
        """`(style name, style)`; the fallback style (reported) for an unknown name."""
        if isinstance(name, str) and name in self.styles:
            return name, self.styles[name]
        self.warnings.append(
            f"{what} uses the text style “{name}”, which does not exist. "
            f"It is shown as {TEXT_STYLE_LABELS[fallback]}; pick H1–H3, P1–P3 or Caption."
        )
        return fallback, self.styles[fallback]


def _num(value: Any, default: float, low: float, high: float) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number < low or number > high:  # NaN or out of range
        return None
    return number


def resolve_theme(theme: dict | None) -> ResolvedTheme:
    """Every token resolved to something the renderer can print."""
    theme = theme or {}
    warnings: list[str] = []

    palette = dict(DEFAULT_PALETTE)
    for token, value in (theme.get("palette") or {}).items():
        if token not in DEFAULT_PALETTE:
            continue
        if isinstance(value, str) and HEX_COLOUR.match(value):
            palette[token] = value.upper()
        else:
            warnings.append(
                f"The theme colour {PALETTE_LABELS[token]} is “{value}”, which is not a colour like #1A2B3C. "
                f"The default is used; enter a six-digit hex colour."
            )

    fonts = dict(DEFAULT_FONTS)
    for role, family in (theme.get("fonts") or {}).items():
        if role not in DEFAULT_FONTS:
            continue
        if family in FONT_FAMILIES:
            fonts[role] = family
        else:
            warnings.append(
                f"The theme's {role} font “{family}” is not one of the bundled fonts. "
                f"{FONT_FAMILIES[DEFAULT_FONT].label} is used; pick a font from the list."
            )

    resolved = ResolvedTheme(palette=palette, fonts=fonts, styles={}, warnings=warnings)
    given = theme.get("text_styles") or {}
    for name in TEXT_STYLES:
        base = dict(DEFAULT_TEXT_STYLES[name])
        raw = given.get(name) or {}
        label = f"The text style {TEXT_STYLE_LABELS[name]}"
        if raw.get("font") in FONT_ROLES:
            base["font"] = raw["font"]
        size = _num(raw.get("size_pt"), base["size_pt"], *SIZE_RANGE)
        if size is not None:
            base["size_pt"] = size
        elif "size_pt" in raw:
            warnings.append(f"{label} has the size “{raw.get('size_pt')}”; it must be 5–48 pt. The default is used.")
        line = _num(raw.get("line_height"), base["line_height"], *LINE_HEIGHT_RANGE)
        if line is not None:
            base["line_height"] = line
        if raw.get("weight") in WEIGHTS:
            base["weight"] = raw["weight"]
        if "uppercase" in raw:
            base["uppercase"] = bool(raw["uppercase"])
        if "color" in raw:
            base["color"] = raw["color"]
        base["color_hex"] = resolved.colour(base["color"], what=label)
        base["family"] = fonts[base["font"]]
        resolved.styles[name] = base
    return resolved


def theme_problems(theme: dict) -> list[str]:
    """What a save refuses: the same checks `resolve_theme` reports, as
    refusals, because a stored theme should be right rather than tolerated."""
    return resolve_theme(theme).warnings
