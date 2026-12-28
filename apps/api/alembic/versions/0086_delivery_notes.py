"""Delivery notes, and layouts for delivery notes and equipment lists (DD6).

Revision ID: 0086_delivery_notes
Revises: 0085_purchase_order_texts
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0086_delivery_notes"
down_revision = "0085_purchase_order_texts"
branch_labels = None
depends_on = None

_EMAIL = (
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew', 'email_purchase_order'"
)
_LETTERS = "'quote', 'invoice', 'credit_note', 'purchase_order'"
_GEAR = "'delivery_note', 'equipment_list'"
#: (table, constraint, before, after)
_CHECKS = (
    (
        "document_layout_assignments", "ck_document_layout_assignments_type",
        f"doc_type IN ({_LETTERS}, {_EMAIL})",
        f"doc_type IN ({_LETTERS}, {_GEAR}, {_EMAIL})",
    ),
    (
        "document_theme_favourites", "ck_document_theme_favourites_type",
        "doc_type IN ('quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order')",
        f"doc_type IN ('quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order', {_GEAR})",
    ),
)


def upgrade() -> None:
    op.create_table(
        "delivery_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("parties.id", ondelete="RESTRICT"), nullable=False),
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
    op.create_index("ix_delivery_notes_company_id", "delivery_notes", ["company_id"])
    op.create_index("uq_delivery_notes_number", "delivery_notes", ["company_id", "number"], unique=True)
    op.create_index("ix_delivery_notes_project", "delivery_notes", ["company_id", "project_id"])
    op.create_index("ix_delivery_notes_party", "delivery_notes", ["company_id", "party_id"])
    for table, name, _before, after in _CHECKS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, after)


def downgrade() -> None:
    for table, name, before, _after in _CHECKS:
        op.execute(f"DELETE FROM {table} WHERE doc_type IN ({_GEAR})")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, before)
    op.drop_table("delivery_notes")
