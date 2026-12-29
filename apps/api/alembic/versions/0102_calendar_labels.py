"""Calendar sync, connect a CalDAV calendar (CAL2b): the calendar's own name.

`calendar_connections.label`: the name the calendar has on its server, so a person who connected two
calendars of one account can tell them apart.

Revision ID: 0102_calendar_labels
Revises: 0101_vault_reminder_days
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0102_calendar_labels"
down_revision: Union[str, Sequence[str], None] = "0101_vault_reminder_days"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("calendar_connections", sa.Column("label", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("calendar_connections", "label")
