"""A person's form of address, for the greeting on letters (DD2).

Revision ID: 0076_party_salutation
Revises: 0075_document_text_templates
"""

from alembic import op
import sqlalchemy as sa

revision = "0076_party_salutation"
down_revision = "0075_document_text_templates"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("parties", sa.Column("salutation", sa.String(16), nullable=True))
    op.create_check_constraint(
        "ck_parties_salutation",
        "parties",
        "salutation IS NULL OR (type = 'person' AND salutation IN ('mr', 'ms', 'neutral'))",
    )


def downgrade() -> None:
    op.drop_constraint("ck_parties_salutation", "parties", type_="check")
    op.drop_column("parties", "salutation")
