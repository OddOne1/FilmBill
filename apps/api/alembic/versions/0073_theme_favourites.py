"""A favourite theme per document type (DD2): `document_theme_favourites`.

No row = the company's default theme, so nothing changes for anyone until a
favourite is chosen.

Revision ID: 0073_theme_favourites
Revises: 0072_tasks
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0073_theme_favourites"
down_revision: Union[str, Sequence[str], None] = "0072_tasks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "document_theme_favourites",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doc_type", sa.String(32), nullable=False),
        sa.Column("theme_id", _UUID, sa.ForeignKey("document_themes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "doc_type IN ('quote', 'invoice', 'credit_note', 'call_sheet')",
            name="ck_document_theme_favourites_type",
        ),
    )
    op.create_index("ix_document_theme_favourites_company_id", "document_theme_favourites", ["company_id"])
    op.create_index("ix_document_theme_favourites_theme", "document_theme_favourites", ["theme_id"])
    op.create_index(
        "uq_document_theme_favourites_active",
        "document_theme_favourites",
        ["company_id", "doc_type"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )


def downgrade() -> None:
    op.drop_table("document_theme_favourites")
