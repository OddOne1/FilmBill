"""Purchase orders can be emailed to the supplier (DD5b).

A record of each send, the mail log knows which order a mail carried, and an
email layout can be chosen for these mails.

Revision ID: 0084_purchase_order_email
Revises: 0083_purchase_order_pdf
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0084_purchase_order_email"
down_revision = "0083_purchase_order_pdf"
branch_labels = None
depends_on = None

_TYPE = "ck_document_layout_assignments_type"
_BEFORE = (
    "doc_type IN ('quote', 'invoice', 'credit_note', 'purchase_order', "
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew')"
)
_AFTER = (
    "doc_type IN ('quote', 'invoice', 'credit_note', 'purchase_order', "
    "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
    "'email_call_sheet', 'email_crew', 'email_purchase_order')"
)


def upgrade() -> None:
    op.create_table(
        "purchase_order_dispatches",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purchase_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("pdf_sha256", sa.String(64), nullable=False),
        sa.Column("recipients", postgresql.JSONB(), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_purchase_order_dispatches_company_id", "purchase_order_dispatches", ["company_id"])
    op.create_index("ix_purchase_order_dispatches_order", "purchase_order_dispatches", ["purchase_order_id", "at"])
    op.add_column("mail_log", sa.Column("purchase_order_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_mail_log_purchase_order_id", "mail_log", "purchase_orders", ["purchase_order_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_mail_log_purchase_order_id", "mail_log", ["purchase_order_id"])
    op.drop_constraint(_TYPE, "document_layout_assignments", type_="check")
    op.create_check_constraint(_TYPE, "document_layout_assignments", _AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM document_layout_assignments WHERE doc_type = 'email_purchase_order'")
    op.drop_constraint(_TYPE, "document_layout_assignments", type_="check")
    op.create_check_constraint(_TYPE, "document_layout_assignments", _BEFORE)
    op.drop_index("ix_mail_log_purchase_order_id", table_name="mail_log")
    op.drop_constraint("fk_mail_log_purchase_order_id", "mail_log", type_="foreignkey")
    op.drop_column("mail_log", "purchase_order_id")
    op.drop_table("purchase_order_dispatches")
