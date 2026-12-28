"""Reminder letters: what a sent reminder attached, and layouts for them (DD6c).

Revision ID: 0088_reminder_letters
Revises: 0087_order_confirmations
"""

import sqlalchemy as sa
from alembic import op

revision = "0088_reminder_letters"
down_revision = "0087_order_confirmations"
branch_labels = None
depends_on = None

_EMAIL = (
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew', 'email_purchase_order'"
)
_LETTERS = (
    "'quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list', 'order_confirmation'"
)
_THEMED = (
    "'quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order', 'delivery_note', 'equipment_list', "
    "'order_confirmation'"
)
#: (table, constraint, before, after)
_CHECKS = (
    (
        "document_layout_assignments", "ck_document_layout_assignments_type",
        f"doc_type IN ({_LETTERS}, {_EMAIL})",
        f"doc_type IN ({_LETTERS}, 'dunning_letter', {_EMAIL})",
    ),
    (
        "document_theme_favourites", "ck_document_theme_favourites_type",
        f"doc_type IN ({_THEMED})",
        f"doc_type IN ({_THEMED}, 'dunning_letter')",
    ),
)


def upgrade() -> None:
    op.add_column("dunning_notices", sa.Column("pay_by", sa.Date(), nullable=True))
    op.add_column("dunning_notices", sa.Column("letter_key", sa.String(512), nullable=True))
    op.add_column("dunning_notices", sa.Column("letter_sha256", sa.String(64), nullable=True))
    for table, name, _before, after in _CHECKS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, after)


def downgrade() -> None:
    for table, name, before, _after in _CHECKS:
        op.execute(f"DELETE FROM {table} WHERE doc_type = 'dunning_letter'")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, before)
    op.drop_column("dunning_notices", "letter_sha256")
    op.drop_column("dunning_notices", "letter_key")
    op.drop_column("dunning_notices", "pay_by")
