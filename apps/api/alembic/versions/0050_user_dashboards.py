"""Dashboards: one layout per person per company.

Revision ID: 0050_user_dashboards
Revises: 0049_billing_amounts_additions
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0050_user_dashboards"
down_revision: Union[str, Sequence[str], None] = "0049_billing_amounts_additions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_dashboards",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("layout", postgresql.JSONB(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "company_id", name="uq_user_dashboards_user_company"),
    )
    op.create_index("ix_user_dashboards_company_id", "user_dashboards", ["company_id"])
    op.create_index("ix_user_dashboards_user_id", "user_dashboards", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_user_dashboards_user_id", table_name="user_dashboards")
    op.drop_index("ix_user_dashboards_company_id", table_name="user_dashboards")
    op.drop_table("user_dashboards")
