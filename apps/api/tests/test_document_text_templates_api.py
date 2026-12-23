"""Text templates per box and language (DD2): several can exist, the main one
is what a new document starts with, and a document's boxes offer them all in
the document's own language."""

from __future__ import annotations

import uuid

from apps.api.models.document import DocumentText

from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    _create,
    _factors_budget,
    _h,
    s3,
    world,
)

TEXTS = "/company/document-texts"


def _add(client, world, name, body, *, language="de", kind="intro", document_type="quote", expect=201):
    response = client.post(
        TEXTS, headers=_h(world),
        json={"document_type": document_type, "language": language, "kind": kind, "name": name, "body": body},
    )
    assert response.status_code == expect, response.text
    return response.json()


def _box(client, world, language="de", kind="intro", document_type="quote"):
    """(name, body, is_main) of every text of one box, as the settings screen gets them."""
    texts = client.get(TEXTS, headers=_h(world)).json()["texts"]
    return [
        (t["name"], t["body"], t["is_main"])
        for t in texts
        if (t["document_type"], t["language"], t["kind"]) == (document_type, language, kind)
    ]


def _quote(client, world, **body):
    return _create(client, world, _factors_budget(client, world), **body)


def _options(client, world, quote_id, kind="intro"):
    response = client.get(f"/quotes/{quote_id}/text-options", headers=_h(world))
    assert response.status_code == 200, response.text
    return [(o["name"], o["body"], o["is_main"]) for o in response.json()["options"] if o["kind"] == kind]


def test_only_the_main_text_starts_a_new_draft(pg_client, world):
    built_in = _box(pg_client, world)
    assert [(name, main) for name, _, main in built_in] == [(None, True)]

    extra = _add(pg_client, world, "Kurz", "Hallo {customer_name}.")
    assert [(n, m) for n, _, m in _box(pg_client, world)] == [(None, True), ("Kurz", False)]
    assert _quote(pg_client, world, language="de")["intro_text"].startswith("Sehr geehrte")

    changed = pg_client.patch(f"{TEXTS}/{extra['id']}", headers=_h(world), json={"is_main": True})
    assert changed.status_code == 200, changed.text
    assert [(n, m) for n, _, m in _box(pg_client, world)] == [("Kurz", True)]
    assert _quote(pg_client, world, language="de")["intro_text"].startswith("Hallo ORF")

    # One main per box and language: the next one takes over from this one.
    second = _add(pg_client, world, "Lang", "Guten Tag.")
    pg_client.patch(f"{TEXTS}/{second['id']}", headers=_h(world), json={"is_main": True})
    assert [(n, m) for n, _, m in _box(pg_client, world)] == [("Lang", True), ("Kurz", False)]

    # Without a main one the built-in text is back in its place.
    assert pg_client.delete(f"{TEXTS}/{second['id']}", headers=_h(world)).status_code == 204
    assert [(n, m) for n, _, m in _box(pg_client, world)] == [(None, True), ("Kurz", False)]


def test_saving_the_box_of_the_built_in_text_makes_a_main_one_called_standard(pg_client, world):
    _add(pg_client, world, "Standard", "Nebentext.")
    saved = pg_client.put(f"{TEXTS}/quote/de/intro", headers=_h(world), json={"body": "Haupttext."})
    assert saved.status_code == 200, saved.text
    assert _box(pg_client, world) == [("Standard 2", "Haupttext.", True), ("Standard", "Nebentext.", False)]


def test_a_documents_boxes_offer_the_texts_of_its_language_filled_in(pg_client, world):
    _add(pg_client, world, "SEPA", "Lastschrift für {customer_name}.")
    _add(pg_client, world, "Direct debit", "Debit for {customer_name}.", language="en")
    quote = _quote(pg_client, world, language="de")
    options = _options(pg_client, world, quote["id"])
    assert [(n, m) for n, _, m in options] == [(None, True), ("SEPA", False)]
    assert options[1][1].startswith("Lastschrift für ORF")
    # A box nothing was written for offers nothing.
    assert _options(pg_client, world, quote["id"], kind="extra") == []


def test_changing_the_language_moves_untouched_boxes_to_that_languages_main_text(pg_client, world):
    english = _add(pg_client, world, "Main", "Hello {customer_name}.", language="en")
    pg_client.patch(f"{TEXTS}/{english['id']}", headers=_h(world), json={"is_main": True})
    other = _add(pg_client, world, "Zweit", "Servus.")
    quote = _quote(pg_client, world, language="de")

    def patch(**body):
        response = pg_client.patch(f"/quotes/{quote['id']}", headers=_h(world), json=body)
        assert response.status_code == 200, response.text
        return response.json()

    # A text picked from the list is still a template: it follows. A rewritten one stays.
    patch(intro_text=other["body"], closing_text="Von Hand geschrieben.")
    moved = patch(language="en")
    assert moved["intro_text"].startswith("Hello ORF")
    assert moved["closing_text"] == "Von Hand geschrieben."


def test_names_are_unique_within_a_box_only(pg_client, world):
    _add(pg_client, world, "Kurz", "a")
    _add(pg_client, world, "Kurz", "b", language="en")
    refused = _add(pg_client, world, "Kurz", "c", expect=422)
    assert "Kurz" in refused["detail"]
    second = _add(pg_client, world, "Lang", "d")
    renamed = pg_client.patch(f"{TEXTS}/{second['id']}", headers=_h(world), json={"name": "Kurz"})
    assert renamed.status_code == 422, renamed.text


def test_an_invoice_offers_its_own_texts_not_the_quotes(pg_client, world):
    _add(pg_client, world, "Nur Angebot", "q")
    _add(pg_client, world, "Nur Rechnung", "r", document_type="invoice")
    made = pg_client.post(
        "/invoices", headers=_h(world), json={"party_id": str(world["orf"].id), "language": "de"}
    )
    assert made.status_code in (200, 201), made.text
    options = pg_client.get(f"/invoices/{made.json()['id']}/text-options", headers=_h(world)).json()["options"]
    names = {o["name"] for o in options if o["kind"] == "intro"}
    assert names == {None, "Nur Rechnung"}
    # And a quote's id is not an invoice.
    quote = _quote(pg_client, world)
    assert pg_client.get(f"/invoices/{quote['id']}/text-options", headers=_h(world)).status_code == 404


def test_another_company_cannot_read_change_or_remove_a_text(pg_client, world):
    mine = _add(pg_client, world, "Unser", "Geheim.")
    quote = _quote(pg_client, world)
    theirs = _h(world, "stranger")
    assert pg_client.patch(f"{TEXTS}/{mine['id']}", headers=theirs, json={"body": "x"}).status_code == 404
    assert pg_client.delete(f"{TEXTS}/{mine['id']}", headers=theirs).status_code == 404
    assert pg_client.get(f"/quotes/{quote['id']}/text-options", headers=theirs).status_code == 404
    assert "Geheim." not in pg_client.get(TEXTS, headers=theirs).text
    row = world["db"].query(DocumentText).filter(DocumentText.id == uuid.UUID(mine["id"])).one()
    assert row.body == "Geheim."
