"""Recurring invoices (D277).

`recurring_invoices`: one row per finalized invoice that repeats; a daily task
makes a draft copy on `next_run`. Nothing is backfilled.

Revision ID: 0051_recurring_invoices
Revises: 0050_dunning
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0051_recurring_invoices"
down_revision: Union[str, Sequence[str], None] = "0050_dunning"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recurring_invoices",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("every_months", sa.Integer(), nullable=False),
        sa.Column("next_run", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("runs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("period_shift_months", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_run_on", sa.Date(), nullable=True),
        sa.Column("last_document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("every_months >= 1 AND every_months <= 24", name="ck_recurring_invoices_months"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_document_id"], ["documents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["last_document_id"], ["documents.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", "source_document_id", name="uq_recurring_invoices_source"),
    )
    op.create_index("ix_recurring_invoices_company_id", "recurring_invoices", ["company_id"])
    op.create_index("ix_recurring_invoices_due", "recurring_invoices", ["is_active", "next_run"])


def downgrade() -> None:
    bind = op.get_bind()
    made = bind.execute(sa.text("SELECT count(*) FROM recurring_invoices WHERE runs > 0")).scalar()
    if made:
        raise RuntimeError(
            f"{made} recurring invoice schedule(s) have already made drafts. Their history must not be dropped to make a downgrade pass."
        )
    op.drop_table("recurring_invoices")
