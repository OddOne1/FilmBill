"""E-invoice output through the API (E-invoice). Real PostgreSQL.

An invoice or credit note leaves finalize as a PDF/A-3b with its structured XML
(Factur-X / ZUGFeRD, EN 16931) inside, the same bytes kept for download, and an
XRechnung file beside it for a customer with a Leitweg-ID. Missing data never
stops an ordinary invoice — it is finalized without the XML and says why — but
it does stop one for a customer who needs XRechnung.

Gotenberg is the stub of `test_quotes_api.py` here: these tests are about what
is SENT to it (the XML), STORED and SERVED. That the real thing turns the same
bytes into a valid PDF/A-3 with the XML inside is `test_einvoice_validator.py`,
against a real Gotenberg and the open-source Mustang validator.
"""

from __future__ import annotations

import hashlib

from lxml import etree

from apps.api.models.audit import AuditEvent
from apps.api.models.document import Document, DocumentVersion

from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    _credit,
    _final_invoice,
    _finalized_quote,
    _fin,
    _h,
    _invoice_from,
    _patch,
    SERVICE_PERIOD,
    gotenberg_stub,
    s3,
    world,
)

NS = {
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
}


def _version(world, doc_id) -> DocumentVersion:
    db = world["db"]
    db.expire_all()
    return db.query(DocumentVersion).filter(DocumentVersion.document_id == doc_id).one()


def _text(xml: bytes, path: str) -> str:
    found = etree.fromstring(xml).xpath(path, namespaces=NS)
    assert len(found) == 1, (path, found)
    return found[0].text


def _xml(client, world, kind, doc_id, which="e-invoice", expect=200):
    response = client.get(f"/{kind}/{doc_id}/{which}.xml", headers=_h(world))
    assert response.status_code == expect, response.text
    return response


# ─── The finalized invoice ──────────────────────────────────────────────────


