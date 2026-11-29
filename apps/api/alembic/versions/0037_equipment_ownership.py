"""Every device becomes the ownership part of one equipment item (CAT-1).

**Data, then constraints, in one migration.**

1. Every device without a usable item gets one: an equipment item
   (`kind = equipment_rental`) named like the device, no SKU, the company's
   `day` unit, **no rates**, active exactly when the device is. Its category
   is the device's free-text category matched case-insensitively to an
   ACTIVE equipment category of the same company; when there is none, one is
   created (same label, equipment kind, top level, once per label); an empty
   category stays empty.
2. A device that already links to an item **of its own company** keeps it.
   A link to another company's item (impossible through the API, possible in
   a hand-edited database) is not a link: that device gets its own item.
3. Two devices linking to the same item are NOT merged: the oldest keeps it,
   every later one gets its own new item named "<name> (2)", "(3)", ….
4. One `system` audit line per company that got items, counting them.
   Migrations do not write one audit event per row.

Then `catalog_item_id` becomes NOT NULL and unique per company, the device's
`name`, `name_key` and `category` become nullable and are no longer written
(the API reads them from the item; a later migration drops them), the
unique index on the device name goes, and "I no longer own this" gets its
date and note.

**Idempotent**: step 1–3 touch only devices with no usable, unshared link,
so after one run there is nothing left for them — upgrade, downgrade,
upgrade creates nothing the second time.

**Downgrade** relaxes the constraints and puts the columns back the way 0036
had them (name and name_key filled from the item where empty). It does NOT
remove the items: they may be on budgets by then, and nothing in FilmBill is
deleted. The old code reads a linked device fine.
"""

import json
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0037_equipment_ownership"
down_revision: Union[str, Sequence[str], None] = "0036_document_design"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EQUIPMENT = "equipment_rental"


def _key(value):
    return " ".join((value or "").split()).casefold()


