"""Stops of a project: `project_stops` and `stop_id` (multi-stop projects, slice 1).

* `project_stops`: one stop (a city, a production week, an episode) of a
  project. Never deleted; `is_active = false` retires it. Dates are derived
  from the stop's strips and are not stored.
* `stop_id`, nullable, RESTRICT, on `project_blocks`, `budgets` and
  `documents`: NULL means "project level", which is what every existing row
  keeps. Nothing is backfilled; a project with no stops behaves as before.
* `projects.stop_label` and `stop_label_plural`: the word a project uses for
  its stops ("Stop", "Episode", "Drehblock" ...). NULL means the app default.

This revision also merges the heads main had after the dunning and dashboard
slices both took number 0050 and recurring invoices followed dunning (all three
branch from 0049 or 0050_dunning).

Revision ID: 0052_project_stops
Revises: 0051_recurring_invoices, 0050_user_dashboards
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0052_project_stops"
down_revision: Union[str, Sequence[str], None] = ("0051_recurring_invoices", "0050_user_dashboards")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)
_LINKED = ("project_blocks", "budgets", "documents")


def upgrade() -> None:
    op.create_table(
        "project_stops",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="planning"),
        sa.Column("client_party_id", _UUID, sa.ForeignKey("parties.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('planning', 'confirmed', 'done', 'cancelled')", name="ck_project_stops_status"
        ),
    )
    op.create_index("ix_project_stops_company_id", "project_stops", ["company_id"])
    op.create_index("ix_project_stops_company_project", "project_stops", ["company_id", "project_id"])
    op.create_index("ix_project_stops_client", "project_stops", ["client_party_id"])

    for table in _LINKED:
        op.add_column(
            table,
            sa.Column("stop_id", _UUID, sa.ForeignKey("project_stops.id", ondelete="RESTRICT"), nullable=True),
        )
    op.create_index("ix_project_blocks_stop", "project_blocks", ["stop_id"])
    op.create_index("ix_budgets_stop", "budgets", ["stop_id"])
    op.create_index("ix_documents_stop", "documents", ["stop_id"])

    op.add_column("projects", sa.Column("stop_label", sa.String(40), nullable=True))
    op.add_column("projects", sa.Column("stop_label_plural", sa.String(40), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(sa.text("SELECT count(*) FROM project_stops")).scalar()
    if used:
        raise RuntimeError(
            f"{used} stop(s) exist. Downgrading would drop them and the links to them; "
            "move everything back to project level and retire the stops first, or restore from a backup."
        )
    op.drop_column("projects", "stop_label_plural")
    op.drop_column("projects", "stop_label")
    op.drop_index("ix_documents_stop", table_name="documents")
    op.drop_index("ix_budgets_stop", table_name="budgets")
    op.drop_index("ix_project_blocks_stop", table_name="project_blocks")
    for table in _LINKED:
        op.drop_column(table, "stop_id")
    op.drop_index("ix_project_stops_client", table_name="project_stops")
    op.drop_index("ix_project_stops_company_project", table_name="project_stops")
    op.drop_index("ix_project_stops_company_id", table_name="project_stops")
    op.drop_table("project_stops")
