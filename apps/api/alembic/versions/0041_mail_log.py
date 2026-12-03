"""The mail log (M1).

One table, `mail_log`: one row per mail the instance tried to send or
decided not to send — kind, recipient, sender, subject with any code
replaced by `••••••`, status (`queued | sent | failed | not_sent`), the
transport it went through (`smtp host:port security` / `ses region`, never a
credential), the server's reply or the error (≤ 500 characters), the Celery
task id (unique, so a retry updates its own row), the attempt count, and the
account and company concerned when known (both SET NULL).

No backfill: there is nothing to backfill from. **Down** drops the table.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0041_mail_log"
down_revision: Union[str, Sequence[str], None] = "0040_item_pictures"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mail_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("to_address", sa.String(320), nullable=True),
        sa.Column("from_address", sa.String(320), nullable=True),
        sa.Column("subject", sa.String(500), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("transport", sa.String(300), nullable=True),
        sa.Column("detail", sa.String(500), nullable=True),
        sa.Column("task_id", sa.String(64), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column(
            "company_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.UniqueConstraint("task_id", name="mail_log_task_id_key"),
    )
    op.create_index("ix_mail_log_created_at", "mail_log", ["created_at"])
    op.create_index("ix_mail_log_kind", "mail_log", ["kind"])
    op.create_index("ix_mail_log_status", "mail_log", ["status"])
    op.create_index("ix_mail_log_user_id", "mail_log", ["user_id"])
    op.create_index("ix_mail_log_company_id", "mail_log", ["company_id"])


def downgrade() -> None:
    op.drop_table("mail_log")
