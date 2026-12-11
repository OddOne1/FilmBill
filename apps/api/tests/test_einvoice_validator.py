"""The e-invoice output against open-source validators and a real Gotenberg.

`test_einvoice_cii.py` checks the XML FilmBill builds; `test_einvoice_api.py`
checks what is stored and served with Gotenberg stubbed. This file is the one
that does NOT stub: a real Gotenberg makes the page, `services/pdfa.py`
declares it PDF/A-3b, Gotenberg embeds the XML, and the result is handed to the
**Mustang validator** (Apache-2.0), which runs

* **veraPDF** — the reference PDF/A checker — against the PDF/A-3b profile, and
* the **EN 16931** rules (the official CII schematron: BR-*, BR-CO-*, BR-S-*,
  BR-AE-* …) and the Peppol and **XRechnung 3.0** rules against the XML.

Each case below is an invoice FilmBill itself made through its own API, from the
same budgets the rest of the suite uses (discounts, a surcharge on a section,
rounding on the third decimal, a reverse-charge customer, a billing plan).

Where the validator is not available the tests SKIP on a laptop and FAIL when
`CI` is set — a validator that did not run is a check nobody made (rule 17b).
CI downloads the jar, pinned by hash (see `.github/workflows/ci.yml`);
locally: `MUSTANG_JAR=/path/to/Mustang-CLI-2.27.0.jar`.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess

import pytest
from lxml import etree
from pypdf import PdfReader

from apps.api.services.pdfa import to_pdfa3b

from .test_billing_plans_api import THREE_STEPS, _run_plan
from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    BUILDERS,
    _credit,
    _final_invoice,
    _finalized_quote,
    _fin,
    _h,
    gotenberg,
    s3,
    world,
)


@pytest.fixture(scope="module")
def mustang() -> str:
    jar = os.environ.get("MUSTANG_JAR", "")
    if not (jar and os.path.exists(jar) and shutil.which("java")):
        reason = "the Mustang validator is not available (set MUSTANG_JAR to Mustang-CLI-2.27.0.jar and have `java` on the PATH)"
        if os.environ.get("CI"):
            pytest.fail(f"These tests need a real validator and {reason}. In CI the workflow downloads it; a skip is a check nobody ran.")
        pytest.skip(reason)
    return jar


def validate(jar: str, path) -> etree._Element:
    """Mustang's own report for one file, as XML."""
    done = subprocess.run(
        ["java", "-jar", jar, "--action", "validate", "--source", str(path), "--disable-file-logging"],
        capture_output=True, timeout=240, check=False,
    )
    out = done.stdout.decode("utf-8", errors="replace")
    assert "<validation" in out, f"The validator printed no report: {out[-500:]!r} {done.stderr.decode()[-500:]!r}"
    return etree.fromstring(out[out.index("<?xml"):].encode("utf-8"))


def assert_valid_pdf(report) -> None:
    (verdict,) = report.xpath("/validation/pdf//validationReport")
    assert verdict.get("profileName") == "PDF/A-3b validation profile"
    assert verdict.get("isCompliant") == "true", etree.tostring(verdict)[:600]


def assert_valid_xml(report) -> None:
    assert report.xpath("/validation/xml/summary/@status") == ["valid"], etree.tostring(report.xpath("/validation/xml")[0])[:1500]
    # Errors and warnings of the EN 16931 / Peppol rules. (The XRechnung-only rules
    # also run on a plain EN 16931 file and answer as *notices* — buyer reference,
    # business process — which are not for this profile.)
    assert report.xpath("/validation/xml/messages/error") == []
    assert [etree.tostring(w)[:300] for w in report.xpath("/validation/xml/messages/warning")] == []
    assert report.xpath("/validation/summary/@status") == ["valid"]


def stored_pdf(client, world, doc_id, kind="invoices", tmp_path=None, name="doc.pdf"):
    body = client.get(f"/{kind}/{doc_id}/pdf?log_download=false", headers=_h(world)).content
    path = tmp_path / name
    path.write_bytes(body)
    return body, path


def embedded_xml(pdf: bytes) -> bytes:
    attachments = PdfReader(io.BytesIO(pdf)).attachments
    assert list(attachments) == ["factur-x.xml"]
    (xml,) = attachments["factur-x.xml"]
    return xml


def font_names(pdf: bytes) -> set[str]:
    names = set()
    for page in PdfReader(io.BytesIO(pdf)).pages:
        for font in (page["/Resources"].get("/Font") or {}).values():
            font = font.get_object()
            descriptor = (font.get("/FontDescriptor") or {})
            descriptor = descriptor.get_object() if hasattr(descriptor, "get_object") else descriptor
            names.add(str(font.get("/BaseFont") or font.get("/Name") or descriptor.get("/FontName") or ""))
    return names


# ─── Real invoices, validated ───────────────────────────────────────────────


@pytest.mark.parametrize("builder", list(BUILDERS))
def test_an_invoice_is_a_valid_pdfa3_with_a_valid_en16931_xml_inside(pg_client, world, s3, gotenberg, mustang, tmp_path, builder):
    done = _final_invoice(pg_client, world, builder)
    pdf, path = stored_pdf(pg_client, world, done["id"], tmp_path=tmp_path)
    report = validate(mustang, path)
    assert_valid_pdf(report)
    assert_valid_xml(report)
    # The XML inside the PDF is the XML FilmBill stored and serves for download: one byte string.
    served = pg_client.get(f"/invoices/{done['id']}/e-invoice.xml", headers=_h(world)).content
    assert embedded_xml(pdf) == served
    assert f"<ram:ID>{done['number']}</ram:ID>".encode() in served


