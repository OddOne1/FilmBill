"""Images for documents: logos and pictures in free text (D1). No commit here.

The device picture's pattern (`services/device_images.py`), with the rules a
printed page needs:

* **PNG, JPEG or WebP, decided by the content.** Pillow must decode the
  bytes as one of those; the file name and the browser's content type are
  not trusted. A text file renamed `.png` is refused.
* **SVG is refused with its own sentence.** An SVG is a document that can
  name other files — fonts, images, stylesheets — by URL, and the printer
  would try to fetch them (D168). Converting it safely is a renderer of its
  own; asking for a PNG is honest.
* **2 MB at most**, and a pixel limit so a decompression bomb is refused
  before it is decoded.
* **Decoded and re-encoded**: never stored or served as uploaded. At most
  `MAX_EDGE` pixels on the long side, the camera's rotation applied,
  metadata (GPS included) dropped. An image with transparency stays PNG (a
  logo on a coloured header must keep its transparent background); anything
  else becomes JPEG.
"""

from __future__ import annotations

import base64
import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_EDGE = 1600
ALLOWED = {"JPEG", "PNG", "WEBP"}

NOT_AN_IMAGE = "That file is not a PNG, JPEG or WebP picture. Save it as a PNG and upload that."
SVG_REFUSED = (
    "That file is an SVG drawing. An SVG can load other files from the internet when it is printed, "
    "so FilmBill does not take them. Save it as a PNG and upload that."
)


class ImageRefused(ValueError):
    """A sentence for the person; the router answers 422."""


@dataclass(frozen=True)
class Processed:
    data: bytes
    content_type: str
    width: int
    height: int
    sha256: str


def _looks_like_svg(payload: bytes, filename: str | None, content_type: str | None) -> bool:
    head = payload[:1024].lstrip().lower()
    return (
        head.startswith(b"<?xml")
        or head.startswith(b"<svg")
        or b"<svg" in head
        or (content_type or "").lower().startswith("image/svg")
        or (filename or "").lower().endswith((".svg", ".svgz"))
    )


def process(payload: bytes, *, filename: str | None = None, content_type: str | None = None) -> Processed:
    if not payload:
        raise ImageRefused("That file is empty. Choose a PNG, JPEG or WebP picture.")
    if len(payload) > MAX_BYTES:
        raise ImageRefused(
            f"That picture is {len(payload) / (1024 * 1024):.1f} MB and the limit is 2 MB. "
            f"Choose a smaller picture or save it at a lower resolution."
        )
    if _looks_like_svg(payload, filename, content_type):
        raise ImageRefused(SVG_REFUSED)
    try:
        with Image.open(io.BytesIO(payload)) as probe:
            if probe.format not in ALLOWED:
                raise ImageRefused(NOT_AN_IMAGE)
            width, height = probe.size
            if width * height > MAX_PIXELS:
                raise ImageRefused(
                    f"That picture is {width} × {height} pixels, too large to process. Choose a smaller picture."
                )
            probe.load()
            image = ImageOps.exif_transpose(probe)
            alpha = "A" in image.getbands() or "transparency" in image.info
            image = image.convert("RGBA" if alpha else "RGB")
    except ImageRefused:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ImageRefused(NOT_AN_IMAGE) from None
    image.thumbnail((MAX_EDGE, MAX_EDGE), Image.LANCZOS)
    out = io.BytesIO()
    if alpha:
        image.save(out, format="PNG", optimize=True)
        kind = "image/png"
    else:
        image.save(out, format="JPEG", quality=88, optimize=True)
        kind = "image/jpeg"
    data = out.getvalue()
    return Processed(
        data=data,
        content_type=kind,
        width=image.width,
        height=image.height,
        sha256=hashlib.sha256(data).hexdigest(),
    )


def data_uri(data: bytes, content_type: str) -> str:
    return f"data:{content_type};base64,{base64.b64encode(data).decode('ascii')}"


def sniff(data: bytes) -> str | None:
    """The content type of stored bytes, or None for anything not printable
    here (an SVG brand logo included)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None
