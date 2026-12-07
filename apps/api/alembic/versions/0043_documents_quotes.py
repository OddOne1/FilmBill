"""Documents and quotes (Q1, SCOPE §5).

New tables: `documents` (one for every type; only `quote` is enabled),
`document_groups`, `document_lines`, `document_adjustments` (price side only:
no cost column exists), `document_versions` and `document_dispatches`
(append-only by trigger, like `call_sheet_revisions`), and `document_texts`
(a company's intro/closing templates per type × language).

Two columns on `companies`: `quote_valid_days` (default 30) and
`managing_directors` (printed in the document footer).

Nothing existing is copied or changed. **Down** drops the tables, the trigger
function and the two columns.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0043_documents_quotes"
down_revision: Union[str, Sequence[str], None] = "0042_restaurant_bookings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def _id():
    return sa.Column("id", UUID, primary_key=True)


def _company():
    return sa.Column("company_id", UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)


def _fk(name, table, *, nullable=False, ondelete="RESTRICT"):
    return sa.Column(name, UUID, sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def _qty(name, nullable=False):
    return sa.Column(name, sa.Numeric(18, 4), nullable=nullable)


def _now(name):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.add_column("companies", sa.Column("quote_valid_days", sa.Integer(), nullable=False, server_default="30"))
    op.add_column("companies", sa.Column("managing_directors", sa.String(255), nullable=True))

    op.create_table(
        "documents",
        _id(),
        _company(),
        sa.Column("type", sa.String(24), nullable=False),
        _fk("project_id", "projects"),
        _fk("source_budget_id", "budgets", nullable=True),
        sa.Column("chain_id", UUID, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("number", sa.String(64), nullable=True),
        _fk("series_id", "number_series", nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        _fk("party_id", "parties"),
        sa.Column("recipient", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("document_date", sa.Date(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("service_period_start", sa.Date(), nullable=True),
        sa.Column("service_period_end", sa.Date(), nullable=True),
        sa.Column("title", sa.String(255), nullable=True),
        sa.Column("payment_terms", sa.Text(), nullable=True),
        sa.Column("intro_text", sa.Text(), nullable=True),
        sa.Column("closing_text", sa.Text(), nullable=True),
        sa.Column("reference", sa.String(255), nullable=True),
        _fk("contact_user_id", "users", nullable=True, ondelete="SET NULL"),
        sa.Column("contact_text", sa.String(255), nullable=True),
        sa.Column("view_mode", sa.String(8), nullable=False, server_default="lines"),
        sa.Column("tax_override_code", sa.String(32), nullable=True),
        sa.Column("tax_override_reason", sa.Text(), nullable=True),
        _qty("budget_net_at_copy", nullable=True),
        sa.Column("totals", postgresql.JSONB(), nullable=True),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        _fk("finalized_by", "users", nullable=True, ondelete="SET NULL"),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_on", sa.Date(), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_reason", sa.Text(), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        _fk("created_by", "users", nullable=True, ondelete="SET NULL"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        _now("created_at"),
        _now("updated_at"),
        sa.CheckConstraint("type IN ('quote')", name="ck_documents_type"),
        sa.CheckConstraint(
            "status IN ('draft', 'finalized', 'sent', 'accepted', 'declined')", name="ck_documents_status"
        ),
        sa.CheckConstraint("language IN ('de', 'en')", name="ck_documents_language"),
        sa.CheckConstraint("view_mode IN ('lines', 'groups')", name="ck_documents_view_mode"),
        sa.CheckConstraint("version >= 1", name="ck_documents_version"),
        sa.CheckConstraint("status = 'draft' OR number IS NOT NULL", name="ck_documents_numbered"),
        sa.UniqueConstraint("chain_id", "version", name="uq_documents_chain_version"),
    )
    op.create_index("ix_documents_company_id", "documents", ["company_id"])
    op.create_index("ix_documents_company_type_status", "documents", ["company_id", "type", "status"])
    op.create_index("ix_documents_project", "documents", ["project_id"])
    op.create_index("ix_documents_number", "documents", ["company_id", "number"])
    op.create_index("ix_documents_budget", "documents", ["source_budget_id"])

    op.create_table(
        "document_groups",
        _id(),
        _company(),
        _fk("document_id", "documents"),
        _fk("parent_id", "document_groups", nullable=True),
        sa.Column("title", sa.String(255), nullable=False, server_default=""),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_section_id", UUID, nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.create_index("ix_document_groups_company_id", "document_groups", ["company_id"])
    op.create_index("ix_document_groups_document", "document_groups", ["document_id"])

    op.create_table(
        "document_lines",
        _id(),
        _company(),
        _fk("document_id", "documents"),
        _fk("group_id", "document_groups", nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        _fk("item_id", "items", nullable=True, ondelete="SET NULL"),
        sa.Column("source_line_id", UUID, nullable=True),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("serial_text", sa.Text(), nullable=True),
        sa.Column("kind", sa.String(24), nullable=False, server_default="other"),
        _qty("quantity"),
        _qty("period_value"),
        sa.Column("period_unit", sa.String(16), nullable=False, server_default="day"),
        _qty("factor"),
        _qty("unit_price"),
        sa.Column("discount_mode", sa.String(8), nullable=True),
        _qty("discount_value", nullable=True),
        sa.Column("tax_class", sa.String(64), nullable=False, server_default="standard"),
        sa.Column("tax_proposed_code", sa.String(32), nullable=True),
        sa.Column("tax_proposed_rule", sa.String(255), nullable=True),
        sa.Column("tax_override_code", sa.String(32), nullable=True),
        sa.Column("tax_override_reason", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.CheckConstraint(
            "discount_mode IS NULL OR discount_mode IN ('percent', 'amount')", name="ck_document_lines_discount_mode"
        ),
    )
    op.create_index("ix_document_lines_company_id", "document_lines", ["company_id"])
    op.create_index("ix_document_lines_document", "document_lines", ["document_id"])

    op.create_table(
        "document_adjustments",
        _id(),
        _company(),
        _fk("document_id", "documents"),
        _fk("group_id", "document_groups", nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("type", sa.String(16), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        _qty("value"),
        sa.Column("base", sa.String(32), nullable=False, server_default="subtotal"),
        sa.Column("kinds", postgresql.JSONB(), nullable=True),
        sa.Column("role", sa.String(32), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.create_index("ix_document_adjustments_company_id", "document_adjustments", ["company_id"])
    op.create_index("ix_document_adjustments_document", "document_adjustments", ["document_id"])

    op.create_table(
        "document_versions",
        _id(),
        _company(),
        _fk("document_id", "documents"),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(64), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("pdf_key", sa.String(512), nullable=False),
        sa.Column("pdf_sha256", sa.String(64), nullable=False),
        sa.Column("pdf_bytes", sa.BigInteger(), nullable=False),
        _now("created_at"),
        _fk("created_by", "users", nullable=True, ondelete="SET NULL"),
        sa.UniqueConstraint("document_id", name="uq_document_versions_document"),
    )
    op.create_index("ix_document_versions_company_id", "document_versions", ["company_id"])
    op.create_index("ix_document_versions_number", "document_versions", ["company_id", "number"])

    op.create_table(
        "document_dispatches",
        _id(),
        _company(),
        _fk("document_id", "documents"),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("pdf_sha256", sa.String(64), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        _fk("user_id", "users", nullable=True, ondelete="SET NULL"),
        _now("at"),
        sa.CheckConstraint(
            "method IN ('downloaded', 'marked_sent', 'emailed')", name="ck_document_dispatches_method"
        ),
    )
    op.create_index("ix_document_dispatches_company_id", "document_dispatches", ["company_id"])
    op.create_index("ix_document_dispatches_document", "document_dispatches", ["document_id", "at"])

    op.create_table(
        "document_texts",
        _id(),
        _company(),
        sa.Column("document_type", sa.String(24), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        _now("updated_at"),
        sa.UniqueConstraint("company_id", "document_type", "language", "kind", name="uq_document_texts_key"),
        sa.CheckConstraint("language IN ('de', 'en')", name="ck_document_texts_language"),
        sa.CheckConstraint("kind IN ('intro', 'closing')", name="ck_document_texts_kind"),
    )
    op.create_index("ix_document_texts_company_id", "document_texts", ["company_id"])

    op.execute(
        """
        CREATE OR REPLACE FUNCTION document_history_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION USING
                MESSAGE = TG_TABLE_NAME || ' is append-only; '
                          || TG_OP || ' is not permitted on it',
                ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in ("document_versions", "document_dispatches"):
        op.execute(
            f"""
            CREATE TRIGGER {table}_no_update_delete
                BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION document_history_append_only();
            """
        )
        op.execute(
            f"""
            CREATE TRIGGER {table}_no_truncate
                BEFORE TRUNCATE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION document_history_append_only();
            """
        )


def downgrade() -> None:
    for table in ("document_dispatches", "document_versions"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_truncate ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_update_delete ON {table}")
    op.execute("DROP FUNCTION IF EXISTS document_history_append_only()")
    op.drop_table("document_texts")
    op.drop_table("document_dispatches")
    op.drop_table("document_versions")
    op.drop_table("document_adjustments")
    op.drop_table("document_lines")
    op.drop_table("document_groups")
    op.drop_table("documents")
    op.drop_column("companies", "managing_directors")
    op.drop_column("companies", "quote_valid_days")
