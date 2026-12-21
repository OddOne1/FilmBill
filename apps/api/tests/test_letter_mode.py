"""Letter mode (DD1): quotes, invoices and credit notes from a layout.

Part one is pure. The golden pages in `documents_golden/` were written by the
fixed quote template as it was on main before letter mode existed; the
default layout must print them byte for byte (the template is gone, so this
is the only thing that still knows what it printed). Part two is real
PostgreSQL: the company's layout is really used, really stored with the
version, really refused when it cannot print a valid document, and a
finalized document is shown in the layout it was printed with.
"""

from __future__ import annotations

import copy
import pathlib
import re
import uuid

import pytest
from sqlalchemy import text

from apps.api.billing.documents import LayoutRefused
from apps.api.billing.documents.letter import (
    BLOCK_LABELS,
    default_layout,
    layout_problems,
    render_letter,
    required_blocks,
)
from apps.api.billing.documents.quote import render_quote
from apps.api.models.document import DocumentVersion
from apps.api.models.document_design import DocumentLayout, DocumentLayoutAssignment
from apps.api.services import document_design_service as design

from .documents_golden.fixtures import CASES
from .test_invoices_api import SERVICE_PERIOD, _final_invoice, _finalized_quote, _fin, _invoice, _patch  # noqa: F401
from .test_quotes_api import (  # noqa: F401 — fixtures are used by name
    _factors_budget,
    _create,
    _finalize,
    _h,
    _preview,
    gotenberg,
    gotenberg_stub,
    s3,
    world,
)

GOLDEN = pathlib.Path(__file__).parent / "documents_golden"


# ─── Part one: pure ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_default_layout_prints_the_page_the_fixed_template_printed(name):
    rendered = render_quote(CASES[name], None, None)
    assert rendered.html == (GOLDEN / f"{name}.html").read_text(encoding="utf-8")
    assert (rendered.footer_html or "") == (GOLDEN / f"{name}.footer.html").read_text(encoding="utf-8")


def test_the_goldens_are_not_empty_and_say_what_they_pin():
    # A golden that is an empty file would make the test above meaningless.
    for name in CASES:
        text = (GOLDEN / f"{name}.html").read_text(encoding="utf-8")
        assert 'class="items"' in text and 'class="head"' in text and "<title>" in text


def test_the_layout_decides_the_order_of_the_page():
    data = CASES["quote_de"]
    layout = default_layout("quote")
    by_type = {block["type"]: block for block in layout["blocks"]}
    default_html = render_letter(layout, data, None, None).html
    assert default_html.index('class="items"') < default_html.index('class="totals"')
    swapped = copy.deepcopy(layout)
    blocks = swapped["blocks"]
    i, j = blocks.index(by_type["items_table"]), blocks.index(by_type["totals"])
    blocks[i], blocks[j] = blocks[j], blocks[i]
    html = render_letter(swapped, data, None, None).html
    assert html.index('class="totals"') < html.index('class="items"')


def test_a_quote_may_leave_out_what_the_law_does_not_require():
    layout = default_layout("quote")
    layout["blocks"] = [b for b in layout["blocks"] if b["type"] not in ("payment_block", "closing_text", "signature", "footer_columns")]
    rendered = render_letter(layout, CASES["quote_de"], None, None)
    assert "validity" not in rendered.html.replace(".validity", "") and 'class="block closing"' not in rendered.html
    assert rendered.footer_html is None  # no footer block: nothing printed at the foot of the pages


@pytest.mark.parametrize("doc_type, case", [("quote", "quote_de"), ("invoice", "invoice_de"), ("credit_note", "credit_note_de")])
def test_every_locked_block_is_refused_when_missing(doc_type, case):
    for kind in required_blocks(doc_type):
        layout = default_layout(doc_type)
        layout["blocks"] = [b for b in layout["blocks"] if b["type"] != kind]
        with pytest.raises(LayoutRefused) as refused:
            render_letter(layout, CASES[case], None, None)
        sentence = " ".join(refused.value.problems)
        assert BLOCK_LABELS[kind] in sentence, (kind, sentence)


def test_the_default_layouts_are_valid_for_their_own_type():
    for doc_type in ("quote", "invoice", "credit_note"):
        assert layout_problems(default_layout(doc_type), doc_type, BLOCK_LABELS) == []
        assert layout_problems(default_layout(doc_type), None, BLOCK_LABELS) == []


