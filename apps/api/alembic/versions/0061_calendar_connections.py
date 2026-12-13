"""Calendar sync, real-time push (CAL2): connected calendars and what was written to them.

* `calendar_connections`: one per person, company and calendar; the secret (a Google refresh
  token or a CalDAV app password) is stored encrypted.
* `calendar_event_links`: one per entry written to a connection, so later runs update or delete it.

Revision ID: 0061_calendar_connections
Revises: 0060_calendar_sync
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0061_calendar_connections"
down_revision: Union[str, Sequence[str], None] = "0060_calendar_sync"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "calendar_connections",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("account", sa.String(320), nullable=False),
        sa.Column("calendar_url", sa.String(1024), nullable=False),
        sa.Column("secret_enc", sa.Text, nullable=False),
        sa.Column("language", sa.String(8), server_default="en", nullable=False),
        sa.Column("status", sa.String(16), server_default="active", nullable=False),
        sa.Column("last_error", sa.String(500), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "company_id", "calendar_url", name="uq_calendar_connections_user_company_url"),
        sa.CheckConstraint("provider IN ('google', 'caldav')", name="ck_calendar_connections_provider"),
        sa.CheckConstraint("status IN ('active', 'needs_reconnect', 'error')", name="ck_calendar_connections_status"),
    )
    op.create_index("ix_calendar_connections_company_id", "calendar_connections", ["company_id"])
    op.create_index("ix_calendar_connections_user_id", "calendar_connections", ["user_id"])

    op.create_table(
        "calendar_event_links",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "connection_id", _UUID, sa.ForeignKey("calendar_connections.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("uid", sa.String(255), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("ends_on", sa.Date, nullable=False),
        sa.Column("pushed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("connection_id", "uid", name="uq_calendar_event_links_connection_uid"),
    )
    op.create_index("ix_calendar_event_links_connection_id", "calendar_event_links", ["connection_id"])


def downgrade() -> None:
    op.drop_table("calendar_event_links")
    op.drop_table("calendar_connections")
