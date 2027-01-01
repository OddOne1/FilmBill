"""Which map a company's call sheets link to (D375).

`companies.map_provider`: `google` (the default) or `osm`.

Revision ID: 0106_company_map_provider
Revises: 0105_overtime_line_surcharge
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0106_company_map_provider"
down_revision: Union[str, Sequence[str], None] = "0105_overtime_line_surcharge"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "companies", sa.Column("map_provider", sa.String(length=8), nullable=False, server_default="google")
    )
    op.create_check_constraint("ck_companies_map_provider", "companies", "map_provider IN ('google', 'osm')")


def downgrade() -> None:
    op.drop_constraint("ck_companies_map_provider", "companies", type_="check")
    op.drop_column("companies", "map_provider")
