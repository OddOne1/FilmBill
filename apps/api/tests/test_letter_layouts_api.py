"""Designing quote, invoice and credit note layouts through the API (DD2).

Real Postgres, the real routes and the real finalize: a layout made over the
API has to be the page Gotenberg is then asked to print. Only Gotenberg and S3
are stood in for.
"""

from __future__ import annotations

import base64
import io
import re
import uuid

import pytest
from PIL import Image

from apps.api.billing.documents.letter import default_layout, required_blocks
from apps.api.models.audit import AuditEvent
from apps.api.models.company import Company
from apps.api.models.document_design import DocumentAsset, DocumentLayout, DocumentLayoutAssignment
from apps.api.services import s3_service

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

BASE = "/documents/letter"
GERMAN = {"Accept-Language": "de"}


def _blocks(*, drop=(), doc_type="quote"):
    return [
        {"id": b["id"], "type": b["type"]}
        for b in default_layout(doc_type)["blocks"]
        if b["type"] not in drop
    ]


def _make(client, world, name="Our letter", expect=201, **body):
    response = client.post(f"{BASE}/layouts", headers=_h(world), json={"name": name, **body})
    assert response.status_code == expect, response.text
    return response.json()


def _use(client, world, layout_id, doc_type="quote", language=None, expect=200):
    response = client.post(
        f"{BASE}/layouts/{layout_id}/use", headers=_h(world), json={"doc_type": doc_type, "language": language}
    )
    assert response.status_code == expect, response.text
    return response.json()


def _assigned(client, world):
    response = client.get(f"{BASE}/assignments", headers=_h(world))
    assert response.status_code == 200, response.text
    return {(a["doc_type"], a["language"]): a["layout_id"] for a in response.json()["assignments"]}


def _print_quote(client, world, **body):
    draft = _create(client, world, _factors_budget(client, world), **body)
    return _finalize(client, world, draft["id"])


def test_the_catalog_names_the_blocks_and_what_each_document_cannot_do_without(pg_client, world):
    catalog = pg_client.get(f"{BASE}/catalog", headers=_h(world)).json()
    assert {b["type"] for b in catalog["blocks"]} >= {"letterhead", "items_table", "footer_columns"}
    by_type = {d["doc_type"]: d for d in catalog["doc_types"]}
    assert set(by_type) == {"quote", "invoice", "credit_note", "purchase_order", "delivery_note", "equipment_list", "order_confirmation", "dunning_letter", "overtime_sheet", "letter"}
    # A page without money is not offered the blocks that would print nothing on it.
    assert "totals" in by_type["delivery_note"]["absent_blocks"] and "signature" in by_type["equipment_list"]["absent_blocks"]
    assert "signature" not in by_type["delivery_note"]["absent_blocks"] and by_type["quote"]["absent_blocks"] == []
    assert by_type["purchase_order"]["absent_columns"] == ["description", "days", "discount"]
    assert by_type["invoice"]["required"] == list(required_blocks("invoice"))
    assert catalog["languages"] == ["de", "en"] and catalog["presets"] == ["din5008_b"]


def test_a_new_layout_starts_as_a_copy_of_the_standard_page(pg_client, world):
    made = _make(pg_client, world)
    assert [b["type"] for b in made["blocks"]] == [b["type"] for b in default_layout("quote")["blocks"]]
    assert made["version"] == 1 and made["used_for"] == [] and made["is_active"]
    listed = pg_client.get(f"{BASE}/layouts", headers=_h(world)).json()["layouts"]
    assert [row["id"] for row in listed] == [made["id"]]


def test_a_layout_made_and_assigned_over_the_api_is_what_gets_printed(pg_client, world, s3, gotenberg_stub):
    made = _make(pg_client, world, blocks=_blocks(drop=("payment_block", "signature")))
    used = _use(pg_client, world, made["id"])
    assert used["used_for"] == [{"doc_type": "quote", "language": None, "layout_id": made["id"]}]
    _print_quote(pg_client, world)
    page = gotenberg_stub["pages"][-1].decode()
    assert 'class="items' in page and 'class="block validity"' not in page


def test_back_to_the_standard_page_prints_the_standard_page_again(pg_client, world, s3, gotenberg_stub):
    made = _make(pg_client, world, blocks=_blocks(drop=("payment_block",)))
    _use(pg_client, world, made["id"])
    response = pg_client.post(f"{BASE}/assignments/standard", headers=_h(world), json={"doc_type": "quote"})
    assert response.status_code == 200 and response.json() == {"assignments": []}
    _print_quote(pg_client, world)
    assert b'class="block validity"' in gotenberg_stub["pages"][-1]


