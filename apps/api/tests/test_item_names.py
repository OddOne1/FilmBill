"""Item names: English required, German optional, one display rule (UI-2).

Four layers, each against the real thing it is about:

  * the display rule (`services/item_names.display_name`), as a table;
  * the save rules, through the API against a real PostgreSQL, under both
    company settings (`en` and `en+de`);
  * the list: search by either name, sort by the shown name, the "German
    name missing" filter, scoped to the company;
  * migration 0039 on a scratch database migrated to 0038 first: an empty
    English name is filled from the German one, a typed English name is
    left alone, an inactive item is filled too, and a second run changes
    nothing.
"""

import os
import uuid

import pytest
from sqlalchemy import create_engine, text

from apps.api.models.catalog import Item
from apps.api.models.company import CompanyRole
from apps.api.models.site_settings import SiteSettings
from apps.api.services import catalog_service, item_names, tax_service

from .company_factories import auth_headers, grant, make_company, make_item, make_superadmin, make_user
from .test_projects_api import _alembic, _scratch_database


# ─── The display rule ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "name_en, name_de, language, shown",
    [
        ("Camera dolly", "Kamerawagen", "de", "Kamerawagen"),
        ("Camera dolly", "Kamerawagen", "de-AT", "Kamerawagen"),
        ("Camera dolly", "Kamerawagen", "en", "Camera dolly"),
        ("Camera dolly", "Kamerawagen", None, "Camera dolly"),
        ("Camera dolly", None, "de", "Camera dolly"),
        ("Camera dolly", "   ", "de", "Camera dolly"),
        ("Camera dolly", None, "en", "Camera dolly"),
        ("  Camera dolly ", "Kamerawagen", "fr", "Camera dolly"),
    ],
)
def test_a_german_document_shows_the_german_name_else_the_english_one(name_en, name_de, language, shown):
    assert item_names.display_name(name_en, name_de, language) == shown


# ─── The API ────────────────────────────────────────────────────────────────


def _world(pg_db, name, email, setting="en"):
    company = make_company(pg_db, name, address_country="AT")
    company.item_name_languages = setting
    owner = make_user(pg_db, email)
    grant(pg_db, company, owner, CompanyRole.owner)
    tax_service.seed_tax_configuration(pg_db, company=company)
    catalog_service.seed_catalog(pg_db, company=company)
    pg_db.commit()
    return {"company": company, "owner": owner, "headers": auth_headers(owner, company)}


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    return _world(pg_db, "YON Studio OG", "names-owner@example.com")


def _set(pg_client, world, setting):
    response = pg_client.patch("/company", headers=world["headers"], json={"item_name_languages": setting})
    assert response.status_code == 200, response.text
    assert response.json()["item_name_languages"] == setting


def _post(pg_client, world, **body):
    body.setdefault("kind", "equipment_rental")
    return pg_client.post("/catalog/items", headers=world["headers"], json=body)


def test_an_english_name_alone_is_enough_while_the_company_names_items_in_english(pg_client, world):
    response = _post(pg_client, world, name_en="Camera dolly")
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["name_en"], body["name_de"], body["display_name"]) == ("Camera dolly", None, "Camera dolly")


def test_an_item_without_an_english_name_is_refused_and_told_why(pg_client, world):
    response = _post(pg_client, world, name_de="Kamerawagen")
    assert response.status_code == 422
    assert response.json()["detail"] == "Give the item an English name."
    blank = _post(pg_client, world, name_en="   ", name_de="Kamerawagen")
    assert blank.status_code == 422


def test_with_german_switched_on_a_new_item_needs_both_names(pg_client, world):
    _set(pg_client, world, "en+de")
    refused = _post(pg_client, world, name_en="Camera dolly")
    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("Your company names items in German too.")
    accepted = _post(pg_client, world, name_en="Camera dolly", name_de="Kamerawagen")
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["name_de"] == "Kamerawagen"


