"""Emailing a quote (Q3, prompt 54).

* `mail_log.document_id` (nullable, SET NULL, indexed): the document a
  `document` mail carries, so a quote lists its own mail.
* `document_dispatches.recipients` (JSONB, nullable): who an `emailed`
  dispatch went to. The table is append-only; this is a new column, not an
  update, and every existing row keeps NULL.
* `document_texts.kind` gains `email_subject` and `email_body` (the CHECK
  is rebuilt).
* `notificationtype` gains `document`: "the email for quote … could not be
  sent".

**Down** removes the column and the new text rows (an email template has
nowhere to live without its kind), rebuilds the CHECK, and turns `document`
notifications into `account` ones rather than losing them.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0045_quote_email"
down_revision: Union[str, Sequence[str], None] = "0044_quote_editing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column(
        "mail_log",
        sa.Column("document_id", UUID, sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_mail_log_document_id", "mail_log", ["document_id"])

    # Append-only trigger forbids UPDATE and DELETE, not ALTER TABLE.
    op.add_column("document_dispatches", sa.Column("recipients", postgresql.JSONB(), nullable=True))

    op.drop_constraint("ck_document_texts_kind", "document_texts", type_="check")
    op.create_check_constraint(
        "ck_document_texts_kind",
        "document_texts",
        "kind IN ('intro', 'closing', 'email_subject', 'email_body')",
    )

    # PostgreSQL 12+ allows this inside a transaction; the value is not used
    # in this one.
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'document'")


def downgrade() -> None:
    op.execute("UPDATE notifications SET type = 'account' WHERE type = 'document'")
    op.execute("ALTER TYPE notificationtype RENAME TO notificationtype_q3")
    op.execute("CREATE TYPE notificationtype AS ENUM ('account', 'team')")
    op.execute(
        "ALTER TABLE notifications ALTER COLUMN type TYPE notificationtype "
        "USING type::text::notificationtype"
    )
    op.execute("DROP TYPE notificationtype_q3")

    op.execute("DELETE FROM document_texts WHERE kind IN ('email_subject', 'email_body')")
    op.drop_constraint("ck_document_texts_kind", "document_texts", type_="check")
    op.create_check_constraint("ck_document_texts_kind", "document_texts", "kind IN ('intro', 'closing')")

    op.drop_column("document_dispatches", "recipients")
    op.drop_index("ix_mail_log_document_id", table_name="mail_log")
    op.drop_column("mail_log", "document_id")
