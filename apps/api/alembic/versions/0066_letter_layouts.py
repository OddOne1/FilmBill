"""Letter mode (DD1): `document_layout_assignments`, `document_versions.layout_snapshot`.

* `document_layout_assignments`: which letter layout a company prints a
  document type in, per language (NULL = any language). No row = the built-in
  default layout, which prints the page the fixed quote template always did.
* `document_versions.layout_snapshot`: the layout and theme a finalized
  quote, invoice or credit note was printed with (hard rule 4). NULL for
  everything finalized before this migration.

Revision ID: 0066_letter_layouts
Revises: 0065_overtime_sheet
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0066_letter_layouts"
down_revision: Union[str, Sequence[str], None] = "0065_overtime_sheet"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "document_layout_assignments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doc_type", sa.String(32), nullable=False),
        sa.Column("language", sa.String(8), nullable=True),
        sa.Column("layout_id", _UUID, sa.ForeignKey("document_layouts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("doc_type IN ('quote', 'invoice', 'credit_note')", name="ck_document_layout_assignments_type"),
    )
    op.create_index("ix_document_layout_assignments_company_id", "document_layout_assignments", ["company_id"])
    op.create_index("ix_document_layout_assignments_layout", "document_layout_assignments", ["layout_id"])
    op.create_index(
        "uq_document_layout_assignments_active",
        "document_layout_assignments",
        ["company_id", "doc_type", sa.text("coalesce(language, '')")],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.add_column("document_versions", sa.Column("layout_snapshot", sa.dialects.postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("document_versions", "layout_snapshot")
    op.drop_table("document_layout_assignments")
