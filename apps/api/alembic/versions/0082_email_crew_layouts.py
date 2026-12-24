"""An email layout can be chosen for call sheet and crew mails (DD4c).

Revision ID: 0082_email_crew_layouts
Revises: 0081_email_reminder_layouts
"""

from alembic import op

revision = "0082_email_crew_layouts"
down_revision = "0081_email_reminder_layouts"
branch_labels = None
depends_on = None

_TYPE = "ck_document_layout_assignments_type"
_BEFORE = (
    "doc_type IN ('quote', 'invoice', 'credit_note', "
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder')"
)
_AFTER = (
    "doc_type IN ('quote', 'invoice', 'credit_note', "
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew')"
)


def upgrade() -> None:
    op.drop_constraint(_TYPE, "document_layout_assignments", type_="check")
    op.create_check_constraint(_TYPE, "document_layout_assignments", _AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM document_layout_assignments WHERE doc_type IN ('email_call_sheet', 'email_crew')")
    op.drop_constraint(_TYPE, "document_layout_assignments", type_="check")
    op.create_check_constraint(_TYPE, "document_layout_assignments", _BEFORE)
