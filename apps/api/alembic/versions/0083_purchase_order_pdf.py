"""Purchase orders have a stored PDF, and a layout can be chosen for them (DD5a).

Revision ID: 0083_purchase_order_pdf
Revises: 0082_email_crew_layouts
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0083_purchase_order_pdf"
down_revision = "0082_email_crew_layouts"
branch_labels = None
depends_on = None

_EMAIL = (
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew'"
)
#: (table, constraint, before, after)
_CHECKS = (
    (
        "document_layout_assignments", "ck_document_layout_assignments_type",
        f"doc_type IN ('quote', 'invoice', 'credit_note', {_EMAIL})",
        f"doc_type IN ('quote', 'invoice', 'credit_note', 'purchase_order', {_EMAIL})",
    ),
    (
        "document_theme_favourites", "ck_document_theme_favourites_type",
        "doc_type IN ('quote', 'invoice', 'credit_note', 'call_sheet')",
        "doc_type IN ('quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order')",
    ),
)


def upgrade() -> None:
    op.add_column("purchase_orders", sa.Column("pdf_key", sa.String(512), nullable=True))
    op.add_column("purchase_orders", sa.Column("pdf_sha256", sa.String(64), nullable=True))
    op.add_column("purchase_orders", sa.Column("pdf_bytes", sa.BigInteger(), nullable=True))
    op.add_column("purchase_orders", sa.Column("layout_snapshot", postgresql.JSONB(), nullable=True))
    for table, name, _before, after in _CHECKS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, after)


def downgrade() -> None:
    for table, name, before, _after in _CHECKS:
        op.execute(f"DELETE FROM {table} WHERE doc_type = 'purchase_order'")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, before)
    for column in ("layout_snapshot", "pdf_bytes", "pdf_sha256", "pdf_key"):
        op.drop_column("purchase_orders", column)
