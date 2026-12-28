"""Email layouts for order confirmations, delivery notes, equipment lists and letters (DD7).

Revision ID: 0091_page_email_layouts
Revises: 0090_letters
"""

from alembic import op

revision = "0091_page_email_layouts"
down_revision = "0090_letters"
branch_labels = None
depends_on = None

_NAME = "ck_document_layout_assignments_type"
_TABLE = "document_layout_assignments"
_BEFORE = (
    "'quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list', 'order_confirmation', "
    "'dunning_letter', 'overtime_sheet', 'letter', 'email_quote', 'email_invoice', 'email_credit_note', "
    "'email_reminder', 'email_call_sheet', 'email_crew', 'email_purchase_order'"
)
_NEW = "'email_order_confirmation', 'email_delivery_note', 'email_equipment_list', 'email_letter'"


def upgrade() -> None:
    op.drop_constraint(_NAME, _TABLE, type_="check")
    op.create_check_constraint(_NAME, _TABLE, f"doc_type IN ({_BEFORE}, {_NEW})")


def downgrade() -> None:
    op.execute(f"DELETE FROM {_TABLE} WHERE doc_type IN ({_NEW})")
    op.drop_constraint(_NAME, _TABLE, type_="check")
    op.create_check_constraint(_NAME, _TABLE, f"doc_type IN ({_BEFORE})")
