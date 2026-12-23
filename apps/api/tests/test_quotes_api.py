"""Quotes through the API (Q1). Real PostgreSQL.

**The world.** An Austrian company with its tax pack, catalog and number
series seeded the way a new company gets them, and a full letterhead; a
second company with its own owner and a quote of its own, for isolation.
Three customers: ORF (Vienna, domestic), Berlin Film GmbH (a German VAT ID
with a VALID VIES check — reverse charge) and Hamburg Media GmbH (a German VAT
ID that was never checked). One project, "Spot Sommer 2026", whose client is
ORF, and its budgets built through the budget API — so the quote is copied
from what the budget sheet itself shows, not from a hand-made row.

The bucket is the in-memory `FakeS3`; Gotenberg is stubbed at
`pdf_service.requests.post` (the last call before the network) wherever a
test is about what is SENT and STORED — the stub's PDF embeds a hash of the
HTML, so two different pages give two different files. The real Gotenberg is
used by the tests that read a PDF's text: skipped locally without one and
FAILED in CI without one.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
import requests
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from apps.api.middleware.company import Membership
from apps.api.models.audit import AuditEvent
from apps.api.models.company import Company, CompanyMembership, CompanyRole
from apps.api.models.document import Document, DocumentDispatch, DocumentVersion
from apps.api.models.party import PartyVatCheck
from apps.api.models.project import Budget
from apps.api.models.site_settings import SiteSettings
from apps.api.models.user import User
from apps.api.services import audit, catalog_service, number_series, party_service, quote_service, tax_service

from .company_factories import (
    auth_headers,
    grant,
    make_bank_account,
    make_company,
    make_party,
    make_party_address,
    make_superadmin,
    make_user,
)
from .document_helpers import remote_references
from .test_device_picture import FakeS3

# Not read inside tests: a run that crosses midnight made a test compare the server's "today" to this import-time one (2026-12-10). Use date.today() at the call.
TODAY = date.today()
YEAR = TODAY.year
#: A unit cost no price in these budgets has, in both spellings a page could
#: print it. If it shows up anywhere a customer can see, the cost side leaked.
SECRET_COST = "4321.98"
SECRET_COST_DE = "4.321,98"
SECRET_COST_EN = "4,321.98"


# ─── Fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def s3(monkeypatch):
    fake = FakeS3()
    monkeypatch.setattr("apps.api.services.s3_service.get_s3_client", lambda *a, **k: fake)
    return fake


def _stub_pdf(tag: bytes) -> bytes:
    """A real, readable one-page PDF that carries `tag` — what the stub answers
    with. It has to be a PDF a reader can open, not a string that starts with
    %PDF: invoices are converted to PDF/A by pypdf after Gotenberg answers, and
    that step reads the file (a stub that is not a PDF would test the stub)."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
    ]
    out = b"%PDF-1.4\n% stub " + tag + b"\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


class _PdfResponse:
    def __init__(self, html: bytes, status_code: int = 200):
        self.status_code = status_code
        self.content = _stub_pdf(hashlib.sha256(html).hexdigest().encode())
        self.text = "" if status_code == 200 else "boom"


@pytest.fixture
def gotenberg_stub(monkeypatch):
    """What the PDF route SENDS: every index.html and footer.html, in order.
    `fail` makes the next calls answer 503, as a Gotenberg that is down;
    `fail_embed` fails only the e-invoice step. `xml` is every XML sent to be
    embedded in an invoice's PDF."""
    state = {"pages": [], "footers": [], "fail": False, "fail_embed": False, "xml": []}
    lock = threading.Lock()

    def post(url, files=None, data=None, timeout=None):
        if url.endswith("/forms/pdfengines/factur-x"):
            # The e-invoice step: the PDF that came in, with the XML "inside".
            pdf = next(f[1][1] for f in files if f[1][0] == "document.pdf")
            xml = next(f[1][1] for f in files if f[1][0] == "factur-x.xml")
            with lock:
                state["xml"].append(xml)
            if state["fail"] or state["fail_embed"]:
                return _PdfResponse(pdf, status_code=503)
            response = _PdfResponse(pdf)
            response.content = pdf + b"\n%%FACTUR-X " + hashlib.sha256(xml).hexdigest().encode()
            return response
        page = next(f[1][1] for f in files if f[1][0] == "index.html")
        footer = next((f[1][1] for f in files if f[1][0] == "footer.html"), b"")
        with lock:
            state["pages"].append(page)
            state["footers"].append(footer)
        if state["fail"]:
            return _PdfResponse(page, status_code=503)
        return _PdfResponse(page + footer)

    monkeypatch.setattr("apps.api.services.pdf_service.requests.post", post)
    return state


@pytest.fixture
def gotenberg():
    from apps.api.config import settings

    url = settings.gotenberg_url.rstrip("/")
    try:
        healthy = requests.get(f"{url}/health", timeout=5).status_code == 200
    except requests.RequestException:
        healthy = False
    if not healthy:
        reason = f"no Gotenberg answers at {url}/health."
        if os.environ.get("CI"):
            pytest.fail(f"This test needs a real Gotenberg and {reason} In CI the workflow starts one; a skip is a check nobody ran.")
        pytest.skip(reason)
    return url


def _vies_valid(db, company, party, country):
    tax_id = party_service.primary_tax_id(db, party)
    db.add(
        PartyVatCheck(
            company_id=company.id, party_id=party.id, tax_id_id=tax_id.id, vat_id=tax_id.value, country=country,
            kind="vat", provider="vies", status="valid", response={},
        )
    )
    db.commit()


def _seed(db, company):
    tax_service.seed_tax_configuration(db, company=company)
    catalog_service.seed_catalog(db, company=company)
    number_series.seed_number_series(db, company_id=company.id)
    db.commit()


@pytest.fixture
def world(pg_db, pg_client):
    db = pg_db
    db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(db)
    company = make_company(
        db, "YON Studio OG", address_country="AT", address_street="Neubaugasse 1", address_zip="1070",
        address_city="Wien", vat_id="ATU12345678", register_number="FN 123456a", register_court="Handelsgericht Wien",
        email="office@yon.example", phone="+43 1 2345678", managing_directors="Anna Berger",
    )
    make_bank_account(db, company)
    _seed(db, company)
    people = {}
    for role in CompanyRole:
        user = make_user(db, f"q1-{role.value}@example.com")
        user.first_name, user.last_name = role.value.capitalize(), "Tester"
        grant(db, company, user, role)
        people[role.value] = user
    db.commit()

    other = make_company(db, "Other Films GmbH", address_country="DE")
    _seed(db, other)
    stranger = make_user(db, "q1-other-owner@example.com")
    grant(db, other, stranger, CompanyRole.owner)

    orf = make_party(db, company, name="ORF Enterprise", is_customer=True, vat_id="ATU16360407", party_number="K-1001")
    make_party_address(db, company, orf, street="Würzburggasse 30", zip="1136", city="Wien", country="AT")
    berlin = make_party(db, company, name="Berlin Film GmbH", is_customer=True, vat_id="DE123456789", tax_country="DE")
    make_party_address(db, company, berlin, street="Torstraße 1", zip="10119", city="Berlin", country="DE")
    _vies_valid(db, company, berlin, "DE")
    hamburg = make_party(db, company, name="Hamburg Media GmbH", is_customer=True, vat_id="DE987654321", tax_country="DE")
    make_party_address(db, company, hamburg, street="Elbchaussee 2", zip="22763", city="Hamburg", country="DE")
    supplier = make_party(db, company, name="Kamera Verleih", is_supplier=True)
    other_customer = make_party(db, other, name="Fremdkunde AG", is_customer=True)

    w = {
        "db": db, "company": company, "other": other, "people": people, "stranger": stranger,
        "orf": orf, "berlin": berlin, "hamburg": hamburg, "supplier": supplier, "other_customer": other_customer,
    }
    response = pg_client.post(
        "/projects", headers=_h(w),
        json={"name": "Spot Sommer 2026", "start_date": "2026-06-01", "client_party_id": str(orf.id)},
    )
    assert response.status_code == 201, response.text
    w["project"] = response.json()
    return w


