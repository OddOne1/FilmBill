"""Overtime sheet: one line per day and surcharge (film agreement steps, night).

A day's overtime can take +50 % for its first hours and +100 % after that, so
the one-line-per-time-entry constraint becomes one per time entry and surcharge.
Existing sheets keep their lines and figures.

Revision ID: 0105_overtime_line_surcharge
Revises: 0104_call_sheet_weather
"""

from alembic import op

revision = "0105_overtime_line_surcharge"
down_revision = "0104_call_sheet_weather"
branch_labels = None
depends_on = None

TABLE = "overtime_sheet_lines"


def upgrade() -> None:
    op.create_unique_constraint("uq_overtime_sheet_lines_entry_surcharge", TABLE, ["time_entry_id", "surcharge_percent"])
    op.drop_constraint("uq_overtime_sheet_lines_entry", TABLE, type_="unique")


def downgrade() -> None:
    # Refused by the database while a day has two lines: discard those draft sheets first.
    op.create_unique_constraint("uq_overtime_sheet_lines_entry", TABLE, ["time_entry_id"])
    op.drop_constraint("uq_overtime_sheet_lines_entry_surcharge", TABLE, type_="unique")
