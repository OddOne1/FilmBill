"""Calendar sync, first step (CAL1): what goes into a person's calendar, and the feed's secret address.

* `calendar_sync_prefs`: a person's global choice of categories (no row = everything their role allows).
* `calendar_project_overrides`: per person and project, `none` or `only` these categories.
  Removed with the project (`CASCADE`).
* `calendar_feed_tokens`: one per person and company; only the SHA-256 of the token is stored.

Revision ID: 0060_calendar_sync
Revises: 0059_time_tracker
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0060_calendar_sync"
down_revision: Union[str, Sequence[str], None] = "0059_time_tracker"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)
_JSONB = sa.dialects.postgresql.JSONB()


def upgrade() -> None:
    op.create_table(
        "calendar_sync_prefs",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("categories", _JSONB, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "company_id", name="uq_calendar_sync_prefs_user_company"),
    )
    op.create_index("ix_calendar_sync_prefs_company_id", "calendar_sync_prefs", ["company_id"])
    op.create_index("ix_calendar_sync_prefs_user_id", "calendar_sync_prefs", ["user_id"])

    op.create_table(
        "calendar_project_overrides",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("categories", _JSONB, nullable=False, server_default="[]"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "project_id", name="uq_calendar_project_overrides_user_project"),
        sa.CheckConstraint("mode IN ('none', 'only')", name="ck_calendar_project_overrides_mode"),
    )
    op.create_index("ix_calendar_project_overrides_company_id", "calendar_project_overrides", ["company_id"])
    op.create_index("ix_calendar_project_overrides_user_id", "calendar_project_overrides", ["user_id"])
    op.create_index("ix_calendar_project_overrides_project_id", "calendar_project_overrides", ["project_id"])

    op.create_table(
        "calendar_feed_tokens",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("language", sa.String(8), nullable=False, server_default="en"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "company_id", name="uq_calendar_feed_tokens_user_company"),
        sa.UniqueConstraint("token_hash", name="uq_calendar_feed_tokens_token_hash"),
    )
    op.create_index("ix_calendar_feed_tokens_company_id", "calendar_feed_tokens", ["company_id"])
    op.create_index("ix_calendar_feed_tokens_user_id", "calendar_feed_tokens", ["user_id"])


def downgrade() -> None:
    # Choices and addresses only; nothing business-related is lost.
    for table in ("calendar_feed_tokens", "calendar_project_overrides", "calendar_sync_prefs"):
        op.drop_table(table)