def _h(world, role: str = "owner"):
    if role == "stranger":
        return auth_headers(world["stranger"], world["other"])
    return auth_headers(world["people"][role], world["company"])


# ─── Budgets, built through the budget API ──────────────────────────────────


def _post(client, world, path, body=None, expect=201, role="owner"):
    response = client.post(path, headers=_h(world, role), json=body if body is not None else {})
    assert response.status_code == expect, response.text
    return response.json()


def _budget(client, world, name="Estimate", *, primary=True):
    budget = _post(client, world, f"/projects/{world['project']['id']}/budgets", {"name": name})
    if primary:
        _post(client, world, f"/budgets/{budget['id']}/set-primary", expect=200)
    return budget


def _section(client, world, budget_id, name, parent_id=None):
    body = {"name": name}
    if parent_id:
        body["parent_id"] = parent_id
    return _post(client, world, f"/budgets/{budget_id}/sections", body)


def _line(client, world, budget_id, section_id, description, **body):
    body = {"section_id": section_id, "description": description, "kind": "labor", **body}
    body.setdefault("unit_price", "100.00")
    body.setdefault("unit_cost", SECRET_COST)
    return _post(client, world, f"/budgets/{budget_id}/lines", body)


def _example(client, world):
    """The S1 example budget the budget screen offers, made primary."""
    budget = _post(client, world, f"/projects/{world['project']['id']}/budgets/example")
    _post(client, world, f"/budgets/{budget['id']}/set-primary", expect=200)
    return budget


def _factors_budget(client, world):
    """Nested sections, a factor, a percent line discount, an amount
    discount, a section surcharge and a budget-wide discount."""
    budget = _budget(client, world, "Factors")
    crew = _section(client, world, budget["id"], "Crew")
    camera = _section(client, world, budget["id"], "Camera")
    lenses = _section(client, world, budget["id"], "Lenses", parent_id=camera["id"])
    _line(client, world, budget["id"], crew["id"], "Director", quantity="1", period_value="4", unit_price="1250.00")
    _line(client, world, budget["id"], crew["id"], "Runner", quantity="2", period_value="3", unit_price="180.00",
          discount_mode="percent", discount_value="7.5")
    _line(client, world, budget["id"], camera["id"], "Alexa 35", kind="equipment_rental", quantity="1", period_value="5",
          factor="3.5", unit_price="890.00")
    _line(client, world, budget["id"], lenses["id"], "Signature Primes", kind="equipment_rental", quantity="1", period_value="5",
          factor="3.5", unit_price="420.00", discount_mode="amount", discount_value="55.55")
    _post(client, world, f"/budgets/{budget['id']}/adjustments",
          {"label": "Weekend surcharge", "type": "surcharge", "mode": "percent", "value": "12.5", "section_id": crew["id"]})
    _post(client, world, f"/budgets/{budget['id']}/adjustments",
          {"label": "Loyalty discount", "type": "discount", "mode": "percent", "value": "3"})
    return budget


def _rounding_budget(client, world):
    """Prices and quantities whose products have a third and fourth decimal."""
    budget = _budget(client, world, "Rounding")
    misc = _section(client, world, budget["id"], "Misc")
    _line(client, world, budget["id"], misc["id"], "Fuel", kind="other", quantity="3", period_value="1",
          period_unit="flat", unit_price="33.335")
    _line(client, world, budget["id"], misc["id"], "Catering", kind="other", quantity="7", period_value="1.5",
          period_unit="flat", unit_price="12.345", discount_mode="percent", discount_value="2.5")
    _line(client, world, budget["id"], misc["id"], "Parking", kind="other", quantity="1", period_value="1",
          period_unit="flat", unit_price="0.005")
    return budget


def _fee_locked_budget(client, world):
    """The factors budget with an 8 % production fee on everything, locked —
    the state a budget is in once the customer has said yes to it."""
    budget = _factors_budget(client, world)
    response = client.put(f"/budgets/{budget['id']}/production-fee", headers=_h(world), json={"enabled": True, "percent": "8"})
    assert response.status_code == 200, response.text
    _post(client, world, f"/budgets/{budget['id']}/lock", expect=200)
    return budget


def _baseline_net(client, world, budget_id):
    response = client.get(f"/budgets/{budget_id}/calculated", headers=_h(world))
    assert response.status_code == 200, response.text
    return response.json()["totals"]["baseline"]["net"]


# ─── Quotes ─────────────────────────────────────────────────────────────────


def _create(client, world, budget, party=None, expect=201, role="owner", **body):
    payload = {"budget_id": budget["id"], "party_id": str((party or world["orf"]).id), **body}
    response = client.post("/quotes", headers=_h(world, role), json=payload)
    assert response.status_code == expect, response.text
    return response.json()


