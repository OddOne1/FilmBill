"""The EN 16931 XML of an invoice or credit note, from a snapshot (E-invoice).

Pure: no database, no Gotenberg. Every test parses the XML the builder returned
and asserts a figure or a sentence that is *there* — never that something is
absent (rule 17b). The schema check inside `build_xml` is the second wall: a
document that does not match the official EN 16931 XSD is an error, so each
call below is also a schema-validity test.

What the XML *means* to a receiving system is checked elsewhere, against the
open-source Mustang validator (`test_einvoice_validator.py`).
"""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest
from lxml import etree

from apps.api.billing.einvoice import EN16931, XRECHNUNG, EInvoiceError, build_xml, problems
from apps.api.billing.einvoice.cii import effective_quantity

NS = {
    "rsm": "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100",
    "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
    "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
}


def snapshot(**changes) -> dict:
    """An invoice as `print_data` stores it: two lines, one of them discounted,
    and a document discount on top; 20 % VAT."""
    data = {
        "type": "invoice", "language": "de", "currency": "EUR", "number": "AR-2026-0001", "document_date": "2026-12-10",
        "due_date": "2026-12-24", "service_period": ["2026-12-01", "2026-12-05"], "customer_no": "K-0007",
        "reference": "PO 4711", "contact": "Anna Berger", "payment_terms": "Zahlbar innerhalb von 14 Tagen netto",
        "company": {
            "name": "YON Studio OG", "street": "Neubaugasse 1", "zip": "1070", "city": "Wien", "country": "AT",
            "email": "office@yon.example", "phone": "+43 1 2345678", "vat_id": "ATU12345678", "tax_number": None,
            "register_number": "FN 123456a", "bank": {"iban": "AT61 1904 3002 3457 3201", "bic": "BKAUATWW", "bank_name": "Bank"},
        },
        "recipient": {"name": "ORF Enterprise", "vat_id": "ATU16360407"},
        "totals": {
            "net": "4690.00", "adjustments": [{"label": "Loyalty discount", "amount": "-1309.00"}],
            "vat": [{"code": "AT-20", "rate": "20", "net": "4690.00", "vat": "938.00", "gross": "5628.00"}],
            "vat_total": "938.00", "gross": "5628.00",
        },
        "rows": [{"type": "adjustment", "label": "Loyalty discount", "amount": "-1309.00"}],
        "einvoice": {
            "schema": 1,
            "lines": [
                {"name": "Director", "description": "", "unit": "DAY", "quantity": "4", "unit_price": "1250.00", "discount": None, "net": "5000.00", "tax_code": "AT-20"},
                {"name": "Runner", "description": "2 persons", "unit": "DAY", "quantity": "6", "unit_price": "180.00", "discount": "81.00", "net": "999.00", "tax_code": "AT-20"},
            ],
            "tax": {"AT-20": {"category": "S", "rate": "20", "note": ""}},
            "buyer": {"street": "Würzburggasse 30", "zip": "1136", "city": "Wien", "country": "AT", "email": "ap@orf.example"},
        },
    }
    for key, value in changes.items():
        data[key] = value
    return data


def parse(xml: bytes):
    return etree.fromstring(xml)


def one(root, path: str) -> str:
    found = root.xpath(path, namespaces=NS)
    assert len(found) == 1, (path, found)
    return found[0].text if hasattr(found[0], "text") else str(found[0])


def values(root, path: str) -> list[str]:
    return [node.text for node in root.xpath(path, namespaces=NS)]


SUM = "//ram:SpecifiedTradeSettlementHeaderMonetarySummation"


# ─── The standard's arithmetic ──────────────────────────────────────────────


def test_an_invoice_states_the_engines_totals_and_the_adjustment_the_lines_do_not_explain():
    root = parse(build_xml(snapshot()))
    assert one(root, "//ram:GuidelineSpecifiedDocumentContextParameter/ram:ID") == "urn:cen.eu:en16931:2017"
    assert one(root, "//rsm:ExchangedDocument/ram:TypeCode") == "380"
    assert one(root, "//rsm:ExchangedDocument/ram:ID") == "AR-2026-0001"
    assert values(root, "//ram:LineTotalAmount") == ["5000.00", "999.00", "5999.00"]
    assert one(root, SUM + "/ram:LineTotalAmount") == "5999.00"
    # 5 999.00 of lines, 4 690.00 net: the 1 309.00 between them is the document discount.
    assert one(root, SUM + "/ram:AllowanceTotalAmount") == "1309.00"
    assert one(root, SUM + "/ram:ChargeTotalAmount") == "0.00"
    assert one(root, SUM + "/ram:TaxBasisTotalAmount") == "4690.00"
    assert one(root, SUM + "/ram:TaxTotalAmount") == "938.00"
    assert one(root, SUM + "/ram:GrandTotalAmount") == "5628.00"
    assert one(root, SUM + "/ram:DuePayableAmount") == "5628.00"
    assert one(root, "//ram:SpecifiedTradeAllowanceCharge[ram:ChargeIndicator/udt:Indicator='false']/ram:Reason[../ram:CategoryTradeTax]") == "Loyalty discount"
    assert one(root, "//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax/ram:BasisAmount") == "4690.00"
    assert one(root, "//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax/ram:CalculatedAmount") == "938.00"


