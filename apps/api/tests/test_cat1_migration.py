"""Migration 0037 (CAT-1) on devices shaped like the server's test data.
Real PostgreSQL, a scratch database migrated to 0036 first.

Company A ("YON"):
  (a) Alexa 35 — already linked to the item "Alexa 35 Paket", category Camera;
  (b) SkyPanel — unlinked, category "camera " (matches the existing Camera);
  (c) Dolly Track and (c2) Apple Box — unlinked, category "Grip" / "grip"
      (no such category: ONE is created for both, spelled like the older);
  (d) Gaffer Tape — unlinked, no category;
  (e) Slider (older) and Slider Mini — both linked to one item "Slider set";
  (f) Old Lamp — archived, unlinked.
Company B ("Other"):
  (g) B Cam — linked to company A's item "A Spare" (a hand-edited database:
      the company guard is the only thing that keeps it from staying linked).
"""

import os

import pytest
from sqlalchemy import create_engine, text

from .test_projects_api import _alembic, _scratch_database



@pytest.fixture
def at_revision_0036(pg_engine):
    name, url, admin = _scratch_database(os.environ["DATABASE_URL"])
    result = _alembic(url, "upgrade", "0036_document_design")
    if result.returncode != 0:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()
        pytest.fail(f"could not migrate to 0036:\n{result.stderr}")
    engine = create_engine(url)
    try:
        yield engine, url
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()


def _one(conn, sql, **params):
    return conn.execute(text(sql), params).scalar()


def _company(conn, name):
    return _one(
        conn,
        "INSERT INTO companies (id, legal_name, default_currency, default_language, fiscal_year_start_month, "
        "timezone, require_2fa_roles, tax_advisor_reports) VALUES (gen_random_uuid(), :n, 'EUR', 'de', 1, "
        "'Europe/Vienna', '[]', false) RETURNING id",
        n=name,
    )


def _item(conn, company, name, kind="equipment_rental", category=None):
    return _one(
        conn,
        "INSERT INTO items (id, company_id, name_de, kind, category_id) VALUES (gen_random_uuid(), :c, :n, :k, :cat) "
        "RETURNING id",
        c=company, n=name, k=kind, cat=category,
    )


def _device(conn, company, name, *, category=None, item=None, active=True, created="2026-01-01 10:00"):
    return _one(
        conn,
        "INSERT INTO devices (id, company_id, name, name_key, category, catalog_item_id, is_active, quantity_owned, "
        "created_at) VALUES (gen_random_uuid(), :c, :n, lower(:n), :cat, :i, :a, 2, :t) RETURNING id",
        c=company, n=name, cat=category, i=item, a=active, t=created,
    )


def _seed(engine):
    with engine.begin() as conn:
        a = _company(conn, "YON Studio OG")
        b = _company(conn, "Other Films GmbH")
        day = _one(
            conn,
            "INSERT INTO units (id, company_id, key, label_de, period_unit, is_system) VALUES "
            "(gen_random_uuid(), :c, 'day', 'Tag', 'day', true) RETURNING id",
            c=a,
        )
        camera = _one(
            conn,
            "INSERT INTO item_categories (id, company_id, name, kind) VALUES (gen_random_uuid(), :c, 'Camera', "
            "'equipment_rental') RETURNING id",
            c=a,
        )
        # A labor category of the same label must not be matched.
        _one(
            conn,
            "INSERT INTO item_categories (id, company_id, name, kind) VALUES (gen_random_uuid(), :c, 'Grip', "
            "'labor') RETURNING id",
            c=a,
        )
        paket = _item(conn, a, "Alexa 35 Paket", category=camera)
        slider_set = _item(conn, a, "Slider set")
        spare = _item(conn, a, "A Spare")
        ids = {
            "a": _device(conn, a, "Alexa 35", category="Camera", item=paket),
            "b": _device(conn, a, "SkyPanel", category="camera "),
            # Ordered on purpose: the first device's spelling names the new
            # category (same created_at would leave it to the uuid order).
            "c": _device(conn, a, "Dolly Track", category="Grip", created="2026-01-01 08:00"),
            "c2": _device(conn, a, "Apple Box", category="grip", created="2026-01-01 08:30"),
            "d": _device(conn, a, "Gaffer Tape"),
            "e1": _device(conn, a, "Slider", item=slider_set, created="2026-01-01 09:00"),
            "e2": _device(conn, a, "Slider Mini", item=slider_set, created="2026-01-02 09:00"),
            "f": _device(conn, a, "Old Lamp", category="Light", active=False),
            "g": _device(conn, b, "B Cam", item=spare),
        }
    return {"a": a, "b": b, "day": day, "camera": camera, "paket": paket, "slider_set": slider_set, "spare": spare, **{f"dev_{k}": v for k, v in ids.items()}}


ROWS = (
    "SELECT d.id, i.id AS item_id, i.company_id, i.name_de, i.kind, i.sku, i.unit_id, i.is_active, "
    "c.name AS category, c.kind AS category_kind, c.parent_id, "
    "(SELECT count(*) FROM item_rates r WHERE r.item_id = i.id) AS rates "
    "FROM devices d JOIN items i ON i.id = d.catalog_item_id LEFT JOIN item_categories c ON c.id = i.category_id"
)


