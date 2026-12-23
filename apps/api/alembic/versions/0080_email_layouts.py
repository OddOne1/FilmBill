"""Email layouts (DD4): a third layout kind and the mails that use one.

Revision ID: 0080_email_layouts
Revises: 0079_document_head_style
"""

from alembic import op

revision = "0080_email_layouts"
down_revision = "0079_document_head_style"
branch_labels = None
depends_on = None

_KIND = "ck_document_layouts_kind"
_TYPE = "ck_document_layout_assignments_type"


def upgrade() -> None:
    op.drop_constraint(_KIND, "document_layouts", type_="check")
    op.create_check_constraint(_KIND, "document_layouts", "kind IN ('sheet', 'letter', 'email')")
    op.drop_constraint(_TYPE, "document_layout_assignments", type_="check")
    op.create_check_constraint(
        _TYPE, "document_layout_assignments",
        "doc_type IN ('quote', 'invoice', 'credit_note', 'email_quote', 'email_invoice', 'email_credit_note')",
    )


def downgrade() -> None:
    # The older schema cannot hold email layouts; they are removed with it.
    op.execute("DELETE FROM document_layout_assignments WHERE doc_type LIKE 'email\\_%'")
    op.execute("DELETE FROM document_layouts WHERE kind = 'email'")
    op.drop_constraint(_TYPE, "document_layout_assignments", type_="check")
    op.create_check_constraint(_TYPE, "document_layout_assignments", "doc_type IN ('quote', 'invoice', 'credit_note')")
    op.drop_constraint(_KIND, "document_layouts", type_="check")
    op.create_check_constraint(_KIND, "document_layouts", "kind IN ('sheet', 'letter')")
