"""A project's main language: what its documents, call sheets and crew emails
start in (DD2). It wins over the contact's language; an explicit choice wins
over both."""

from __future__ import annotations

import uuid

from apps.api.models.party import Party
from apps.api.services import crew_link_service

from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    _create,
    _factors_budget,
    _h,
    world,
)


def _project_language(client, world, language):
    response = client.patch(f"/projects/{world['project']['id']}", headers=_h(world), json={"language": language})
    assert response.status_code == 200, response.text
    assert response.json()["language"] == language


def _contact_speaks(world, language):
    world["db"].get(Party, world["orf"].id).language = language
    world["db"].commit()


def test_the_project_language_wins_over_the_contacts_and_an_explicit_choice_over_both(pg_client, world):
    budget = _factors_budget(pg_client, world)
    _contact_speaks(world, "de")
    assert _create(pg_client, world, budget)["language"] == "de"

    _project_language(pg_client, world, "en")
    quote = _create(pg_client, world, budget)
    assert quote["language"] == "en" and quote["intro_text"].startswith("Dear Sir or Madam,")
    assert _create(pg_client, world, budget, language="de")["language"] == "de"

    options = pg_client.get(f"/projects/{world['project']['id']}/quote-options", headers=_h(world)).json()
    assert options["default_language"] == "en"
    invoice = pg_client.post(
        "/invoices", headers=_h(world),
        json={"party_id": str(world["orf"].id), "project_id": world["project"]["id"], "title": "x"},
    )
    assert invoice.status_code == 201 and invoice.json()["language"] == "en", invoice.text

    _project_language(pg_client, world, None)
    assert _create(pg_client, world, budget)["language"] == "de"


def test_the_new_dialogs_offer_the_chosen_contacts_language(pg_client, world):
    _contact_speaks(world, "en")
    assert pg_client.get("/quote-options", headers=_h(world)).json()["default_language"] == "de"
    chosen = pg_client.get("/quote-options", headers=_h(world), params={"party_id": str(world["orf"].id)})
    assert chosen.json()["default_language"] == "en"


def test_crew_are_written_to_in_the_projects_language(pg_client, world):
    from apps.api.models.project import Project

    party = world["db"].get(Party, world["orf"].id)
    party.language = "de"
    project = world["db"].get(Project, uuid.UUID(world["project"]["id"]))
    assert crew_link_service.language_for(party, world["company"], project) == "de"
    project.language = "en"
    assert crew_link_service.language_for(party, world["company"], project) == "en"


def test_only_german_or_english_can_be_the_project_language(pg_client, world):
    response = pg_client.patch(f"/projects/{world['project']['id']}", headers=_h(world), json={"language": "fr"})
    assert response.status_code == 422
