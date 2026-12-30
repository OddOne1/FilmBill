"""Document reminders: 60, 30, 14 and 7 days before, and once after (V4a, D365).

Mathias, 2026-12-29: "60, 30, 14 and 7 days and once after". The first build
had guessed 60, 30, 7 and the day itself, and wrote that guess into every
company's `vault_kinds` rows when they were first seeded. New companies get the
new default from the code. This moves the rows that still hold *exactly* the old
guess; a kind whose days a person has changed is not touched, because that
choice is theirs.

**Down** puts the old guess back on the rows that hold exactly the new default.
Nothing is created or dropped.

Revision ID: 0101_vault_reminder_days
Revises: 0100_receipts_paid_back
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0101_vault_reminder_days"
down_revision: Union[str, Sequence[str], None] = "0100_receipts_paid_back"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE vault_kinds SET reminder_days = ARRAY[60,30,14,7] WHERE reminder_days = ARRAY[60,30,7,0]")


def downgrade() -> None:
    op.execute("UPDATE vault_kinds SET reminder_days = ARRAY[60,30,7,0] WHERE reminder_days = ARRAY[60,30,14,7]")