def _get(client, world, quote_id, role="owner"):
    response = client.get(f"/quotes/{quote_id}", headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()


def _finalize(client, world, quote_id, expect=200, **body):
    response = client.post(f"/quotes/{quote_id}/finalize", headers=_h(world), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def _preview(client, world, quote_id):
    response = client.get(f"/quotes/{quote_id}/preview", headers=_h(world))
    assert response.status_code == 200, response.text
    return response.json()["html"]


def _visible(html: str) -> str:
    """The text a reader sees: tags and styles removed, entities kept."""
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# ─── Totals equal the budget ────────────────────────────────────────────────


BUILDERS = {
    "example": _example,  # S1: crew discount, production fee, four groups
    "factors": _factors_budget,  # nested groups, factor, line discounts, section surcharge, budget discount
    "fee_locked": _fee_locked_budget,  # the same with an 8 % fee, locked
    "rounding": _rounding_budget,  # third and fourth decimals
}


@pytest.mark.parametrize("builder", list(BUILDERS))
def test_the_quote_net_equals_the_budget_quote_total_to_the_cent(pg_client, world, builder):
    budget = BUILDERS[builder](pg_client, world)
    expected = _baseline_net(pg_client, world, budget["id"])
    quote = _create(pg_client, world, budget)
    assert quote["totals"]["net"] == expected
    assert quote["net"] == expected
    # Domestic customer: every line 20 %, and the gross is net + VAT from the engine.
    assert [Decimal(row["rate"]) for row in quote["totals"]["vat"]] == [Decimal("20")]
    gross = Decimal(quote["totals"]["gross"])
    assert gross == Decimal(quote["totals"]["net"]) + Decimal(quote["totals"]["vat_total"])
    print(f"Q1-TOTALS {builder}: budget baseline net {expected} = quote net {quote['totals']['net']}, gross {quote['totals']['gross']}")


def test_the_s1_example_quotes_its_known_net(pg_client, world):
    """The S1 figure the budget tests pin, independent of either screen."""
    quote = _create(pg_client, world, _example(pg_client, world))
    assert quote["totals"]["net"] == "12517.20"


def test_vat_is_taken_once_on_the_sum_of_nets_not_per_line(pg_client, world):
    """Three lines of €0.03. VAT per line would be 0.006 → 0.01, three times:
    €0.03. VAT on the sum of nets, as §5.6 says, is 0.09 × 20 % = 0.018 →
    €0.02. The two methods differ by a cent; the quote takes the second."""
    budget = _budget(pg_client, world, "Cents")
    misc = _section(pg_client, world, budget["id"], "Misc")
    for name in ("Clip", "Tape", "Pin"):
        _line(pg_client, world, budget["id"], misc["id"], name, kind="other", period_unit="flat", unit_price="0.03")
    quote = _create(pg_client, world, budget)
    assert [l["net"] for l in quote["lines"]] == ["0.03", "0.03", "0.03"]
    assert quote["totals"]["net"] == "0.09"
    assert quote["totals"]["vat_total"] == "0.02"
    assert quote["totals"]["gross"] == "0.11"


def test_a_rounding_golden_case(pg_client, world):
    """Hand-worked. A budget price is money, so it is saved to the cent,
    half up: 33.335 → 33.34, 12.345 → 12.35, 0.005 → 0.01.

    * Fuel: 3 × 33.34 = 100.02.
    * Catering: 7 × 1.5 × 12.35 = 129.675; the 2.5 % discount is taken from
      the unrounded amount, 3.241875, leaving 126.433125 → 126.43. (Rounding
      first would give 129.68 − 3.242 = 126.44: the cent this case is about.)
    * Parking: 1 × 0.01 = 0.01.

    Net 226.46; VAT 20 % of the net, once: 45.292 → 45.29; gross 271.75."""
    quote = _create(pg_client, world, _rounding_budget(pg_client, world))
    nets = {line["name"]: line["net"] for line in quote["lines"]}
    assert nets == {"Fuel": "100.02", "Catering": "126.43", "Parking": "0.01"}
    assert quote["totals"]["net"] == "226.46"
    assert quote["totals"]["vat_total"] == "45.29"
    assert quote["totals"]["gross"] == "271.75"


# ─── Tax ────────────────────────────────────────────────────────────────────


def _code_row(world, code):
    from apps.api.models.tax import TaxCode

    return world["db"].query(TaxCode).filter(TaxCode.company_id == world["company"].id, TaxCode.code == code).one()


def test_a_domestic_customer_gets_20_percent_on_every_line(pg_client, world):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    codes = {line["tax_code"] for line in quote["lines"]}
    assert len(codes) == 1
    assert {Decimal(line["tax_rate"]) for line in quote["lines"]} == {Decimal("20")}
    assert [Decimal(row["rate"]) for row in quote["totals"]["vat"]] == [Decimal("20")]
    assert quote["totals"]["vat_total"] == str((Decimal(quote["totals"]["net"]) * Decimal("0.2")).quantize(Decimal("0.01")))
    assert quote["warnings"] == []


def test_reverse_charge_with_a_verified_vat_id_prints_the_note_in_the_quote_language(pg_client, world):
    import html as htmllib

    quote = _create(pg_client, world, _factors_budget(pg_client, world), party=world["berlin"])
    assert quote["totals"]["vat_total"] == "0.00"
    assert quote["totals"]["gross"] == quote["totals"]["net"]
    (code,) = {line["tax_code"] for line in quote["lines"]}
    notes = _code_row(world, code).legal_notes
    assert notes.get("de") and notes.get("en") and notes["de"] != notes["en"]

    german = htmllib.unescape(_visible(_preview(pg_client, world, quote["id"])))
    assert notes["de"] in german and notes["en"] not in german
    assert "DE123456789" in german  # the customer's VAT ID is on the page

    response = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"language": "en"})
    assert response.status_code == 200, response.text
    english = htmllib.unescape(_visible(_preview(pg_client, world, quote["id"])))
    assert notes["en"] in english and notes["de"] not in english


def test_an_unverified_vat_id_warns_and_does_not_block(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world), party=world["hamburg"])
    assert any("not verified" in w for w in quote["warnings"])
    assert all(Decimal(line["tax_rate"]) == Decimal("20") for line in quote["lines"])  # no reverse charge
    check = pg_client.get(f"/quotes/{quote['id']}/finalize-check", headers=_h(world)).json()
    flagged = [c for c in check["checks"] if c["code"] == "vat_id_not_verified"]
    assert flagged and flagged[0]["blocking"] is False
    assert _finalize(pg_client, world, quote["id"])["status"] == "finalized"


def _other_code(quote):
    proposed = quote["lines"][0]["tax_code"]
    rate = quote["lines"][0]["tax_rate"]
    return next(c["code"] for c in quote["tax_codes"] if c["code"] != proposed and c["rate"] != rate)


def test_a_line_tax_override_needs_a_reason_and_is_audited(pg_client, world):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    line = quote["lines"][0]
    other = _other_code(quote)
    refused = pg_client.patch(f"/quotes/{quote['id']}/lines/{line['id']}", headers=_h(world), json={"tax_override_code": other})
    assert refused.status_code == 422
    assert "Say why" in refused.json()["detail"]

    reason = "Customer confirmed the reduced rate in writing"
    done = pg_client.patch(
        f"/quotes/{quote['id']}/lines/{line['id']}", headers=_h(world),
        json={"tax_override_code": other, "tax_override_reason": reason},
    )
    assert done.status_code == 200, done.text
    changed = next(l for l in done.json()["lines"] if l["id"] == line["id"])
    assert changed["tax_code"] == other
    assert changed["tax_proposed_code"] == line["tax_code"]  # the yellow warning's "would have been"
    world["db"].expire_all()
    event = (
        world["db"].query(AuditEvent)
        .filter(AuditEvent.entity_id == uuid.UUID(line["id"]), AuditEvent.action == "quote.tax_override")
        .one()
    )
    assert event.reason == reason
    check = pg_client.get(f"/quotes/{quote['id']}/finalize-check", headers=_h(world)).json()
    assert any(c["code"] == "tax_overrides" and line["name"] in c["message"] for c in check["checks"])


def test_a_document_tax_override_needs_a_reason_and_is_audited(pg_client, world):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    other = _other_code(quote)
    refused = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"tax_override_code": other})
    assert refused.status_code == 422
    done = pg_client.patch(
        f"/quotes/{quote['id']}", headers=_h(world),
        json={"tax_override_code": other, "tax_override_reason": "Export of services outside the EU"},
    )
    assert done.status_code == 200, done.text
    assert {l["tax_code"] for l in done.json()["lines"]} == {other}
    world["db"].expire_all()
    event = (
        world["db"].query(AuditEvent)
        .filter(AuditEvent.entity_id == uuid.UUID(quote["id"]), AuditEvent.action == "quote.tax_override")
        .one()
    )
    assert event.reason == "Export of services outside the EU"


# ─── Nothing from the cost side ─────────────────────────────────────────────


