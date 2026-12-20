"""Crew confirm links (CL1): a no-login page where one crew member answers a booking.

* `crew_links`: one live link per crew assignment, its token stored as a hash
  (lookup) and encrypted (so a producer can copy it again).
* `crew_link_events`: what happened to a link. UPDATE and TRUNCATE are refused
  by a trigger; DELETE is allowed only through the cascade from the assignment
  (a project that was deleted for real).
* `notificationtype` gains `crew`.

Revision ID: 0066_crew_links
Revises: 0065_overtime_sheet
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0066_crew_links"
down_revision: Union[str, Sequence[str], None] = "0065_overtime_sheet"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)
_KINDS = (
    "created", "sent_email", "copied", "reminded", "answered_yes", "answered_no",
    "change_requested", "acknowledged", "updates_on", "updates_off", "rotated",
)


def upgrade() -> None:
    op.create_table(
        "crew_links",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assignment_id", _UUID, sa.ForeignKey("crew_assignments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("token_enc", sa.Text, nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updates_on", sa.Boolean, server_default="false", nullable=False),
        sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_crew_links_company_id", "crew_links", ["company_id"])
    op.create_index("ix_crew_links_assignment", "crew_links", ["assignment_id"])
    op.create_index(
        "uq_crew_links_assignment_live", "crew_links", ["assignment_id"], unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )

    op.create_table(
        "crew_link_events",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("link_id", _UUID, sa.ForeignKey("crew_links.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("actor", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("terms_hash", sa.String(64), nullable=True),
        sa.Column("revision_number", sa.Integer, nullable=True),
        sa.Column("payload", sa.dialects.postgresql.JSONB, server_default="{}", nullable=False),
        sa.CheckConstraint("kind IN (" + ", ".join(f"'{k}'" for k in _KINDS) + ")", name="ck_crew_link_events_kind"),
    )
    op.create_index("ix_crew_link_events_company_id", "crew_link_events", ["company_id"])
    op.create_index("ix_crew_link_events_link", "crew_link_events", ["link_id", "at"])
    op.execute(
        """
        CREATE OR REPLACE FUNCTION crew_link_events_no_update() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION USING
                MESSAGE = TG_TABLE_NAME || ' is append-only; '
                          || TG_OP || ' is not permitted on it',
                ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER crew_link_events_no_update BEFORE UPDATE ON crew_link_events "
        "FOR EACH ROW EXECUTE FUNCTION crew_link_events_no_update()"
    )
    op.execute(
        "CREATE TRIGGER crew_link_events_no_truncate BEFORE TRUNCATE ON crew_link_events "
        "FOR EACH STATEMENT EXECUTE FUNCTION crew_link_events_no_update()"
    )

    op.execute("ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS 'crew'")


def downgrade() -> None:
    op.drop_table("crew_link_events")
    op.execute("DROP FUNCTION IF EXISTS crew_link_events_no_update()")
    op.drop_table("crew_links")
    op.execute("UPDATE notifications SET type = 'account' WHERE type = 'crew'")
    op.execute("ALTER TYPE notificationtype RENAME TO notificationtype_crew")
    op.execute("CREATE TYPE notificationtype AS ENUM ('account', 'team', 'document', 'catalog', 'project')")
    op.execute(
        "ALTER TABLE notifications ALTER COLUMN type TYPE notificationtype "
        "USING type::text::notificationtype"
    )
    op.execute("DROP TYPE notificationtype_crew")