def test_switching_german_on_changes_no_stored_name_and_old_items_stay_saveable(pg_client, world, pg_db):
    english_only = _post(pg_client, world, name_en="Camera dolly").json()
    both = _post(pg_client, world, name_en="Tripod", name_de="Stativ").json()

    _set(pg_client, world, "en+de")
    pg_db.expire_all()
    stored = {row.id: (row.name_en, row.name_de) for row in pg_db.query(Item).all()}
    assert stored[uuid.UUID(english_only["id"])] == ("Camera dolly", None)
    assert stored[uuid.UUID(both["id"])] == ("Tripod", "Stativ")

    # The item that never had a German name may still be saved without one …
    kept = pg_client.patch(
        f"/catalog/items/{english_only['id']}",
        headers=world["headers"],
        json={"name_en": "Camera dolly XL", "name_de": None, "kind": "equipment_rental"},
    )
    assert kept.status_code == 200, kept.text
    # … but a German name that is there cannot be taken away.
    removed = pg_client.patch(
        f"/catalog/items/{both['id']}",
        headers=world["headers"],
        json={"name_en": "Tripod", "name_de": "", "kind": "equipment_rental"},
    )
    assert removed.status_code == 422
    assert "German name" in removed.json()["detail"]


def test_the_german_name_missing_filter_lists_exactly_those_of_this_company(pg_client, world, pg_db):
    other = _world(pg_db, "Other GmbH", "names-other@example.com")
    _post(pg_client, world, name_en="Camera dolly")
    _post(pg_client, world, name_en="Tripod", name_de="Stativ")
    _post(pg_client, world, name_en="Apple box", name_de="  ")
    _post(pg_client, other, name_en="Foreign light")

    listed = pg_client.get("/catalog/items?german_missing=true", headers=world["headers"]).json()
    assert sorted(item["name_en"] for item in listed["items"]) == ["Apple box", "Camera dolly"]
    everything = pg_client.get("/catalog/items", headers=world["headers"]).json()
    assert everything["total"] == 3


def test_search_finds_either_name_and_the_list_sorts_by_the_shown_one(pg_client, world):
    _post(pg_client, world, name_en="Zoom lens", name_de="Objektiv")
    _post(pg_client, world, name_en="Apple box", name_de="Zwischenkiste")
    _post(pg_client, world, name_en="Monitor")

    def names(query):
        return [item["name_en"] for item in pg_client.get(f"/catalog/items?{query}", headers=world["headers"]).json()["items"]]

    assert names("search=objektiv") == ["Zoom lens"]
    assert names("search=zoom") == ["Zoom lens"]
    assert names("search=zwischen") == ["Apple box"]
    # The interface is English, so the list is in English order — by the
    # name shown, not by the German one ("Zwischenkiste" would be last).
    assert names("sort=name") == ["Apple box", "Monitor", "Zoom lens"]


def test_another_companys_item_is_a_404_for_the_names_too(pg_client, world, pg_db):
    other = _world(pg_db, "Other GmbH", "names-other2@example.com")
    theirs = _post(pg_client, other, name_en="Foreign light").json()
    assert pg_client.get(f"/catalog/items/{theirs['id']}", headers=world["headers"]).status_code == 404
    patched = pg_client.patch(
        f"/catalog/items/{theirs['id']}",
        headers=world["headers"],
        json={"name_en": "Mine now", "kind": "equipment_rental"},
    )
    assert patched.status_code == 404


def test_the_setting_accepts_only_its_two_values(pg_client, world):
    response = pg_client.patch("/company", headers=world["headers"], json={"item_name_languages": "de"})
    assert response.status_code == 422


# ─── The CSV import ─────────────────────────────────────────────────────────


