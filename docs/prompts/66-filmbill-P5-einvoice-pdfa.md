# 66 — P5: e-invoice and PDF/A-3

Written by Claude from SCOPE §13 P5 and the coordinator's brief (2026-12-10): invoices and credit notes output as PDF/A-3 with embedded structured data (Factur-X / ZUGFeRD, EN 16931), an optional XRechnung file for public-sector customers, the Austrian requirements checked, Gotenberg 8.40 for rendering, an open-source validator, every library's licence stated. All of CLAUDE.md applies.

**Why.** An invoice FilmBill sends should be a document a customer's accounting software can read without typing it again, and one a tax advisor can archive. Until now it was a plain PDF.

## What
1. **PDF/A-3b** for finalized invoices and credit notes, made by our own step (`services/pdfa.py`) because Gotenberg's `pdfa` option replaces the design font (D279).
2. **The EN 16931 XML** (`billing/einvoice/cii.py`, pure, from the finalize snapshot) embedded with Gotenberg's Factur-X route, stored beside the PDF and served from `/invoices|credit-notes/{id}/e-invoice.xml` (D280).
3. **XRechnung 3.0** as a separate stored file for a customer with a Leitweg-ID, `…/xrechnung.xml` (D282).
4. **Behaviour when data is missing:** plain PDF/A-3b plus a stored reason and a non-blocking finalize check; blocking only for Leitweg-ID customers (D281).
5. **Migration:** seven nullable columns on `document_versions`.
6. **Web, minimal:** buttons *E-invoice XML* and *XRechnung XML* on a finalized invoice or credit note, and the reason when there is no XML.
7. **CI:** the Mustang validator is downloaded by hash; its tests fail, not skip, without it (D283).

## Not in this prompt
Peppol sending, e-Rechnung.gv.at upload (P8). ebInterface and Peppol UBL output. The customer's order reference and supplier number for the Austrian federal government. A screen for the Leitweg-ID (set through the API field `einvoice_routing` for now). Converting invoices finalized before this change.

## Tests
Pure: totals, allowances and charges, two VAT rates, credit note 381, reverse charge, messages, due-date default, a mismatch raises, XRechnung, quantity rule. API with the Gotenberg stub: stored and served bytes equal what was sent, audit event, draft 409, missing data finalizes without XML, Gotenberg failure finalizes nothing, Leitweg blocking, cross-company 404 and role checks. Real Gotenberg and Mustang: valid PDF/A-3b and EN 16931 for four budget shapes, a credit note, reverse charge, a three-invoice plan, an XRechnung file; fonts retained; page streams unchanged. Web: the buttons, the routes they call, the note.
