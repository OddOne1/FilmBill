"""Order confirmations (DD6b). Real PostgreSQL.

What these tests are about: only an **accepted** quote is confirmed; the page
states **the quote's own lines and totals** under its own `AB-` number; the
texts can be changed; a failed PDF gives the number back; **one standing
confirmation** per quote, cancelled with a reason; another company gets 404.
"""

from __future__ import annotations

import hashlib
import re
import uuid

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.order_confirmation import OrderConfirmation

from .test_quotes_api import _create, _factors_budget, _finalize, _h, gotenberg_stub, s3, world  # noqa: F401


@pytest.fixture(autouse=True)
def _pdf_service(pg_client, gotenberg_stub, s3):
    """After `pg_client`, which stubs the object store with a mock of its own."""
    return gotenberg_stub


@pytest.fixture
def quote(pg_client, world):
    made = _create(pg_client, world, _factors_budget(pg_client, world))
    return _finalize(pg_client, world, made["id"])


def _accept(client, world, quote):
    response = client.post(f"/quotes/{quote['id']}/accept", headers=_h(world), json={})
    assert response.status_code == 200, response.text


def _list(client, world, quote):
    response = client.get(f"/quotes/{quote['id']}/order-confirmations", headers=_h(world))
    assert response.status_code == 200, response.text
    return response.json()


def _make(client, world, quote, expect=201, **over):
    body = {"document_date": "2026-07-06", **over}
    response = client.post(f"/quotes/{quote['id']}/order-confirmations", headers=_h(world), json=body)
    assert response.status_code == expect, response.text
    return response.json()


def test_only_an_accepted_quote_can_be_confirmed(pg_client, world, quote):
    listed = _list(pg_client, world, quote)
    assert listed["can_create"] is False and listed["texts"] == []
    refused = _make(pg_client, world, quote, expect=409)
    assert "accepted" in refused["detail"]
    assert world["db"].query(OrderConfirmation).count() == 0
    _accept(pg_client, world, quote)
    listed = _list(pg_client, world, quote)
    assert listed["can_create"] is True
    main = {t["kind"]: t["body"] for t in listed["texts"] if t["is_main"]}
    assert "Auftrag" in main["intro"] and "{" not in main["intro"] and main["closing"]


def test_the_confirmation_states_the_quotes_lines_and_totals_under_its_own_number(pg_client, world, quote, gotenberg_stub):
    _accept(pg_client, world, quote)
    quote_page = gotenberg_stub["pages"][-1].decode()
    made = _make(pg_client, world, quote)
    page = gotenberg_stub["pages"][-1].decode()
    assert made["number"].startswith("AB-") and made["status"] == "issued"
    assert "Auftragsbestätigung" in page and made["number"] in page and quote["number"] in page
    for text in ("Director", "Runner", "Alexa 35", "Signature Primes", "Weekend surcharge"):
        assert text in page
    # The same lines, taxes and totals, figure for figure.
    def table(html):
        return re.search(r'<table class="items[^>]*>.*?</table>', html, re.S).group(0)

    money = lambda html: re.findall(r"\d[\d.]*,\d\d", html)  # noqa: E731
    assert table(page) == table(quote_page)
    assert sorted(money(page)) == sorted(money(quote_page))
    assert "ENTWURF" not in page

    row = world["db"].get(OrderConfirmation, uuid.UUID(made["id"]))
    pdf = pg_client.get(f"/order-confirmations/{made['id']}/pdf", headers=_h(world))
    assert pdf.status_code == 200 and hashlib.sha256(pdf.content).hexdigest() == row.pdf_sha256
    assert row.snapshot["totals"]["gross"] and row.snapshot["quote_ref"]["number"] == quote["number"]
    assert world["db"].query(AuditEvent).filter(AuditEvent.action == "order_confirmation.issued").count() == 1


def test_the_texts_can_be_changed_and_the_preview_takes_no_number(pg_client, world, quote, gotenberg_stub):
    _accept(pg_client, world, quote)
    response = pg_client.post(
        f"/quotes/{quote['id']}/order-confirmations/preview", headers=_h(world),
        json={"document_date": "2026-07-06", "intro_text": "Danke für den Auftrag zu {number}!"},
    )
    assert response.status_code == 200, response.text
    assert "ENTWURF" in gotenberg_stub["pages"][-1].decode()
    assert world["db"].query(OrderConfirmation).count() == 0
    made = _make(pg_client, world, quote, intro_text="Danke! Nummer {number}.", closing_text="")
    page = gotenberg_stub["pages"][-1].decode()
    assert f"Danke! Nummer {made['number']}." in page and "Zusammenarbeit" not in page
    assert made["number"].endswith("-0001")


def test_one_confirmation_stands_at_a_time_and_cancelling_keeps_its_number(pg_client, world, quote, gotenberg_stub):
    _accept(pg_client, world, quote)
    gotenberg_stub["fail"] = True
    _make(pg_client, world, quote, expect=502)
    gotenberg_stub["fail"] = False
    first = _make(pg_client, world, quote)
    assert first["number"].endswith("-0001"), "a failed PDF kept its number"
    assert first["number"] in _make(pg_client, world, quote, expect=409)["detail"]
    assert _list(pg_client, world, quote)["can_create"] is False

    path = f"/order-confirmations/{first['id']}/cancel"
    assert pg_client.post(path, headers=_h(world), json={"reason": " "}).status_code == 422
    assert pg_client.post(path, headers=_h(world), json={"reason": "Wrong date"}).json()["status"] == "cancelled"
    second = _make(pg_client, world, quote)
    assert second["number"].endswith("-0002")
    assert [r["status"] for r in _list(pg_client, world, quote)["order_confirmations"]] == ["issued", "cancelled"]


def test_another_company_gets_404_on_every_route(pg_client, world, quote):
    _accept(pg_client, world, quote)
    made = _make(pg_client, world, quote)
    base = f"/quotes/{quote['id']}/order-confirmations"
    for method, path, body in (
        ("get", base, None),
        ("post", base, {"document_date": "2026-07-06"}),
        ("post", f"{base}/preview", {"document_date": "2026-07-06"}),
        ("get", f"/order-confirmations/{made['id']}/pdf", None),
        ("post", f"/order-confirmations/{made['id']}/cancel", {"reason": "x"}),
    ):
        kwargs = {"headers": _h(world, "stranger"), **({"json": body} if body is not None else {})}
        response = getattr(pg_client, method)(path, **kwargs)
        assert response.status_code == 404, (path, response.status_code, response.text)
