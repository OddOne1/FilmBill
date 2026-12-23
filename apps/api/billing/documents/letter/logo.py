"""The picture in the letterhead's logo box (DD2).

Pure: it takes the image as the ``data:`` URI the renderer already has and
gives one back, so nothing here reads storage.
"""

from __future__ import annotations

import base64
import io

from PIL import Image

from .model import CROP_KEYS


def cropped(data_uri: str, settings: dict) -> str:
    """`data_uri` with the layout's cut-off percentages taken from each side,
    for a file whose logo sits small inside a larger picture. Unchanged when
    nothing is cut off, or when the picture cannot be read."""
    left, top, right, bottom = (settings.get(key, 0) for key in CROP_KEYS)
    if not any((left, top, right, bottom)):
        return data_uri
    try:
        image = Image.open(io.BytesIO(base64.b64decode(data_uri.split(",", 1)[1])))
        width, height = image.size
        box = (
            round(width * left / 100),
            round(height * top / 100),
            width - round(width * right / 100),
            height - round(height * bottom / 100),
        )
        out = io.BytesIO()
        image.crop(box).convert("RGBA").save(out, format="PNG")
    except (OSError, ValueError, IndexError, SystemError):
        return data_uri
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")
