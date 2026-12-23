"""An email layout can be chosen for payment reminders (DD4b).

Revision ID: 0081_email_reminder_layouts
Revises: 0080_email_layouts
"""

from alembic import op

revision = "0081_email_reminder_layouts"
down_revision = "0080_email_layouts"
branch_labels = None
depends_on = None

_TYPE = "ck_document_layout_assignments_type"
_BEFORE = "doc_type IN ('quote', 'invoice', 'credit_note', 'email_quote', 'email_invoice', 'email_credit_note')"
_AFTER = (
    "doc_type IN ('quote', 'invoice', 'credit_note', "
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder')"
)


def upgrade() -> None:
    op.drop_constraint(_TYPE, "document_layout_assignments", type_="check")
    op.create_check_constraint(_TYPE, "document_layout_assignments", _AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM document_layout_assignments WHERE doc_type = 'email_reminder'")
    op.drop_constraint(_TYPE, "document_layout_assignments", type_="check")
    op.create_check_constraint(_TYPE, "document_layout_assignments", _BEFORE)