def test_shape_problems_are_sentences_naming_the_block():
    base = default_layout("invoice")
    twice = copy.deepcopy(base)
    twice["blocks"].append({"id": "x", "type": "totals", "settings": {}})
    assert any("Totals" in p and "twice" in p for p in layout_problems(twice, "invoice", BLOCK_LABELS))
    moved = copy.deepcopy(base)
    moved["blocks"].append(moved["blocks"].pop(0))
    assert any("letterhead has to be the first" in p for p in layout_problems(moved, "invoice", BLOCK_LABELS))
    unknown = copy.deepcopy(base)
    unknown["blocks"][3]["type"] = "weather"
    assert any("not a block FilmBill knows" in p for p in layout_problems(unknown, "invoice", BLOCK_LABELS))
    sheet = {**base, "kind": "sheet"}
    assert any("not a letter layout" in p for p in layout_problems(sheet, "invoice", BLOCK_LABELS))
    assert layout_problems("junk", "invoice", BLOCK_LABELS)
    for problem in layout_problems(twice, "invoice", BLOCK_LABELS) + layout_problems(moved, "invoice", BLOCK_LABELS):
        assert not re.search(r"engine|SCOPE|slice|D1\d\d|json", problem, re.I), problem


def test_a_designed_page_names_no_host():
    # The no-remote-URL rule (D168) holds for the letter page and its footer.
    for name in CASES:
        rendered = render_quote(CASES[name], None, None)
        for page in (rendered.html, rendered.footer_html or ""):
            assert not re.search(r"https?://|<link|@import|file:", page), name


# ─── Part two: real database ────────────────────────────────────────────────


def _letter_layout(db, company, *, drop=(), name="Our letter", **fields):
    layout = default_layout("quote")
    blocks = [b for b in layout["blocks"] if b["type"] not in drop]
    row = DocumentLayout(
        company_id=company.id, name=name, name_key=name.lower(), kind="letter", page=layout["page"], rows=blocks,
        schema_version=layout["schema_version"], **fields,
    )
    db.add(row)
    db.commit()
    return row


def _assign(db, company, layout, doc_type="quote", language=None):
    row = DocumentLayoutAssignment(company_id=company.id, doc_type=doc_type, language=language, layout_id=layout.id)
    db.add(row)
    db.commit()
    return row


def _version(db, doc_id):
    db.expire_all()
    return db.query(DocumentVersion).filter(DocumentVersion.document_id == uuid.UUID(doc_id)).one()


def _quote(client, world, **body):
    return _create(client, world, _factors_budget(client, world), **body)


def test_finalize_stores_the_layout_it_printed_with_the_default_when_none_is_assigned(pg_client, world, s3, gotenberg_stub):
    quote = _finalize(pg_client, world, _quote(pg_client, world)["id"])
    snapshot = _version(world["db"], quote["id"]).layout_snapshot
    assert snapshot["source"] == "default" and snapshot["layout_id"] is None
    assert snapshot["layout"] == default_layout("quote")
    assert snapshot["theme"]["palette"]  # the theme it was printed with, not a pointer to it
    assert b'class="block validity"' in gotenberg_stub["pages"][-1]


