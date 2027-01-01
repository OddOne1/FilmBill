"""Call sheets link to both maps by default (D382).

`companies.map_provider` also takes `both`, the new default. A company on
`google` moves to it, unless its audit log shows that somebody changed the
setting: that was a choice and stays.

Revision ID: 0108_map_provider_both
Revises: 0107_surcharge_switches
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0108_map_provider_both"
down_revision: Union[str, Sequence[str], None] = "0107_surcharge_switches"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _allow(values: str) -> None:
    op.drop_constraint("ck_companies_map_provider", "companies", type_="check")
    op.create_check_constraint("ck_companies_map_provider", "companies", f"map_provider IN ({values})")


def upgrade() -> None:
    _allow("'both', 'google', 'osm'")
    op.alter_column("companies", "map_provider", server_default="both")
    op.execute(
        """
        UPDATE companies SET map_provider = 'both'
        WHERE map_provider = 'google' AND NOT EXISTS (
            SELECT 1 FROM audit_events e
            WHERE e.company_id = companies.id AND e.entity_type = 'companies'
              AND jsonb_exists(e.changes::jsonb, 'map_provider')
        )
        """
    )


def downgrade() -> None:
    op.execute("UPDATE companies SET map_provider = 'google' WHERE map_provider = 'both'")
    op.alter_column("companies", "map_provider", server_default="google")
    _allow("'google', 'osm'")
