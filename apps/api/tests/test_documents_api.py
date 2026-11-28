"""Document themes, layouts, images and the preview through the API (D1
part 2). Real PostgreSQL.

The bucket is the in-memory `FakeS3` of `test_device_picture.py`, installed
at both places that make an S3 client; every upload test asserts the fake
really holds the re-encoded bytes, so a path that skipped the store could not
pass. Gotenberg is stubbed only where the test is about what the PDF route
SENDS (the bytes are captured at `pdf_service.requests.post`, the last call
before the network); the real Gotenberg is in `test_documents_gotenberg.py`.
"""

from __future__ import annotations

import hashlib
import io
import uuid

import pytest
from PIL import Image
from sqlalchemy.exc import IntegrityError

from apps.api.billing.documents import new_block
from apps.api.models.audit import AuditEvent
from apps.api.models.company import CompanyRole
from apps.api.models.document_design import DocumentAsset, DocumentLayout, DocumentTheme
from apps.api.models.site_settings import SiteSettings

from .company_factories import (
    auth_headers,
    grant,
    make_company,
    make_document_asset,
    make_document_layout,
    make_document_theme,
    make_superadmin,
    make_user,
)
from .document_helpers import remote_references
from .test_device_picture import FakeS3


@pytest.fixture
def s3(monkeypatch):
    fake = FakeS3()
    monkeypatch.setattr("apps.api.services.s3_service.get_s3_client", lambda *a, **k: fake)
    monkeypatch.setattr("apps.api.routers.files.get_s3_client", lambda *a, **k: fake)
    return fake


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    other = make_company(pg_db, "Other Films GmbH", address_country="AT")
    people = {}
    for role in (CompanyRole.owner, CompanyRole.producer, CompanyRole.staff, CompanyRole.tax_advisor, CompanyRole.accountant):
        user = make_user(pg_db, f"design-{role.value}@example.com")
        grant(pg_db, company, user, role)
        people[role.value] = user
    stranger = make_user(pg_db, "other-owner@example.com")
    grant(pg_db, other, stranger, CompanyRole.owner)
    pg_db.commit()
    return {"company": company, "other": other, "people": people, "stranger": stranger}


def _h(world, role="owner"):
    return auth_headers(world["people"][role], world["company"])


def _png(size=(40, 20), mode="RGBA", color=(200, 30, 30, 128)) -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, color).save(out, format="PNG")
    return out.getvalue()


