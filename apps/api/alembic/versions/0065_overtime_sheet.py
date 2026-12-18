"""Overtime sheet (TT2): `overtime_sheets`, `overtime_sheet_lines`, `projects.time_tracking`.

* `projects.time_tracking` (default true): whether hours are recorded on the
  project at all. Existing projects keep their Time tab.
* `projects.overtime_factor` now defaults to 1.00 for NEW projects (Mathias:
  overtime is usually paid by law, so nothing is agreed unless a person says
  so). Existing projects keep the value they have.
* `notificationtype` gains `project` (a day recorded above the legal limit).
* `overtime_sheets` / `overtime_sheet_lines`: the per-day overtime calculation
  that must be approved before it is added to an invoice. Replaces the TT1
  draft-quote flow; `time_entries.quote_id` stays, so overtime already put on
  a quote is not offered again.

Revision ID: 0065_overtime_sheet
Revises: 0064_project_finance_access
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0065_overtime_sheet"
down_revision: Union[str, Sequence[str], None] = "0064_project_finance_access"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)
_JSONB = sa.dialects.postgresql.JSONB()


def upgrade() -> None:
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'project'")
    op.alter_column("projects", "overtime_factor", server_default="1.00")
    op.add_column("projects", sa.Column("time_tracking", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.create_table(
        "overtime_sheets",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("stop_id", _UUID, sa.ForeignKey("project_stops.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("rules", _JSONB, nullable=False, server_default="{}"),
        sa.Column("base_minutes", sa.Integer(), nullable=False),
        sa.Column("agreed_factor", sa.Numeric(5, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("approved_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invoice_id", _UUID, sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("invoiced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'approved')", name="ck_overtime_sheets_status"),
    )
    op.create_index("ix_overtime_sheets_company_id", "overtime_sheets", ["company_id"])
    op.create_index("ix_overtime_sheets_company_project", "overtime_sheets", ["company_id", "project_id"])
    op.create_index("ix_overtime_sheets_invoice", "overtime_sheets", ["invoice_id"])
    op.create_table(
        "overtime_sheet_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sheet_id", _UUID, sa.ForeignKey("overtime_sheets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("time_entry_id", _UUID, sa.ForeignKey("time_entries.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("assignment_id", _UUID, sa.ForeignKey("crew_assignments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("person_name", sa.String(255), nullable=False),
        sa.Column("role_name", sa.String(255), nullable=True),
        sa.Column("worked_minutes", sa.Integer(), nullable=False),
        sa.Column("overtime_minutes", sa.Integer(), nullable=False),
        sa.Column("day_kind", sa.String(10), nullable=False),
        sa.Column("surcharge_percent", sa.Numeric(7, 2), nullable=False),
        sa.Column("hourly_rate", sa.Numeric(18, 2), nullable=True),
        sa.Column("rate_source", sa.String(8), nullable=True),
        sa.Column("included", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("over_limit", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.UniqueConstraint("time_entry_id", name="uq_overtime_sheet_lines_entry"),
        sa.CheckConstraint("overtime_minutes > 0", name="ck_overtime_sheet_lines_minutes"),
    )
    op.create_index("ix_overtime_sheet_lines_company_id", "overtime_sheet_lines", ["company_id"])
    op.create_index("ix_overtime_sheet_lines_sheet", "overtime_sheet_lines", ["sheet_id"])


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(sa.text("SELECT count(*) FROM overtime_sheets")).scalar()
    if used:
        raise RuntimeError(
            f"{used} overtime sheet(s) exist. Downgrading would drop them; export them or restore from a backup first."
        )
    op.drop_index("ix_overtime_sheet_lines_sheet", table_name="overtime_sheet_lines")
    op.drop_index("ix_overtime_sheet_lines_company_id", table_name="overtime_sheet_lines")
    op.drop_table("overtime_sheet_lines")
    op.drop_index("ix_overtime_sheets_invoice", table_name="overtime_sheets")
    op.drop_index("ix_overtime_sheets_company_project", table_name="overtime_sheets")
    op.drop_index("ix_overtime_sheets_company_id", table_name="overtime_sheets")
    op.drop_table("overtime_sheets")
    op.drop_column("projects", "time_tracking")
    op.alter_column("projects", "overtime_factor", server_default="1.50")
    op.execute("UPDATE notifications SET type = 'account' WHERE type = 'project'")
    op.execute("ALTER TYPE notificationtype RENAME TO notificationtype_prj")
    op.execute("CREATE TYPE notificationtype AS ENUM ('account', 'team', 'document', 'catalog')")
    op.execute(
        "ALTER TABLE notifications ALTER COLUMN type TYPE notificationtype "
        "USING type::text::notificationtype"
    )
    op.execute("DROP TYPE notificationtype_prj")