def test_the_pdfa_page_keeps_the_design_font(pg_client, world, s3, gotenberg, tmp_path):
    """Gotenberg's own PDF/A option re-sets the text in whatever fonts its container has
    (DM Sans became Noto Sans, bold and italic were lost). The conversion here must not."""
    done = _final_invoice(pg_client, world)
    pdf, _ = stored_pdf(pg_client, world, done["id"], tmp_path=tmp_path)
    assert any("DMSans" in name for name in font_names(pdf)), font_names(pdf)
    assert not any("DejaVu" in name for name in font_names(pdf)), font_names(pdf)


def test_a_credit_note_is_valid_too(pg_client, world, s3, gotenberg, mustang, tmp_path):
    invoice = _final_invoice(pg_client, world, "factors")
    note = _fin(pg_client, world, _credit(pg_client, world, invoice["id"])["id"], kind="credit-notes")
    pdf, path = stored_pdf(pg_client, world, note["id"], "credit-notes", tmp_path)
    report = validate(mustang, path)
    assert_valid_pdf(report)
    assert_valid_xml(report)
    assert b"<ram:TypeCode>381</ram:TypeCode>" in embedded_xml(pdf)


def test_a_reverse_charge_invoice_to_a_german_company_is_valid(pg_client, world, s3, gotenberg, mustang, tmp_path):
    from .test_quotes_api import _create, _finalize, _factors_budget

    quote = _finalize(pg_client, world, _create(pg_client, world, _factors_budget(pg_client, world), party=world["berlin"], language="de")["id"])
    from .test_invoices_api import SERVICE_PERIOD, _invoice_from, _patch

    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    done = _fin(pg_client, world, draft["id"])
    pdf, path = stored_pdf(pg_client, world, done["id"], tmp_path=tmp_path)
    report = validate(mustang, path)
    assert_valid_pdf(report)
    assert_valid_xml(report)
    xml = embedded_xml(pdf)
    assert b"<ram:CategoryCode>AE</ram:CategoryCode>" in xml and b"DE123456789" in xml


def test_every_invoice_of_a_billing_plan_is_valid(pg_client, world, s3, gotenberg, mustang, tmp_path):
    quote = _finalized_quote(pg_client, world, BUILDERS["factors"](pg_client, world))
    invoices = _run_plan(pg_client, world, quote, THREE_STEPS)
    assert len(invoices) == 3
    for index, invoice in enumerate(invoices):
        pdf, path = stored_pdf(pg_client, world, invoice["id"], tmp_path=tmp_path, name=f"plan-{index}.pdf")
        report = validate(mustang, path)
        assert_valid_pdf(report)
        assert_valid_xml(report)
        assert f"<ram:GrandTotalAmount>{invoice['totals']['gross']}</ram:GrandTotalAmount>".encode() in embedded_xml(pdf)


def test_the_xrechnung_file_is_valid_against_the_xrechnung_30_rules(pg_client, world, s3, gotenberg, mustang, tmp_path):
    world["orf"].einvoice_routing = {"leitweg_id": "04011000-1234512345-06"}
    world["db"].commit()
    done = _final_invoice(pg_client, world, "factors")
    path = tmp_path / "xrechnung.xml"
    path.write_bytes(pg_client.get(f"/invoices/{done['id']}/xrechnung.xml", headers=_h(world)).content)
    report = validate(mustang, path)
    assert report.xpath("/validation/xml/info/profile/text()") == ["urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"]
    assert report.xpath("/validation/xml/info/rules/failed/text()") == ["0"], etree.tostring(report.xpath("/validation/xml")[0])[:2500]
    assert report.xpath("/validation/summary/@status") == ["valid"]
    # The same invoice's PDF is valid as well, with its own EN 16931 XML inside.
    _, pdf_path = stored_pdf(pg_client, world, done["id"], tmp_path=tmp_path)
    assert_valid_pdf(validate(mustang, pdf_path))


# ─── The conversion itself, on a real Chromium page ─────────────────────────


def test_the_pdfa_conversion_leaves_every_page_exactly_as_chromium_wrote_it(gotenberg):
    from apps.api.services.pdf_service import render_html_to_pdf

    plain = render_html_to_pdf("<html><body><h1>Rechnung AR-2026-0001</h1><p>Hallo äöü €</p></body></html>")
    converted = to_pdfa3b(plain, title="Rechnung AR-2026-0001")
    before, after = PdfReader(io.BytesIO(plain)), PdfReader(io.BytesIO(converted))
    assert len(before.pages) == len(after.pages) == 1
    assert before.pages[0].get_contents().get_data() == after.pages[0].get_contents().get_data()
    assert after.metadata["/Title"] == "Rechnung AR-2026-0001"
    xmp = after.xmp_metadata
    assert xmp is not None and b"<pdfaid:part>3</pdfaid:part>" in after.trailer["/Root"]["/Metadata"].get_object().get_data()
    assert after.trailer["/Root"]["/OutputIntents"][0]["/S"] == "/GTS_PDFA1"


def test_bytes_that_are_not_a_pdf_are_refused_rather_than_declared_pdfa():
    with pytest.raises(ValueError) as caught:
        to_pdfa3b(b"%PDF-1.4 not really", title="x")
    assert "could not be read" in str(caught.value)