def test_choosing_another_layout_replaces_the_one_before_and_keeps_the_history(pg_client, world):
    first, second = _make(pg_client, world, "First"), _make(pg_client, world, "Second")
    _use(pg_client, world, first["id"])
    _use(pg_client, world, first["id"], language="de")
    _use(pg_client, world, second["id"])
    assert _assigned(pg_client, world) == {("quote", None): second["id"], ("quote", "de"): first["id"]}
    rows = world["db"].query(DocumentLayoutAssignment).filter(DocumentLayoutAssignment.language.is_(None)).all()
    assert sorted((str(r.layout_id), r.is_active) for r in rows) == sorted(
        [(first["id"], False), (second["id"], True)]
    )
    actions = {e.action for e in world["db"].query(AuditEvent).all()}
    assert {"design_layout.created", "design_layout.assigned", "design_layout.unassigned"} <= actions


def test_choosing_the_same_layout_twice_changes_nothing(pg_client, world):
    made = _make(pg_client, world)
    _use(pg_client, world, made["id"])
    _use(pg_client, world, made["id"])
    assert world["db"].query(DocumentLayoutAssignment).count() == 1


def test_a_layout_cannot_be_used_for_a_document_it_cannot_print(pg_client, world):
    made = _make(pg_client, world, blocks=_blocks(drop=("legal_notes",)))
    refused = _use(pg_client, world, made["id"], doc_type="invoice", expect=422)
    assert "Legal notes" in refused["detail"]
    assert _assigned(pg_client, world) == {}
    # A quote does not need them.
    _use(pg_client, world, made["id"], doc_type="quote")


def test_a_layout_in_use_cannot_be_changed_into_one_that_stops_finalizing(pg_client, world):
    made = _make(pg_client, world)
    _use(pg_client, world, made["id"])
    response = pg_client.patch(
        f"{BASE}/layouts/{made['id']}", headers=_h(world), json={"blocks": _blocks(drop=("items_table",))}
    )
    assert response.status_code == 422, response.text
    assert "Items table" in response.json()["detail"]
    stored = pg_client.get(f"{BASE}/layouts/{made['id']}", headers=_h(world)).json()
    assert stored["version"] == 1 and "items_table" in [b["type"] for b in stored["blocks"]]


def test_the_same_change_is_fine_while_nothing_uses_the_layout(pg_client, world):
    made = _make(pg_client, world)
    response = pg_client.patch(
        f"{BASE}/layouts/{made['id']}", headers=_h(world), json={"blocks": _blocks(drop=("items_table",))}
    )
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 2


def test_a_save_over_someone_elses_save_is_refused(pg_client, world):
    made = _make(pg_client, world)
    ok = pg_client.patch(f"{BASE}/layouts/{made['id']}", headers=_h(world), json={"name": "A", "expected_version": 1})
    assert ok.status_code == 200, ok.text
    late = pg_client.patch(f"{BASE}/layouts/{made['id']}", headers=_h(world), json={"name": "B", "expected_version": 1})
    assert late.status_code == 409 and "someone else" in late.json()["detail"]


def test_a_layout_in_use_cannot_be_archived_and_an_archived_one_cannot_be_used(pg_client, world):
    made = _make(pg_client, world)
    _use(pg_client, world, made["id"], doc_type="invoice")
    refused = pg_client.post(f"{BASE}/layouts/{made['id']}/archive", headers=_h(world))
    assert refused.status_code == 422 and "used for invoices" in refused.json()["detail"]
    german = pg_client.post(f"{BASE}/layouts/{made['id']}/archive", headers={**_h(world), **GERMAN})
    assert german.json()["detail"].startswith("Das Layout „Our letter“ wird für Rechnungen verwendet.")

    other = _make(pg_client, world, "Spare")
    archived = pg_client.post(f"{BASE}/layouts/{other['id']}/archive", headers=_h(world))
    assert archived.status_code == 200 and archived.json()["is_active"] is False
    assert "archived" in _use(pg_client, world, other["id"], expect=422)["detail"]
    assert [r["id"] for r in pg_client.get(f"{BASE}/layouts", headers=_h(world)).json()["layouts"]] == [made["id"]]
    restored = pg_client.post(f"{BASE}/layouts/{other['id']}/restore", headers=_h(world))
    assert restored.status_code == 200 and restored.json()["is_active"] is True