def test_a_line_discount_is_a_line_allowance_and_the_unit_price_stays_the_one_the_customer_sees():
    root = parse(build_xml(snapshot()))
    runner = root.xpath("//ram:IncludedSupplyChainTradeLineItem[ram:SpecifiedTradeProduct/ram:Name='Runner']", namespaces=NS)[0]
    assert one(runner, ".//ram:NetPriceProductTradePrice/ram:ChargeAmount") == "180.00"
    assert one(runner, ".//ram:BilledQuantity") == "6"
    assert runner.xpath(".//ram:BilledQuantity/@unitCode", namespaces=NS) == ["DAY"]
    assert one(runner, ".//ram:SpecifiedTradeAllowanceCharge/ram:ActualAmount") == "81.00"
    # false = allowance (a discount); a true here would turn the customer's discount into a surcharge.
    assert one(runner, ".//ram:SpecifiedTradeAllowanceCharge/ram:ChargeIndicator/udt:Indicator") == "false"
    assert one(runner, ".//ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount") == "999.00"


def test_a_document_surcharge_is_a_charge_not_a_discount():
    data = snapshot()
    data["einvoice"]["lines"] = [data["einvoice"]["lines"][0]]  # 5 000.00 of lines ...
    data["totals"]["net"] = "5500.00"  # ... and 500.00 of surcharge on top
    data["totals"]["adjustments"] = [{"label": "Weekend surcharge", "amount": "500.00"}]
    data["totals"]["vat"] = [{"code": "AT-20", "rate": "20", "net": "5500.00", "vat": "1100.00", "gross": "6600.00"}]
    data["totals"].update(vat_total="1100.00", gross="6600.00")
    data["rows"] = [{"type": "adjustment", "label": "Weekend surcharge", "amount": "500.00"}]
    root = parse(build_xml(data))
    assert one(root, SUM + "/ram:ChargeTotalAmount") == "500.00"
    assert one(root, SUM + "/ram:AllowanceTotalAmount") == "0.00"
    assert one(root, "//ram:SpecifiedTradeAllowanceCharge[ram:ChargeIndicator/udt:Indicator='true']/ram:Reason") == "Weekend surcharge"
    assert one(root, SUM + "/ram:TaxBasisTotalAmount") == "5500.00"


def test_two_vat_rates_give_two_breakdown_rows_and_the_adjustment_lands_on_the_right_one():
    data = snapshot()
    data["einvoice"]["lines"] = [
        {"name": "Crew", "description": "", "unit": "DAY", "quantity": "1", "unit_price": "1000.00", "discount": None, "net": "1000.00", "tax_code": "AT-20"},
        {"name": "Book", "description": "", "unit": "C62", "quantity": "1", "unit_price": "100.00", "discount": None, "net": "100.00", "tax_code": "AT-10"},
    ]
    data["einvoice"]["tax"]["AT-10"] = {"category": "S", "rate": "10", "note": ""}
    # A 50.00 document discount, shared pro rata by the engine: 5.00 to the 10 % lines, 45.00 to the 20 % lines.
    data["totals"] = {
        "net": "1050.00", "adjustments": [{"label": "Rabatt", "amount": "-50.00"}],
        "vat": [
            {"code": "AT-10", "rate": "10", "net": "95.00", "vat": "9.50", "gross": "104.50"},
            {"code": "AT-20", "rate": "20", "net": "955.00", "vat": "191.00", "gross": "1146.00"},
        ],
        "vat_total": "200.50", "gross": "1250.50",
    }
    root = parse(build_xml(data))
    rows = root.xpath("//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax", namespaces=NS)
    assert sorted((one(r, "ram:RateApplicablePercent"), one(r, "ram:BasisAmount"), one(r, "ram:CalculatedAmount")) for r in rows) == [
        ("10", "95.00", "9.50"), ("20", "955.00", "191.00"),
    ]
    allowances = root.xpath("//ram:ApplicableHeaderTradeSettlement/ram:SpecifiedTradeAllowanceCharge", namespaces=NS)
    assert sorted((one(a, "ram:CategoryTradeTax/ram:RateApplicablePercent"), one(a, "ram:ActualAmount")) for a in allowances) == [("10", "5.00"), ("20", "45.00")]


