"""A billing-plan milestone can name a stop (multi-stop projects, slice 4).

`billing_plan_items.stop_id`, nullable, RESTRICT: the stop the invoice of
that milestone is listed under. NULL = wherever the quote is. Nothing is
backfilled.

Revision ID: 0058_billing_item_stop
Revises: 0057_dashboard_snoozes
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0058_billing_item_stop"
down_revision: Union[str, Sequence[str], None] = "0057_dashboard_snoozes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "billing_plan_items",
        sa.Column("stop_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_billing_plan_items_stop", "billing_plan_items", "project_stops", ["stop_id"], ["id"], ondelete="RESTRICT"
    )
    op.create_index("ix_billing_plan_items_stop", "billing_plan_items", ["stop_id"])


def downgrade() -> None:
    op.drop_index("ix_billing_plan_items_stop", table_name="billing_plan_items")
    op.drop_constraint("fk_billing_plan_items_stop", "billing_plan_items", type_="foreignkey")
    op.drop_column("billing_plan_items", "stop_id")
