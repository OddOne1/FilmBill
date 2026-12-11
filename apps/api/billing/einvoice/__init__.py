"""Structured invoices (EN 16931) from a finalized document's snapshot.

Pure, like the rest of `billing/`: no database, no web framework. The one
input is the plain dict `quote_service.print_data` stores as the snapshot of
an invoice or credit note, so the XML can always be explained from, and
rebuilt out of, what was frozen at finalize (rule 4).

* `problems(data, profile)` — what is missing before an XML can be made, as
  sentences a user can act on (rule 17f).
* `build_xml(data, profile)` — the UN/CEFACT Cross Industry Invoice (CII) XML,
  checked against the official schema before it is returned.

Two profiles, one builder: `en16931` is the Factur-X / ZUGFeRD standard
profile that goes *inside* the PDF/A-3; `xrechnung` is the German public-sector
flavour of the same syntax, delivered as a separate file.
"""

from .cii import (
    EN16931,
    XRECHNUNG,
    EInvoiceError,
    Problem,
    build_xml,
    problems,
)

__all__ = ["EN16931", "XRECHNUNG", "EInvoiceError", "Problem", "build_xml", "problems"]