# ─── Credit notes ───────────────────────────────────────────────────────────


def credit_note() -> dict:
    """What FilmBill stores: the invoice, negated everywhere."""
    data = snapshot(type="credit_note", number="KR-2026-0001", due_date=None, payment_terms="")
    data["corrects"] = {"number": "AR-2026-0001", "date": "2026-12-10", "reason": "Customer cancelled the shoot"}
    block = data["einvoice"]
    for line in block["lines"]:
        line["quantity"] = "-" + line["quantity"]
        line["net"] = "-" + line["net"]
        line["discount"] = "-" + line["discount"] if line["discount"] else None
    data["totals"] = {
        "net": "-4690.00", "adjustments": [{"label": "Loyalty discount", "amount": "1309.00"}],
        "vat": [{"code": "AT-20", "rate": "20", "net": "-4690.00", "vat": "-938.00", "gross": "-5628.00"}],
        "vat_total": "-938.00", "gross": "-5628.00",
    }
    data["rows"] = [{"type": "adjustment", "label": "Loyalty discount", "amount": "1309.00"}]
    return data


def test_a_credit_note_is_type_381_with_positive_amounts_and_names_the_invoice_it_corrects():
    root = parse(build_xml(credit_note()))
    assert one(root, "//rsm:ExchangedDocument/ram:TypeCode") == "381"
    assert one(root, SUM + "/ram:GrandTotalAmount") == "5628.00"
    assert one(root, SUM + "/ram:TaxBasisTotalAmount") == "4690.00"
    assert values(root, "//ram:BilledQuantity") == ["4", "6"]
    assert one(root, "//ram:InvoiceReferencedDocument/ram:IssuerAssignedID") == "AR-2026-0001"
    assert one(root, "//ram:InvoiceReferencedDocument/ram:FormattedIssueDateTime/*") == "20261210"
    assert one(root, "//rsm:ExchangedDocument/ram:IncludedNote/ram:Content") == "Customer cancelled the shoot"
    # The negated discount is a discount again, not a charge.
    assert one(root, "//ram:ApplicableHeaderTradeSettlement/ram:SpecifiedTradeAllowanceCharge/ram:ChargeIndicator/udt:Indicator") == "false"


# ─── Tax categories ─────────────────────────────────────────────────────────


def reverse_charge() -> dict:
    data = snapshot(recipient={"name": "Berlin Film GmbH", "vat_id": "DE123456789"})
    data["einvoice"]["tax"] = {"AT-20": {"category": "AE", "rate": "0", "note": "Reverse charge: the customer owes the tax."}}
    data["einvoice"]["buyer"].update(country="DE", street="Torstraße 1", zip="10119", city="Berlin")
    data["totals"]["vat"] = [{"code": "AT-20", "rate": "0", "net": "4690.00", "vat": "0.00", "gross": "4690.00"}]
    data["totals"].update(vat_total="0.00", gross="4690.00")
    return data


def test_reverse_charge_names_its_category_the_note_as_reason_and_both_vat_ids():
    root = parse(build_xml(reverse_charge()))
    tax = root.xpath("//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax", namespaces=NS)[0]
    assert one(tax, "ram:CategoryCode") == "AE"
    assert one(tax, "ram:RateApplicablePercent") == "0"
    assert one(tax, "ram:CalculatedAmount") == "0.00"
    assert one(tax, "ram:ExemptionReason") == "Reverse charge: the customer owes the tax."
    assert one(root, "//ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID") == "ATU12345678"
    assert one(root, "//ram:BuyerTradeParty/ram:SpecifiedTaxRegistration/ram:ID") == "DE123456789"
    assert one(root, "//ram:BuyerTradeParty/ram:PostalTradeAddress/ram:CountryID") == "DE"


def test_a_category_without_a_note_gets_a_standard_reason_in_the_documents_language():
    data = reverse_charge()
    data["einvoice"]["tax"]["AT-20"]["note"] = ""
    assert "Reverse Charge" in one(parse(build_xml(data)), "//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax/ram:ExemptionReason")


