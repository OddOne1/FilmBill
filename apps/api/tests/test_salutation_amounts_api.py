"""The greeting by name and the amount placeholders in document texts (DD2)."""

from __future__ import annotations

import pytest

from apps.api.billing.documents.salutation import greeting

from .company_factories import make_party, make_party_address
from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    _create,
    _factors_budget,
    _finalize,
    _h,
    gotenberg_stub,
    s3,
    world,
)

ANNA = {"salutation": "ms", "title": "Mag.", "first_name": "Anna", "last_name": "Huber", "name": "Anna Huber"}


@pytest.mark.parametrize(
    "change, language, expected",
    [
        ({}, "de", "Sehr geehrte Frau Mag. Huber"),
        ({"salutation": "mr", "title": None}, "de", "Sehr geehrter Herr Huber"),
        ({"salutation": "neutral", "title": None}, "de", "Guten Tag Anna Huber"),
        ({"title": None}, "en", "Dear Ms Huber"),
        ({"salutation": "mr", "title": "Dr."}, "en", "Dear Dr. Huber"),
        ({"salutation": "neutral", "title": None}, "en", "Dear Anna Huber"),
        ({"salutation": None}, "de", "Sehr geehrte Damen und Herren"),
        ({"salutation": None}, "en", "Dear Sir or Madam"),
        # A name nobody has split into parts is used whole.
        ({"title": None, "first_name": None, "last_name": None}, "de", "Sehr geehrte Frau Anna Huber"),
    ],
)
def test_the_greeting(change, language, expected):
    assert greeting({**ANNA, **change}, language) == expected


def _anna(world):
    row = make_party(world["db"], world["company"], type="person", name="Anna Huber", is_customer=True)
    row.first_name, row.last_name, row.salutation, row.title = "Anna", "Huber", "ms", "Mag."
    make_party_address(world["db"], world["company"], row, street="Ring 1", zip="1010", city="Wien", country="AT")
    world["db"].commit()
    return row


def _draft(client, world, **body):
    return _create(client, world, _factors_budget(client, world), **body)


def test_a_new_quote_greets_a_person_by_name_and_an_organisation_generally(pg_client, world):
    anna = _anna(world)
    budget = _factors_budget(pg_client, world)
    assert _create(pg_client, world, budget, party=anna)["intro_text"].startswith("Sehr geehrte Frau Mag. Huber,\n")
    assert _create(pg_client, world, budget)["intro_text"].startswith("Sehr geehrte Damen und Herren,\n")


def test_changing_the_customer_greets_the_new_one_and_keeps_a_rewritten_box(pg_client, world):
    anna = _anna(world)
    quote = _draft(pg_client, world)
    pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"closing_text": "Bis bald."})
    changed = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"party_id": str(anna.id)}).json()
    assert changed["intro_text"].startswith("Sehr geehrte Frau Mag. Huber,\n")
    assert changed["closing_text"] == "Bis bald."
    english = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"language": "en"}).json()
    assert english["intro_text"].startswith("Dear Mag. Huber,\n")


def test_amounts_stay_in_braces_on_the_draft_and_are_printed_and_frozen(pg_client, world, s3, gotenberg_stub):
    quote = _draft(pg_client, world)
    text = "Netto {total_net}, brutto {total_gross}."
    saved = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json={"closing_text": text})
    assert saved.json()["closing_text"] == text
    gross = saved.json()["totals"]["gross"]
    assert gross == "34475.74"
    preview = pg_client.get(f"/quotes/{quote['id']}/preview", headers=_h(world)).json()["html"]
    assert "Netto € 28.729,78, brutto € 34.475,74." in preview
    _finalize(pg_client, world, quote["id"])
    assert "Netto € 28.729,78, brutto € 34.475,74." in gotenberg_stub["pages"][-1].decode()


def test_the_form_of_address_is_saved_on_a_person_and_refused_on_an_organisation(pg_client, world):
    made = pg_client.post(
        "/parties", headers=_h(world),
        json={"type": "person", "first_name": "Max", "last_name": "Mayr", "salutation": "mr", "is_customer": True},
    )
    assert made.status_code == 201, made.text
    assert made.json()["salutation"] == "mr"
    cleared = pg_client.patch(f"/parties/{made.json()['id']}", headers=_h(world), json={"salutation": None})
    assert cleared.status_code == 200 and cleared.json()["salutation"] is None
    refused = pg_client.patch(f"/parties/{world['orf'].id}", headers=_h(world), json={"salutation": "ms"})
    assert refused.status_code == 422, refused.text
    assert "person" in refused.json()["detail"]
