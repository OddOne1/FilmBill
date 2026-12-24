"""Purchase orders (PO1): what a production orders from a supplier, before it is invoiced.

A **purchase order** is a document with a header and lines. A draft or any
other order that has not been issued moves no figure on the budget; **issuing
it** takes a gap-free number and creates one commitment per line
(`budget_commitments.purchase_order_line_id`), which is the only way an order
reaches `tracking.py`. Manual commitments typed on the budget stay as they
are (B1), so a verbal booking with no document is still possible.

Status words (stored): `draft`, `issued`, `cancelled`; the API also says
`closed` for an issued order whose every commitment is settled by invoices
(derived, never stored). `cancelled` is a person's decision with a reason. An issued order is never overwritten
(CLAUDE.md rule 3): changing one is a revision, built in a later slice.

Money: every amount is a `Decimal`, `NUMERIC(18,2)`; a quantity or unit price
is `NUMERIC(18,4)`. The order is net of VAT, like a commitment (D84).
"""

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..core.money import AmountColumn, QtyColumn
    from ..database import Base
    from .company import CompanyScoped
except ImportError:  # pragma: no cover - direct-import path for alembic
    from core.money import AmountColumn, QtyColumn
    from database import Base
    from models.company import CompanyScoped

#: Stored. "Closed" (every line settled by invoices) is derived from the
#: commitments when an order is read, so it cannot disagree with them.
PO_STATUSES = ("draft", "issued", "cancelled")
PO_DOCUMENT_TYPE = "purchase_order"


class PurchaseOrder(CompanyScoped, Base):
    __tablename__ = "purchase_orders"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    budget_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("budgets.id", ondelete="RESTRICT"), nullable=False
    )
    #: The supplier, a contact (a party) of this company.
    party_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("parties.id", ondelete="RESTRICT"), nullable=False
    )
    #: Null until issued: a draft has no number, so a number is never wasted.
    number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    order_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: A preset ("NET30") or free text.
    payment_terms: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    notes_to_supplier: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: This order's own intro and closing text. None follows the company's preset
    #: (Settings → Document texts) as it reads at issue; "" prints nothing.
    intro_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    closing_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Supplier and own company data as they were on the day it was issued (rule 4).
    snapshot: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    #: The PDF made at issue, and the layout it was printed with. Empty on a draft
    #: and on an order issued before orders had a PDF.
    pdf_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    pdf_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    pdf_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    layout_snapshot: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    issued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    issued_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_purchase_orders_project", "company_id", "project_id"),
        Index("ix_purchase_orders_budget", "budget_id"),
        Index("ix_purchase_orders_party", "company_id", "party_id"),
        # A number belongs to one order of one company. Partial: drafts have none.
        Index(
            "uq_purchase_orders_number",
            "company_id",
            "number",
            "revision",
            unique=True,
            postgresql_where=text("number IS NOT NULL"),
        ),
    )


class PurchaseOrderLine(CompanyScoped, Base):
    __tablename__ = "purchase_order_lines"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity: Mapped[Any] = mapped_column(QtyColumn(), nullable=False)
    unit: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    unit_price: Mapped[Any] = mapped_column(QtyColumn(), nullable=False)
    #: `quantity × unit_price`, rounded once (core/money.py). Net.
    amount: Mapped[Any] = mapped_column(AmountColumn(), nullable=False)
    #: The budget place the money is set aside on, as on a commitment.
    section_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("budget_sections.id", ondelete="RESTRICT"), nullable=False
    )
    line_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("budget_lines.id", ondelete="RESTRICT"), nullable=True
    )
    #: The company tax code this line is taxed with (PO1b), or none: the
    #: order is then net only. Never changes the commitment, which is net.
    tax_code_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tax_codes.id", ondelete="RESTRICT"), nullable=True
    )

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_purchase_order_lines_amount_positive"),
        Index("ix_purchase_order_lines_order", "purchase_order_id", "position"),
    )


class PurchaseOrderDispatch(CompanyScoped, Base):
    """One email of an order the mail server took (DD5b). Never changed."""

    __tablename__ = "purchase_order_dispatches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=False
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    #: `{"to": [...], "cc": [...], "copy_to_sender": bool}`.
    recipients: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_purchase_order_dispatches_order", "purchase_order_id", "at"),)