def test_no_cost_figure_reaches_the_quote_the_page_or_the_snapshot(pg_client, world, s3, gotenberg_stub):
    budget = _factors_budget(pg_client, world)
    calc = pg_client.get(f"/budgets/{budget['id']}/calculated", headers=_h(world)).json()
    cost_total = calc["totals"]["baseline"]["cost"]
    margin = calc["totals"]["baseline"]["margin"]
    quote = _create(pg_client, world, budget)
    forbidden = [SECRET_COST, SECRET_COST_DE, SECRET_COST_EN, cost_total, margin, "unit_cost", "margin"]

    detail = json.dumps(_get(pg_client, world, quote["id"]))
    page = _preview(pg_client, world, quote["id"])
    finalized = _finalize(pg_client, world, quote["id"])
    world["db"].expire_all()
    snapshot = json.dumps(world["db"].query(DocumentVersion).filter_by(document_id=uuid.UUID(quote["id"])).one().snapshot)
    sent = b"".join(gotenberg_stub["pages"] + gotenberg_stub["footers"]).decode()
    listing = json.dumps(pg_client.get("/quotes", headers=_h(world)).json())

    # The positive marker: the price side IS there, so the scan looks at a real page.
    assert "Signature Primes" in page and "Signature Primes" in snapshot and quote["totals"]["net"] in detail
    for where, body in (("detail", detail), ("preview", page), ("snapshot", snapshot), ("sent PDF page", sent),
                        ("list", listing), ("finalized", json.dumps(finalized))):
        # Numbers anywhere in the markup; words only in what a reader sees,
        # because CSS says `margin` on every page.
        readable = body if where in ("detail", "snapshot", "list", "finalized") else _visible(body)
        for value in forbidden:
            haystack = readable if value.isalpha() or "_" in value else body
            assert value not in haystack, f"the cost side leaked into the {where}: {value!r}"


# ─── Numbering ──────────────────────────────────────────────────────────────


def _quote_numbers(world):
    """Numbers allocated to quotes — not the project's own (PRJ-…)."""
    from apps.api.models.number_series import NumberAllocation

    return [a.number for a in world["db"].query(NumberAllocation).filter(NumberAllocation.entity_type == "documents")]


def _drafts(client, world, n):
    budget = _factors_budget(client, world)
    return [_create(client, world, budget) for _ in range(n)]


def test_numbers_are_taken_at_finalize_in_order_without_gaps(pg_client, world, s3, gotenberg_stub):
    drafts = _drafts(pg_client, world, 3)
    assert all(d["number"] is None for d in drafts)
    numbers = [_finalize(pg_client, world, d["id"])["number"] for d in drafts]
    assert numbers == [f"AN-{YEAR}-0001", f"AN-{YEAR}-0002", f"AN-{YEAR}-0003"]
    world["db"].expire_all()
    event = world["db"].query(AuditEvent).filter(
        AuditEvent.entity_id == uuid.UUID(drafts[0]["id"]), AuditEvent.action == "quote.finalized"
    ).one()
    assert numbers[0] in json.dumps(event.changes)


def test_a_failed_pdf_gives_the_number_back(pg_client, world, s3, gotenberg_stub):
    first, second = _drafts(pg_client, world, 2)
    gotenberg_stub["fail"] = True
    response = pg_client.post(f"/quotes/{first['id']}/finalize", headers=_h(world), json={})
    assert response.status_code == 502
    assert "PDF service" in response.json()["detail"]
    after = _get(pg_client, world, first["id"])
    assert after["status"] == "draft" and after["number"] is None
    world["db"].expire_all()
    assert _quote_numbers(world) == []
    assert world["db"].query(DocumentVersion).count() == 0
    assert s3.objects == {}

    gotenberg_stub["fail"] = False
    assert _finalize(pg_client, world, second["id"])["number"] == f"AN-{YEAR}-0001"
    assert _finalize(pg_client, world, first["id"])["number"] == f"AN-{YEAR}-0002"
    world["db"].expire_all()
    assert sorted(_quote_numbers(world)) == [f"AN-{YEAR}-0001", f"AN-{YEAR}-0002"]


def test_concurrent_finalizes_take_distinct_gap_free_numbers(pg_engine, pg_client, world, s3, gotenberg_stub):
    """Eight drafts finalized at once, each in its own session, as eight
    requests would be. The series row lock is what keeps them apart."""
    drafts = _drafts(pg_client, world, 8)
    world["db"].commit()
    Session = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    ready = threading.Barrier(len(drafts))
    taken, errors = [], []
    lock = threading.Lock()
    owner_id, company_id = world["people"]["owner"].id, world["company"].id

    def worker(quote_id):
        session = Session()
        try:
            user = session.get(User, owner_id)
            company = session.get(Company, company_id)
            record = session.query(CompanyMembership).filter_by(user_id=owner_id, company_id=company_id).one()
            membership = Membership(user=user, company=company, record=record)
            doc = quote_service.quote(session, membership, uuid.UUID(quote_id))
            ready.wait(timeout=60)
            done = quote_service.finalize(
                session, membership, doc, document_date=None, valid_until=None, confirm_out_of_order=False,
                actor=audit.actor_from(membership=membership),
            )
            number = done.number
            session.commit()
            with lock:
                taken.append(number)
        except BaseException as exc:  # noqa: BLE001 - reported below
            session.rollback()
            with lock:
                errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(d["id"],), daemon=True) for d in drafts]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=180)
    assert not errors, errors[:3]
    assert sorted(taken) == [f"AN-{YEAR}-{n:04d}" for n in range(1, 9)]


def _twice_at_once(pg_engine, world, quote_id, action):
    """Run `action(session, membership, doc)` in two sessions released by one
    barrier, as two clicks on the same button would. Returns (results, errors)."""
    Session = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    ready = threading.Barrier(2)
    results, errors = [], []
    lock = threading.Lock()
    owner_id, company_id = world["people"]["owner"].id, world["company"].id

    def worker():
        session = Session()
        try:
            user = session.get(User, owner_id)
            company = session.get(Company, company_id)
            record = session.query(CompanyMembership).filter_by(user_id=owner_id, company_id=company_id).one()
            membership = Membership(user=user, company=company, record=record)
            doc = quote_service.quote(session, membership, uuid.UUID(quote_id))
            ready.wait(timeout=60)
            result = action(session, membership, doc)
            session.commit()
            with lock:
                results.append(result)
        except BaseException as exc:  # noqa: BLE001 - reported by the caller
            session.rollback()
            with lock:
                errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=180)
    return results, errors


def test_the_same_draft_finalized_twice_at_once_takes_one_number_and_the_other_is_told_why(
    pg_engine, pg_client, world, s3, gotenberg_stub
):
    """Two clicks on Finalize for one draft. The document row lock makes the
    second wait and then see a finalized quote — a conflict that says so —
    instead of reaching the database's unique constraint as a crash."""
    (draft,) = _drafts(pg_client, world, 1)
    world["db"].commit()

    def finalize(session, membership, doc):
        return quote_service.finalize(
            session, membership, doc, document_date=None, valid_until=None, confirm_out_of_order=False,
            actor=audit.actor_from(membership=membership),
        ).number

    taken, errors = _twice_at_once(pg_engine, world, draft["id"], finalize)
    assert taken == [f"AN-{YEAR}-0001"]
    assert len(errors) == 1 and isinstance(errors[0], quote_service.QuoteConflict), errors
    assert "finalized" in str(errors[0])
    world["db"].expire_all()
    assert _quote_numbers(world) == [f"AN-{YEAR}-0001"]
    assert world["db"].query(DocumentVersion).filter_by(document_id=uuid.UUID(draft["id"])).count() == 1


