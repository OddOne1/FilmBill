"""Layouts for the printed overtime sheet (DD6d).

Revision ID: 0089_overtime_sheet_pages
Revises: 0088_reminder_letters
"""

from alembic import op

revision = "0089_overtime_sheet_pages"
down_revision = "0088_reminder_letters"
branch_labels = None
depends_on = None

_EMAIL = (
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew', 'email_purchase_order'"
)
_LETTERS = (
    "'quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list', 'order_confirmation', "
    "'dunning_letter'"
)
_THEMED = (
    "'quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order', 'delivery_note', 'equipment_list', "
    "'order_confirmation', 'dunning_letter'"
)
#: (table, constraint, before, after)
_CHECKS = (
    (
        "document_layout_assignments", "ck_document_layout_assignments_type",
        f"doc_type IN ({_LETTERS}, {_EMAIL})",
        f"doc_type IN ({_LETTERS}, 'overtime_sheet', {_EMAIL})",
    ),
    (
        "document_theme_favourites", "ck_document_theme_favourites_type",
        f"doc_type IN ({_THEMED})",
        f"doc_type IN ({_THEMED}, 'overtime_sheet')",
    ),
)


def upgrade() -> None:
    for table, name, _before, after in _CHECKS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, after)


def downgrade() -> None:
    for table, name, before, _after in _CHECKS:
        op.execute(f"DELETE FROM {table} WHERE doc_type = 'overtime_sheet'")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, before)