def _jpeg(size=(60, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (20, 120, 200)).save(out, format="JPEG", quality=95)
    return out.getvalue()


def _rows(*rows):
    return [{"id": f"r{n + 1}", "blocks": list(r)} for n, r in enumerate(rows)]


def _actions(pg_db, entity_id) -> list[str]:
    rows = pg_db.query(AuditEvent).filter(AuditEvent.entity_id == entity_id).order_by(AuditEvent.created_at, AuditEvent.id).all()
    return sorted(r.action for r in rows)


# ─── themes ─────────────────────────────────────────────────────────────────


def test_a_theme_is_created_edited_duplicated_and_archived(pg_client, pg_db, world):
    created = pg_client.post(
        "/documents/themes",
        headers=_h(world),
        json={"name": "House style", "palette": {"accent": "#e4002b"}, "fonts": {"heading": "lora"}},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["is_default"] is True  # the first theme is the default
    assert body["palette"]["accent"] == "#E4002B"
    assert body["fonts"] == {"heading": "lora", "body": "dm-sans"}
    assert body["text_styles"]["h1"]["size_pt"] == 18

    edited = pg_client.patch(
        f"/documents/themes/{body['id']}",
        headers=_h(world),
        json={"text_styles": {"h1": {"font": "heading", "size_pt": 22, "weight": 700, "line_height": 1.2, "color": "accent", "uppercase": False}, "p1": {"size_pt": 10}}},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["text_styles"]["h1"]["size_pt"] == 22
    assert edited.json()["text_styles"]["h1"]["color"] == "accent"

    copy = pg_client.post(f"/documents/themes/{body['id']}/duplicate", headers=_h(world), json={})
    assert copy.status_code == 201, copy.text
    assert copy.json()["name"] == "House style (copy)" and copy.json()["is_default"] is False
    assert copy.json()["text_styles"]["h1"]["size_pt"] == 22

    archived = pg_client.post(f"/documents/themes/{copy.json()['id']}/archive", headers=_h(world))
    assert archived.status_code == 200 and archived.json()["is_active"] is False
    listed = pg_client.get("/documents/themes", headers=_h(world)).json()["themes"]
    assert [t["name"] for t in listed] == ["House style"]

    theme_id = uuid.UUID(body["id"])
    assert _actions(pg_db, theme_id) == ["design_theme.created", "design_theme.updated"]
    assert _actions(pg_db, uuid.UUID(copy.json()["id"])) == ["design_theme.archived", "design_theme.created"]


def test_a_theme_with_a_bad_colour_is_refused_with_a_sentence(pg_client, world):
    refused = pg_client.post("/documents/themes", headers=_h(world), json={"name": "Bad", "palette": {"accent": "red"}})
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "The theme colour Accent is “red”, which is not a colour like #1A2B3C. The default is used; enter a six-digit hex colour."
    )


def test_one_default_theme_per_company(pg_client, pg_db, world):
    first = pg_client.post("/documents/themes", headers=_h(world), json={"name": "One"}).json()
    second = pg_client.post("/documents/themes", headers=_h(world), json={"name": "Two"}).json()
    assert (first["is_default"], second["is_default"]) == (True, False)

    switched = pg_client.post(f"/documents/themes/{second['id']}/default", headers=_h(world))
    assert switched.status_code == 200 and switched.json()["is_default"] is True
    defaults = pg_db.query(DocumentTheme).filter(DocumentTheme.company_id == world["company"].id, DocumentTheme.is_default.is_(True)).all()
    assert [t.name for t in defaults] == ["Two"]

    refused = pg_client.post(f"/documents/themes/{second['id']}/archive", headers=_h(world))
    assert refused.status_code == 422
    assert refused.json()["detail"] == "This is the default theme. Make another theme the default first, then archive this one."


def test_the_database_itself_refuses_a_second_default(pg_db, world):
    make_document_theme(pg_db, world["company"], name="A", is_default=True)
    with pytest.raises(IntegrityError):
        make_document_theme(pg_db, world["company"], name="B", is_default=True)
    pg_db.rollback()


def test_a_theme_name_is_unique_among_active_themes(pg_client, world):
    assert pg_client.post("/documents/themes", headers=_h(world), json={"name": "Clean"}).status_code == 201
    taken = pg_client.post("/documents/themes", headers=_h(world), json={"name": " clean "})
    assert taken.status_code == 409
    assert taken.json()["detail"] == "Another theme already has this name. Choose a different name."


def test_a_theme_in_use_is_not_archived_and_the_layout_is_named(pg_client, pg_db, world):
    make_document_theme(pg_db, world["company"], name="Default", is_default=True)
    theme = make_document_theme(pg_db, world["company"], name="Red")
    make_document_layout(pg_db, world["company"], name="Day sheet", theme=theme)
    refused = pg_client.post(f"/documents/themes/{theme.id}/archive", headers=_h(world))
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "This theme is used by the layout “Day sheet”. Give that layout another theme first, then archive this one."
    )


# ─── layouts ────────────────────────────────────────────────────────────────


def test_a_layout_is_created_saved_duplicated_and_archived(pg_client, pg_db, world):
    rows = _rows([new_block("header", "h")], [new_block("contacts_table", "ct")])
    created = pg_client.post("/documents/layouts", headers=_h(world, "producer"), json={"name": "Call sheet", "rows": rows})
    assert created.status_code == 201, created.text
    layout = created.json()
    assert layout["version"] == 1 and layout["kind"] == "sheet" and layout["block_count"] == 2
    assert layout["page"]["size"] == "A4" and layout["rows"][1]["blocks"][0]["type"] == "contacts_table"

    rows[1]["blocks"][0]["title"] = {"text": "Crew list", "source": "manual"}
    saved = pg_client.patch(
        f"/documents/layouts/{layout['id']}", headers=_h(world, "producer"), json={"rows": rows, "expected_version": 1}
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 2
    assert saved.json()["rows"][1]["blocks"][0]["title"] == {"text": "Crew list", "source": "manual"}

    stale = pg_client.patch(
        f"/documents/layouts/{layout['id']}", headers=_h(world, "producer"), json={"name": "Late", "expected_version": 1}
    )
    assert stale.status_code == 409
    assert stale.json()["detail"].startswith("This layout was saved by someone else while you were editing it.")

    copy = pg_client.post(f"/documents/layouts/{layout['id']}/duplicate", headers=_h(world, "producer"), json={})
    assert copy.status_code == 201 and copy.json()["name"] == "Call sheet (copy)"
    assert copy.json()["rows"] == saved.json()["rows"]

    archived = pg_client.post(f"/documents/layouts/{layout['id']}/archive", headers=_h(world, "producer"))
    assert archived.status_code == 200 and archived.json()["is_active"] is False
    names = [x["name"] for x in pg_client.get("/documents/layouts", headers=_h(world)).json()["layouts"]]
    assert names == ["Call sheet (copy)"]
    assert _actions(pg_db, uuid.UUID(layout["id"])) == [
        "design_layout.archived",
        "design_layout.created",
        "design_layout.updated",
    ]


def test_a_layout_breaking_a_rule_is_refused_with_the_engine_s_sentence(pg_client, world):
    table = new_block("contacts_table", "ct")
    table["title"] = {"text": "Crew list", "source": "manual"}
    header = new_block("header", "h")
    header["title"] = {"text": "Header", "source": "manual"}
    refused = pg_client.post("/documents/layouts", headers=_h(world), json={"name": "Bad", "rows": _rows([table, header])})
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "“Crew list” grows with its content, so it needs a row of its own across the full width. Move “Header” to another row."
    )
    checked = pg_client.post("/documents/layouts/check", headers=_h(world, "staff"), json={"rows": _rows([table, header])})
    assert checked.status_code == 200
    assert checked.json()["ok"] is False
    assert checked.json()["problems"] == [{"block_id": "ct", "message": refused.json()["detail"]}]
    assert checked.json()["content_width_mm"] == 186.0


def test_a_letter_layout_waits_for_the_documents_phase(pg_client, world):
    refused = pg_client.post("/documents/layouts", headers=_h(world), json={"name": "Letter", "kind": "letter", "rows": []})
    assert refused.status_code == 422
    assert refused.json()["detail"] == "Letter layouts come with quotes and invoices. Choose a sheet layout for now."


def test_free_text_is_sanitised_when_it_is_saved(pg_client, world):
    text = new_block("free_text", "ft")
    text["settings"]["html"] = '<p>Call 7:00 <img src="http://169.254.169.254/"><script>alert(1)</script></p>'
    created = pg_client.post("/documents/layouts", headers=_h(world), json={"name": "Notes", "rows": _rows([text])})
    assert created.status_code == 201, created.text
    assert created.json()["rows"][0]["blocks"][0]["settings"]["html"] == "<p>Call 7:00 </p>"


# ─── images ─────────────────────────────────────────────────────────────────


def test_a_png_is_decoded_re_encoded_and_stored(pg_client, pg_db, world, s3):
    upload = _png()
    sent = pg_client.post(
        "/documents/assets",
        headers=_h(world),
        files={"file": ("logo.png", upload, "image/png")},
        data={"alt_text": "Our logo"},
    )
    assert sent.status_code == 201, sent.text
    body = sent.json()
    assert (body["content_type"], body["width"], body["height"], body["alt_text"]) == ("image/png", 40, 20, "Our logo")
    row = pg_db.get(DocumentAsset, uuid.UUID(body["id"]))
    stored = s3.objects[row.s3_key]
    assert row.s3_key == f"documents/{world['company'].id}/{row.id}.png"
    assert stored != upload  # never kept as uploaded
    assert hashlib.sha256(stored).hexdigest() == row.sha256 and row.bytes == len(stored)
    assert Image.open(io.BytesIO(stored)).mode == "RGBA"  # transparency kept
    assert _actions(pg_db, row.id) == ["design_asset.uploaded"]


def test_a_jpeg_without_transparency_is_stored_as_jpeg(pg_client, pg_db, world, s3):
    sent = pg_client.post("/documents/assets", headers=_h(world), files={"file": ("photo.webp", _jpeg(), "image/webp")})
    assert sent.status_code == 201, sent.text
    row = pg_db.get(DocumentAsset, uuid.UUID(sent.json()["id"]))
    assert row.content_type == "image/jpeg" and s3.objects[row.s3_key].startswith(b"\xff\xd8\xff")


SVG = b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"><image href="http://evil.example/x.png"/></svg>'


@pytest.mark.parametrize(
    "name, payload, content_type",
    [
        ("logo.svg", SVG, "image/svg+xml"),
        ("logo.png", SVG, "image/png"),  # renamed
        ("logo.png", b"   <svg viewBox='0 0 1 1'></svg>", "application/octet-stream"),
    ],
)
def test_an_svg_is_refused_with_its_own_sentence(pg_client, world, s3, name, payload, content_type):
    refused = pg_client.post("/documents/assets", headers=_h(world), files={"file": (name, payload, content_type)})
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "That file is an SVG drawing. An SVG can load other files from the internet when it is printed, "
        "so FilmBill does not take them. Save it as a PNG and upload that."
    )
    assert s3.objects == {}