def test_new_version_clicked_twice_at_once_makes_two_separate_copies_called_v2_and_v3(
    pg_engine, pg_client, world, s3, gotenberg_stub
):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    _finalize(pg_client, world, quote["id"])
    world["db"].commit()

    def new_version(session, membership, doc):
        return quote_service.new_version(session, membership, doc, actor=audit.actor_from(membership=membership)).title

    made, errors = _twice_at_once(pg_engine, world, quote["id"], new_version)
    assert errors == []
    original = _get(pg_client, world, quote["id"])["title"]
    assert sorted(made) == [f"{original} V2", f"{original} V3"]


def test_a_backdated_quote_needs_a_confirmation_that_is_audited(pg_client, world, s3, gotenberg_stub):
    later, earlier = date.today(), date.today() - timedelta(days=1)
    if earlier.year != later.year:
        later, earlier = date.today() + timedelta(days=1), date.today()
    first, second = _drafts(pg_client, world, 2)
    _finalize(pg_client, world, first["id"], document_date=later.isoformat())

    check = pg_client.get(f"/quotes/{second['id']}/finalize-check", headers=_h(world), params={"document_date": earlier.isoformat()}).json()
    assert check["out_of_order"] is not None
    refused = pg_client.post(f"/quotes/{second['id']}/finalize", headers=_h(world), json={"document_date": earlier.isoformat()})
    assert refused.status_code == 409
    assert "Confirm" in refused.json()["detail"]
    assert _get(pg_client, world, second["id"])["number"] is None

    done = _finalize(pg_client, world, second["id"], document_date=earlier.isoformat(), confirm_out_of_order=True)
    assert done["number"] == f"AN-{later.year}-0002" and done["document_date"] == earlier.isoformat()
    world["db"].expire_all()
    event = world["db"].query(AuditEvent).filter(
        AuditEvent.entity_id == uuid.UUID(second["id"]), AuditEvent.action == "quote.backdated_confirmed"
    ).one()
    assert event.reason


# ─── Immutability, downloads, versions ──────────────────────────────────────


def test_a_finalized_quote_cannot_be_changed(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    _finalize(pg_client, world, quote["id"])
    line = quote["lines"][0]
    for method, path, body in (
        ("patch", f"/quotes/{quote['id']}", {"title": "Changed"}),
        ("post", f"/quotes/{quote['id']}/lines", {"name": "Extra line"}),
        ("patch", f"/quotes/{quote['id']}/lines/{line['id']}", {"unit_price": "1.00"}),
        ("post", f"/quotes/{quote['id']}/lines/{line['id']}/remove", None),
        ("post", f"/quotes/{quote['id']}/finalize", {}),
    ):
        response = getattr(pg_client, method)(path, headers=_h(world), json=body)
        assert response.status_code == 409, (path, response.text)
    assert _get(pg_client, world, quote["id"])["lines"][0]["unit_price"] == line["unit_price"]


def test_stored_versions_and_dispatches_refuse_update_and_delete_in_the_database(pg_db, pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    _finalize(pg_client, world, quote["id"])
    pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world))
    for statement in (
        "UPDATE document_versions SET pdf_sha256 = 'x'",
        "DELETE FROM document_versions",
        "UPDATE document_dispatches SET method = 'emailed'",
        "DELETE FROM document_dispatches",
    ):
        with pytest.raises(DBAPIError):
            pg_db.execute(text(statement))
        pg_db.rollback()


def test_the_download_is_the_stored_pdf_never_a_new_render(pg_client, pg_db, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    done = _finalize(pg_client, world, quote["id"])
    version = done["versions"][-1]
    renders = len(gotenberg_stub["pages"])

    # Change what a re-render would print: the company's name and the theme.
    world["company"].legal_name = "Renamed Studio GmbH"
    pg_db.commit()

    first = pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world))
    second = pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world))
    assert first.status_code == 200 and second.status_code == 200
    assert first.content == second.content
    assert hashlib.sha256(first.content).hexdigest() == version["pdf_sha256"]
    assert len(gotenberg_stub["pages"]) == renders, "a download rendered the quote again"
    assert first.headers["content-disposition"].endswith(f'{done["number"]}.pdf"')
    world["db"].expire_all()
    methods = [d.method for d in world["db"].query(DocumentDispatch).filter_by(document_id=uuid.UUID(quote["id"]))]
    assert methods == ["downloaded", "downloaded"]


def test_looking_at_the_stored_pdf_in_the_review_window_is_not_a_download(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    _finalize(pg_client, world, quote["id"])
    looked = pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world), params={"log_download": "false"})
    assert looked.status_code == 200 and looked.content.startswith(b"%PDF")
    world["db"].expire_all()
    assert world["db"].query(DocumentDispatch).filter_by(document_id=uuid.UUID(quote["id"])).count() == 0
    downloaded = pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world))
    assert downloaded.content == looked.content
    world["db"].expire_all()
    assert [d.method for d in world["db"].query(DocumentDispatch).filter_by(document_id=uuid.UUID(quote["id"]))] == ["downloaded"]


def test_a_stored_pdf_that_changed_is_refused(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    _finalize(pg_client, world, quote["id"])
    key = next(iter(s3.objects))
    s3.objects[key] = b"%PDF-1.4 tampered"
    response = pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world))
    assert response.status_code == 500
    assert "no longer matches" in response.json()["detail"]


def test_a_new_version_is_a_complete_separate_quote_that_takes_its_own_number(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"title": "Winter shoot", "reference": "PO-7"})
    v1 = _finalize(pg_client, world, quote["id"])
    v1_hash = v1["versions"][0]["pdf_sha256"]
    _post(pg_client, world, f"/quotes/{quote['id']}/mark-sent", {"note": "Sent by mail to the agency"}, expect=200)

    v2 = _post(pg_client, world, f"/quotes/{quote['id']}/new-version")
    assert v2["title"] == "Winter shoot V2"
    assert v2["status"] == "draft" and v2["number"] is None and v2["version"] == 1
    assert v2["chain_id"] != v1["chain_id"] and v2["id"] != v1["id"]
    assert v2["reference"] == "PO-7" and v2["customer_name"] == v1["customer_name"]
    assert len(v2["lines"]) == len(v1["lines"]) > 1
    assert sorted((l["name"], l["quantity"], l["unit_price"]) for l in v2["lines"]) == sorted(
        (l["name"], l["quantity"], l["unit_price"]) for l in v1["lines"]
    )
    assert v2["intro_text"] == v1["intro_text"] and v2["closing_text"] == v1["closing_text"]

    # A second click makes another copy; the family counts on.
    v3 = _post(pg_client, world, f"/quotes/{quote['id']}/new-version")
    assert v3["title"] == "Winter shoot V3"
    # A copy of a copy continues from its own V.
    done2 = _finalize(pg_client, world, v2["id"])
    v4 = _post(pg_client, world, f"/quotes/{done2['id']}/new-version")
    assert v4["title"] == "Winter shoot V4"

    # Changing the copy does not touch the original, and it gets its own number.
    line = v2["lines"][0]
    pg_client.patch(f"/quotes/{v3['id']}/lines/{line['id']}", headers=_h(world), json={"unit_price": "999.00"})
    done3 = _finalize(pg_client, world, v3["id"])
    assert done3["number"] not in (v1["number"], done2["number"])
    world["db"].expire_all()
    assert sorted(_quote_numbers(world)) == sorted([v1["number"], done2["number"], done3["number"]])

    old = _get(pg_client, world, quote["id"])
    assert old["display_status"] != "superseded" and old["version"] == 1
    download = pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world))
    assert hashlib.sha256(download.content).hexdigest() == v1_hash
    listed = {q["id"] for q in pg_client.get("/quotes", headers=_h(world)).json()["quotes"]}
    assert {quote["id"], v2["id"], v3["id"], v4["id"]} <= listed