def link_devices(conn) -> dict:
    """Steps 1–4. Returns `{company_id: {"items": n, "categories": m,
    "split": k}}` for the companies that got anything. Called by `upgrade`
    and, directly, by the tests."""
    devices = conn.execute(
        sa.text(
            "SELECT d.id, d.company_id, d.name, d.category, d.is_active, d.catalog_item_id, "
            # The company guard: a link counts only to an item of the
            # device's own company.
            "       (i.id IS NOT NULL AND i.company_id = d.company_id) AS usable "
            "FROM devices d LEFT JOIN items i ON i.id = d.catalog_item_id "
            "ORDER BY d.company_id, d.created_at, d.id"
        )
    ).mappings().all()

    taken: dict = {}
    needs: list = []
    for row in devices:
        if row["catalog_item_id"] is not None and row["usable"]:
            if row["catalog_item_id"] in taken:
                needs.append((row, True))
            else:
                taken[row["catalog_item_id"]] = row["id"]
        else:
            needs.append((row, False))

    out: dict = {}
    categories: dict = {}
    day_units: dict = {}
    names_used: dict = {}
    for row, shared in needs:
        company = row["company_id"]
        stats = out.setdefault(company, {"items": 0, "categories": 0, "split": 0})
        if company not in day_units:
            day_units[company] = conn.execute(
                sa.text(
                    "SELECT id FROM units WHERE company_id = :c AND key = 'day' "
                    "ORDER BY is_active DESC, created_at LIMIT 1"
                ),
                {"c": company},
            ).scalar()
        category_id = None
        label = " ".join((row["category"] or "").split())
        if label:
            cache = (company, label.casefold())
            if cache not in categories:
                found = conn.execute(
                    sa.text(
                        "SELECT id FROM item_categories WHERE company_id = :c AND kind = :k "
                        "AND is_active AND lower(btrim(name)) = lower(:n) "
                        "ORDER BY (parent_id IS NULL) DESC, position, created_at, id LIMIT 1"
                    ),
                    {"c": company, "k": EQUIPMENT, "n": label},
                ).scalar()
                if found is None:
                    found = uuid.uuid4()
                    conn.execute(
                        sa.text(
                            "INSERT INTO item_categories (id, company_id, name, kind, parent_id, position, is_active) "
                            "VALUES (:id, :c, :n, :k, NULL, 0, true)"
                        ),
                        {"id": found, "c": company, "n": label, "k": EQUIPMENT},
                    )
                    stats["categories"] += 1
                categories[cache] = found
            category_id = categories[cache]
        name = " ".join((row["name"] or "").split()) or "Device"
        if shared:
            base = _key(name)
            number = names_used.get((company, base), 1) + 1
            names_used[(company, base)] = number
            name = f"{name} ({number})"
            stats["split"] += 1
        item_id = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO items (id, company_id, sku, name_de, kind, category_id, unit_id, "
                "rebilled_cost, is_active) VALUES (:id, :c, NULL, :n, :k, :cat, :u, false, :a)"
            ),
            {
                "id": item_id,
                "c": company,
                "n": name,
                "k": EQUIPMENT,
                "cat": category_id,
                "u": day_units[company],
                "a": bool(row["is_active"]),
            },
        )
        conn.execute(
            sa.text("UPDATE devices SET catalog_item_id = :i WHERE id = :d"),
            {"i": item_id, "d": row["id"]},
        )
        stats["items"] += 1

    for company, stats in out.items():
        conn.execute(
            sa.text(
                "INSERT INTO audit_events (id, company_id, user_id, entity_type, entity_id, action, changes, reason) "
                "VALUES (:id, :c, NULL, 'items', NULL, 'item.created_from_devices', CAST(:ch AS jsonb), :r)"
            ),
            {
                "id": uuid.uuid4(),
                "c": company,
                "ch": json.dumps(
                    {
                        "items_created": [None, stats["items"]],
                        "categories_created": [None, stats["categories"]],
                        "shared_items_split": [None, stats["split"]],
                    }
                ),
                "r": "Migration 0037 (CAT-1): every device became the ownership of its own equipment item.",
            },
        )
    return out


def upgrade() -> None:
    op.add_column("devices", sa.Column("retired_on", sa.Date(), nullable=True))
    op.add_column("devices", sa.Column("retired_note", sa.Text(), nullable=True))
    link_devices(op.get_bind())
    op.drop_index("uq_devices_company_name_active", table_name="devices")
    op.drop_index("ix_devices_catalog_item", table_name="devices")
    op.alter_column("devices", "name", existing_type=sa.String(255), nullable=True)
    op.alter_column("devices", "name_key", existing_type=sa.String(255), nullable=True)
    op.alter_column(
        "devices", "catalog_item_id", existing_type=sa.dialects.postgresql.UUID(as_uuid=True), nullable=False
    )
    op.create_index(
        "uq_devices_company_catalog_item", "devices", ["company_id", "catalog_item_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_devices_company_catalog_item", table_name="devices")
    op.alter_column(
        "devices", "catalog_item_id", existing_type=sa.dialects.postgresql.UUID(as_uuid=True), nullable=True
    )
    op.execute(
        "UPDATE devices d SET name = i.name_de FROM items i WHERE i.id = d.catalog_item_id AND d.name IS NULL"
    )
    op.execute(
        "UPDATE devices SET name_key = lower(regexp_replace(btrim(name), '\\s+', ' ', 'g')) WHERE name_key IS NULL"
    )
    op.alter_column("devices", "name_key", existing_type=sa.String(255), nullable=False)
    op.alter_column("devices", "name", existing_type=sa.String(255), nullable=False)
    op.create_index("ix_devices_catalog_item", "devices", ["catalog_item_id"])
    op.create_index(
        "uq_devices_company_name_active",
        "devices",
        ["company_id", "name_key"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.drop_column("devices", "retired_note")
    op.drop_column("devices", "retired_on")
