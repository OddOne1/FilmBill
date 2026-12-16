"""Which producers may see which project's finances (FIN1).

`project_finance_access`: one row per project and producer. Owner, admin and
accountant see every project's finances and need no row.

Revision ID: 0064_project_finance_access
Revises: 0063_calendar_feed_per_calendar
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0064_project_finance_access"
down_revision: Union[str, Sequence[str], None] = "0063_calendar_feed_per_calendar"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "project_finance_access",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("granted_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("project_id", "user_id", name="uq_project_finance_access"),
    )
    op.create_index("ix_project_finance_access_company_id", "project_finance_access", ["company_id"])
    op.create_index("ix_project_finance_access_user", "project_finance_access", ["company_id", "user_id"])


def downgrade() -> None:
    op.drop_index("ix_project_finance_access_user", table_name="project_finance_access")
    op.drop_index("ix_project_finance_access_company_id", table_name="project_finance_access")
    op.drop_table("project_finance_access")
