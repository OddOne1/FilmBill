"""A company's standard document kinds are seeded once (D386).

Until now a company with no `vault_kinds` rows was treated as a company that had
never looked, and the ten standard kinds were written again. Deleting kinds, the
standard ones too, would then bring them back the moment a company deleted the
last one. `vault_kind_seeds` records that the seeding happened, one row per
company. Every company that already has kinds is marked; a company that has none
yet is seeded, and marked, on its first look as before.

**Down** drops the table. Nothing else changes.

Revision ID: 0110_vault_kind_seeds
Revises: 0109_drop_short_engagement
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0110_vault_kind_seeds"
down_revision: Union[str, Sequence[str], None] = "0109_drop_short_engagement"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "vault_kind_seeds",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seeded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("company_id", name="uq_vault_kind_seeds_company"),
    )
    op.create_index("ix_vault_kind_seeds_company_id", "vault_kind_seeds", ["company_id"])
    op.execute(
        "INSERT INTO vault_kind_seeds (id, company_id) SELECT gen_random_uuid(), company_id FROM vault_kinds GROUP BY company_id"
    )


def downgrade() -> None:
    op.drop_index("ix_vault_kind_seeds_company_id", table_name="vault_kind_seeds")
    op.drop_table("vault_kind_seeds")
