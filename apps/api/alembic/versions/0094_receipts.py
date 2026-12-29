"""Receipts: files that show a cost, waiting to be booked (RC1).

One table. A receipt belongs to a project or to none, is open until it is
booked as a cost entry or marked done, and is never hard-deleted.

**Down** refuses while any receipt exists (the stored files would be orphaned).

Revision ID: 0094_receipts
Revises: 0093_vault_kinds_expiry
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0094_receipts"
down_revision: Union[str, Sequence[str], None] = "0093_vault_kinds_expiry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "receipts",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("paid_by", sa.String(16), nullable=True),
        sa.Column("status", sa.String(8), nullable=False, server_default="open"),
        sa.Column("s3_key", sa.String(500), nullable=False),
        sa.Column("thumb_key", sa.String(500), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("actual_id", _UUID, sa.ForeignKey("budget_actuals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("uploaded_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("closed_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint("status IN ('open','filed','done')", name="ck_receipts_status"),
        sa.CheckConstraint("paid_by IS NULL OR paid_by IN ('company_card','cash','own_pocket')", name="ck_receipts_paid_by"),
        sa.CheckConstraint("amount > 0", name="ck_receipts_amount_positive"),
    )
    op.create_index("ix_receipts_company_id", "receipts", ["company_id"])
    op.create_index("ix_receipts_company_status", "receipts", ["company_id", "status", "uploaded_at"])
    op.create_index("ix_receipts_company_project", "receipts", ["company_id", "project_id"])
    op.create_index("ix_receipts_company_uploader", "receipts", ["company_id", "uploaded_by"])
    op.create_index("ix_receipts_company_sha", "receipts", ["company_id", "sha256"])
    op.create_index("ix_receipts_actual", "receipts", ["actual_id"])


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM receipts LIMIT 1")).first():
        raise RuntimeError("Receipts exist. Downgrading would orphan their stored files; remove the receipts first.")
    op.drop_table("receipts")