def test_a_text_file_renamed_png_and_an_oversized_file_are_refused(pg_client, world, s3):
    renamed = pg_client.post("/documents/assets", headers=_h(world), files={"file": ("logo.png", b"hello, not a picture", "image/png")})
    assert renamed.status_code == 422
    assert renamed.json()["detail"] == "That file is not a PNG, JPEG or WebP picture. Save it as a PNG and upload that."
    big = pg_client.post("/documents/assets", headers=_h(world), files={"file": ("big.png", b"\x89PNG" + b"0" * (2 * 1024 * 1024 + 10), "image/png")})
    assert big.status_code == 422
    assert big.json()["detail"].startswith("That picture is 2.0 MB and the limit is 2 MB.")
    assert s3.objects == {}


def test_an_image_in_use_cannot_be_removed_and_the_layout_is_named(pg_client, pg_db, world, s3):
    asset = make_document_asset(pg_db, world["company"])
    header = new_block("header", "h")
    header["settings"]["logo"] = {"source": "asset", "asset_id": str(asset.id)}
    layout = make_document_layout(pg_db, world["company"], name="Day sheet", rows=_rows([header]))

    refused = pg_client.post(f"/documents/assets/{asset.id}/remove", headers=_h(world))
    assert refused.status_code == 422
    assert refused.json()["detail"] == (
        "This image is used by the layout “Day sheet”. Remove it from that layout first, then remove it here."
    )
    assert pg_client.post(f"/documents/layouts/{layout.id}/archive", headers=_h(world)).status_code == 200
    removed = pg_client.post(f"/documents/assets/{asset.id}/remove", headers=_h(world))
    assert removed.status_code == 200 and removed.json()["is_active"] is False
    assert pg_client.get("/documents/assets", headers=_h(world)).json()["assets"] == []
    assert _actions(pg_db, asset.id) == ["design_asset.removed"]