def test_the_missing_block_sentence_is_german_for_a_german_reader(pg_client, world):
    # Two problems at once: joined first and translated after, neither would be.
    made = _make(pg_client, world, blocks=_blocks(drop=("legal_notes", "payment_block")))
    response = pg_client.post(
        f"{BASE}/layouts/{made['id']}/use", headers={**_h(world), **GERMAN}, json={"doc_type": "invoice"}
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "fehlt der Block „Rechtliche Hinweise“" in detail and "fehlt der Block „Zahlungsinformationen“" in detail


def test_names_are_unique_and_a_duplicate_gets_its_own(pg_client, world):
    made = _make(pg_client, world)
    assert "name" in _make(pg_client, world, "our  LETTER", expect=409)["detail"]
    copy = pg_client.post(f"{BASE}/layouts/{made['id']}/duplicate", headers=_h(world), json={})
    assert copy.status_code == 201, copy.text
    assert copy.json()["name"] != made["name"] and copy.json()["blocks"] == made["blocks"]


def test_sheet_screens_never_see_letter_layouts(pg_client, world):
    made = _make(pg_client, world)
    listed = pg_client.get("/documents/layouts?include_archived=true", headers=_h(world)).json()["layouts"]
    assert made["id"] not in [row["id"] for row in listed]
    assert pg_client.get(f"/documents/layouts/{made['id']}", headers=_h(world)).status_code == 404
    assert pg_client.patch(
        f"/documents/layouts/{made['id']}", headers=_h(world), json={"name": "Sheet"}
    ).status_code == 404


def test_letter_routes_never_see_sheet_layouts(pg_client, world):
    sheet = DocumentLayout(
        company_id=world["company"].id, name="Sheet", name_key="sheet", kind="sheet", page={}, rows=[]
    )
    world["db"].add(sheet)
    world["db"].commit()
    assert pg_client.get(f"{BASE}/layouts/{sheet.id}", headers=_h(world)).status_code == 404
    _use(pg_client, world, str(sheet.id), expect=404)


@pytest.mark.parametrize("doc_type", ["quote", "invoice", "credit_note"])
@pytest.mark.parametrize("language", ["de", "en"])
def test_the_preview_shows_the_unsaved_page_under_the_companys_own_letterhead(pg_client, world, doc_type, language):
    response = pg_client.post(
        f"{BASE}/preview", headers=_h(world), json={"doc_type": doc_type, "language": language}
    )
    assert response.status_code == 200, response.text
    html = response.json()["html"]
    assert "YON Studio OG" in html and 'class="items' in html
    assert ("Kamerapaket" if language == "de" else "Camera package") in html
    assert world["db"].query(DocumentLayout).count() == 0  # a preview saves nothing


def test_the_preview_follows_the_blocks_it_is_given(pg_client, world):
    full = pg_client.post(f"{BASE}/preview", headers=_h(world), json={}).json()["html"]
    without = pg_client.post(
        f"{BASE}/preview", headers=_h(world), json={"blocks": _blocks(drop=("payment_block",))}
    ).json()["html"]
    assert 'class="block validity"' in full and 'class="block validity"' not in without


def test_the_preview_says_which_block_is_missing(pg_client, world):
    response = pg_client.post(
        f"{BASE}/preview", headers=_h(world), json={"blocks": _blocks(drop=("totals",))}
    )
    assert response.status_code == 422 and "Totals" in response.json()["detail"]


def test_the_preview_as_pdf_sends_the_page_to_gotenberg(pg_client, world, gotenberg_stub):
    response = pg_client.post(f"{BASE}/preview/pdf", headers=_h(world), json={"doc_type": "invoice"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert b'class="items' in gotenberg_stub["pages"][-1]


def test_who_may_look_and_who_may_change(pg_client, world):
    """design.edit is the people who make the paper go out; a refusal is the
    same 404 as no membership (`require`)."""
    made = _make(pg_client, world)
    seen, changed = set(), set()
    for role in world["people"]:
        if pg_client.get(f"{BASE}/layouts", headers=_h(world, role)).status_code == 200:
            seen.add(role)
        status = pg_client.post(
            f"{BASE}/layouts/{made['id']}/use", headers=_h(world, role), json={"doc_type": "quote"}
        ).status_code
        assert status in (200, 404), (role, status)
        if status == 200:
            changed.add(role)
    assert changed == {"owner", "admin", "producer"}
    assert changed < seen and "tax_advisor" not in seen


def test_another_companys_layout_and_theme_are_not_found(pg_client, world):
    made = _make(pg_client, world)
    foreign = DocumentLayout(
        company_id=world["other"].id, name="Foreign", name_key="foreign", kind="letter",
        page={"preset": "din5008_b"}, rows=default_layout("quote")["blocks"],
    )
    world["db"].add(foreign)
    world["db"].commit()
    for method, path in (
        ("get", f"{BASE}/layouts/{foreign.id}"),
        ("post", f"{BASE}/layouts/{foreign.id}/archive"),
    ):
        assert getattr(pg_client, method)(path, headers=_h(world)).status_code == 404
    _use(pg_client, world, str(foreign.id), expect=404)
    missing = pg_client.patch(
        f"{BASE}/layouts/{made['id']}", headers=_h(world), json={"theme_id": str(uuid.uuid4())}
    )
    assert missing.status_code == 404


def _placed(places):
    return [{**b, **({"place": places[b["type"]]} if b["type"] in places else {})} for b in _blocks()]


BESIDE = {
    "totals": {"x": 6, "y": 0, "w": 6, "h": 6},
    "legal_notes": {"x": 0, "y": 0, "w": 6, "h": 2},
    "payment_block": {"x": 0, "y": 2, "w": 6, "h": 4},
    "closing_text": {"x": 0, "y": 7, "w": 8, "h": 2},
    "signature": {"x": 8, "y": 7, "w": 4, "h": 2},
}


def test_placed_blocks_are_stored_and_printed_where_they_were_put(pg_client, world, s3, gotenberg_stub):
    made = _make(pg_client, world, blocks=_placed(BESIDE))
    assert {b["type"]: b["place"] for b in made["blocks"] if b["place"]} == BESIDE
    _use(pg_client, world, made["id"])
    quote = _print_quote(pg_client, world)
    page = gotenberg_stub["pages"][-1].decode()
    assert "grid-column:7/span 6" in page  # the totals, on the right
    # The finalized document keeps its places when the layout changes later.
    changed = pg_client.patch(f"{BASE}/layouts/{made['id']}", headers=_h(world), json={"blocks": _blocks()})
    assert changed.status_code == 200, changed.text
    shown = pg_client.get(f"/quotes/{quote['id']}/preview", headers=_h(world))
    assert shown.status_code == 200 and "grid-column:7/span 6" in shown.json()["html"]


def test_overlapping_blocks_cannot_be_saved(pg_client, world):
    overlapping = {**BESIDE, "signature": {"x": 6, "y": 0, "w": 6, "h": 2}}
    refused = pg_client.post(
        f"{BASE}/layouts", headers={**_h(world), **GERMAN}, json={"name": "O", "blocks": _placed(overlapping)}
    )
    assert refused.status_code == 422, refused.text
    assert "überlappen" in refused.json()["detail"]
    assert world["db"].query(DocumentLayout).count() == 0


def test_the_catalog_says_what_can_be_moved_and_how_big_the_grid_is(pg_client, world):
    catalog = pg_client.get(f"{BASE}/catalog", headers=_h(world)).json()
    assert catalog["grid"] == {"columns": 12, "row_mm": 5}
    fixed = {b["type"] for b in catalog["blocks"] if not b["movable"]}
    assert fixed == {"letterhead", "items_table", "footer_columns"}


def _titled(**settings):
    return [{**b, **({"settings": settings} if b["type"] == "document_title" else {})} for b in _blocks()]


def test_the_title_takes_its_size_and_position_and_a_finalized_quote_keeps_them(pg_client, world, s3, gotenberg_stub):
    made = _make(pg_client, world, blocks=_titled(size_pt=22, align="left"))
    title = next(b for b in made["blocks"] if b["type"] == "document_title")
    assert {k: v for k, v in title["settings"].items() if v is not None} == {"size_pt": 22, "align": "left"}
    _use(pg_client, world, made["id"])
    quote = _print_quote(pg_client, world)
    page = gotenberg_stub["pages"][-1].decode()
    assert '<div class="title" style="font-size:22pt;text-align:left">' in page
    # The project name follows the alignment and keeps its own size.
    assert '<div class="subtitle" style="text-align:left">' in page
    pg_client.patch(f"{BASE}/layouts/{made['id']}", headers=_h(world), json={"blocks": _blocks()})
    shown = pg_client.get(f"/quotes/{quote['id']}/preview", headers=_h(world)).json()["html"]
    assert "font-size:22pt" in shown


def test_an_untouched_title_prints_without_a_style(pg_client, world):
    made = _make(pg_client, world)
    title = next(b for b in made["blocks"] if b["type"] == "document_title")
    assert not any((title["settings"] or {}).values())
    html = pg_client.post(f"{BASE}/preview", headers=_h(world), json={}).json()["html"]
    assert '<div class="title">' in html


@pytest.mark.parametrize("settings", [{"size_pt": 90}, {"align": "justify"}, {"colour": "red"}])
def test_a_title_setting_the_page_cannot_print_is_refused(pg_client, world, settings):
    refused = pg_client.post(f"{BASE}/layouts", headers=_h(world), json={"name": "T", "blocks": _titled(**settings)})
    assert refused.status_code == 422, refused.text
    assert world["db"].query(DocumentLayout).count() == 0


def test_the_preview_starts_with_the_companys_own_preset_texts(pg_client, world):
    for kind, body in (("intro", "Servus {customer_name}, zum Projekt {project_name}."), ("closing", "Baba, {contact_name}")):
        saved = pg_client.put(f"/company/document-texts/quote/de/{kind}", headers=_h(world), json={"body": body})
        assert saved.status_code == 200, saved.text
    html = pg_client.post(f"{BASE}/preview", headers=_h(world), json={}).json()["html"]
    assert "Servus Muster Film GmbH, zum Projekt Beispielprojekt." in html
    assert "Baba, Alex Muster" in html
    # Invoices have their own presets, and the quote's are not borrowed.
    invoice = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"doc_type": "invoice"}).json()["html"]
    assert "Servus" not in invoice and 'class="intro"' in invoice


def test_the_screen_preview_shows_the_footer_from_the_company_details(pg_client, world, gotenberg_stub):
    html = pg_client.post(f"{BASE}/preview", headers=_h(world), json={}).json()["html"]
    footer = html.split('class="screen-footer"', 1)[1]
    assert "ATU12345678" in footer and "Handelsgericht Wien" in footer and "Neubaugasse 1" in footer
    without = pg_client.post(
        f"{BASE}/preview", headers=_h(world), json={"blocks": _blocks(drop=("footer_columns",))}
    ).json()["html"]
    assert "screen-footer" not in without
    # The PDF gets the footer from Gotenberg on every page, so not a second one.
    pg_client.post(f"{BASE}/preview/pdf", headers=_h(world), json={})
    assert b"screen-footer" not in gotenberg_stub["pages"][-1]


def test_a_new_layout_sets_the_totals_apart_and_can_be_told_not_to(pg_client, world):
    made = _make(pg_client, world)
    totals = next(b for b in made["blocks"] if b["type"] == "totals")
    assert totals["settings"]["separate"] is True

    def page(blocks):
        response = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"blocks": blocks})
        assert response.status_code == 200, response.text
        return response.json()["html"]

    apart = page(made["blocks"])
    assert '<div class="apart"><table class="totals">' in apart and '<table class="items closed">' in apart
    # Without a layout the page sets them apart too; a layout can join them.
    assert '<div class="apart"><table class="totals">' in page(None)
    joined = page(_blocks())
    assert 'class="apart"' not in joined and '<table class="items">' in joined and ".apart" not in joined


