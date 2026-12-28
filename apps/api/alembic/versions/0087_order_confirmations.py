"""Order confirmations, and layouts for them (DD6b).

Revision ID: 0087_order_confirmations
Revises: 0086_delivery_notes
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0087_order_confirmations"
down_revision = "0086_delivery_notes"
branch_labels = None
depends_on = None

_EMAIL = (
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew', 'email_purchase_order'"
)
_LETTERS = "'quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list'"
#: (table, constraint, before, after)
_CHECKS = (
    (
        "document_layout_assignments", "ck_document_layout_assignments_type",
        f"doc_type IN ({_LETTERS}, {_EMAIL})",
        f"doc_type IN ({_LETTERS}, 'order_confirmation', {_EMAIL})",
    ),
    (
        "document_theme_favourites", "ck_document_theme_favourites_type",
        "doc_type IN ('quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order', 'delivery_note', 'equipment_list')",
        "doc_type IN ('quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order', 'delivery_note', 'equipment_list', "
        "'order_confirmation')",
    ),
)


def upgrade() -> None:
    op.create_table(
        "order_confirmations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("quote_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("number", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="issued"),
        sa.Column("document_date", sa.Date(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("pdf_key", sa.String(512), nullable=False),
        sa.Column("pdf_sha256", sa.String(64), nullable=False),
        sa.Column("pdf_bytes", sa.BigInteger(), nullable=False),
        sa.Column("layout_snapshot", postgresql.JSONB(), nullable=True),
        sa.Column("issued_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.String(500), nullable=True),
    )
    op.create_index("ix_order_confirmations_company_id", "order_confirmations", ["company_id"])
    op.create_index("uq_order_confirmations_number", "order_confirmations", ["company_id", "number"], unique=True)
    op.create_index(
        "uq_order_confirmations_open", "order_confirmations", ["quote_id"], unique=True,
        postgresql_where=sa.text("status = 'issued'"),
    )
    op.create_index("ix_order_confirmations_quote", "order_confirmations", ["company_id", "quote_id"])
    for table, name, _before, after in _CHECKS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, after)


def downgrade() -> None:
    for table, name, before, _after in _CHECKS:
        op.execute(f"DELETE FROM {table} WHERE doc_type = 'order_confirmation'")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, before)
    op.drop_table("order_confirmations")