def test_reverse_charge_without_a_customer_vat_id_is_a_problem_in_plain_words():
    data = reverse_charge()
    data["recipient"]["vat_id"] = None
    assert [p.code for p in problems(data)] == ["buyer_vat"]
    assert problems(data)[0].message == "The customer has no VAT ID, which a reverse-charge or intra-community invoice needs. Add it on the customer's page."


def test_not_subject_to_vat_mixed_with_taxed_lines_is_refused():
    data = snapshot()
    data["einvoice"]["tax"]["AT-0"] = {"category": "O", "rate": "0", "note": ""}
    data["totals"]["vat"].append({"code": "AT-0", "rate": "0", "net": "0.00", "vat": "0.00", "gross": "0.00"})
    assert "mixed_not_subject" in [p.code for p in problems(data)]


# ─── What is missing ────────────────────────────────────────────────────────


def test_each_missing_fact_gets_one_sentence_that_names_whose_problem_it_is():
    data = snapshot()
    data["company"].update(vat_id="", tax_number="", city="")
    data["einvoice"]["buyer"]["country"] = None
    found = {p.code: p.message for p in problems(data)}
    assert found["seller_address"].startswith("Your company's address is incomplete.")
    assert found["seller_vat"] == "Your company has neither a VAT ID nor a tax number. Add one in Settings → Company."
    assert found["buyer_country"] == "The customer's address has no country. Add it on the customer's page."
    with pytest.raises(EInvoiceError) as caught:
        build_xml(data)
    assert "Your company has neither a VAT ID" in str(caught.value)


def test_a_snapshot_from_before_e_invoices_says_so():
    data = snapshot()
    del data["einvoice"]
    assert [p.code for p in problems(data)] == ["no_data"]


def test_an_invoice_with_no_due_date_and_no_terms_is_due_on_the_invoice_date():
    data = snapshot(due_date=None, payment_terms="")
    root = parse(build_xml(data))
    assert one(root, "//ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString") == "20261210"
    assert problems(data) == []


# ─── Totals that do not add up are never embedded ───────────────────────────


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["totals"].update(net="4691.00"),
        lambda d: d["totals"].update(vat_total="937.00"),
        lambda d: d["totals"].update(gross="5629.00"),
    ],
    ids=["net", "vat_total", "gross"],
)
def test_an_invoice_whose_figures_disagree_is_an_error_not_a_document(mutate):
    data = snapshot()
    mutate(data)
    with pytest.raises(EInvoiceError) as caught:
        build_xml(data)
    assert "Nothing was embedded" in str(caught.value)


# ─── Dates, parties, payment ────────────────────────────────────────────────


def test_a_service_period_is_stated_as_a_period_and_its_last_day_as_the_delivery_date():
    root = parse(build_xml(snapshot()))
    assert one(root, "//ram:BillingSpecifiedPeriod/ram:StartDateTime/udt:DateTimeString") == "20261201"
    assert one(root, "//ram:BillingSpecifiedPeriod/ram:EndDateTime/udt:DateTimeString") == "20261205"
    assert one(root, "//ram:ActualDeliverySupplyChainEvent/ram:OccurrenceDateTime/udt:DateTimeString") == "20261205"


def test_one_service_day_is_a_delivery_date_only():
    root = parse(build_xml(snapshot(service_period=["2026-12-03", "2026-12-03"])))
    assert one(root, "//ram:ActualDeliverySupplyChainEvent/ram:OccurrenceDateTime/udt:DateTimeString") == "20261203"


def test_parties_payment_and_references_are_carried_over():
    root = parse(build_xml(snapshot()))
    assert one(root, "//ram:SellerTradeParty/ram:Name") == "YON Studio OG"
    assert one(root, "//ram:SellerTradeParty/ram:PostalTradeAddress/ram:CountryID") == "AT"
    assert one(root, "//ram:BuyerTradeParty/ram:Name") == "ORF Enterprise"
    assert one(root, "//ram:BuyerTradeParty/ram:ID") == "K-0007"
    assert one(root, "//ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID") == "PO 4711"
    assert one(root, "//ram:PayeePartyCreditorFinancialAccount/ram:IBANID") == "AT611904300234573201"
    assert one(root, "//ram:SpecifiedTradeSettlementPaymentMeans/ram:TypeCode") == "58"
    assert one(root, "//ram:PaymentReference") == "AR-2026-0001"
    assert one(root, "//ram:SpecifiedTradePaymentTerms/ram:Description") == "Zahlbar innerhalb von 14 Tagen netto"
    assert one(root, "//ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString") == "20261224"


