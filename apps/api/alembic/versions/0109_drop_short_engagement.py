"""Overtime sheet: drop the per-person short engagement exception (D383).

What a sheet charges is decided by the project's switches only. A draft sheet
made while the exception existed keeps its left-out lines; discarding it and
creating it again charges them.

Revision ID: 0109_drop_short_engagement
Revises: 0108_map_provider_both
"""

from alembic import op
import sqlalchemy as sa

revision = "0109_drop_short_engagement"
down_revision = "0108_map_provider_both"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("overtime_sheet_lines", "exception")


def downgrade() -> None:
    op.add_column("overtime_sheet_lines", sa.Column("exception", sa.Boolean(), nullable=False, server_default=sa.text("false")))
