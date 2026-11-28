"""The bundled fonts (D169). No upload, no CDN, no network.

The files live in `apps/api/data/fonts/` with their licences and
`FONTS.md`; `services/document_fonts.py` reads them and hands the bytes to
the renderer, which embeds each family the theme actually uses as one
`@font-face` data URI. All three are variable fonts, so one file covers every
weight the text styles can ask for and "only the weights used" is one file
per family used.

Embedding a font in a PDF is allowed by the SIL Open Font License; that is
the reason only OFL families are bundled, and the reason custom upload waits
(some commercial licences forbid embedding, and the uploader would carry that).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FontFamily:
    id: str
    label: str
    category: str  # sans | serif | mono
    #: The variable weight axis the file covers.
    weight_min: int
    weight_max: int
    #: Relative to `apps/api/data/fonts/`.
    file: str
    licence: str
    generic: str

    @property
    def css_family(self) -> str:
        # Prefixed so a font installed on the rendering machine can never be
        # picked instead of the embedded one.
        return f"FB {self.label}"


FONT_FAMILIES: dict[str, FontFamily] = {
    "dm-sans": FontFamily(
        "dm-sans", "DM Sans", "sans", 100, 1000, "dm-sans/DMSans-Variable.woff2", "OFL-1.1", "sans-serif"
    ),
    "lora": FontFamily("lora", "Lora", "serif", 400, 700, "lora/Lora-Variable.woff2", "OFL-1.1", "serif"),
    "jetbrains-mono": FontFamily(
        "jetbrains-mono",
        "JetBrains Mono",
        "mono",
        100,
        800,
        "jetbrains-mono/JetBrainsMono-Variable.woff2",
        "OFL-1.1",
        "monospace",
    ),
}

DEFAULT_FONT = "dm-sans"


def font_stack(family_id: str) -> str:
    family = FONT_FAMILIES.get(family_id) or FONT_FAMILIES[DEFAULT_FONT]
    return f'"{family.css_family}", {family.generic}'
