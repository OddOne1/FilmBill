"""Invoices and credit notes (I1).

* `documents.type` also accepts `invoice` and `credit_note` (the table was
  made generic on purpose in 0043).
* `documents.due_date`: an invoice's due date.
* `documents.source_document_id`: the quote an invoice was made from, or the
  invoice a credit note corrects. A plain link, `RESTRICT` — nothing is ever
  deleted.
* `documents.credit_reason`: why a credit note was issued.
* `document_payments`: payments recorded by hand against an invoice. Voided
  softly with a reason; never deleted.

**Down** refuses while any invoice or credit note exists: dropping the
widened `type` check would leave rows the old constraint forbids, and
deleting somebody's invoices to make a downgrade pass is not a migration.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0045_invoices_credit_notes"
down_revision: Union[str, Sequence[str], None] = "0044_quote_editing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.drop_constraint("ck_documents_type", "documents", type_="check")
    op.create_check_constraint(
        "ck_documents_type", "documents", "type IN ('quote', 'invoice', 'credit_note')"
    )
    op.add_column("documents", sa.Column("due_date", sa.Date(), nullable=True))
    op.add_column(
        "documents",
        sa.Column("source_document_id", UUID, sa.ForeignKey("documents.id", ondelete="RESTRICT"), nullable=True),
    )
    op.add_column("documents", sa.Column("credit_reason", sa.Text(), nullable=True))
    op.create_index("ix_documents_source_document", "documents", ["source_document_id"])

    op.create_table(
        "document_payments",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("company_id", UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", UUID, sa.ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        # NUMERIC(18,2) — money (CLAUDE.md rule 1).
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("method", sa.String(16), nullable=False, server_default="bank_transfer"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("voided_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("void_reason", sa.Text(), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_document_payments_amount"),
        sa.CheckConstraint(
            "method IN ('bank_transfer', 'cash', 'card', 'other')", name="ck_document_payments_method"
        ),
    )
    op.create_index("ix_document_payments_company_id", "document_payments", ["company_id"])
    op.create_index("ix_document_payments_document", "document_payments", ["document_id"])


def downgrade() -> None:
    bind = op.get_bind()
    blocking = bind.execute(
        sa.text("SELECT count(*) FROM documents WHERE type IN ('invoice', 'credit_note')")
    ).scalar()
    if blocking:
        raise RuntimeError(
            f"{blocking} invoice(s) or credit note(s) exist. 0044 has no place for them, and they are "
            "legal documents that must not be deleted to make a downgrade pass."
        )
    op.drop_index("ix_document_payments_document", table_name="document_payments")
    op.drop_index("ix_document_payments_company_id", table_name="document_payments")
    op.drop_table("document_payments")
    op.drop_index("ix_documents_source_document", table_name="documents")
    op.drop_column("documents", "credit_reason")
    op.drop_column("documents", "source_document_id")
    op.drop_column("documents", "due_date")
    op.drop_constraint("ck_documents_type", "documents", type_="check")
    op.create_check_constraint("ck_documents_type", "documents", "type IN ('quote')")