def _preview(pg_client, world, csv):
    response = pg_client.post(
        "/catalog/items/import/preview",
        headers=world["headers"],
        files={"file": ("items.csv", csv.encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_an_old_name_column_is_read_as_english_and_the_preview_says_so(pg_client, world):
    plan = _preview(pg_client, world, "sku;name;kind\nCAM-1;Camera dolly;equipment_rental\n")
    assert plan["created"] == 1 and plan["errors"] == 0
    assert plan["rows"][0]["name_en"] == "Camera dolly"
    assert any("name_en" in notice for notice in plan["notices"])


def test_the_new_columns_need_no_notice_and_a_row_without_english_is_an_error(pg_client, world):
    plan = _preview(
        pg_client,
        world,
        "sku;name_en;name_de;kind\nCAM-1;Camera dolly;Kamerawagen;equipment_rental\nCAM-2;;Stativ;equipment_rental\n",
    )
    assert plan["notices"] == []
    by_sku = {row["sku"]: row for row in plan["rows"]}
    assert (by_sku["CAM-1"]["name_en"], by_sku["CAM-1"]["name_de"]) == ("Camera dolly", "Kamerawagen")
    assert by_sku["CAM-2"]["action"] == "error"
    assert "English name" in by_sku["CAM-2"]["message"]


def test_the_export_has_both_name_columns(pg_client, world):
    _post(pg_client, world, name_en="Camera dolly", name_de="Kamerawagen")
    response = pg_client.get("/catalog/items/export.csv", headers=world["headers"])
    assert response.status_code == 200
    header, row = response.text.splitlines()[:2]
    assert header.lstrip("\ufeff").startswith("sku;name_en;name_de;")
    assert ";Camera dolly;Kamerawagen;" in row


# ─── Migration 0039 ─────────────────────────────────────────────────────────


@pytest.fixture
def at_revision_0038(pg_engine):
    name, url, admin = _scratch_database(os.environ["DATABASE_URL"])
    result = _alembic(url, "upgrade", "0038_call_sheets")
    if result.returncode != 0:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()
        pytest.fail(f"could not migrate to 0038:\n{result.stderr}")
    engine = create_engine(url)
    try:
        yield engine, url
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_the_migration_fills_only_empty_english_names_and_runs_twice_unchanged(at_revision_0038):
    engine, url = at_revision_0038
    with engine.begin() as conn:
        company = conn.execute(
            text(
                "INSERT INTO companies (id, legal_name, default_currency, default_language, fiscal_year_start_month, "
                "timezone, require_2fa_roles, tax_advisor_reports) VALUES (gen_random_uuid(), 'YON', 'EUR', 'de', 1, "
                "'Europe/Vienna', '[]', false) RETURNING id"
            )
        ).scalar()

        def item(name_de, name_en, active=True):
            return conn.execute(
                text(
                    "INSERT INTO items (id, company_id, name_de, name_en, kind, is_active) "
                    "VALUES (gen_random_uuid(), :c, :de, :en, 'equipment_rental', :a) RETURNING id"
                ),
                {"c": company, "de": name_de, "en": name_en, "a": active},
            ).scalar()

        empty = item("Kamerawagen", None)
        blank = item("Stativ", "  ")
        typed = item("Objektiv", "Zoom lens")
        inactive = item("Alte Lampe", None, active=False)
        unit = conn.execute(
            text(
                "INSERT INTO units (id, company_id, key, label_de, label_en, period_unit, is_system) "
                "VALUES (gen_random_uuid(), :c, 'drehtag', 'Drehtag', NULL, 'day', false) RETURNING id"
            ),
            {"c": company},
        ).scalar()

    def state():
        with engine.connect() as conn:
            items = {
                row[0]: (row[1], row[2])
                for row in conn.execute(text("SELECT id, name_en, name_de FROM items"))
            }
            units = {row[0]: (row[1], row[2]) for row in conn.execute(text("SELECT id, label_en, label_de FROM units"))}
            setting = conn.execute(text("SELECT item_name_languages FROM companies")).scalar()
            nullable = dict(
                conn.execute(
                    text(
                        "SELECT column_name, is_nullable FROM information_schema.columns "
                        "WHERE table_name = 'items' AND column_name IN ('name_en', 'name_de')"
                    )
                ).all()
            )
        return items, units, setting, nullable

    up = _alembic(url, "upgrade", "0039_item_names_english_required")
    assert up.returncode == 0, up.stderr
    items, units, setting, nullable = state()
    assert items[empty] == ("Kamerawagen", "Kamerawagen")
    assert items[blank] == ("Stativ", "Stativ")
    assert items[typed] == ("Zoom lens", "Objektiv"), "a typed English name was overwritten"
    assert items[inactive] == ("Alte Lampe", "Alte Lampe")
    assert units[unit] == ("Drehtag", "Drehtag")
    assert setting == "en"
    assert nullable == {"name_en": "NO", "name_de": "YES"}

    # A German name may now be missing; the English one may not.
    with engine.begin() as conn:
        conn.execute(text("UPDATE items SET name_de = NULL WHERE id = :i"), {"i": typed})
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(text("UPDATE items SET name_en = NULL WHERE id = :i"), {"i": typed})

    # The second run: down and up again changes nothing that was there.
    before = state()
    assert _alembic(url, "downgrade", "0038_call_sheets").returncode == 0
    again = _alembic(url, "upgrade", "0039_item_names_english_required")
    assert again.returncode == 0, again.stderr
    after = state()
    assert after[0][empty] == before[0][empty]
    assert after[0][typed][0] == "Zoom lens"
    assert after[2:] == before[2:]
