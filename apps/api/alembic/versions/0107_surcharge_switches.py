"""Overtime sheet: night, Saturday, Sunday and holiday surcharges, switchable per project.

`projects.charge_night` / `charge_weekend` (on, except on all-in projects), and
on a sheet line what it charges (`kind`) and whether the person is a short
engagement (`exception`). Existing lines are all overtime.

Revision ID: 0107_surcharge_switches
Revises: 0106_company_map_provider
"""

from alembic import op
import sqlalchemy as sa

revision = "0107_surcharge_switches"
down_revision = "0106_company_map_provider"
branch_labels = None
depends_on = None

LINES = "overtime_sheet_lines"


def upgrade() -> None:
    for column in ("charge_night", "charge_weekend"):
        op.add_column("projects", sa.Column(column, sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.execute("UPDATE projects SET charge_night = false, charge_weekend = false WHERE overtime_all_in")
    op.add_column(LINES, sa.Column("kind", sa.String(10), nullable=False, server_default="overtime"))
    op.add_column(LINES, sa.Column("exception", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.create_unique_constraint("uq_overtime_sheet_lines_entry_kind", LINES, ["time_entry_id", "kind", "surcharge_percent"])
    op.drop_constraint("uq_overtime_sheet_lines_entry_surcharge", LINES, type_="unique")


def downgrade() -> None:
    # Refused by the database while a day has two lines at one percentage: discard those draft sheets first.
    op.create_unique_constraint("uq_overtime_sheet_lines_entry_surcharge", LINES, ["time_entry_id", "surcharge_percent"])
    op.drop_constraint("uq_overtime_sheet_lines_entry_kind", LINES, type_="unique")
    op.drop_column(LINES, "exception")
    op.drop_column(LINES, "kind")
    op.drop_column("projects", "charge_weekend")
    op.drop_column("projects", "charge_night")
