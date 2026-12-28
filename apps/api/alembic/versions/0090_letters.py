"""Plain letters, and layouts for them (DD6e).

Revision ID: 0090_letters
Revises: 0089_overtime_sheet_pages
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0090_letters"
down_revision = "0089_overtime_sheet_pages"
branch_labels = None
depends_on = None

_EMAIL = (
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew', 'email_purchase_order'"
)
_LETTERS = (
    "'quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list', 'order_confirmation', "
    "'dunning_letter', 'overtime_sheet'"
)
_THEMED = (
    "'quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order', 'delivery_note', 'equipment_list', "
    "'order_confirmation', 'dunning_letter', 'overtime_sheet'"
)
#: (table, constraint, before, after)
_CHECKS = (
    (
        "document_layout_assignments", "ck_document_layout_assignments_type",
        f"doc_type IN ({_LETTERS}, {_EMAIL})",
        f"doc_type IN ({_LETTERS}, 'letter', {_EMAIL})",
    ),
    (
        "document_theme_favourites", "ck_document_theme_favourites_type",
        f"doc_type IN ({_THEMED})",
        f"doc_type IN ({_THEMED}, 'letter')",
    ),
)


def upgrade() -> None:
    op.create_table(
        "letters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("party_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("parties.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("document_date", sa.Date(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("pdf_key", sa.String(512), nullable=False),
        sa.Column("pdf_sha256", sa.String(64), nullable=False),
        sa.Column("pdf_bytes", sa.BigInteger(), nullable=False),
        sa.Column("layout_snapshot", postgresql.JSONB(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_letters_company_id", "letters", ["company_id"])
    op.create_index("ix_letters_party", "letters", ["company_id", "party_id"])
    for table, name, _before, after in _CHECKS:
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, after)


def downgrade() -> None:
    for table, name, before, _after in _CHECKS:
        op.execute(f"DELETE FROM {table} WHERE doc_type = 'letter'")
        op.drop_constraint(name, table, type_="check")
        op.create_check_constraint(name, table, before)
    op.drop_table("letters")
