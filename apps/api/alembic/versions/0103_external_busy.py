"""Calendar sync, busy times in (CAL3): when a person is busy in their own calendar.

`external_busy`: days only (no titles), replaced wholesale each time a calendar is read.
`calendar_connections`: the three switches (read it at all, all-day counts, tentative counts)
and when it was last read. Calendars connected before this stay unread (`use_for_busy` false).

Revision ID: 0103_external_busy
Revises: 0102_calendar_labels
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0103_external_busy"
down_revision: Union[str, Sequence[str], None] = "0102_calendar_labels"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("calendar_connections", sa.Column("use_for_busy", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("calendar_connections", sa.Column("all_day_busy", sa.Boolean(), nullable=False, server_default="true"))
    op.add_column("calendar_connections", sa.Column("tentative_busy", sa.Boolean(), nullable=False, server_default="true"))
    op.add_column("calendar_connections", sa.Column("busy_synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("calendar_connections", sa.Column("busy_error", sa.String(500), nullable=True))
    op.create_table(
        "external_busy",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("connection_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("calendar_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("all_day", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("tentative", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.create_index("ix_external_busy_company_id", "external_busy", ["company_id"])
    op.create_index("ix_external_busy_connection_id", "external_busy", ["connection_id"])


def downgrade() -> None:
    op.drop_index("ix_external_busy_connection_id", table_name="external_busy")
    op.drop_index("ix_external_busy_company_id", table_name="external_busy")
    op.drop_table("external_busy")
    for column in ("busy_error", "busy_synced_at", "tentative_busy", "all_day_busy", "use_for_busy"):
        op.drop_column("calendar_connections", column)