def test_a_new_version_of_a_quote_without_a_subject_uses_its_number_and_a_draft_cannot_be_copied(
    pg_client, world, s3, gotenberg_stub
):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    refused = pg_client.post(f"/quotes/{quote['id']}/new-version", headers=_h(world))
    assert refused.status_code == 409 and "still a draft" in refused.json()["detail"]
    pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"title": None})
    done = _finalize(pg_client, world, quote["id"])
    copy = _post(pg_client, world, f"/quotes/{quote['id']}/new-version")
    assert copy["title"] == f"{done['number']} V2"


# ─── Languages ──────────────────────────────────────────────────────────────


def test_german_and_english_quotes_print_their_own_words_dates_and_money(pg_client, world):
    budget = _factors_budget(pg_client, world)
    net = Decimal(_baseline_net(pg_client, world, budget["id"]))
    assert net == Decimal("28729.78")
    de = _create(pg_client, world, budget, language="de")
    en = _create(pg_client, world, budget, language="en")
    valid = date.fromisoformat(de["valid_until"])
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

    german = _visible(_preview(pg_client, world, de["id"]))
    assert "Angebot" in german and "Summe netto" in german and "Bezeichnung" in german
    assert "€ 28.729,78" in german
    assert valid.strftime("%d.%m.%Y") in german
    assert "Total net" not in german and "€28,729.78" not in german

    english = _visible(_preview(pg_client, world, en["id"]))
    assert "Quote" in english and "Total net" in english and "Name" in english
    assert "€28,729.78" in english
    assert f"{valid.day} {months[valid.month - 1]} {valid.year}" in english
    assert "Summe netto" not in english and "€ 28.729,78" not in english


def test_a_new_quote_takes_the_customers_language_else_the_companys(pg_client, world):
    world["hamburg"].language = "en"
    world["db"].commit()
    budget = _factors_budget(pg_client, world)
    assert _create(pg_client, world, budget, party=world["hamburg"])["language"] == "en"
    assert _create(pg_client, world, budget)["language"] == "de"


def test_changing_the_language_refills_texts_that_were_not_edited(pg_client, world):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    assert "Spot Sommer 2026" in quote["intro_text"] and "Angebot" in quote["intro_text"]
    english = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"language": "en"}).json()
    assert english["intro_text"].startswith("Dear Sir or Madam")
    edited = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"intro_text": "Hi team, here it is."}).json()
    back = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"language": "de"}).json()
    assert back["intro_text"] == edited["intro_text"] == "Hi team, here it is."


# ─── Preview, draft PDF, the page itself ────────────────────────────────────


def test_the_draft_pdf_is_watermarked_unnumbered_and_not_logged(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    response = pg_client.get(f"/quotes/{quote['id']}/draft.pdf", headers=_h(world))
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    page = gotenberg_stub["pages"][-1].decode()
    assert "ENTWURF / DRAFT" in page
    assert "ENTWURF" in gotenberg_stub["footers"][-1].decode()
    assert f"AN-{YEAR}" not in page
    assert page == _preview(pg_client, world, quote["id"])  # the preview IS the PDF's HTML
    world["db"].expire_all()
    assert world["db"].query(DocumentDispatch).count() == 0
    assert s3.objects == {}


def test_the_finalized_page_has_no_watermark_and_carries_the_number(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    done = _finalize(pg_client, world, quote["id"])
    page = gotenberg_stub["pages"][-1].decode()
    assert "ENTWURF / DRAFT" not in page
    assert done["number"] in page
    assert "ENTWURF" not in gotenberg_stub["footers"][-1].decode()


def test_hostile_text_is_escaped_and_nothing_is_fetched_from_outside(pg_client, world):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    hostile = '<script>alert(1)</script><img src="https://evil.example/x.png">'
    response = pg_client.post(f"/quotes/{quote['id']}/lines", headers=_h(world), json={"name": hostile, "unit_price": "10.00"})
    assert response.status_code == 201, response.text
    pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"intro_text": '<iframe src="//evil.example"></iframe>', "title": "<b>bold</b>"})
    page = _preview(pg_client, world, quote["id"])
    assert "<script>alert" not in page and "<iframe" not in page and "<b>bold" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert remote_references(page) == []


def test_missing_company_fields_are_left_out_never_printed_as_none(pg_client, world):
    world["company"].register_court = None
    world["company"].managing_directors = None
    world["db"].commit()
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    check = pg_client.get(f"/quotes/{quote['id']}/finalize-check", headers=_h(world)).json()
    flagged = next(c for c in check["checks"] if c["code"] == "company_footer_incomplete")
    assert "register court" in flagged["message"] and "managing directors" in flagged["message"]
    assert flagged["blocking"] is False
    rendered, _ = quote_service.render_draft(world["db"], world["db"].get(Document, uuid.UUID(quote["id"])))
    assert "None" not in _visible(rendered.html) and "None" not in rendered.footer_html
    assert "Neubaugasse 1" in rendered.footer_html and "AT61" in rendered.footer_html.replace("&nbsp;", " ")


# ─── Create rules ───────────────────────────────────────────────────────────


def test_quote_options_offer_the_primary_and_locked_budgets_only(pg_client, world):
    primary = _factors_budget(pg_client, world)
    draft = _budget(pg_client, world, "Second draft", primary=False)
    locked = _budget(pg_client, world, "Locked alternative", primary=False)
    _section(pg_client, world, locked["id"], "Crew")
    _post(pg_client, world, f"/budgets/{locked['id']}/lock", expect=200)
    archived = _budget(pg_client, world, "Old", primary=False)
    _post(pg_client, world, f"/budgets/{archived['id']}/archive", expect=200)

    options = pg_client.get(f"/projects/{world['project']['id']}/quote-options", headers=_h(world)).json()
    assert {b["name"] for b in options["budgets"]} == {primary["name"], locked["name"]}
    assert options["default_party_id"] == str(world["orf"].id)
    assert options["default_language"] == "de"

    refused = _create(pg_client, world, draft, expect=422)
    assert "primary" in refused["detail"]
    assert "archived" in _create(pg_client, world, archived, expect=422)["detail"]
    _create(pg_client, world, locked)


def test_extras_are_not_copied_and_the_options_count_them(pg_client, world):
    budget = _factors_budget(pg_client, world)
    _post(pg_client, world, f"/budgets/{budget['id']}/lock", expect=200)
    extra = _post(
        pg_client, world, f"/budgets/{budget['id']}/extras",
        {"description": "Second drone day", "unit_price": "500.00", "unit_cost": "300.00", "note": "Asked by phone"},
    )
    _post(pg_client, world, f"/budgets/{budget['id']}/extras/{extra['id']}/accept", expect=200)
    options = pg_client.get(f"/projects/{world['project']['id']}/quote-options", headers=_h(world)).json()
    assert next(b for b in options["budgets"] if b["id"] == budget["id"])["extras_count"] == 1
    quote = _create(pg_client, world, budget)
    assert "Second drone day" not in [l["name"] for l in quote["lines"]]
    assert quote["totals"]["net"] == _baseline_net(pg_client, world, budget["id"]) == "28729.78"


