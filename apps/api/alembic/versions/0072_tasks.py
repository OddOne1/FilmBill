"""Tasks of a project and the daily task reminder (N2).

* `project_tasks`: one creator, one owner, at most one due date; open or done.
* `task_digest_log`: one row per person, company, slot and local day, so the
  daily reminder is sent once.
* `companies.task_reminder_time` (default 07:00) and `task_reminder_lead_days`
  (default 1): the company's reminder; its time zone is `companies.timezone`.
* `projects.task_reminder_time` / `task_reminder_timezone` /
  `task_reminder_lead_days`: optional overrides, NULL = the company's.

**Down** refuses while tasks exist (they would be lost).

Revision ID: 0072_tasks
Revises: 0070_purchase_orders
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0072_tasks"
down_revision: Union[str, Sequence[str], None] = "0071_purchase_order_vat"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def _user(name: str):
    return sa.Column(name, _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    op.add_column("companies", sa.Column("task_reminder_time", sa.Time(), nullable=False, server_default="07:00"))
    op.add_column("companies", sa.Column("task_reminder_lead_days", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("projects", sa.Column("task_reminder_time", sa.Time(), nullable=True))
    op.add_column("projects", sa.Column("task_reminder_timezone", sa.String(64), nullable=True))
    op.add_column("projects", sa.Column("task_reminder_lead_days", sa.Integer(), nullable=True))
    op.create_table(
        "project_tasks",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("stop_id", _UUID, sa.ForeignKey("project_stops.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        _user("owner_id"),
        _user("created_by_id"),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(8), nullable=False, server_default="open"),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        _user("done_by_id"),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
        _user("assigned_by_id"),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=True),
        _user("changed_by_id"),
        sa.Column("changed_kind", sa.String(8), nullable=True),
        sa.Column("starter_key", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('open', 'done')", name="ck_project_tasks_status"),
    )
    op.create_index("ix_project_tasks_company_id", "project_tasks", ["company_id"])
    op.create_index("ix_project_tasks_company_project", "project_tasks", ["company_id", "project_id"])
    op.create_index("ix_project_tasks_owner_open", "project_tasks", ["owner_id", "status"])
    op.create_table(
        "task_digest_log",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("slot", sa.String(96), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("user_id", "company_id", "slot", "local_date", name="uq_task_digest_log_slot_day"),
    )
    op.create_index("ix_task_digest_log_company_id", "task_digest_log", ["company_id"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM project_tasks LIMIT 1")).first():
        raise RuntimeError("Tasks exist; downgrading would delete them. Remove them first if you really want this.")
    op.drop_table("task_digest_log")
    op.drop_table("project_tasks")
    for column in ("task_reminder_lead_days", "task_reminder_timezone", "task_reminder_time"):
        op.drop_column("projects", column)
    op.drop_column("companies", "task_reminder_lead_days")
    op.drop_column("companies", "task_reminder_time")
