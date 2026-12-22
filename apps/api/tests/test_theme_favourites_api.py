"""A favourite theme per document type (DD2), through the real routes, the
real finalize and the real Postgres. Only Gotenberg and S3 are stood in for.

The order under test: a layout's own theme, then the favourite for the
document type, then the company's default theme.
"""

from __future__ import annotations

import uuid

from apps.api.models.audit import AuditEvent
from apps.api.models.document import DocumentVersion
from apps.api.models.document_design import DocumentThemeFavourite
from apps.api.services import document_design_service as design

from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    _create,
    _factors_budget,
    _finalize,
    _h,
    gotenberg,
    gotenberg_stub,
    s3,
    world,
)

DEFAULT_INK, FAVOURITE_INK, LAYOUT_INK = "#111111", "#AA0000", "#0000AA"


def _theme(client, world, name, ink):
    response = client.post("/documents/themes", headers=_h(world), json={"name": name, "palette": {"text": ink}})
    assert response.status_code == 201, response.text
    return response.json()


def _favourite(client, world, theme_id, doc_type="quote", expect=200):
    response = client.post(f"/documents/themes/{theme_id}/favourite", headers=_h(world), json={"doc_type": doc_type})
    assert response.status_code == expect, response.text
    return response.json()


def _themes(client, world):
    """A default theme and a second one."""
    return _theme(client, world, "Standard", DEFAULT_INK), _theme(client, world, "Loud", FAVOURITE_INK)


def _printed_ink(client, world) -> str:
    draft = _create(client, world, _factors_budget(client, world))
    quote = _finalize(client, world, draft["id"])
    db = world["db"]
    db.expire_all()
    version = db.query(DocumentVersion).filter(DocumentVersion.document_id == uuid.UUID(quote["id"])).one()
    return version.layout_snapshot["theme"]["palette"]["text"]


def test_without_a_favourite_the_default_theme_is_printed(pg_client, world, s3, gotenberg_stub):
    _themes(pg_client, world)
    assert _printed_ink(pg_client, world) == DEFAULT_INK


def test_the_favourite_for_quotes_is_what_a_quote_is_printed_with(pg_client, world, s3, gotenberg_stub):
    _, loud = _themes(pg_client, world)
    assert _favourite(pg_client, world, loud["id"])["favourite_for"] == ["quote"]
    assert _printed_ink(pg_client, world) == FAVOURITE_INK
    assert FAVOURITE_INK.encode() in gotenberg_stub["pages"][-1]


def test_a_favourite_for_invoices_leaves_quotes_alone(pg_client, world, s3, gotenberg_stub):
    _, loud = _themes(pg_client, world)
    _favourite(pg_client, world, loud["id"], doc_type="invoice")
    assert _printed_ink(pg_client, world) == DEFAULT_INK


def test_a_layouts_own_theme_wins_over_the_favourite(pg_client, world, s3, gotenberg_stub):
    _, loud = _themes(pg_client, world)
    own = _theme(pg_client, world, "Own", LAYOUT_INK)
    _favourite(pg_client, world, loud["id"])
    layout = pg_client.post(
        "/documents/letter/layouts", headers=_h(world), json={"name": "L", "theme_id": own["id"]}
    ).json()
    pg_client.post(f"/documents/letter/layouts/{layout['id']}/use", headers=_h(world), json={"doc_type": "quote"})
    assert _printed_ink(pg_client, world) == LAYOUT_INK


def test_an_assigned_layout_without_a_theme_takes_the_favourite(pg_client, world, s3, gotenberg_stub):
    _, loud = _themes(pg_client, world)
    _favourite(pg_client, world, loud["id"])
    layout = pg_client.post("/documents/letter/layouts", headers=_h(world), json={"name": "L"}).json()
    pg_client.post(f"/documents/letter/layouts/{layout['id']}/use", headers=_h(world), json={"doc_type": "quote"})
    assert _printed_ink(pg_client, world) == FAVOURITE_INK


def test_both_previews_use_the_favourite_of_their_type(pg_client, world):
    _, loud = _themes(pg_client, world)
    _favourite(pg_client, world, loud["id"], doc_type="invoice")
    letter = pg_client.post("/documents/letter/preview", headers=_h(world), json={"doc_type": "invoice"})
    assert FAVOURITE_INK in letter.json()["html"]
    other = pg_client.post("/documents/letter/preview", headers=_h(world), json={"doc_type": "quote"})
    assert FAVOURITE_INK not in other.json()["html"] and DEFAULT_INK in other.json()["html"]
    _favourite(pg_client, world, loud["id"], doc_type="call_sheet")
    assert design.theme_row_for(world["db"], world["company"].id, "call_sheet").id == uuid.UUID(loud["id"])


def test_one_favourite_per_type_and_the_change_is_in_the_history(pg_client, world):
    standard, loud = _themes(pg_client, world)
    _favourite(pg_client, world, loud["id"])
    _favourite(pg_client, world, loud["id"])
    assert world["db"].query(DocumentThemeFavourite).count() == 1
    assert _favourite(pg_client, world, standard["id"])["favourite_for"] == ["quote"]
    listed = pg_client.get("/documents/themes", headers=_h(world)).json()["themes"]
    assert {t["name"]: t["favourite_for"] for t in listed} == {"Standard": ["quote"], "Loud": []}
    actions = {e.action for e in world["db"].query(AuditEvent).all()}
    assert {"design_theme.favourite_set", "design_theme.favourite_cleared"} <= actions


def test_clearing_goes_back_to_the_default(pg_client, world, s3, gotenberg_stub):
    _, loud = _themes(pg_client, world)
    _favourite(pg_client, world, loud["id"])
    cleared = pg_client.post("/documents/theme-favourites/clear", headers=_h(world), json={"doc_type": "quote"})
    assert cleared.status_code == 200, cleared.text
    assert all(t["favourite_for"] == [] for t in cleared.json()["themes"])
    assert _printed_ink(pg_client, world) == DEFAULT_INK


def test_a_favourite_cannot_be_archived_and_the_sentence_says_why(pg_client, world):
    _, loud = _themes(pg_client, world)
    _favourite(pg_client, world, loud["id"], doc_type="call_sheet")
    refused = pg_client.post(f"/documents/themes/{loud['id']}/archive", headers=_h(world))
    assert refused.status_code == 422 and "favourite for call sheets" in refused.json()["detail"]
    german = pg_client.post(f"/documents/themes/{loud['id']}/archive", headers={**_h(world), "Accept-Language": "de"})
    assert "Favorit für Dispositionen" in german.json()["detail"]


def test_another_companys_favourite_is_never_used(pg_client, world):
    _themes(pg_client, world)
    db = world["db"]
    from apps.api.models.document_design import DocumentTheme

    theirs = DocumentTheme(company_id=world["other"].id, name="Theirs", name_key="theirs", palette={"text": LAYOUT_INK})
    db.add(theirs)
    db.commit()
    # Two rows, each refused by only one of the two company checks.
    mine = db.query(DocumentTheme).filter(DocumentTheme.company_id == world["company"].id, DocumentTheme.name == "Loud").one()
    planted = DocumentThemeFavourite(company_id=world["other"].id, doc_type="quote", theme_id=mine.id)
    db.add(planted)
    db.commit()
    assert design.theme_row_for(db, world["company"].id, "quote").name == "Standard"
    db.delete(planted)
    db.add(DocumentThemeFavourite(company_id=world["company"].id, doc_type="quote", theme_id=theirs.id))
    db.commit()
    assert design.theme_row_for(db, world["company"].id, "quote").name == "Standard"
    _favourite(pg_client, world, str(theirs.id), expect=404)
