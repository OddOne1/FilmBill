"""Billing plans: advance, partial and final invoices (P3).

* `billing_plans`: one active plan per finalized quote (partial unique index).
* `billing_plan_items`: the milestones — label, kind (`advance`, `partial`,
  `final`), the percent of the service it bills (none for the final one, which
  bills the balance), a trigger and an optional date.
* `documents.billing_item_id`: the milestone an invoice bills. The foreign key
  is added after both tables exist (documents -> items -> plans -> documents).
* `documents.billing_share`: the percent an advance or partial invoice bills,
  copied onto a credit note of it.

Nothing is backfilled: no existing document belongs to a plan.

Revision ID: 0048_billing_plans
Revises: 0047_service_date_assumed
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0048_billing_plans"
down_revision: Union[str, Sequence[str], None] = "0047_service_date_assumed"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "billing_plans",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("company_id", UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quote_id", UUID, sa.ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_billing_plans_company_id", "billing_plans", ["company_id"])
    op.create_index("ix_billing_plans_quote", "billing_plans", ["quote_id"])
    op.create_index(
        "uq_billing_plans_active_quote", "billing_plans", ["quote_id"], unique=True, postgresql_where=sa.text("is_active")
    )

    op.create_table(
        "billing_plan_items",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("company_id", UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("plan_id", UUID, sa.ForeignKey("billing_plans.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("percent", sa.Numeric(18, 4), nullable=True),
        sa.Column("trigger", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.CheckConstraint("kind IN ('advance', 'partial', 'final')", name="ck_billing_plan_items_kind"),
        sa.CheckConstraint(
            "trigger IN ('manual', 'on_acceptance', 'date', 'on_delivery')", name="ck_billing_plan_items_trigger"
        ),
        sa.CheckConstraint(
            "(kind = 'final' AND percent IS NULL) OR (kind <> 'final' AND percent > 0 AND percent < 100)",
            name="ck_billing_plan_items_percent",
        ),
        sa.UniqueConstraint("plan_id", "position", name="uq_billing_plan_items_position"),
    )
    op.create_index("ix_billing_plan_items_company_id", "billing_plan_items", ["company_id"])
    op.create_index("ix_billing_plan_items_plan", "billing_plan_items", ["plan_id"])

    op.add_column("documents", sa.Column("billing_item_id", UUID, nullable=True))
    op.add_column("documents", sa.Column("billing_share", sa.Numeric(18, 4), nullable=True))
    op.create_foreign_key(
        "fk_documents_billing_item", "documents", "billing_plan_items", ["billing_item_id"], ["id"], ondelete="RESTRICT"
    )
    op.create_index("ix_documents_billing_item", "documents", ["billing_item_id"])
    op.create_check_constraint(
        "ck_documents_billing_share", "documents", "billing_share IS NULL OR (billing_share > 0 AND billing_share <= 100)"
    )


def downgrade() -> None:
    bind = op.get_bind()
    blocking = bind.execute(sa.text("SELECT count(*) FROM billing_plans")).scalar()
    if blocking:
        raise RuntimeError(
            f"{blocking} billing plan(s) exist. Invoices made from them are legal documents and must not lose "
            "their share to make a downgrade pass."
        )
    op.drop_constraint("ck_documents_billing_share", "documents", type_="check")
    op.drop_index("ix_documents_billing_item", table_name="documents")
    op.drop_constraint("fk_documents_billing_item", "documents", type_="foreignkey")
    op.drop_column("documents", "billing_share")
    op.drop_column("documents", "billing_item_id")
    op.drop_index("ix_billing_plan_items_plan", table_name="billing_plan_items")
    op.drop_index("ix_billing_plan_items_company_id", table_name="billing_plan_items")
    op.drop_table("billing_plan_items")
    op.drop_index("uq_billing_plans_active_quote", table_name="billing_plans")
    op.drop_index("ix_billing_plans_quote", table_name="billing_plans")
    op.drop_index("ix_billing_plans_company_id", table_name="billing_plans")
    op.drop_table("billing_plans")
