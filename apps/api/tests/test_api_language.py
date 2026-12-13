"""The API's own sentences in the language of the request (LANG1).

Real parts, not stand-ins (CLAUDE.md 17b): the language comes from a real
`Accept-Language` header through the real app, the quote screen's refusal
reasons and an HTTP 409 come from the real services over real Postgres, and the
catalogue is the shipped `core/messages/de.json`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from apps.api.core import i18n
from apps.api.core.i18n import parse_accept_language, tr, translate

from .test_invoices_api import (  # noqa: F401 — fixtures are used by name
    BUILDERS,
    _finalized_quote,
    _h,
    gotenberg_stub,
    s3,
    world,
)

CATALOGUE = json.loads((Path(i18n.__file__).parent / "messages" / "de.json").read_text(encoding="utf-8"))
GERMAN = {"Accept-Language": "de"}


@pytest.fixture
def german():
    token = i18n.set_language("de")
    yield
    i18n.reset_language(token)


# ─── Reading the header ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "header, expected",
    [
        (None, "en"),
        ("", "en"),
        ("de", "de"),
        ("de-AT", "de"),
        ("DE-at,en;q=0.5", "de"),
        ("en-GB,en;q=0.9,de;q=0.8", "en"),
        ("fr,de;q=0.4", "de"),
        ("fr-FR", "en"),
        ("de;q=0", "en"),
        ("de;q=abc", "en"),
        ("*", "en"),
    ],
)
def test_the_best_supported_language_wins_and_english_is_the_default(header, expected):
    assert parse_accept_language(header) == expected


# ─── Asking for a sentence ───────────────────────────────────────────────────


def test_english_is_untouched_whatever_the_catalogue_holds():
    assert tr("This project already has a budget.") == "This project already has a budget."
    assert tr("Invoice {number} was already made.", number="AR-1") == "Invoice AR-1 was already made."
    assert translate("This project already has a budget.") == "This project already has a budget."


def test_a_known_sentence_comes_back_in_german(german):
    assert tr("This project already has a budget.") == "Dieses Projekt hat bereits ein Budget."
    assert translate("This project already has a budget.") == "Dieses Projekt hat bereits ein Budget."


def test_a_finished_sentence_is_matched_against_its_template_and_keeps_what_stood_in_the_placeholder(german):
    english = "A later version of this quote exists (version 3). Open it to change it."
    assert translate(english) == "Es gibt eine spätere Version dieses Angebots (Version 3). Zum Ändern diese öffnen."


def test_words_inside_a_sentence_are_translated_too(german):
    assert (
        translate("This quote was declined, and a revision would change what was decided. Make a new version instead.")
        == "Dieses Angebot wurde abgelehnt, und eine Überarbeitung würde ändern, was entschieden wurde. Stattdessen eine neue Version erstellen."
    )
    assert (
        translate("This invoice is finalized and cannot be changed. Issue a credit note and a new invoice to correct it.")
        == "Dieses Dokument (Rechnung) ist finalisiert und kann nicht geändert werden. Zum Korrigieren eine Gutschrift und eine neue Rechnung ausstellen."
    )


def test_a_sentence_the_catalogue_does_not_know_stays_english_and_is_never_lost(german):
    assert translate("Something nobody translated yet.") == "Something nobody translated yet."
    assert tr("Something nobody translated yet, {x}.", x="really") == "Something nobody translated yet, really."


# ─── The catalogue itself ────────────────────────────────────────────────────

_PLACEHOLDER = re.compile(r"\{(\w+)\}")
_ADDRESSING = re.compile(r"\b(Sie|Ihr\w*|Ihnen|du|dein\w*|dir|dich|euch|euer\w*)\b")


def test_every_german_sentence_keeps_the_placeholders_of_its_english_source():
    for english, german_text in CATALOGUE["messages"].items():
        assert sorted(_PLACEHOLDER.findall(english)) == sorted(_PLACEHOLDER.findall(german_text)), english


def test_the_german_addresses_nobody_so_one_wording_serves_du_and_Sie():
    """The API does not know which form of address a person chose, so its German
    must not use one. ("Sie" meaning "it" would read as the polite form.)"""
    for english, german_text in CATALOGUE["messages"].items():
        found = _ADDRESSING.search(german_text)
        assert found is None, f"{english!r}: {german_text!r} uses {found.group(0)!r}"


def test_every_sentence_is_found_again_by_its_own_template():
    """A template whose regex cannot match its own text would never translate."""
    token = i18n.set_language("de")
    try:
        for english, german_text in CATALOGUE["messages"].items():
            sample = _PLACEHOLDER.sub(lambda m: "X1", english)
            expected = _PLACEHOLDER.sub(lambda m: "X1", german_text)
            assert translate(sample) == expected, english
    finally:
        i18n.reset_language(token)


# ─── Through the real app ────────────────────────────────────────────────────


def _withdrawn_quote(client, world):
    quote = _finalized_quote(client, world, BUILDERS["factors"](client, world))
    client.post(f"/quotes/{quote['id']}/withdraw", headers=_h(world), json={"reason": "x"}).raise_for_status()
    return quote


def test_the_quote_screen_gets_its_reasons_in_the_language_of_the_request(client_with_quote):
    client, world, quote = client_with_quote
    english = client.get(f"/quotes/{quote['id']}", headers=_h(world)).json()
    assert english["invoice_refusal"] == "This quote was withdrawn, so there is nothing to invoice."
    assert english["revise_refusal"] == "This quote was withdrawn. Make a new version instead."

    german_ = client.get(f"/quotes/{quote['id']}", headers={**_h(world), **GERMAN}).json()
    assert german_["invoice_refusal"] == "Dieses Angebot wurde zurückgezogen, es gibt also nichts abzurechnen."
    assert german_["revise_refusal"] == "Dieses Angebot wurde zurückgezogen. Stattdessen eine neue Version erstellen."


def test_a_function_that_returns_a_reason_returns_it_in_the_request_language(german):
    @i18n.localised
    def why():
        return "This project already has a budget."

    @i18n.localised
    def nothing_to_say():
        return None

    assert why() == "Dieses Projekt hat bereits ein Budget."
    assert nothing_to_say() is None


def test_a_refused_action_says_so_in_german_too(client_with_quote):
    client, world, quote = client_with_quote
    english = client.post(f"/quotes/{quote['id']}/withdraw", headers=_h(world), json={"reason": "again"})
    assert english.status_code == 409 and english.json()["detail"] == "This quote was already withdrawn."
    german_ = client.post(f"/quotes/{quote['id']}/withdraw", headers={**_h(world), **GERMAN}, json={"reason": "again"})
    assert german_.status_code == 409
    assert german_.json()["detail"] == "Dieses Angebot wurde bereits zurückgezogen."


def test_the_language_does_not_leak_from_one_request_to_the_next(client_with_quote):
    client, world, quote = client_with_quote
    client.get(f"/quotes/{quote['id']}", headers={**_h(world), **GERMAN}).raise_for_status()
    after = client.get(f"/quotes/{quote['id']}", headers=_h(world)).json()
    assert after["invoice_refusal"].startswith("This quote was withdrawn")
    assert i18n.current_language() == "en"


@pytest.fixture
def client_with_quote(pg_client, world, s3, gotenberg_stub):
    return pg_client, world, _withdrawn_quote(pg_client, world)


# ─── Other screens: sign-in, contacts, the invite status ─────────────────────


def test_a_failed_sign_in_says_so_in_german(pg_client, world):
    body = {"email": "nobody@example.com", "password": "not-the-password-1A!"}
    english = pg_client.post("/auth/login", json=body)
    assert english.status_code == 401 and english.json()["detail"] == "Invalid credentials"
    german_ = pg_client.post("/auth/login", json=body, headers=GERMAN)
    assert german_.status_code == 401
    assert german_.json()["detail"] == "E-Mail-Adresse oder Passwort stimmt nicht"


def test_a_contact_that_cannot_be_saved_says_why_in_german(pg_client, world):
    body = {"type": "person", "first_name": "", "last_name": ""}
    english = pg_client.post("/parties", headers=_h(world), json=body)
    assert english.status_code in (400, 422), english.text
    german_ = pg_client.post("/parties", headers={**_h(world), **GERMAN}, json=body)
    assert german_.status_code == english.status_code
    assert german_.json()["detail"] == "Diese Person hat keinen Namen. Einen Vor- oder Nachnamen eintragen."
    assert english.json()["detail"] == "This person has no name. Enter a first or last name."


def test_inviting_an_address_that_is_already_registered_is_a_409_in_both_languages(pg_client, world):
    """The bulk-invite dialog counts these by status, so the sentence can be translated."""
    from .company_factories import auth_headers, make_superadmin

    admin = make_superadmin(world["db"], "language-admin@example.com")
    headers = auth_headers(admin)
    first = pg_client.post("/users/invite", headers=headers, json={"email": "new.person@example.com", "name": "New"})
    assert first.status_code == 201, first.text
    again = pg_client.post("/users/invite", headers=headers, json={"email": "new.person@example.com", "name": "New"})
    assert again.status_code == 409 and again.json()["detail"] == "Email already registered"
    again_de = pg_client.post("/users/invite", headers={**headers, **GERMAN}, json={"email": "new.person@example.com", "name": "New"})
    assert again_de.status_code == 409
    assert again_de.json()["detail"] == "Diese E-Mail-Adresse ist bereits registriert"
