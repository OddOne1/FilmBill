"""The document vault, third slice, part b (V3b): documents attached to notes.

* `note_attachments`: a link from a note to a stored document (never a copy),
  unique per note and document. The document keeps its own folder's access.

**Down** drops the table when no note holds an attachment; otherwise it stops
and says how many links would be lost.

Revision ID: 0095_note_attachments
Revises: 0094_receipts
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0095_note_attachments"
down_revision: Union[str, Sequence[str], None] = "0094_receipts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "note_attachments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("note_id", _UUID, sa.ForeignKey("project_notes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("file_id", _UUID, sa.ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("added_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("note_id", "file_id", name="uq_note_attachments_note_file"),
    )
    op.create_index("ix_note_attachments_company_id", "note_attachments", ["company_id"])
    op.create_index("ix_note_attachments_file", "note_attachments", ["file_id"])


def downgrade() -> None:
    used = op.get_bind().execute(sa.text("SELECT count(*) FROM note_attachments")).scalar()
    if used:
        raise RuntimeError(
            f"{used} document(s) are attached to notes. Downgrading would drop those links; remove them first or restore from a backup."
        )
    op.drop_index("ix_note_attachments_file", table_name="note_attachments")
    op.drop_index("ix_note_attachments_company_id", table_name="note_attachments")
    op.drop_table("note_attachments")
