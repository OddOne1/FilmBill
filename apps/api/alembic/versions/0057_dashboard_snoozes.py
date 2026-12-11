"""Dashboard to-dos a person hid for a week (DASH2).

Revision ID: 0057_dashboard_snoozes
Revises: 0056_project_stops
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0057_dashboard_snoozes"
down_revision: Union[str, Sequence[str], None] = "0056_project_stops"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dashboard_snoozes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_key", sa.String(200), nullable=False),
        sa.Column("until", sa.Date(), nullable=False),
        sa.UniqueConstraint("user_id", "company_id", "item_key", name="uq_dashboard_snoozes_user_company_key"),
    )
    op.create_index("ix_dashboard_snoozes_company_id", "dashboard_snoozes", ["company_id"])
    op.create_index("ix_dashboard_snoozes_user_id", "dashboard_snoozes", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_dashboard_snoozes_user_id", table_name="dashboard_snoozes")
    op.drop_index("ix_dashboard_snoozes_company_id", table_name="dashboard_snoozes")
    op.drop_table("dashboard_snoozes")
