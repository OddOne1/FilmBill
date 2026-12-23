"""Several text templates per box and language, one of them the main one (DD2).

`document_texts` held one text per company, document type, language and box.
It now holds named templates; the one marked main is what a new document
starts with. Every existing text becomes the main one, called "Standard", so
new documents start as before.

Revision ID: 0075_document_text_templates
Revises: 0074_document_note_texts
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0075_document_text_templates"
down_revision: Union[str, Sequence[str], None] = "0074_document_note_texts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_KEY = ["company_id", "document_type", "language", "kind"]


def upgrade() -> None:
    op.add_column("document_texts", sa.Column("name", sa.String(80), nullable=False, server_default="Standard"))
    op.add_column("document_texts", sa.Column("is_main", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE document_texts SET is_main = true")
    op.drop_constraint("uq_document_texts_key", "document_texts", type_="unique")
    op.create_unique_constraint("uq_document_texts_name", "document_texts", [*_KEY, "name"])
    op.create_index("uq_document_texts_main", "document_texts", _KEY, unique=True, postgresql_where=sa.text("is_main"))


def downgrade() -> None:
    op.execute("DELETE FROM document_texts WHERE NOT is_main")
    op.drop_index("uq_document_texts_main", table_name="document_texts")
    op.drop_constraint("uq_document_texts_name", "document_texts", type_="unique")
    op.create_unique_constraint("uq_document_texts_key", "document_texts", _KEY)
    op.drop_column("document_texts", "is_main")
    op.drop_column("document_texts", "name")
