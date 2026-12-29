"""The company year plan (YP1): settings, typed rows, overwritten figures.

Revision ID: 0099_year_plan
Revises: 0100_receipts_paid_back
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0099_year_plan"
down_revision = "0100_receipts_paid_back"
branch_labels = None
depends_on = None


def _id() -> sa.Column:
    return sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True)


def _company() -> sa.Column:
    return sa.Column(
        "company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "year_plans",
        _id(),
        _company(),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("starting_balance", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("include_sent_quotes", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("project_tax_rate", sa.Numeric(5, 2), nullable=True),
        sa.UniqueConstraint("company_id", "year", "currency", name="uq_year_plans_company_year"),
    )
    op.create_index("ix_year_plans_company_id", "year_plans", ["company_id"])

    op.create_table(
        "year_plan_entries",
        _id(),
        _company(),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("frequency", sa.String(12), nullable=False),
        sa.Column("first_month", sa.Date(), nullable=False),
        sa.Column("last_month", sa.Date(), nullable=True),
        sa.Column("extra_month_1", sa.Integer(), nullable=True),
        sa.Column("extra_month_2", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("direction IN ('in', 'out')", name="ck_year_plan_entries_direction"),
        sa.CheckConstraint(
            "frequency IN ('once', 'monthly', 'quarterly', 'yearly', 'salary14')", name="ck_year_plan_entries_frequency"
        ),
        sa.CheckConstraint("amount > 0", name="ck_year_plan_entries_amount_positive"),
    )
    op.create_index("ix_year_plan_entries_company_id", "year_plan_entries", ["company_id"])
    op.create_index("ix_year_plan_entries_company", "year_plan_entries", ["company_id", "currency"])

    op.create_table(
        "year_plan_cells",
        _id(),
        _company(),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("row_key", sa.String(48), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("net", sa.Numeric(18, 2), nullable=False),
        sa.Column("gross", sa.Numeric(18, 2), nullable=False),
        sa.UniqueConstraint("company_id", "year", "currency", "row_key", "month", name="uq_year_plan_cells_place"),
        sa.CheckConstraint("month >= 1 AND month <= 12", name="ck_year_plan_cells_month"),
    )
    op.create_index("ix_year_plan_cells_company_id", "year_plan_cells", ["company_id"])


def downgrade() -> None:
    op.drop_table("year_plan_cells")
    op.drop_table("year_plan_entries")
    op.drop_table("year_plans")
