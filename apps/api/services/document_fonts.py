"""The bundled document fonts' bytes, read from `apps/api/data/fonts/` (D162).

The renderer is pure and takes the bytes as an argument; this is the one
place that reads the files. Read once per process: they are part of the image
and never change while it runs.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from ..billing.documents import FONT_FAMILIES

FONT_DIR = Path(__file__).resolve().parents[1] / "data" / "fonts"


@lru_cache(maxsize=1)
def bundled_fonts() -> dict[str, bytes]:
    """`{family id: woff2 bytes}` for every bundled family whose file exists.

    A missing file is left out rather than raised: the renderer then reports
    the font as unavailable and prints in a standard font, which is a sheet
    in the wrong typeface rather than no sheet.
    """
    out: dict[str, bytes] = {}
    for family_id, family in FONT_FAMILIES.items():
        path = FONT_DIR / family.file
        if path.is_file():
            out[family_id] = path.read_bytes()
    return out