def test_a_finalized_invoice_is_pdfa_with_the_xml_that_was_embedded_kept_for_download(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    version = _version(world, done["id"])
    assert version.pdf_conformance == "PDF/A-3b" and version.einvoice_profile == "en16931" and version.einvoice_note is None
    # What Gotenberg was asked to embed is what is stored and what is served — one byte string.
    (sent,) = gotenberg_stub["xml"]
    assert hashlib.sha256(sent).hexdigest() == version.einvoice_xml_sha256
    assert s3.objects[version.einvoice_xml_key] == sent
    served = _xml(pg_client, world, "invoices", done["id"])
    assert served.content == sent and served.headers["content-type"].startswith("application/xml")
    assert f"{done['number']}-factur-x.xml" in served.headers["content-disposition"]
    # And it says what the API says.
    assert _text(sent, "//rsm:ExchangedDocument/ram:ID") == done["number"]
    assert _text(sent, "//ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:GrandTotalAmount") == done["totals"]["gross"]
    assert _text(sent, "//ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:TaxBasisTotalAmount") == done["totals"]["net"]
    # The stored PDF is the one the e-invoice step returned (the stub marks it).
    pdf = pg_client.get(f"/invoices/{done['id']}/pdf", headers=_h(world)).content
    assert b"%%FACTUR-X " + hashlib.sha256(sent).hexdigest().encode() in pdf
    assert done["e_invoice"] == {"pdf_conformance": "PDF/A-3b", "embedded": True, "xrechnung": False, "note": None}


def test_the_finalize_audit_event_says_what_kind_of_e_invoice_was_made(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    db = world["db"]
    event = db.query(AuditEvent).filter(AuditEvent.entity_id == done["id"], AuditEvent.action == "invoice.finalized").one()
    assert event.changes["pdf"][1] == "PDF/A-3b"
    assert event.changes["e_invoice"][1] == "factur-x (EN 16931)"
    assert event.changes["xrechnung"][1] is False


def test_a_quote_is_still_a_plain_pdf_with_no_e_invoice_columns(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    version = _version(world, quote["id"])
    assert version.pdf_conformance is None and version.einvoice_xml_key is None and gotenberg_stub["xml"] == []


def test_a_draft_has_no_e_invoice_and_its_download_says_why(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    assert draft["e_invoice"] is None
    response = pg_client.get(f"/invoices/{draft['id']}/e-invoice.xml", headers=_h(world))
    assert response.status_code == 409 and "draft" in response.json()["detail"]


def test_missing_company_data_finalizes_the_invoice_without_the_xml_and_says_why(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    world["company"].vat_id = ""
    world["company"].tax_number = None
    db.commit()
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    check = pg_client.get(f"/invoices/{draft['id']}/finalize-check", headers=_h(world)).json()
    (warning,) = [c for c in check["checks"] if c["code"] == "einvoice_incomplete"]
    assert not warning["blocking"]
    assert "Your company has neither a VAT ID nor a tax number. Add one in Settings → Company." in warning["message"]
    done = _fin(pg_client, world, draft["id"])
    assert gotenberg_stub["xml"] == []
    assert done["e_invoice"]["embedded"] is False and done["e_invoice"]["pdf_conformance"] == "PDF/A-3b"
    assert "neither a VAT ID" in done["e_invoice"]["note"]
    response = pg_client.get(f"/invoices/{done['id']}/e-invoice.xml", headers=_h(world))
    assert response.status_code == 409 and "neither a VAT ID" in response.json()["detail"]


def test_the_customers_missing_street_and_city_are_named_as_the_customers_problem(pg_client, world, s3, gotenberg_stub):
    from apps.api.models.party import PartyAddress

    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    db = world["db"]
    for address in db.query(PartyAddress).filter(PartyAddress.party_id == world["orf"].id):
        address.country = None
    db.commit()
    check = pg_client.get(f"/invoices/{draft['id']}/finalize-check", headers=_h(world)).json()
    messages = [c["message"] for c in check["checks"] if c["code"] == "einvoice_incomplete"]
    assert messages and "The customer's address has no country. Add it on the customer's page." in messages[0]


def test_a_gotenberg_that_fails_at_the_e_invoice_step_finalizes_nothing(pg_client, world, s3, gotenberg_stub):
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    gotenberg_stub["fail_embed"] = True
    response = pg_client.post(f"/invoices/{draft['id']}/finalize", headers=_h(world), json={})
    assert response.status_code == 502
    db = world["db"]
    db.expire_all()
    row = db.get(Document, draft["id"])
    assert row.status == "draft" and row.number is None
    assert db.query(DocumentVersion).filter(DocumentVersion.document_id == draft["id"]).count() == 0
    # Back up: the same draft finalizes, with the first number the series had.
    gotenberg_stub["fail_embed"] = False
    assert _fin(pg_client, world, draft["id"])["number"].endswith("0001")


# ─── Credit notes ───────────────────────────────────────────────────────────


def test_a_credit_note_carries_a_381_xml_with_positive_amounts_that_names_its_invoice(pg_client, world, s3, gotenberg_stub):
    invoice = _final_invoice(pg_client, world)
    note = _fin(pg_client, world, _credit(pg_client, world, invoice["id"])["id"], kind="credit-notes")
    assert note["e_invoice"]["embedded"] is True
    xml = _xml(pg_client, world, "credit-notes", note["id"]).content
    assert _text(xml, "//rsm:ExchangedDocument/ram:TypeCode") == "381"
    assert _text(xml, "//ram:InvoiceReferencedDocument/ram:IssuerAssignedID") == invoice["number"]
    assert _text(xml, "//ram:SpecifiedTradeSettlementHeaderMonetarySummation/ram:GrandTotalAmount") == invoice["totals"]["gross"]
    assert note["totals"]["gross"] == "-" + invoice["totals"]["gross"]


# ─── XRechnung ──────────────────────────────────────────────────────────────


def _leitweg(world, value="04011000-1234512345-06"):
    world["orf"].einvoice_routing = {"leitweg_id": value}
    world["db"].commit()


def test_a_customer_with_a_leitweg_id_also_gets_an_xrechnung_file(pg_client, world, s3, gotenberg_stub):
    _leitweg(world)
    done = _final_invoice(pg_client, world)
    assert done["e_invoice"] == {"pdf_conformance": "PDF/A-3b", "embedded": True, "xrechnung": True, "note": None}
    xr = _xml(pg_client, world, "invoices", done["id"], "xrechnung")
    assert f"{done['number']}-xrechnung.xml" in xr.headers["content-disposition"]
    assert _text(xr.content, "//ram:BuyerReference") == "04011000-1234512345-06"
    assert "xrechnung_3.0" in _text(xr.content, "//ram:GuidelineSpecifiedDocumentContextParameter/ram:ID")
    # The XML inside the PDF is the plain EN 16931 one, not the XRechnung.
    assert "xrechnung" not in _text(_xml(pg_client, world, "invoices", done["id"]).content, "//ram:GuidelineSpecifiedDocumentContextParameter/ram:ID")
    assert _version(world, done["id"]).xrechnung_sha256 == hashlib.sha256(xr.content).hexdigest()


def test_a_customer_without_a_leitweg_id_has_no_xrechnung_and_the_download_says_so(pg_client, world, s3, gotenberg_stub):
    done = _final_invoice(pg_client, world)
    response = pg_client.get(f"/invoices/{done['id']}/xrechnung.xml", headers=_h(world))
    assert response.status_code == 409 and "no Leitweg-ID" in response.json()["detail"]


def test_a_customer_who_needs_xrechnung_blocks_finalize_until_the_data_is_complete(pg_client, world, s3, gotenberg_stub):
    _leitweg(world)
    world["company"].phone = ""
    world["db"].commit()
    quote = _finalized_quote(pg_client, world)
    draft = _invoice_from(pg_client, world, quote)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    check = pg_client.get(f"/invoices/{draft['id']}/finalize-check", headers=_h(world)).json()
    (block,) = [c for c in check["checks"] if c["code"] == "einvoice_incomplete"]
    assert block["blocking"] is True
    assert block["message"].startswith("This customer receives XRechnung, but the structured invoice cannot be made yet.")
    assert "Your company has no phone number" in block["message"]
    refused = pg_client.post(f"/invoices/{draft['id']}/finalize", headers=_h(world), json={})
    assert refused.status_code == 422 and "no phone number" in refused.json()["detail"]
    world["company"].phone = "+43 1 2345678"
    world["db"].commit()
    assert _fin(pg_client, world, draft["id"])["e_invoice"]["xrechnung"] is True