def test_only_an_active_customer_of_this_company_can_receive_a_quote(pg_client, world):
    budget = _factors_budget(pg_client, world)
    assert "not a customer" in _create(pg_client, world, budget, party=world["supplier"], expect=422)["detail"]
    _create(pg_client, world, budget, party=world["other_customer"], expect=404)


def test_refresh_from_the_budget_needs_a_confirmation(pg_client, world):
    budget = _factors_budget(pg_client, world)
    quote = _create(pg_client, world, budget)
    pg_client.post(f"/quotes/{quote['id']}/lines", headers=_h(world), json={"name": "Hand-added line", "unit_price": "10.00"})
    check = pg_client.get(f"/quotes/{quote['id']}/refresh-check", headers=_h(world)).json()
    assert check["added_lines"] == ["Hand-added line"]
    refused = pg_client.post(f"/quotes/{quote['id']}/refresh", headers=_h(world), json={})
    assert refused.status_code == 409 and "Confirm" in refused.json()["detail"]
    assert "Hand-added line" in [l["name"] for l in _get(pg_client, world, quote["id"])["lines"]]
    done = _post(pg_client, world, f"/quotes/{quote['id']}/refresh", {"confirm": True}, expect=200)
    assert "Hand-added line" not in [l["name"] for l in done["lines"]]
    assert done["totals"]["net"] == "28729.78"


def test_company_texts_fill_the_variables(pg_client, world):
    template = "Hallo {customer_name}, zu {project_name}: gültig bis {valid_until}. {contact_name} {unknown}"
    response = pg_client.put("/company/document-texts/quote/de/intro", headers=_h(world), json={"body": template})
    assert response.status_code == 200 and response.json()["is_default"] is False
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    valid = date.fromisoformat(quote["valid_until"]).strftime("%d.%m.%Y")
    assert quote["intro_text"] == f"Hallo ORF Enterprise, zu Spot Sommer 2026: gültig bis {valid}. Owner Tester {{unknown}}"
    listed = pg_client.get("/company/document-texts", headers=_h(world)).json()
    assert listed["variables"] == [
        "salutation", "customer_name", "first_name", "last_name", "customer_number",
        "project_name", "valid_until", "contact_name", "company_name",
    ]
    reset = pg_client.put("/company/document-texts/quote/de/intro", headers=_h(world), json={"body": ""}).json()
    assert reset["is_default"] is True
    assert pg_client.put("/company/document-texts/quote/de/intro", headers=_h(world, "accountant"), json={"body": "x"}).status_code == 404


# ─── After sending ──────────────────────────────────────────────────────────


def test_accepting_can_lock_the_budget_and_is_audited(pg_client, world, s3, gotenberg_stub):
    budget = _factors_budget(pg_client, world)
    quote = _create(pg_client, world, budget)
    refused = pg_client.post(f"/quotes/{quote['id']}/accept", headers=_h(world), json={})
    assert refused.status_code == 409 and "Finalize" in refused.json()["detail"]
    _finalize(pg_client, world, quote["id"])
    _post(pg_client, world, f"/quotes/{quote['id']}/mark-sent", {}, expect=200)
    outcome = _post(pg_client, world, f"/quotes/{quote['id']}/accept",
                    {"decided_on": date.today().isoformat(), "note": "Signed PDF received", "lock_budget": True}, expect=200)
    assert outcome["locked_budget"] == "Factors" and outcome["expired_when_accepted"] is False
    assert outcome["quote"]["status"] == "accepted" and outcome["quote"]["budget_locked"] is True
    world["db"].expire_all()
    assert world["db"].get(Budget, uuid.UUID(budget["id"])).locked_at is not None
    event = world["db"].query(AuditEvent).filter(AuditEvent.entity_id == uuid.UUID(budget["id"]), AuditEvent.action == "budget.locked").one()
    assert outcome["quote"]["number"] in event.reason
    assert pg_client.post(f"/quotes/{quote['id']}/decline", headers=_h(world), json={}).status_code == 409


def test_accepting_an_expired_quote_says_so(pg_client, world, s3, gotenberg_stub):
    quote = _create(pg_client, world, _factors_budget(pg_client, world))
    _finalize(pg_client, world, quote["id"], document_date=(date.today() - timedelta(days=5)).isoformat(),
              valid_until=(date.today() - timedelta(days=1)).isoformat())
    assert _get(pg_client, world, quote["id"])["display_status"] == "expired"
    outcome = _post(pg_client, world, f"/quotes/{quote['id']}/accept", {}, expect=200)
    assert outcome["expired_when_accepted"] is True and outcome["locked_budget"] is None


def test_declining_withdrawing_and_marking_sent(pg_client, world, s3, gotenberg_stub):
    budget = _factors_budget(pg_client, world)
    a, b = _create(pg_client, world, budget), _create(pg_client, world, budget)
    assert pg_client.post(f"/quotes/{a['id']}/mark-sent", headers=_h(world), json={}).status_code == 409  # a draft
    _finalize(pg_client, world, a["id"])
    sent = _post(pg_client, world, f"/quotes/{a['id']}/mark-sent", {"note": "By post"}, expect=200)
    assert sent["status"] == "sent" and sent["dispatches"][-1]["method"] == "marked_sent"
    declined = _post(pg_client, world, f"/quotes/{a['id']}/decline", {"note": "Too expensive"}, expect=200)
    assert declined["quote"]["status"] == "declined" and declined["quote"]["decision_note"] == "Too expensive"

    _finalize(pg_client, world, b["id"])
    refused = pg_client.post(f"/quotes/{b['id']}/withdraw", headers=_h(world), json={})
    assert refused.status_code == 422 and "Say why" in refused.json()["detail"]
    withdrawn = _post(pg_client, world, f"/quotes/{b['id']}/withdraw", {"reason": "Project postponed"}, expect=200)
    assert withdrawn["withdrawn"] is True and withdrawn["withdrawn_reason"] == "Project postponed"
    assert pg_client.post(f"/quotes/{b['id']}/accept", headers=_h(world), json={}).status_code == 409
    assert [q["id"] for q in pg_client.get("/quotes", headers=_h(world), params={"status": "withdrawn"}).json()["quotes"]] == [b["id"]]


# ─── Isolation and permissions ──────────────────────────────────────────────


def _routes(quote_id, line_id, budget_id, project_id):
    return [
        ("get", f"/quotes/{quote_id}", None),
        ("patch", f"/quotes/{quote_id}", {"title": "x"}),
        ("post", f"/quotes/{quote_id}/lines", {"name": "x"}),
        ("patch", f"/quotes/{quote_id}/lines/{line_id}", {"name": "x"}),
        ("post", f"/quotes/{quote_id}/lines/{line_id}/remove", None),
        ("post", f"/quotes/{quote_id}/adjustments", {"label": "x", "value": "1"}),
        ("get", f"/quotes/{quote_id}/refresh-check", None),
        ("post", f"/quotes/{quote_id}/refresh", {"confirm": True}),
        ("get", f"/quotes/{quote_id}/preview", None),
        ("get", f"/quotes/{quote_id}/draft.pdf", None),
        ("get", f"/quotes/{quote_id}/finalize-check", None),
        ("post", f"/quotes/{quote_id}/finalize", {}),
        ("get", f"/quotes/{quote_id}/pdf", None),
        ("post", f"/quotes/{quote_id}/mark-sent", {}),
        ("post", f"/quotes/{quote_id}/accept", {}),
        ("post", f"/quotes/{quote_id}/decline", {}),
        ("post", f"/quotes/{quote_id}/withdraw", {"reason": "x"}),
        ("post", f"/quotes/{quote_id}/new-version", None),
        ("get", f"/projects/{project_id}/quote-options", None),
        ("post", "/quotes", {"budget_id": budget_id, "party_id": str(uuid.uuid4())}),
    ]


