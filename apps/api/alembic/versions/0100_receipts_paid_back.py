"""Receipts: when a person who paid with their own money was paid back (RC1b).

Two nullable columns. "Who paid" stays nullable in the database: receipts
uploaded before it was required keep their empty value, and the API asks for it
before they can be closed.

Revision ID: 0100_receipts_paid_back
Revises: 0098_company_entries
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0100_receipts_paid_back"
down_revision: Union[str, Sequence[str], None] = "0098_company_entries"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("receipts", sa.Column("paid_back_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("receipts", sa.Column("paid_back_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_receipts_paid_back_by_users", "receipts", "users", ["paid_back_by"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("fk_receipts_paid_back_by_users", "receipts", type_="foreignkey")
    op.drop_column("receipts", "paid_back_by")
    op.drop_column("receipts", "paid_back_at")
