"""Approved call sheet revisions and their automatic mails (CL1, slice 4).

* `call_sheet_approvals`: who approved which released revision, how it goes out,
  and whether it was stopped. Revisions themselves stay untouched.
* `call_sheet_deliveries`: one row per person and revision mailed because of an
  approval; `UNIQUE (revision_id, link_id)` is what keeps a person from being
  mailed a revision twice.
* `call_sheet_events.kind` accepts `approved` and `approval_stopped`.

Revision ID: 0068_call_sheet_approvals
Revises: 0067_crew_links
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0068_call_sheet_approvals"
down_revision: str | None = "0067_crew_links"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)
_OLD = ("created", "released", "downloaded", "marked_sent", "reopened_draft", "duplicated")
_NEW = _OLD + ("approved", "approval_stopped")


def _check(kinds: tuple) -> str:
    return "kind IN (" + ", ".join(f"'{k}'" for k in kinds) + ")"


def upgrade() -> None:
    op.create_table(
        "call_sheet_approvals",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("call_sheet_id", _UUID, sa.ForeignKey("call_sheets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("revision_id", _UUID, sa.ForeignKey("call_sheet_revisions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("approved_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("send_mode", sa.String(8), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("subject", sa.String(300), server_default="", nullable=False),
        sa.Column("body", sa.Text, server_default="", nullable=False),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint("send_mode IN ('now', 'at', 'none')", name="ck_call_sheet_approvals_mode"),
    )
    op.create_index("ix_call_sheet_approvals_company_id", "call_sheet_approvals", ["company_id"])
    op.create_index("ix_call_sheet_approvals_sheet", "call_sheet_approvals", ["call_sheet_id"])
    op.create_index(
        "uq_call_sheet_approvals_live", "call_sheet_approvals", ["revision_id"], unique=True,
        postgresql_where=sa.text("stopped_at IS NULL"),
    )
    op.create_index(
        "ix_call_sheet_approvals_pending", "call_sheet_approvals", ["due_at"],
        postgresql_where=sa.text("queued_at IS NULL AND stopped_at IS NULL"),
    )

    op.create_table(
        "call_sheet_deliveries",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("approval_id", _UUID, sa.ForeignKey("call_sheet_approvals.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("revision_id", _UUID, sa.ForeignKey("call_sheet_revisions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("link_id", _UUID, sa.ForeignKey("crew_links.id", ondelete="CASCADE"), nullable=False),
        sa.Column("address", sa.String(320), nullable=False),
        sa.Column("state", sa.String(8), server_default="queued", nullable=False),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("revision_id", "link_id", name="uq_call_sheet_deliveries_once"),
        sa.CheckConstraint("state IN ('queued', 'sent', 'failed')", name="ck_call_sheet_deliveries_state"),
    )
    op.create_index("ix_call_sheet_deliveries_company_id", "call_sheet_deliveries", ["company_id"])
    op.create_index("ix_call_sheet_deliveries_approval", "call_sheet_deliveries", ["approval_id"])

    op.drop_constraint("ck_call_sheet_events_kind", "call_sheet_events", type_="check")
    op.create_check_constraint("ck_call_sheet_events_kind", "call_sheet_events", _check(_NEW))


def downgrade() -> None:
    # The two new event kinds cannot stay in a table whose check refuses them. Events are
    # append-only (the trigger refuses DELETE for a released sheet), so the trigger is lifted
    # for this one statement and put back.
    op.execute("ALTER TABLE call_sheet_events DISABLE TRIGGER call_sheet_events_no_update_delete")
    op.execute("DELETE FROM call_sheet_events WHERE kind IN ('approved', 'approval_stopped')")
    op.execute("ALTER TABLE call_sheet_events ENABLE TRIGGER call_sheet_events_no_update_delete")
    op.drop_constraint("ck_call_sheet_events_kind", "call_sheet_events", type_="check")
    op.create_check_constraint("ck_call_sheet_events_kind", "call_sheet_events", _check(_OLD))
    op.drop_table("call_sheet_deliveries")
    op.drop_table("call_sheet_approvals")
