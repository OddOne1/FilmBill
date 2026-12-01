"""Emergency numbers a call sheet starts with (C1). **[Likely]**.

A small table, deliberately: **only Austria, Germany, Switzerland, and the
EU's 112 for the rest of the EU**. Any other country returns NOTHING, and the
emergency block then shows empty fields for a person to fill — never a guess,
because a wrong emergency number on a call sheet is worse than an empty one.

**Not verified against an official source** (SCOPE, C1): these are the
numbers as commonly published, and every one of them can be edited on the
sheet. Rules are data (CLAUDE.md rule 7): this is a table, not a branch per
country.
"""

from __future__ import annotations

from typing import Optional

#: The keys, in print order.
KEYS: tuple[str, ...] = ("police", "fire", "ambulance", "general")

NUMBERS: dict[str, dict[str, str]] = {
    "AT": {"police": "133", "fire": "122", "ambulance": "144", "general": "112"},
    "DE": {"police": "110", "fire": "112", "ambulance": "112", "general": "112"},
    "CH": {"police": "117", "fire": "118", "ambulance": "144", "general": "112"},
}

#: The other EU member states: 112 for all three.
EU_112: frozenset[str] = frozenset(
    {
        "BE", "BG", "CY", "CZ", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU", "IE",
        "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK",
    }
)


def emergency_numbers(country: Optional[str]) -> dict[str, str]:
    """`{police, fire, ambulance, general}` for the country, or `{}`."""
    code = (country or "").strip().upper()
    if code in NUMBERS:
        return dict(NUMBERS[code])
    if code in EU_112:
        return {key: "112" for key in KEYS}
    return {}
