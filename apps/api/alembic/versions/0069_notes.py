"""Notes and @mentions on a project, a stop or a day (N1).

* `project_notes`: a plain-text message on a project, a stop or a day (never
  both a stop and a day), one level of replies, soft delete, an optional
  "management only" flag.
* `note_mentions`: who was told about which note, once.
* `notificationtype` gains `note` (a mention) and `task` (used by the task
  list that follows).

**Down** refuses while notes exist (they would be lost), turns `note` and
`task` notifications into `account` ones and rebuilds the enum.

Revision ID: 0069_notes
Revises: 0068_call_sheet_approvals
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0069_notes"
down_revision: Union[str, Sequence[str], None] = "0068_call_sheet_approvals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'note'")
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'task'")
    op.create_table(
        "project_notes",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("stop_id", _UUID, sa.ForeignKey("project_stops.id", ondelete="SET NULL"), nullable=True),
        sa.Column("day_id", _UUID, sa.ForeignKey("project_days.id", ondelete="SET NULL"), nullable=True),
        sa.Column("day_date", sa.Date(), nullable=True),
        sa.Column("parent_id", _UUID, sa.ForeignKey("project_notes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("author_id", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("management_only", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("stop_id IS NULL OR day_id IS NULL", name="ck_project_notes_one_scope"),
    )
    op.create_index("ix_project_notes_company_id", "project_notes", ["company_id"])
    op.create_index("ix_project_notes_company_project_created", "project_notes", ["company_id", "project_id", "created_at"])
    op.create_index("ix_project_notes_parent", "project_notes", ["parent_id"])
    op.create_table(
        "note_mentions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("note_id", _UUID, sa.ForeignKey("project_notes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notified_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("note_id", "user_id", name="uq_note_mentions_note_user"),
    )
    op.create_index("ix_note_mentions_company_id", "note_mentions", ["company_id"])


def downgrade() -> None:
    bind = op.get_bind()
    used = bind.execute(sa.text("SELECT count(*) FROM project_notes")).scalar()
    if used:
        raise RuntimeError(
            f"{used} note(s) exist. Downgrading would drop them; export them or restore from a backup first."
        )
    op.drop_index("ix_note_mentions_company_id", table_name="note_mentions")
    op.drop_table("note_mentions")
    op.drop_index("ix_project_notes_parent", table_name="project_notes")
    op.drop_index("ix_project_notes_company_project_created", table_name="project_notes")
    op.drop_index("ix_project_notes_company_id", table_name="project_notes")
    op.drop_table("project_notes")
    op.execute("UPDATE notifications SET type = 'account' WHERE type IN ('note', 'task')")
    op.execute("ALTER TYPE notificationtype RENAME TO notificationtype_nt")
    op.execute("CREATE TYPE notificationtype AS ENUM ('account', 'team', 'document', 'catalog', 'project', 'crew')")
    op.execute(
        "ALTER TABLE notifications ALTER COLUMN type TYPE notificationtype "
        "USING type::text::notificationtype"
    )
    op.execute("DROP TYPE notificationtype_nt")
