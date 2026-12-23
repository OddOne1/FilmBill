"""A preset text under the legal notes and one for an own text block (DD2).

Two new kinds of document text, `notes` and `extra`, and the two columns a
document keeps its own copy in. Existing documents have neither, so they print
as before.

Revision ID: 0074_document_note_texts
Revises: 0073_theme_favourites
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0074_document_note_texts"
down_revision: Union[str, Sequence[str], None] = "0073_theme_favourites"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _kinds(*names: str) -> str:
    return "kind IN (%s)" % ", ".join(f"'{name}'" for name in names)


def upgrade() -> None:
    op.add_column("documents", sa.Column("notes_text", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("extra_text", sa.Text(), nullable=True))
    op.drop_constraint("ck_document_texts_kind", "document_texts", type_="check")
    op.create_check_constraint(
        "ck_document_texts_kind",
        "document_texts",
        _kinds("intro", "closing", "notes", "extra", "email_subject", "email_body"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM document_texts WHERE kind IN ('notes', 'extra')")
    op.drop_constraint("ck_document_texts_kind", "document_texts", type_="check")
    op.create_check_constraint(
        "ck_document_texts_kind", "document_texts", _kinds("intro", "closing", "email_subject", "email_body")
    )
    op.drop_column("documents", "extra_text")
    op.drop_column("documents", "notes_text")
