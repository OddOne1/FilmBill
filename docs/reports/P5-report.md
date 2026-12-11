# P5 report: e-invoice and PDF/A-3

**In plain words.** Every invoice and credit note FilmBill finalizes is now a PDF/A-3b file with the invoice's data inside it as a machine-readable Factur-X (EN 16931) XML. A customer with a Leitweg-ID (German public sector) also gets a separate XRechnung 3.0 file. Both pass an independent open-source validator. Nothing is sent anywhere; Peppol and the Austrian portal are untouched.

## What changed
See SCOPE D279 to D283 and prompt 66. One migration (seven nullable columns on `document_versions`), no data is rewritten, old invoices stay as they were.

## Licences (all open source; `docs/licences.md` updated)
lxml BSD-3 · pypdf BSD-3 · Pillow HPND (LittleCMS MIT) · drafthorse Apache-2.0 (only its official XSD files) · Gotenberg MIT · Mustang CLI Apache-2.0 with veraPDF (GPL-3 or MPL-2 dual), test and CI only.

## Verification, in the three tiers (rule 13)
**Run and observed**
- Real Gotenberg 8.40.0 and Mustang CLI 2.27.0 (veraPDF, EN 16931, Peppol and XRechnung 3.0 rules): invoices from four budget shapes (day factors, an example with discounts, a locked fee, third-decimal rounding), a credit note, a reverse-charge invoice to a German company, a three-invoice billing plan, and an XRechnung file. veraPDF: PDF/A-3b compliant. Schematron: zero failed rules.
- PDF/A conversion leaves the page content streams byte-identical; the DM Sans font stays embedded. (Gotenberg's own `pdfa` option did not: it swapped the font.)
- Mutation check (rule 12): flipping the line-allowance indicator makes the validator test FAIL and, after one assertion was added, the pure unit test too.
- The pure XML tests, the API tests with the Gotenberg stub, the cross-company and role tests of the new routes, and the web tests for the buttons and the note.

**Statically checked only**
- Python 3.13 locally; CI and the server run 3.15. lxml 6.2.1 has 3.15 wheels, but this was not run on 3.15 here.

**Not checked**
- A real customer's accounting software reading the file. Another validator than Mustang (for example the KoSIT validator) or an official portal.
- The page in a browser (Safari), and the server update itself.
- Anything about Austrian federal e-invoicing beyond secondary sources: e-rechnung.gv.at could not be reached from the build environment.

## Assumptions for the tax advisor (also SCOPE Q12)
1. Due date in the XML = document date when the invoice has none.
2. Billing-plan invoices are one line per VAT rate for that invoice's amount, with no "prepaid amount" deduction.
3. Exemption reasons are the tax code's own legal note, no VATEX code.
4. Seller identified by VAT ID, tax number only without one.
5. The customer's consent to receive e-invoices (Austria) is not checked by FilmBill.

## Open for Mathias
- **ebInterface** (the Austrian standard) and Peppol UBL are not built. SCOPE §13 P5 lists ebInterface; the brief for this task asked for Factur-X and XRechnung. Say if you want it as the next step.
- No screen for the Leitweg-ID yet (API field only).
