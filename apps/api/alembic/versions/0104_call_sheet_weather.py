"""Weather on call sheets (C2).

`call_sheets.weather`: the forecast last fetched for the sheet. `weather_settings`
on `call_sheets` and `projects`: what the weather block shows (NULL = inherit).

Revision ID: 0104_call_sheet_weather
Revises: 0103_external_busy
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0104_call_sheet_weather"
down_revision: Union[str, Sequence[str], None] = "0103_external_busy"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("call_sheets", sa.Column("weather", postgresql.JSONB(), nullable=True))
    op.add_column("call_sheets", sa.Column("weather_settings", postgresql.JSONB(), nullable=True))
    op.add_column("projects", sa.Column("weather_settings", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("projects", "weather_settings")
    op.drop_column("call_sheets", "weather_settings")
    op.drop_column("call_sheets", "weather")
