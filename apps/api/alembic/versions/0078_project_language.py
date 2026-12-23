"""A project's main language (DD2).

Revision ID: 0078_project_language
Revises: 0077_party_salutation
"""

from alembic import op
import sqlalchemy as sa

revision = "0078_project_language"
down_revision = "0077_party_salutation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("language", sa.String(2), nullable=True))
    op.create_check_constraint("ck_projects_language", "projects", "language IS NULL OR language IN ('de', 'en')")


def downgrade() -> None:
    op.drop_constraint("ck_projects_language", "projects", type_="check")
    op.drop_column("projects", "language")