# ─── XRechnung ──────────────────────────────────────────────────────────────


def xrechnung() -> dict:
    data = snapshot()
    data["einvoice"]["buyer"]["leitweg_id"] = "04011000-1234512345-06"
    return data


def test_xrechnung_carries_its_guideline_the_leitweg_id_and_the_sellers_contact():
    root = parse(build_xml(xrechnung(), XRECHNUNG))
    assert one(root, "//ram:GuidelineSpecifiedDocumentContextParameter/ram:ID") == "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0"
    assert one(root, "//ram:BuyerReference") == "04011000-1234512345-06"
    assert one(root, "//ram:SellerTradeParty/ram:DefinedTradeContact/ram:PersonName") == "Anna Berger"
    assert one(root, "//ram:SellerTradeParty/ram:DefinedTradeContact/ram:TelephoneUniversalCommunication/ram:CompleteNumber") == "+43 1 2345678"
    assert root.xpath("//ram:BuyerTradeParty/ram:URIUniversalCommunication/ram:URIID/@schemeID", namespaces=NS) == ["0204"]


def test_xrechnung_without_leitweg_id_phone_email_or_bank_account_says_which():
    data = snapshot()
    data["company"].update(phone="", email="")
    data["company"]["bank"] = None
    found = {p.code for p in problems(data, XRECHNUNG)}
    assert found == {"leitweg", "seller_phone", "seller_email", "seller_iban"}
    assert problems(data, EN16931) == []


# ─── Lines ──────────────────────────────────────────────────────────────────


def test_quantity_period_and_factor_collapse_into_one_quantity_that_reproduces_the_amount():
    # 2 persons x 3 days x factor 1.5 = 9 days at 100.00 = 900.00
    assert effective_quantity("2", "3", "1.5", "100.0000", "900.00", "day") == ("9", "DAY", "100.00")
    assert effective_quantity("1", "1", "1", "49.9900", "49.99", "piece") == ("1", "C62", "49.99")
    assert effective_quantity("3", "2", "1", "12.5000", "75.00", "hour")[1] == "HUR"


def test_when_quantity_times_price_would_not_give_the_printed_amount_the_line_is_one_piece_at_that_amount():
    # 0.3333 x 3 x 0.3333 = 0.33323...: not four decimals, so no exact quantity exists.
    assert effective_quantity("0.3333", "3", "0.3333", "10.0000", "3.33", "day") == ("1", "C62", "3.33")
    # Exact quantity, but quantity x price rounds to 0.01 off the amount the page prints.
    assert effective_quantity("1", "1", "1.0001", "100.0000", "100.00", "day") == ("1", "C62", "100.00")


def test_a_plan_invoice_with_a_credit_balance_is_a_negative_quantity_never_a_negative_price():
    data = snapshot()
    data["totals"] = {
        "net": "-100.00", "adjustments": [], "billing": {"kind": "final", "label": "Final invoice"},
        "vat": [{"code": "AT-20", "rate": "20", "net": "-100.00", "vat": "-20.00", "gross": "-120.00"}],
        "vat_total": "-20.00", "gross": "-120.00",
    }
    data["einvoice"]["lines"] = [
        {"name": "Final invoice – AN-2026-0001", "description": "", "unit": "C62", "quantity": "-1", "unit_price": "100.00", "discount": None, "net": "-100.00", "tax_code": "AT-20"}
    ]
    root = parse(build_xml(data))
    assert one(root, "//ram:NetPriceProductTradePrice/ram:ChargeAmount") == "100.00"
    assert one(root, "//ram:BilledQuantity") == "-1"
    assert one(root, SUM + "/ram:GrandTotalAmount") == "-120.00"


def test_the_xml_is_deterministic_for_the_same_snapshot():
    assert build_xml(snapshot()) == build_xml(copy.deepcopy(snapshot()))
    assert Decimal(one(parse(build_xml(snapshot())), SUM + "/ram:GrandTotalAmount")) == Decimal("5628.00")


def test_the_companys_own_note_is_in_the_structured_data_too():
    notes = "//rsm:ExchangedDocument/ram:IncludedNote/ram:Content"
    assert values(parse(build_xml(snapshot())), notes) == []
    xml = build_xml(snapshot(notes_text="Es gelten unsere AGB."))
    assert values(parse(xml), notes) == ["Es gelten unsere AGB."]