def _preset(client, world, kind, body, document_type="quote"):
    saved = client.put(f"/company/document-texts/{document_type}/de/{kind}", headers=_h(world), json={"body": body})
    assert saved.status_code == 200, saved.text


def _with_own_block():
    blocks = _blocks()
    return blocks[:-1] + [{"id": "own", "type": "custom_text"}, blocks[-1]]


def test_preset_notes_and_own_text_start_on_a_document_and_print_as_edited(pg_client, world, s3, gotenberg_stub):
    _preset(pg_client, world, "notes", "Es gelten unsere AGB, {customer_name}.")
    _preset(pg_client, world, "extra", "Drehtermine nach Absprache.")
    made = _make(pg_client, world, blocks=_with_own_block())
    _use(pg_client, world, made["id"])
    draft = _create(pg_client, world, _factors_budget(pg_client, world))
    assert draft["notes_text"].startswith("Es gelten unsere AGB, ORF") and draft["extra_text"] == "Drehtermine nach Absprache."
    changed = pg_client.patch(
        f"/quotes/{draft['id']}", headers=_h(world), json={"extra_text": "Nur für dieses Angebot."}
    )
    assert changed.status_code == 200, changed.text
    quote = _finalize(pg_client, world, draft["id"])
    page = gotenberg_stub["pages"][-1].decode()
    assert '<div class="block own">Nur für dieses Angebot.</div>' in page
    assert "Drehtermine nach Absprache." not in page
    assert "Es gelten unsere AGB" in page.split('<div class="notes">', 1)[1].split("</div>", 1)[0]
    # A finalized document keeps its words when the preset changes.
    _preset(pg_client, world, "notes", "Etwas anderes.")
    shown = pg_client.get(f"/quotes/{quote['id']}/preview", headers=_h(world)).json()["html"]
    assert "Es gelten unsere AGB" in shown and "Etwas anderes." not in shown


