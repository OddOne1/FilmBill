"""Item names: English required, German optional (UI-2).

Before: `items.name_de` NOT NULL, `items.name_en` nullable — the German name
was the one an item could not do without. Decided with Mathias on
2026-12-01: English is required; German is optional unless the company
names items in German too, a new company setting.

1. `companies.item_name_languages` — `en` (default) or `en+de`, checked.
2. `items.name_en` is filled from `items.name_de` wherever it is NULL or
   blank. Those names were typed in whatever language the user used; they
   are now the English name until somebody types a better one. An existing
   `name_en` is never touched. `name_de` is kept as it is.
3. `items.name_en` becomes NOT NULL, `items.name_de` nullable.
4. The same for `units.label_en` / `units.label_de`, the one sibling table
   with the same pair (categories and rental factor tables have one `name`
   and are left alone).

**Idempotent**: the fill only touches empty English names, and setting a
column's nullability to what it already is does nothing; the column is
added only when missing. Running the upgrade twice changes nothing the
second time.

**Down**: a German name is put back where it is missing (from the English
one) so `name_de` can be NOT NULL again; the English names the upgrade
copied are NOT removed — after the upgrade nobody can tell a copied one
from a typed one, and blanking a typed English name would lose data.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0039_item_names_english_required"
down_revision: Union[str, Sequence[str], None] = "0038_call_sheets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column(table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _has_check(table: str, name: str) -> bool:
    return name in {c["name"] for c in sa.inspect(op.get_bind()).get_check_constraints(table)}


def upgrade() -> None:
    if not _has_column("companies", "item_name_languages"):
        op.add_column(
            "companies",
            sa.Column("item_name_languages", sa.String(8), nullable=False, server_default="en"),
        )
    if not _has_check("companies", "ck_companies_item_name_languages"):
        op.create_check_constraint(
            "ck_companies_item_name_languages",
            "companies",
            "item_name_languages IN ('en', 'en+de')",
        )

    op.execute(
        "UPDATE items SET name_en = name_de "
        "WHERE (name_en IS NULL OR btrim(name_en) = '') AND name_de IS NOT NULL AND btrim(name_de) <> ''"
    )
    # A row whose German name was blank too (never through the API, which
    # refused it): an empty English name rather than a failed migration.
    op.execute("UPDATE items SET name_en = coalesce(name_de, '') WHERE name_en IS NULL")
    op.alter_column("items", "name_en", existing_type=sa.String(255), nullable=False)
    op.alter_column("items", "name_de", existing_type=sa.String(255), nullable=True)

    op.execute(
        "UPDATE units SET label_en = label_de "
        "WHERE (label_en IS NULL OR btrim(label_en) = '') AND label_de IS NOT NULL AND btrim(label_de) <> ''"
    )
    op.execute("UPDATE units SET label_en = coalesce(label_de, '') WHERE label_en IS NULL")
    op.alter_column("units", "label_en", existing_type=sa.String(64), nullable=False)
    op.alter_column("units", "label_de", existing_type=sa.String(64), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE units SET label_de = label_en WHERE label_de IS NULL OR btrim(label_de) = ''")
    op.alter_column("units", "label_de", existing_type=sa.String(64), nullable=False)
    op.alter_column("units", "label_en", existing_type=sa.String(64), nullable=True)

    op.execute("UPDATE items SET name_de = name_en WHERE name_de IS NULL OR btrim(name_de) = ''")
    op.alter_column("items", "name_de", existing_type=sa.String(255), nullable=False)
    op.alter_column("items", "name_en", existing_type=sa.String(255), nullable=True)

    if _has_check("companies", "ck_companies_item_name_languages"):
        op.drop_constraint("ck_companies_item_name_languages", "companies", type_="check")
    if _has_column("companies", "item_name_languages"):
        op.drop_column("companies", "item_name_languages")