def test_the_companys_own_layout_is_what_gets_printed_and_stored(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    layout = _letter_layout(db, world["company"], drop=("payment_block", "signature"))
    _assign(db, world["company"], layout)
    quote = _finalize(pg_client, world, _quote(pg_client, world)["id"])
    page = gotenberg_stub["pages"][-1].decode()
    # The positive marker: the block the layout kept is there, the one it left out is not.
    assert 'class="items"' in page and 'class="block validity"' not in page
    snapshot = _version(db, quote["id"]).layout_snapshot
    assert snapshot["source"] == "assigned" and snapshot["layout_id"] == str(layout.id)
    assert snapshot["layout_version"] == layout.version
    assert [b["type"] for b in snapshot["layout"]["blocks"]] == [b["type"] for b in layout.rows]


def test_the_layout_for_the_documents_language_beats_the_one_for_any_language(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    anyone = _letter_layout(db, world["company"], name="Any", drop=("payment_block",))
    german = _letter_layout(db, world["company"], name="German", drop=("signature", "closing_text"))
    _assign(db, world["company"], anyone)
    _assign(db, world["company"], german, language="de")
    quote = _finalize(pg_client, world, _quote(pg_client, world, language="de")["id"])
    assert _version(db, quote["id"]).layout_snapshot["layout_id"] == str(german.id)
    other = _finalize(pg_client, world, _quote(pg_client, world, language="en")["id"])
    assert _version(db, other["id"]).layout_snapshot["layout_id"] == str(anyone.id)


def test_another_companys_assignment_is_never_used(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    foreign = _letter_layout(db, world["other"], name="Foreign", drop=("payment_block",))
    _assign(db, world["other"], foreign)
    assert design.assigned_layout_row(db, world["company"].id, "quote", "de") is None
    assert design.assigned_layout_row(db, world["other"].id, "quote", "de").id == foreign.id
    quote = _finalize(pg_client, world, _quote(pg_client, world)["id"])
    assert _version(db, quote["id"]).layout_snapshot["source"] == "default"


def test_each_guard_of_the_assignment_lookup_holds_on_its_own(pg_client, world, s3, gotenberg_stub):
    # Two rows, each of which only ONE of the two company checks refuses: an
    # assignment of the other company that names OUR layout, and an assignment
    # of ours that names THEIR layout.
    db = world["db"]
    ours = _letter_layout(db, world["company"], name="Ours")
    theirs = _letter_layout(db, world["other"], name="Theirs")
    planted = _assign(db, world["other"], ours, doc_type="invoice")
    assert design.assigned_layout_row(db, world["company"].id, "invoice", "de") is None
    db.delete(planted)
    db.commit()
    _assign(db, world["company"], theirs, doc_type="invoice")
    assert design.assigned_layout_row(db, world["company"].id, "invoice", "de") is None


def test_a_layout_that_cannot_print_a_quote_stops_finalize_with_a_sentence(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    broken = _letter_layout(db, world["company"], drop=("items_table",))
    _assign(db, world["company"], broken)
    draft = _quote(pg_client, world)
    response = pg_client.post(f"/quotes/{draft['id']}/finalize", headers=_h(world), json={})
    assert response.status_code in (409, 422), response.text
    detail = response.json()["detail"]
    assert "Our letter" in detail and "Items table" in detail and "Settings, Design" in detail
    assert pg_client.get(f"/quotes/{draft['id']}", headers=_h(world)).json()["status"] == "draft"
    assert gotenberg_stub["pages"] == []  # nothing was printed half-right


def test_an_invoice_layout_without_a_legally_required_block_cannot_finalize(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    draft = _invoice(pg_client, world)
    _patch(pg_client, world, draft["id"], SERVICE_PERIOD)
    layout = default_layout("invoice")
    blocks = [b for b in layout["blocks"] if b["type"] != "legal_notes"]
    row = DocumentLayout(
        company_id=world["company"].id, name="No notes", name_key="no notes", kind="letter", page=layout["page"],
        rows=blocks, schema_version=1,
    )
    db.add(row)
    db.commit()
    _assign(db, world["company"], row, doc_type="invoice")
    response = pg_client.post(f"/invoices/{draft['id']}/finalize", headers=_h(world), json={})
    assert response.status_code in (409, 422), response.text
    assert "Legal notes" in response.json()["detail"]
    assert pg_client.get(f"/invoices/{draft['id']}", headers=_h(world)).json()["status"] == "draft"


def test_a_finalized_document_is_shown_in_the_layout_it_was_printed_with(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    layout = _letter_layout(db, world["company"], drop=("payment_block",))
    assignment = _assign(db, world["company"], layout)
    quote = _finalize(pg_client, world, _quote(pg_client, world)["id"])
    assert 'class="block validity"' not in _preview(pg_client, world, quote["id"])
    # The company changes its mind: nothing assigned any more. The old document
    # still shows what its PDF shows.
    assignment.is_active = False
    db.commit()
    assert 'class="block validity"' not in _preview(pg_client, world, quote["id"])


def test_a_version_from_before_letter_mode_is_shown_in_the_default(pg_client, world, s3, gotenberg_stub):
    db = world["db"]
    quote = _finalize(pg_client, world, _quote(pg_client, world)["id"])
    version = _version(db, quote["id"])
    # As finalized before migration 0066. The table refuses UPDATE (it is
    # append-only), so the trigger is stood down for this one statement; the
    # refusal itself is pinned in test_quotes_api.
    db.execute(text("ALTER TABLE document_versions DISABLE TRIGGER USER"))
    try:
        db.execute(text("UPDATE document_versions SET layout_snapshot = NULL WHERE id = :id"), {"id": version.id})
        db.commit()
    finally:
        db.execute(text("ALTER TABLE document_versions ENABLE TRIGGER USER"))
        db.commit()
    layout = _letter_layout(db, world["company"], drop=("payment_block",))
    _assign(db, world["company"], layout)
    assert 'class="block validity"' in _preview(pg_client, world, quote["id"])