def test_without_a_preset_nothing_new_is_on_the_document(pg_client, world):
    draft = _create(pg_client, world, _factors_budget(pg_client, world))
    assert draft["notes_text"] is None and draft["extra_text"] is None
    html = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"blocks": _with_own_block()}).json()["html"]
    assert 'class="block own"' not in html


def test_the_preview_shows_the_preset_note_and_own_text(pg_client, world):
    _preset(pg_client, world, "notes", "Unser Zusatz.")
    _preset(pg_client, world, "extra", "Unser Textblock.")
    html = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"blocks": _with_own_block()}).json()["html"]
    assert "<p>Unser Zusatz.</p>" in html and '<div class="block own">Unser Textblock.</div>' in html


def _columns(**settings):
    return [{**b, **({"settings": settings} if b["type"] == "items_table" else {})} for b in _blocks()]


def _table(html):
    """(header texts, cells per row with their span) of the items table."""
    table = re.search(r'<table class="items[^"]*">(.*?)</table>', html, re.S).group(1)
    head, body = table.split("<tbody>", 1)
    header = re.findall(r"<th[^>]*>([^<]*)</th>", head)
    spans = [
        sum(int(span or 1) for span in re.findall(r'<td(?: class="[^"]*")?(?: colspan="(\d+)")?>', row))
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S)
    ]
    return header, spans


