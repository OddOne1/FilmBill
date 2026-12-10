"""Chromium's PDF → a PDF/A-3b file, without changing a single page.

**Why this exists and Gotenberg's own `pdfa` option is not used.** Gotenberg
converts to PDF/A by handing the PDF to LibreOffice, which *re-imports* it:
the text is re-set in whatever fonts the Gotenberg container happens to have.
On an invoice that replaced DM Sans with Noto Sans and lost every bold and
italic (checked, 2026-12-10, side by side). The PDF Chromium writes is already
what PDF/A-3b asks of the pages — every font embedded, no JavaScript, no
encryption — so what is missing is only the *declaration*:

* an XMP metadata packet that says "PDF/A-3, level B" and agrees with the
  document's Info entries (title, creator, producer, dates);
* an output intent with an sRGB colour profile, because the page paints in
  device RGB.

Both are added here, in place, with pypdf (BSD-3-Clause); the profile is the
sRGB profile Pillow's bundled LittleCMS builds (MIT), so no colour-profile
file is shipped. The page content is copied byte for byte: the invoice looks
exactly like the quote and the preview (one renderer, SCOPE §7.3).

The result is **checked, not assumed**: tests/test_einvoice_validator.py runs
the open-source veraPDF rules (inside the Mustang validator) over real
invoices produced by this function and a real Gotenberg.
"""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Optional
from xml.sax.saxutils import escape

from PIL import ImageCms
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

PRODUCER = "FilmBill"
_PDF_DATE = re.compile(r"D:(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?(?:Z|([+-])(\d{2})'?(\d{2})?'?)?")


def _xmp_date(value: Optional[str], fallback: datetime) -> str:
    """A PDF date string (`D:20261210205715+00'00'`) as the ISO form XMP uses."""
    match = _PDF_DATE.match(value or "")
    if not match:
        return fallback.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    year, month, day, hour, minute, second, sign, off_h, off_m = match.groups()
    stamp = f"{year}-{month or '01'}-{day or '01'}T{hour or '00'}:{minute or '00'}:{second or '00'}"
    return stamp + (f"{sign}{off_h}:{off_m or '00'}" if sign else "+00:00")


def _xmp(title: str, creator: str, producer: str, created: str, modified: str) -> bytes:
    packet = f"""<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/">
   <pdfaid:part>3</pdfaid:part>
   <pdfaid:conformance>B</pdfaid:conformance>
  </rdf:Description>
  <rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">
   <dc:title><rdf:Alt><rdf:li xml:lang="x-default">{escape(title)}</rdf:li></rdf:Alt></dc:title>
  </rdf:Description>
  <rdf:Description rdf:about="" xmlns:pdf="http://ns.adobe.com/pdf/1.3/">
   <pdf:Producer>{escape(producer)}</pdf:Producer>
  </rdf:Description>
  <rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/">
   <xmp:CreatorTool>{escape(creator)}</xmp:CreatorTool>
   <xmp:CreateDate>{created}</xmp:CreateDate>
   <xmp:ModifyDate>{modified}</xmp:ModifyDate>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""
    return packet.encode("utf-8")


def to_pdfa3b(pdf: bytes, *, title: str) -> bytes:
    """`pdf` with the PDF/A-3b declaration added; its pages untouched.

    `title` becomes the document title (a viewer's title bar and the XMP).
    Raises `ValueError` for bytes that are not a readable PDF — never returns
    a file that only claims to be PDF/A."""
    try:
        reader = PdfReader(io.BytesIO(pdf))
        writer = PdfWriter(clone_from=reader)
    except Exception as exc:  # pypdf raises a family of errors for damaged files
        raise ValueError(f"The PDF could not be read to make it PDF/A: {exc}") from exc
    info = reader.metadata or {}
    now = datetime.now(timezone.utc)
    creator = str(info.get("/Creator") or PRODUCER)
    producer = str(info.get("/Producer") or PRODUCER)
    created = _xmp_date(info.get("/CreationDate"), now)
    modified = _xmp_date(info.get("/ModDate") or info.get("/CreationDate"), now)
    # The Info dictionary and the XMP must say the same thing (ISO 19005-3, 6.6.2.3).
    writer.add_metadata({"/Title": title, "/Creator": creator, "/Producer": producer})

    packet = DecodedStreamObject()
    packet.set_data(_xmp(title, creator, producer, created, modified))
    packet.update({NameObject("/Type"): NameObject("/Metadata"), NameObject("/Subtype"): NameObject("/XML")})
    writer._root_object[NameObject("/Metadata")] = writer._add_object(packet)

    profile = DecodedStreamObject()
    profile.set_data(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    profile.update({NameObject("/N"): NumberObject(3)})
    intent = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/OutputIntent"),
            NameObject("/S"): NameObject("/GTS_PDFA1"),
            NameObject("/OutputConditionIdentifier"): TextStringObject("sRGB"),
            NameObject("/Info"): TextStringObject("sRGB"),
            NameObject("/RegistryName"): TextStringObject("http://www.color.org"),
            NameObject("/DestOutputProfile"): writer._add_object(profile),
        }
    )
    writer._root_object[NameObject("/OutputIntents")] = ArrayObject([writer._add_object(intent)])

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