def test_another_company_gets_404_on_every_quote_route(pg_client, world, s3, gotenberg_stub):
    budget = _factors_budget(pg_client, world)
    quote = _create(pg_client, world, budget)
    before = _get(pg_client, world, quote["id"])
    for method, path, body in _routes(quote["id"], quote["lines"][0]["id"], budget["id"], world["project"]["id"]):
        kwargs = {"headers": _h(world, "stranger")}
        if method != "get":
            kwargs["json"] = body
        response = getattr(pg_client, method)(path, **kwargs)
        assert response.status_code == 404, (method, path, response.status_code, response.text)
    assert pg_client.get("/quotes", headers=_h(world, "stranger")).json()["quotes"] == []
    # A budget of another project is not offered for this one.
    other_project = _post(pg_client, world, "/projects", {"name": "Other spot", "start_date": "2026-08-01"})
    elsewhere = _post(pg_client, world, f"/projects/{other_project['id']}/budgets", {"name": "Elsewhere"})
    _post(pg_client, world, f"/budgets/{elsewhere['id']}/set-primary", expect=200)
    offered = pg_client.get(f"/projects/{world['project']['id']}/quote-options", headers=_h(world)).json()["budgets"]
    assert elsewhere["id"] not in [b["id"] for b in offered]
    # A real budget of ours with a real customer of theirs is still a 404.
    stranger_create = pg_client.post(
        "/quotes", headers=_h(world, "stranger"), json={"budget_id": budget["id"], "party_id": str(world["other_customer"].id)}
    )
    assert stranger_create.status_code == 404
    assert _get(pg_client, world, quote["id"]) == before  # nothing changed


VIEW = {"owner", "admin", "accountant", "producer"}
EDIT = {"owner", "admin", "producer"}


@pytest.mark.parametrize("role", [r.value for r in CompanyRole])
def test_who_may_read_write_and_finalize_quotes(pg_client, world, s3, gotenberg_stub, role):
    budget = _factors_budget(pg_client, world)
    quote = _create(pg_client, world, budget)
    listing = pg_client.get("/quotes", headers=_h(world, role))
    detail = pg_client.get(f"/quotes/{quote['id']}", headers=_h(world, role))
    preview = pg_client.get(f"/quotes/{quote['id']}/preview", headers=_h(world, role))
    assert listing.status_code == detail.status_code == preview.status_code == (200 if role in VIEW else 404)

    edit = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world, role), json={"reference": "PO-77"})
    create = pg_client.post("/quotes", headers=_h(world, role), json={"budget_id": budget["id"], "party_id": str(world["orf"].id)})
    options = pg_client.get(f"/projects/{world['project']['id']}/quote-options", headers=_h(world, role))
    assert edit.status_code == (200 if role in EDIT else 404)
    assert create.status_code == (201 if role in EDIT else 404)
    assert options.status_code == (200 if role in EDIT else 404)

    finalize = pg_client.post(f"/quotes/{quote['id']}/finalize", headers=_h(world, role), json={})
    assert finalize.status_code == (200 if role in EDIT else 404), finalize.text


# ─── The real Gotenberg ─────────────────────────────────────────────────────


def _long_budget(client, world, lines=45):
    budget = _budget(client, world, "Long")
    sections = [_section(client, world, budget["id"], name) for name in ("Crew", "Camera", "Light")]
    for n in range(lines):
        _line(client, world, budget["id"], sections[n % 3]["id"], f"Position {n + 1:02d}",
              quantity="1", period_value="2", unit_price=f"{100 + n}.50")
    return budget


def _pdf_pages(pdf: bytes) -> list[str]:
    from pypdf import PdfReader

    return [page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages]


def test_a_45_line_quote_runs_over_pages_with_the_header_and_footer_on_each(pg_client, world, s3, gotenberg):
    quote = _create(pg_client, world, _long_budget(pg_client, world))
    done = _finalize(pg_client, world, quote["id"])
    pdf = pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world)).content
    assert hashlib.sha256(pdf).hexdigest() == done["versions"][-1]["pdf_sha256"]
    pages = _pdf_pages(pdf)
    assert len(pages) >= 2, f"45 lines fit on {len(pages)} page"
    total = len(pages)
    # The column header repeats on every page the table runs onto. The closing
    # text may run over onto a further page, which has no table to head.
    table_pages = [i for i, page in enumerate(pages, start=1) if re.search(r"Position \d{2}", page)]
    assert len(table_pages) >= 2, f"the table is on pages {table_pages} only"
    for index, page in enumerate(pages, start=1):
        # The header row is set in capitals by CSS; the text layer says so too.
        if index in table_pages:
            assert "BEZEICHNUNG" in page and "SUMME" in page, f"page {index} has no column header"
        assert f"Seite {index} von {total}" in page, f"page {index} has no page number"
        assert "YON Studio OG" in page and "FN 123456a" in page, f"page {index} has no footer"
        assert "None" not in page
        assert "ENTWURF" not in page
    text_ = "\n".join(pages)
    for n in range(45):
        assert f"Position {n + 1:02d}" in text_
    assert done["number"] in pages[0] and "Angebot" in pages[0]
    assert "ORF Enterprise" in pages[0] and "Würzburggasse 30" in pages[0]
    # The totals block is a fixed block: it never splits across pages.
    totals_pages = [i for i, page in enumerate(pages) if "Summe Positionen" in page or "Gesamtbetrag brutto" in page]
    assert len(set(totals_pages)) == 1, f"the totals block is split over pages {totals_pages}"
    assert totals_pages[0] + 1 >= table_pages[-1], "the totals are printed before the table ends"
    assert "€ " + "{:,.2f}".format(Decimal(done["totals"]["gross"])).replace(",", "X").replace(".", ",").replace("X", ".") in pages[totals_pages[0]]


def test_the_real_draft_pdf_says_draft_and_has_no_number(pg_client, world, gotenberg):
    quote = _create(pg_client, world, _factors_budget(pg_client, world), language="en")
    response = pg_client.get(f"/quotes/{quote['id']}/draft.pdf", headers=_h(world))
    assert response.status_code == 200, response.text
    pages = _pdf_pages(response.content)
    assert "DRAFT" in pages[0] and "Page 1 of" in pages[0]
    assert f"AN-{YEAR}" not in "\n".join(pages)


def test_the_real_pdf_prints_the_reverse_charge_note_in_english(pg_client, world, s3, gotenberg):
    quote = _create(pg_client, world, _factors_budget(pg_client, world), party=world["berlin"], language="en")
    (code,) = {line["tax_code"] for line in quote["lines"]}
    note = _code_row(world, code).legal_notes["en"]
    _finalize(pg_client, world, quote["id"])
    text_ = " ".join(" ".join(_pdf_pages(pg_client.get(f"/quotes/{quote['id']}/pdf", headers=_h(world)).content)).split())
    assert " ".join(note.split())[:60] in text_
    assert "DE123456789" in text_ and "Quote" in text_