def test_item_columns_are_hidden_and_reordered_between_name_and_sum(pg_client, world):
    blocks = _columns(column_order=["vat", "price", "amount"], hidden_columns=["days", "discount"])
    made = _make(pg_client, world, blocks=blocks)
    stored = next(b for b in made["blocks"] if b["type"] == "items_table")["settings"]
    assert stored["column_order"] == ["vat", "price", "amount"] and stored["hidden_columns"] == ["days", "discount"]
    html = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"blocks": blocks}).json()["html"]
    header, spans = _table(html)
    assert header == ["Bezeichnung", "USt", "Preis", "Menge", "Beschreibung / Seriennr.", "Summe"]
    # Group and adjustment rows still reach exactly to the sum column.
    assert len(spans) > 2 and set(spans) == {len(header)}
    # The hidden discount is said under the name, so the sum can be followed.
    assert '<div class="desc">Rabatt 10' in html


def test_a_hidden_factor_and_discount_go_under_the_name(pg_client, world, s3, gotenberg_stub):
    made = _make(pg_client, world, blocks=_columns(hidden_columns=["description", "discount"]))
    _use(pg_client, world, made["id"])
    _print_quote(pg_client, world)
    page = gotenberg_stub["pages"][-1].decode()
    name = page.split("Alexa 35", 1)[1].split("</td>", 1)[0]
    assert "3,5" in name
    primes = page.split("Signature Primes", 1)[1].split("</td>", 1)[0]
    assert "Rabatt" in primes and "55,55" in primes


def test_an_invoice_prints_quantity_days_and_vat_even_when_the_layout_hides_them(pg_client, world):
    everything = ["description", "amount", "days", "price", "discount", "vat"]
    blocks = [
        {**b, **({"settings": {"hidden_columns": everything}} if b["type"] == "items_table" else {})}
        for b in _blocks(doc_type="invoice")
    ]

    def header(doc_type):
        response = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"doc_type": doc_type, "blocks": blocks})
        assert response.status_code == 200, response.text
        return _table(response.json()["html"])[0]

    assert header("invoice") == ["Bezeichnung", "Menge", "Tage", "USt", "Summe"]
    assert header("quote") == ["Bezeichnung", "Summe"]


