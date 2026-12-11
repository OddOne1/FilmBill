"""Payment reminders, first slice (D276).

* `dunning_settings`: the company's timing (days after the due date for levels
  1-3) and an optional yearly interest rate. One row per company.
* `dunning_notices`: one row per reminder the mail server accepted, with what
  was open, how late it was and the interest the text named.

Nothing is backfilled: no reminder was ever sent before this.

Revision ID: 0050_dunning
Revises: 0049_billing_amounts_additions
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0050_dunning"
down_revision: Union[str, Sequence[str], None] = "0049_billing_amounts_additions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dunning_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("level1_days", sa.Integer(), server_default="7", nullable=False),
        sa.Column("level2_days", sa.Integer(), server_default="21", nullable=False),
        sa.Column("level3_days", sa.Integer(), server_default="35", nullable=False),
        sa.Column("interest_rate", sa.Numeric(6, 3), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "level1_days >= 1 AND level1_days < level2_days AND level2_days < level3_days AND level3_days <= 365",
            name="ck_dunning_settings_days",
        ),
        sa.CheckConstraint("interest_rate IS NULL OR (interest_rate >= 0 AND interest_rate <= 100)", name="ck_dunning_settings_rate"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("company_id", name="uq_dunning_settings_company"),
    )
    op.create_index("ix_dunning_settings_company_id", "dunning_settings", ["company_id"])
    op.create_table(
        "dunning_notices",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recipients", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("open_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("days_overdue", sa.Integer(), nullable=False),
        sa.Column("interest_amount", sa.Numeric(18, 2), nullable=True),
        sa.Column("interest_rate", sa.Numeric(6, 3), nullable=True),
        sa.CheckConstraint("level >= 1 AND level <= 3", name="ck_dunning_notices_level"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dunning_notices_company_id", "dunning_notices", ["company_id"])
    op.create_index("ix_dunning_notices_document", "dunning_notices", ["company_id", "document_id"])


def downgrade() -> None:
    bind = op.get_bind()
    sent = bind.execute(sa.text("SELECT count(*) FROM dunning_notices")).scalar()
    if sent:
        raise RuntimeError(
            f"{sent} payment reminder(s) were sent. They are the record of what customers were told and must not be "
            "dropped to make a downgrade pass."
        )
    op.drop_table("dunning_notices")
    op.drop_table("dunning_settings")
