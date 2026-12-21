"""Purchase orders (PO1): `purchase_orders`, `purchase_order_lines`, `budget_commitments.purchase_order_line_id`.

* An order is a header and lines. A draft moves no budget figure; issuing it
  takes a number from the new `purchase_order` series and creates one
  commitment per line, linked by `budget_commitments.purchase_order_line_id`.
* Every existing company gets the `BE-{YYYY}-{SEQ}` series ("Bestellungen"),
  the same backfill migration 0015 made for projects, idempotent.
* No existing status or commitment changes.

Revision ID: 0069_purchase_orders
Revises: 0068_call_sheet_approvals
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0069_purchase_orders"
down_revision: Union[str, Sequence[str], None] = "0068_call_sheet_approvals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.dialects.postgresql.UUID(as_uuid=True)
_SERIES = ("purchase_order", "BE", "Bestellungen", 4)


def upgrade() -> None:
    op.create_table(
        "purchase_orders",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", _UUID, sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("budget_id", _UUID, sa.ForeignKey("budgets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("party_id", _UUID, sa.ForeignKey("parties.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("number", sa.String(64), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("order_date", sa.Date(), nullable=False),
        sa.Column("delivery_note", sa.Text(), nullable=True),
        sa.Column("payment_terms", sa.String(200), nullable=True),
        sa.Column("notes_to_supplier", sa.Text(), nullable=True),
        sa.Column("snapshot", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_reason", sa.String(500), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_purchase_orders_company_id", "purchase_orders", ["company_id"])
    op.create_index("ix_purchase_orders_project", "purchase_orders", ["company_id", "project_id"])
    op.create_index("ix_purchase_orders_budget", "purchase_orders", ["budget_id"])
    op.create_index("ix_purchase_orders_party", "purchase_orders", ["company_id", "party_id"])
    op.create_index(
        "uq_purchase_orders_number",
        "purchase_orders",
        ["company_id", "number", "revision"],
        unique=True,
        postgresql_where=sa.text("number IS NOT NULL"),
    )

    op.create_table(
        "purchase_order_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("company_id", _UUID, sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("purchase_order_id", _UUID, sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("unit", sa.String(32), nullable=True),
        sa.Column("unit_price", sa.Numeric(18, 4), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("section_id", _UUID, sa.ForeignKey("budget_sections.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("line_id", _UUID, sa.ForeignKey("budget_lines.id", ondelete="RESTRICT"), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_purchase_order_lines_amount_positive"),
    )
    op.create_index("ix_purchase_order_lines_company_id", "purchase_order_lines", ["company_id"])
    op.create_index("ix_purchase_order_lines_order", "purchase_order_lines", ["purchase_order_id", "position"])

    op.add_column("budget_commitments", sa.Column("purchase_order_line_id", _UUID, nullable=True))
    op.create_foreign_key(
        "fk_budget_commitments_purchase_order_line",
        "budget_commitments",
        "purchase_order_lines",
        ["purchase_order_line_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_budget_commitments_purchase_order_line_id", "budget_commitments", ["purchase_order_line_id"])

    _backfill_series()


def _backfill_series() -> None:
    """The order series for every company that exists today (idempotent)."""
    import uuid as _uuid

    connection = op.get_bind()
    companies = [row[0] for row in connection.execute(sa.text("SELECT id FROM companies")).fetchall()]
    document_type, prefix, name, padding = _SERIES
    insert = sa.text(
        "INSERT INTO number_series (id, company_id, document_type, name, pattern, reset, "
        "next_value, current_period, padding, is_active) "
        "VALUES (:id, :company_id, :document_type, :name, :pattern, 'yearly', 1, NULL, :padding, true) "
        "ON CONFLICT DO NOTHING"
    )
    for company_id in companies:
        connection.execute(
            insert,
            {
                "id": _uuid.uuid4(),
                "company_id": company_id,
                "document_type": document_type,
                "name": name,
                "pattern": f"{prefix}-{{YYYY}}-{{SEQ}}",
                "padding": padding,
            },
        )


def downgrade() -> None:
    connection = op.get_bind()
    op.drop_index("ix_budget_commitments_purchase_order_line_id", table_name="budget_commitments")
    op.drop_constraint("fk_budget_commitments_purchase_order_line", "budget_commitments", type_="foreignkey")
    op.drop_column("budget_commitments", "purchase_order_line_id")
    op.drop_table("purchase_order_lines")
    op.drop_table("purchase_orders")
    connection.execute(
        sa.text(
            "DELETE FROM number_allocations WHERE series_id IN "
            "(SELECT id FROM number_series WHERE document_type = :t)"
        ),
        {"t": _SERIES[0]},
    )
    connection.execute(sa.text("DELETE FROM number_series WHERE document_type = :t"), {"t": _SERIES[0]})