def test_the_catalog_names_the_item_columns_and_the_locked_ones(pg_client, world):
    catalog = pg_client.get(f"{BASE}/catalog", headers=_h(world)).json()
    assert catalog["item_columns"] == ["description", "amount", "days", "price", "discount", "vat"]
    locked = {d["doc_type"]: d["locked_columns"] for d in catalog["doc_types"]}
    assert locked == {
        "quote": [], "invoice": ["amount", "days", "vat"], "credit_note": ["amount", "days", "vat"],
        "purchase_order": ["amount", "price"], "delivery_note": ["amount"], "equipment_list": ["amount"], "order_confirmation": [],
        "dunning_letter": ["description", "amount", "days", "price", "discount", "vat"],
        "overtime_sheet": ["description", "amount", "days", "price", "discount", "vat"],
        "letter": ["description", "amount", "days", "price", "discount", "vat"],
    }


@pytest.mark.parametrize("settings", [{"hidden_columns": ["name"]}, {"column_order": ["sum"]}])
def test_the_name_and_the_sum_cannot_be_hidden_or_moved(pg_client, world, settings):
    refused = pg_client.post(f"{BASE}/layouts", headers=_h(world), json={"name": "C", "blocks": _columns(**settings)})
    assert refused.status_code == 422, refused.text


def _letterhead(**settings):
    return [{**b, **({"settings": settings} if b["type"] == "letterhead" else {})} for b in _blocks()]


def _png(width, height, color, inner=None):
    """A PNG, optionally with a red rectangle `inner` = (box) inside."""
    image = Image.new("RGBA", (width, height), color)
    if inner:
        image.paste((255, 0, 0, 255), inner)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _upload(client, world, data, expect=201):
    response = client.post("/documents/assets", headers=_h(world), files={"file": ("logo.png", data, "image/png")})
    assert response.status_code == expect, response.text
    return response.json()


def _logo(html):
    """(style attribute, the picture) of the logo box."""
    tag = re.search(r'<img class="logo" src="data:image/png;base64,([^"]+)" alt=""([^>]*)>', html)
    assert tag, "no logo on the page"
    return tag.group(2), Image.open(io.BytesIO(base64.b64decode(tag.group(1))))


def test_the_logo_box_stretches_and_crops_the_picture_the_layout_names(pg_client, world, s3, gotenberg_stub):
    # Red in the middle of a much larger white file: the "logo sits small inside" case.
    asset = _upload(pg_client, world, _png(200, 100, (255, 255, 255, 255), inner=(80, 40, 120, 60)))
    crop = dict(logo_crop_left=40, logo_crop_right=40, logo_crop_top=40, logo_crop_bottom=40)
    blocks = _letterhead(logo_asset_id=asset["id"], logo_fit="stretch", **crop)

    html = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"blocks": blocks}).json()["html"]
    style, picture = _logo(html)
    assert "object-fit:fill" in style
    assert picture.size == (40, 20) and picture.convert("RGB").getcolors() == [(800, (255, 0, 0))]

    made = _make(pg_client, world, blocks=blocks)
    stored = next(b for b in made["blocks"] if b["type"] == "letterhead")["settings"]
    assert stored["logo_asset_id"] == asset["id"] and stored["logo_crop_left"] == 40
    _use(pg_client, world, made["id"])
    quote = _print_quote(pg_client, world)
    assert _logo(gotenberg_stub["pages"][-1].decode())[1].size == (40, 20)

    # The layout holds the picture: it cannot be removed, and a finalized
    # quote still shows it after the layout moved on.
    refused = pg_client.post(f"/documents/assets/{asset['id']}/remove", headers=_h(world))
    assert refused.status_code == 422 and made["name"] in refused.json()["detail"]
    pg_client.patch(f"{BASE}/layouts/{made['id']}", headers=_h(world), json={"blocks": _blocks()})
    assert pg_client.post(f"/documents/assets/{asset['id']}/remove", headers=_h(world)).status_code == 200
    shown = pg_client.get(f"/quotes/{quote['id']}/preview", headers=_h(world)).json()["html"]
    assert _logo(shown)[1].size == (40, 20)
    # But a new save may not pick up a removed picture.
    again = pg_client.post(f"{BASE}/layouts", headers=_h(world), json={"name": "B", "blocks": blocks})
    assert again.status_code == 422, again.text


