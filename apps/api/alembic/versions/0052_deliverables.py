"""Deliverables and review rounds (B3, D278).

* `deliverables`: what a project delivers, with a due date and a status.
* `deliverable_rounds`: one row per review round of a deliverable.

Nothing is backfilled.

Revision ID: 0052_deliverables
Revises: 0051_recurring_invoices, 0050_user_dashboards

This revision also joins two heads: dunning (0050) and the dashboards (0050)
were both written against 0049 and merged one after the other, which left
main with two heads and `alembic upgrade head` refusing to run.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0052_deliverables"
down_revision: Union[str, Sequence[str], None] = ("0051_recurring_invoices", "0050_user_dashboards")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "deliverables",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("format", sa.String(300), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(16), server_default="planned", nullable=False),
        sa.Column("delivered_on", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('planned','in_progress','in_review','approved','delivered')", name="ck_deliverables_status"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_deliverables_company_id", "deliverables", ["company_id"])
    op.create_index("ix_deliverables_project", "deliverables", ["company_id", "project_id"])
    op.create_table(
        "deliverable_rounds",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("deliverable_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("sent_on", sa.Date(), nullable=False),
        sa.Column("feedback_due", sa.Date(), nullable=True),
        sa.Column("outcome", sa.String(16), server_default="open", nullable=False),
        sa.Column("closed_on", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("number >= 1", name="ck_deliverable_rounds_number"),
        sa.CheckConstraint("outcome IN ('open','changes','approved')", name="ck_deliverable_rounds_outcome"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["deliverable_id"], ["deliverables.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("deliverable_id", "number", name="uq_deliverable_rounds_number"),
    )
    op.create_index("ix_deliverable_rounds_company_id", "deliverable_rounds", ["company_id"])


def downgrade() -> None:
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT count(*) FROM deliverables")).scalar()
    if rows:
        raise RuntimeError(
            f"{rows} deliverable(s) are recorded. They are the production's own record and must not be dropped to make a downgrade pass."
        )
    op.drop_table("deliverable_rounds")
    op.drop_table("deliverables")
