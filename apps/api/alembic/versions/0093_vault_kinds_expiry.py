"""The document vault, second slice (V2): kinds as data and expiry reminders.

* `vault_kinds`: the kinds of document a company keeps, with whether the kind
  asks for a "valid until" date and when the reminders are due. Rows are seeded
  per company the first time they are asked for (no data to move here: a file's
  `kind` already holds the seeded key).
* `vault_expiry_notices`: which reminder was decided for which person and
  version, unique, so the nightly job can run twice and tell a person once.
* `vault_files.no_longer_needed`: a document somebody has stopped caring about
  drops out of the warnings.
* The notification type `vault`.

**Down** drops the two tables and the column. The `vault` notification type
stays (Postgres cannot remove an enum value); the rows that use it stay valid.

Revision ID: 0093_vault_kinds_expiry
Revises: 0092_vault
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0093_vault_kinds_expiry"
down_revision: Union[str, Sequence[str], None] = "0092_vault"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'vault'")
    op.add_column("vault_files", sa.Column("no_longer_needed", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.create_table(
        "vault_kinds",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(24), nullable=False),
        sa.Column("name", sa.String(80), nullable=True),
        sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("has_expiry", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reminder_days", sa.dialects.postgresql.ARRAY(sa.Integer()), nullable=False),
        sa.Column("remind_after", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notify_admins", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("company_id", "key", name="uq_vault_kinds_company_key"),
        sa.CheckConstraint("name IS NULL OR length(trim(name)) > 0", name="ck_vault_kinds_name"),
    )
    op.create_index("ix_vault_kinds_company_id", "vault_kinds", ["company_id"])
    op.create_table(
        "vault_expiry_notices",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", _UUID, sa.ForeignKey("vault_file_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=False),
        sa.Column("sent", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("version_id", "user_id", "days", "expires_on", name="uq_vault_expiry_notices"),
    )
    op.create_index("ix_vault_expiry_notices_company_id", "vault_expiry_notices", ["company_id"])


def downgrade() -> None:
    op.drop_index("ix_vault_expiry_notices_company_id", table_name="vault_expiry_notices")
    op.drop_table("vault_expiry_notices")
    op.drop_index("ix_vault_kinds_company_id", table_name="vault_kinds")
    op.drop_table("vault_kinds")
    op.drop_column("vault_files", "no_longer_needed")
