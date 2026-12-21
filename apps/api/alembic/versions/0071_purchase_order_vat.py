"""Purchase orders show net and gross (PO1b): `purchase_order_lines.tax_code_id`.

A line may name one of the company's tax codes. The order then shows net, VAT
and gross, worked out by the calc engine; the commitment on the budget stays
the net amount (D84). Nullable: an order whose lines name no code is net only,
as PO1 shipped it.

Revision ID: 0071_purchase_order_vat
Revises: 0070_purchase_orders
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0071_purchase_order_vat"
down_revision: Union[str, Sequence[str], None] = "0070_purchase_orders"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("purchase_order_lines", sa.Column("tax_code_id", _UUID, nullable=True))
    op.create_foreign_key(
        "fk_purchase_order_lines_tax_code",
        "purchase_order_lines",
        "tax_codes",
        ["tax_code_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("fk_purchase_order_lines_tax_code", "purchase_order_lines", type_="foreignkey")
    op.drop_column("purchase_order_lines", "tax_code_id")