def test_every_device_gets_exactly_one_item_of_its_own_company(at_revision_0036):
    engine, url = at_revision_0036
    w = _seed(engine)
    up = _alembic(url, "upgrade", "0037_equipment_ownership")
    assert up.returncode == 0, up.stderr

    with engine.connect() as conn:
        rows = {row.id: row for row in conn.execute(text(ROWS)).all()}
        by = {key: rows[w[f"dev_{key}"]] for key in ("a", "b", "c", "c2", "d", "e1", "e2", "f", "g")}
        grip = _one(conn, "SELECT id FROM item_categories WHERE company_id = :c AND name = 'Grip' AND kind = 'equipment_rental'", c=w["a"])
        light = _one(conn, "SELECT id FROM item_categories WHERE company_id = :c AND name = 'Light'", c=w["a"])

    # (a) already linked: keeps its item, untouched.
    assert by["a"].item_id == w["paket"] and by["a"].name_de == "Alexa 35 Paket"
    # (b) the existing Camera, matched case- and space-insensitively.
    assert (by["b"].name_de, by["b"].category, by["b"].item_id != w["paket"]) == ("SkyPanel", "Camera", True)
    # (c, c2) one new top-level equipment category "Grip" for both lines
    # (the labor "Grip" is not matched).
    assert by["c"].category == by["c2"].category == "Grip"
    assert (by["c"].category_kind, by["c"].parent_id) == ("equipment_rental", None)
    assert grip is not None
    # (d) no category stays none.
    assert (by["d"].name_de, by["d"].category) == ("Gaffer Tape", None)
    # (e) two devices on one item: the older keeps it, the other gets "(2)".
    assert by["e1"].item_id == w["slider_set"]
    assert by["e2"].name_de == "Slider Mini (2)" and by["e2"].item_id != w["slider_set"]
    # (f) archived device → archived item, its category made too.
    assert (by["f"].name_de, by["f"].is_active, by["f"].category) == ("Old Lamp", False, "Light")
    assert light is not None
    # (g) the link to ANOTHER company's item does not count: own item, in B.
    assert by["g"].item_id != w["spare"]
    assert (by["g"].company_id, by["g"].name_de) == (w["b"], "B Cam")
    # Every new item: equipment, no SKU, no rates, the day unit (B has none).
    for key in ("b", "c", "c2", "d", "e2", "f", "g"):
        row = by[key]
        assert (row.kind, row.sku, row.rates) == ("equipment_rental", None, 0)
        assert row.unit_id == (w["day"] if key != "g" else None)
        assert row.company_id == (w["a"] if key != "g" else w["b"])
    for key in ("a", "b", "c", "c2", "d", "e1", "e2", "g"):
        assert by[key].is_active is True

    with engine.connect() as conn:
        events = conn.execute(
            text("SELECT company_id, user_id, entity_type, changes FROM audit_events WHERE action = 'item.created_from_devices'")
        ).all()
        # Nobody's item was touched beyond what is listed above.
        assert _one(conn, "SELECT name_de FROM items WHERE id = :i", i=w["spare"]) == "A Spare"
        assert _one(conn, "SELECT count(*) FROM items") == 3 + 7
    counts = {row.company_id: row.changes for row in events}
    assert {row.user_id for row in events} == {None} and {row.entity_type for row in events} == {"items"}
    assert counts[w["a"]] == {"items_created": [None, 6], "categories_created": [None, 2], "shared_items_split": [None, 1]}
    assert counts[w["b"]] == {"items_created": [None, 1], "categories_created": [None, 0], "shared_items_split": [None, 0]}


def test_the_constraints_hold_and_a_second_run_creates_nothing(at_revision_0036):
    engine, url = at_revision_0036
    w = _seed(engine)
    assert _alembic(url, "upgrade", "0037_equipment_ownership").returncode == 0

    with engine.connect() as conn:
        nullable = dict(
            conn.execute(
                text("SELECT column_name, is_nullable FROM information_schema.columns WHERE table_name = 'devices'")
            ).all()
        )
        assert nullable["catalog_item_id"] == "NO"
        assert (nullable["name"], nullable["name_key"], nullable["category"]) == ("YES", "YES", "YES")
        items_after_first = _one(conn, "SELECT count(*) FROM items")
        events_after_first = _one(conn, "SELECT count(*) FROM audit_events")
    with pytest.raises(Exception, match="catalog_item_id"):
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO devices (id, company_id) VALUES (gen_random_uuid(), :c)"), {"c": w["a"]})
    with pytest.raises(Exception, match="uq_devices_company_catalog_item"):
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO devices (id, company_id, catalog_item_id) VALUES (gen_random_uuid(), :c, :i)"),
                {"c": w["a"], "i": w["paket"]},
            )
    # A device no longer needs a name of its own (the item has it).
    with engine.begin() as conn:
        lone = _item(conn, w["a"], "Lone")
        conn.execute(
            text("INSERT INTO devices (id, company_id, catalog_item_id) VALUES (gen_random_uuid(), :c, :i)"),
            {"c": w["a"], "i": lone},
        )
        conn.execute(text("DELETE FROM devices WHERE catalog_item_id = :i"), {"i": lone})

    down = _alembic(url, "downgrade", "0036_document_design")
    assert down.returncode == 0, down.stderr
    with engine.connect() as conn:
        # The old shape: names back, NOT NULL again; the items stay linked.
        assert _one(conn, "SELECT count(*) FROM devices WHERE name IS NULL OR catalog_item_id IS NULL") == 0
        assert _one(conn, "SELECT count(*) FROM items") == items_after_first + 1

    again = _alembic(url, "upgrade", "0037_equipment_ownership")
    assert again.returncode == 0, again.stderr
    with engine.connect() as conn:
        assert _one(conn, "SELECT count(*) FROM items") == items_after_first + 1
        assert _one(conn, "SELECT count(*) FROM audit_events") == events_after_first
        assert _one(conn, "SELECT count(DISTINCT catalog_item_id) FROM devices") == _one(conn, "SELECT count(*) FROM devices")
