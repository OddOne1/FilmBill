"""Call sheets, their released revisions and their log (C1).

Three company-scoped tables:

* `call_sheets` — one strip (`block_id`) of one project, a chosen set of its
  days (`days`, JSONB list of ISO dates), a `language` (`en`/`de`), the
  sheet's own copy of the layout (`page`, `rows`), the template it came from
  (`source_layout_id`, informational, SET NULL), a theme (NULL = the
  company's default), `include_scheduled`, `overrides` (JSONB),
  `schema_version`, `draft_version`, `created_by`, archived by `is_active`;
* `call_sheet_revisions` — number (unique per sheet, from 1), released at /
  by, note, the `draft_version` it came from, the full resolved `snapshot`,
  the stored PDF's key, sha256 and size, the change sentences;
* `call_sheet_events` — created / released / downloaded / marked_sent /
  reopened_draft / duplicated, with actor, time and payload.

**Revisions and events are append-only**: one trigger function raises on
UPDATE, DELETE and TRUNCATE, attached to both tables — the pattern of
`audit_events` (0009) and `party_vat_checks` (0012), with its own copy of
the DDL because a migration records what happened on its day.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0038_call_sheets"
down_revision: Union[str, Sequence[str], None] = "0037_equipment_ownership"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _company():
    return sa.Column(
        "company_id",
        postgresql.UUID(as_uuid=True),
        sa.ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )


def _user(name: str):
    return sa.Column(name, postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


def upgrade() -> None:
    op.create_table(
        "call_sheets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        _company(),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("block_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("project_blocks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("language", sa.String(2), nullable=False, server_default="en"),
        sa.Column("days", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("theme_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_themes.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("page", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("rows", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column(
            "source_layout_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("document_layouts.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("include_scheduled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("overrides", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("schema_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("draft_version", sa.Integer(), nullable=False, server_default="1"),
        _user("created_by"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("language IN ('en', 'de')", name="ck_call_sheets_language"),
    )
    op.create_index("ix_call_sheets_company_id", "call_sheets", ["company_id"])
    op.create_index("ix_call_sheets_company_project", "call_sheets", ["company_id", "project_id"])
    op.create_index("ix_call_sheets_block", "call_sheets", ["block_id"])

    op.create_table(
        "call_sheet_revisions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        _company(),
        sa.Column("call_sheet_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("call_sheets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        _user("released_by"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("draft_version", sa.Integer(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("pdf_key", sa.String(512), nullable=False),
        sa.Column("pdf_sha256", sa.String(64), nullable=False),
        sa.Column("pdf_bytes", sa.BigInteger(), nullable=False),
        sa.Column("changes", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.UniqueConstraint("call_sheet_id", "number", name="uq_call_sheet_revisions_number"),
        sa.CheckConstraint("number >= 1", name="ck_call_sheet_revisions_number"),
    )
    op.create_index("ix_call_sheet_revisions_company_id", "call_sheet_revisions", ["company_id"])
    op.create_index("ix_call_sheet_revisions_sheet", "call_sheet_revisions", ["call_sheet_id"])

    op.create_table(
        "call_sheet_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        _company(),
        sa.Column("call_sheet_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("call_sheets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column(
            "revision_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("call_sheet_revisions.id", ondelete="RESTRICT"), nullable=True
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        _user("actor"),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.CheckConstraint(
            "kind IN ('created', 'released', 'downloaded', 'marked_sent', 'reopened_draft', 'duplicated')",
            name="ck_call_sheet_events_kind",
        ),
    )
    op.create_index("ix_call_sheet_events_company_id", "call_sheet_events", ["company_id"])
    op.create_index("ix_call_sheet_events_sheet", "call_sheet_events", ["call_sheet_id", "at"])

    op.execute(
        """
        CREATE OR REPLACE FUNCTION call_sheet_history_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION USING
                MESSAGE = TG_TABLE_NAME || ' is append-only; '
                          || TG_OP || ' is not permitted on it',
                ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in ("call_sheet_revisions", "call_sheet_events"):
        op.execute(
            f"""
            CREATE TRIGGER {table}_no_update_delete
                BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION call_sheet_history_append_only();
            """
        )
        op.execute(
            f"""
            CREATE TRIGGER {table}_no_truncate
                BEFORE TRUNCATE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION call_sheet_history_append_only();
            """
        )


def downgrade() -> None:
    for table in ("call_sheet_events", "call_sheet_revisions"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_truncate ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_update_delete ON {table}")
    op.drop_table("call_sheet_events")
    op.drop_table("call_sheet_revisions")
    op.drop_table("call_sheets")
    op.execute("DROP FUNCTION IF EXISTS call_sheet_history_append_only()")