# ─── the preview ────────────────────────────────────────────────────────────


def test_the_preview_is_the_engine_s_html_and_the_sample_size_counts(pg_client, world, s3):
    rows = _rows([new_block("header", "h")], [new_block("contacts_table", "ct")])
    small = pg_client.post("/documents/preview", headers=_h(world, "staff"), json={"rows": rows, "sample_size": 5})
    large = pg_client.post("/documents/preview", headers=_h(world, "staff"), json={"rows": rows, "sample_size": 40})
    assert small.status_code == 200 and large.status_code == 200, small.text
    people = lambda html: html.count("<tr><td")  # noqa: E731 - a person's row; headings carry a class
    assert (people(small.json()["html"]), people(large.json()["html"])) == (5, 40)
    assert remote_references(large.json()["html"]) == []


def test_an_inline_theme_reaches_the_page(pg_client, world, s3):
    rows = _rows([new_block("header", "h")])
    shown = pg_client.post(
        "/documents/preview",
        headers=_h(world),
        json={"rows": rows, "theme": {"palette": {"primary": "#AA0000"}, "text_styles": {"h1": {"size_pt": 22, "color": "primary"}}}},
    )
    assert shown.status_code == 200, shown.text
    assert "font-size:22pt" in shown.json()["html"] and "color:#AA0000" in shown.json()["html"]


