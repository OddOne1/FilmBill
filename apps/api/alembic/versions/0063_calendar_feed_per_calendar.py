"""One feed address per calendar (COMP2).

`calendar_feed_tokens` held one address per person and company. It now holds one per person, company and calendar:
`choice` (every existing row: the address that follows the person's own choices) and the dashboard's calendars.

Revision ID: 0063_calendar_feed_per_calendar
Revises: 0062_catalog_notifications
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0063_calendar_feed_per_calendar"
down_revision: Union[str, Sequence[str], None] = "0062_catalog_notifications"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "calendar_feed_tokens",
        sa.Column("calendar", sa.String(16), server_default="choice", nullable=False),
    )
    op.drop_constraint("uq_calendar_feed_tokens_user_company", "calendar_feed_tokens", type_="unique")
    op.create_unique_constraint(
        "uq_calendar_feed_tokens_user_company_calendar", "calendar_feed_tokens", ["user_id", "company_id", "calendar"]
    )
    op.create_check_constraint(
        "ck_calendar_feed_tokens_calendar",
        "calendar_feed_tokens",
        "calendar IN ('choice', 'company', 'projects', 'people', 'equipment', 'mine')",
    )


def downgrade() -> None:
    # Only the address that follows the person's choices can survive: the
    # others would break the old one-per-person rule.
    op.execute("DELETE FROM calendar_feed_tokens WHERE calendar <> 'choice'")
    op.drop_constraint("ck_calendar_feed_tokens_calendar", "calendar_feed_tokens", type_="check")
    op.drop_constraint("uq_calendar_feed_tokens_user_company_calendar", "calendar_feed_tokens", type_="unique")
    op.create_unique_constraint("uq_calendar_feed_tokens_user_company", "calendar_feed_tokens", ["user_id", "company_id"])
    op.drop_column("calendar_feed_tokens", "calendar")