def test_the_companys_own_logo_is_cropped_when_the_layout_names_no_picture(pg_client, world, s3):
    company = world["db"].query(Company).filter(Company.id == world["company"].id).one()
    company.logo_s3_key = f"documents/{company.id}/main.png"
    world["db"].commit()
    s3_service.put_object(company.logo_s3_key, _png(100, 50, (0, 0, 255, 255)), content_type="image/png")

    def size(blocks):
        response = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"blocks": blocks})
        assert response.status_code == 200, response.text
        return _logo(response.json()["html"])

    style, picture = size(_blocks())
    assert style == "" and picture.size == (100, 50)
    assert size(_letterhead(logo_crop_left=10, logo_crop_bottom=20))[1].size == (90, 40)


def test_another_companys_picture_is_not_found_and_nothing_is_stored(pg_client, world, s3):
    asset = _upload(pg_client, world, _png(10, 10, (0, 0, 0, 255)))
    row = world["db"].query(DocumentAsset).filter(DocumentAsset.id == uuid.UUID(asset["id"])).one()
    row.company_id = world["other"].id
    world["db"].commit()
    blocks = _letterhead(logo_asset_id=asset["id"])
    for path, body in (("preview", {"blocks": blocks}), ("layouts", {"name": "X", "blocks": blocks})):
        response = pg_client.post(f"{BASE}/{path}", headers=_h(world), json=body)
        assert response.status_code == 404, response.text
    assert world["db"].query(DocumentLayout).count() == 0


def test_a_logo_window_far_to_one_side_is_printed_as_cut(pg_client, world, s3):
    company = world["db"].query(Company).filter(Company.id == world["company"].id).one()
    company.logo_s3_key = f"documents/{company.id}/main.png"
    world["db"].commit()
    s3_service.put_object(company.logo_s3_key, _png(100, 50, (0, 0, 255, 255)), content_type="image/png")

    blocks = _letterhead(logo_crop_left=70, logo_crop_top=60, logo_crop_right=10)
    saved = pg_client.post(f"{BASE}/layouts", headers=_h(world), json={"name": "Corner", "blocks": blocks})
    assert saved.status_code == 201, saved.text
    stored = next(b for b in saved.json()["blocks"] if b["type"] == "letterhead")["settings"]
    assert (stored["logo_crop_left"], stored["logo_crop_top"], stored["logo_crop_right"]) == (70, 60, 10)
    response = pg_client.post(f"{BASE}/preview", headers=_h(world), json={"blocks": blocks})
    assert response.status_code == 200, response.text
    assert _logo(response.json()["html"])[1].size == (20, 20)


def test_the_editor_is_given_the_logo_the_page_prints(pg_client, world, s3, monkeypatch):
    # The link is followed too, so the file proxy reads the same storage.
    monkeypatch.setattr("apps.api.routers.files.get_s3_client", lambda *a, **k: s3)

    def url():
        response = pg_client.get("/documents/assets/company-logo", headers=_h(world))
        assert response.status_code == 200, response.text
        return response.json()["url"]

    assert url() is None
    company = world["db"].query(Company).filter(Company.id == world["company"].id).one()
    company.logo_s3_key = f"documents/{company.id}/main.png"
    world["db"].commit()
    picture = _png(100, 50, (0, 0, 255, 255))
    s3_service.put_object(company.logo_s3_key, picture, content_type="image/png")
    assert pg_client.get(url()).content == picture
    # A file the renderer cannot print is not offered for cutting either.
    s3_service.put_object(company.logo_s3_key, b"<svg xmlns='http://www.w3.org/2000/svg'/>", content_type="image/svg+xml")
    assert url() is None


@pytest.mark.parametrize(
    "settings",
    [
        {"logo_crop_left": 91},
        {"logo_crop_left": 50, "logo_crop_right": 41},
        {"logo_crop_top": 45, "logo_crop_bottom": 46},
        {"logo_fit": "cover"},
        {"logo_asset_id": "x"},
    ],
)
def test_a_logo_setting_the_page_cannot_print_is_refused(pg_client, world, settings):
    refused = pg_client.post(f"{BASE}/layouts", headers=_h(world), json={"name": "L", "blocks": _letterhead(**settings)})
    assert refused.status_code == 422, refused.text