def test_a_preview_of_another_company_s_theme_or_image_is_404(pg_client, pg_db, world, s3):
    their_theme = make_document_theme(pg_db, world["other"], name="Theirs")
    their_asset = make_document_asset(pg_db, world["other"])
    s3.objects[their_asset.s3_key] = _png()
    rows = _rows([new_block("header", "h")])
    assert pg_client.post("/documents/preview", headers=_h(world), json={"rows": rows, "theme_id": str(their_theme.id)}).status_code == 404

    header = new_block("header", "h")
    header["settings"]["logo"] = {"source": "asset", "asset_id": str(their_asset.id)}
    leak = pg_client.post("/documents/preview", headers=_h(world), json={"rows": _rows([header])})
    assert leak.status_code == 404, leak.text
    saved = pg_client.post("/documents/layouts", headers=_h(world), json={"name": "Leak", "rows": _rows([header])})
    assert saved.status_code == 404


def test_the_company_s_own_image_is_embedded_as_data(pg_client, pg_db, world, s3):
    mine = make_document_asset(pg_db, world["company"])
    s3.objects[mine.s3_key] = _png(size=(1, 1))
    text = new_block("free_text", "ft")
    text["settings"]["html"] = f'<p>Map <img data-asset-id="{mine.id}" data-size="s"></p>'
    shown = pg_client.post("/documents/preview", headers=_h(world), json={"rows": _rows([text])})
    assert shown.status_code == 200, shown.text
    assert 'class="ft-img ft-img-s" src="data:image/png;base64,' in shown.json()["html"]


def test_the_pdf_route_sends_exactly_the_previewed_html(pg_client, world, s3, monkeypatch):
    sent = {}

    class _Answer:
        status_code = 200
        content = b"%PDF-1.7 stub"
        text = ""

    def capture(url, files=None, data=None, timeout=None):
        sent["files"] = {name: body for _field, (name, body, _type) in files}
        sent["data"] = data
        return _Answer()

    monkeypatch.setattr("apps.api.services.pdf_service.requests.post", capture)
    body = {"rows": _rows([new_block("header", "h")], [new_block("contacts_table", "ct")]), "sample_size": 25}
    html = pg_client.post("/documents/preview", headers=_h(world), json=body).json()["html"]
    pdf = pg_client.post("/documents/preview/pdf", headers=_h(world), json=body)
    assert pdf.status_code == 200 and pdf.content == b"%PDF-1.7 stub"
    assert pdf.headers["content-type"] == "application/pdf"
    assert sent["files"]["index.html"].decode("utf-8") == html
    assert b'<span class="pageNumber"></span>' in sent["files"]["footer.html"]
    assert sent["data"]["paperWidth"] == str(round(210 / 25.4, 4))


def test_a_gotenberg_failure_answers_with_a_sentence_not_an_empty_file(pg_client, world, s3, monkeypatch):
    import requests

    def down(*a, **k):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr("apps.api.services.pdf_service.requests.post", down)
    failed = pg_client.post("/documents/preview/pdf", headers=_h(world), json={"rows": _rows([new_block("header", "h")])})
    assert failed.status_code == 502
    assert failed.json()["detail"] == (
        "The PDF preview could not be made because the PDF service did not answer. "
        "Try again in a minute; if it keeps failing, tell your administrator."
    )


# ─── who may ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "role, can_view, can_edit",
    [
        ("owner", True, True),
        ("producer", True, True),
        ("accountant", True, False),
        ("staff", True, False),
        ("tax_advisor", False, False),
    ],
)
def test_who_may_see_and_edit_designs(pg_client, world, s3, role, can_view, can_edit):
    listed = pg_client.get("/documents/layouts", headers=_h(world, role))
    assert listed.status_code == (200 if can_view else 404)
    preview = pg_client.post("/documents/preview", headers=_h(world, role), json={"rows": []})
    assert preview.status_code == (200 if can_view else 404)
    created = pg_client.post("/documents/themes", headers=_h(world, role), json={"name": f"By {role}"})
    assert created.status_code == (201 if can_edit else 404)
    layout = pg_client.post("/documents/layouts", headers=_h(world, role), json={"name": f"By {role}", "rows": []})
    assert layout.status_code == (201 if can_edit else 404)
