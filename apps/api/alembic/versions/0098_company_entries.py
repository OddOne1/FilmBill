"""Company entries: what happens outside every project (PL4).

Revision ID: 0098_company_entries
Revises: 0096_general_tasks
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0098_company_entries"
down_revision = "0096_general_tasks"
branch_labels = None
depends_on = None


def _id() -> sa.Column:
    return sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True)


def _ref(name: str, target: str, *, ondelete: str = "CASCADE", nullable: bool = False) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "company_entries",
        _id(),
        _ref("company_id", "companies.id"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        _ref("created_by_id", "users.id", ondelete="SET NULL", nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("end_date >= start_date", name="ck_company_entries_range"),
    )
    op.create_index("ix_company_entries_company_id", "company_entries", ["company_id"])
    op.create_index("ix_company_entries_company_start", "company_entries", ["company_id", "start_date"])

    op.create_table(
        "company_entry_people",
        _id(),
        _ref("company_id", "companies.id"),
        _ref("entry_id", "company_entries.id"),
        _ref("party_id", "parties.id"),
        sa.UniqueConstraint("entry_id", "party_id", name="uq_company_entry_people"),
    )
    op.create_index("ix_company_entry_people_company_id", "company_entry_people", ["company_id"])
    op.create_index("ix_company_entry_people_party_id", "company_entry_people", ["party_id"])

    op.create_table(
        "company_entry_gear",
        _id(),
        _ref("company_id", "companies.id"),
        _ref("entry_id", "company_entries.id"),
        _ref("device_id", "devices.id"),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.UniqueConstraint("entry_id", "device_id", name="uq_company_entry_gear"),
        sa.CheckConstraint("quantity >= 1", name="ck_company_entry_gear_quantity"),
    )
    op.create_index("ix_company_entry_gear_company_id", "company_entry_gear", ["company_id"])
    op.create_index("ix_company_entry_gear_device_id", "company_entry_gear", ["device_id"])


def downgrade() -> None:
    op.drop_table("company_entry_gear")
    op.drop_table("company_entry_people")
    op.drop_table("company_entries")
