"""Time tracker (TT1): `time_entries` and the project's working-hours settings.

* `time_entries`: one person's start and end on one day of one crew
  assignment. Working material of the project; the stop is derived through
  the assignment's strip. `quote_id` / `quoted_overtime_minutes` remember how
  much overtime was already offered in a draft quote.
* `projects.base_hours` (default 10), `overtime_all_in` (default false),
  `default_break_minutes` (default 0) and `overtime_factor` (default 1.50).
  Existing projects get the defaults; nothing else changes.

Revision ID: 0059_time_tracker
Revises: 0058_billing_item_stop
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0059_time_tracker"
down_revision: Union[str, Sequence[str], None] = "0058_billing_item_stop"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("projects", sa.Column("base_hours", sa.Numeric(5, 2), nullable=False, server_default="10"))
    op.add_column("projects", sa.Column("overtime_all_in", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("projects", sa.Column("default_break_minutes", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("projects", sa.Column("overtime_factor", sa.Numeric(5, 2), nullable=False, server_default="1.50"))

    op.create_table(
        "time_entries",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("assignment_id", _UUID, sa.ForeignKey("crew_assignments.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("break_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worked_minutes", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("quote_id", _UUID, sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quoted_overtime_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("assignment_id", "work_date", name="uq_time_entries_assignment_date"),
        sa.CheckConstraint("break_minutes >= 0", name="ck_time_entries_break"),
        sa.CheckConstraint("worked_minutes > 0 AND worked_minutes <= 1440", name="ck_time_entries_worked"),
        sa.CheckConstraint("quoted_overtime_minutes >= 0", name="ck_time_entries_quoted"),
    )
    op.create_index("ix_time_entries_company_id", "time_entries", ["company_id"])
    op.create_index("ix_time_entries_company_project_date", "time_entries", ["company_id", "project_id", "work_date"])
    op.create_index("ix_time_entries_quote", "time_entries", ["quote_id"])


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(sa.text("SELECT count(*) FROM time_entries")).scalar()
    if used:
        raise RuntimeError(
            f"{used} time entr(y/ies) exist. Downgrading would drop the recorded hours; "
            "export them or restore from a backup first."
        )
    op.drop_index("ix_time_entries_quote", table_name="time_entries")
    op.drop_index("ix_time_entries_company_project_date", table_name="time_entries")
    op.drop_index("ix_time_entries_company_id", table_name="time_entries")
    op.drop_table("time_entries")
    for column in ("overtime_factor", "default_break_minutes", "overtime_all_in", "base_hours"):
        op.drop_column("projects", column)
