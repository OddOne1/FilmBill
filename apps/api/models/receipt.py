"""A receipt: a file that shows a cost, waiting to be booked (RC1).

`docs/design/purchasing-and-actuals.md` section 4. A receipt is uploaded by
anybody who works on a production (crew included), belongs to one project or
to none, and stays **open** until somebody with budget rights either books it
as a cost entry (**filed**) or marks it done without one (**done**, for costs
that belong to no budget, office supplies for instance).

Its own table and its own stored objects, not the document vault: a receipt is
visible to its uploader and to the people with budget rights, and the vault's
rights are per folder, not per uploader. Nothing is hard-deleted; a removed
receipt keeps its row and its bytes (`deleted_at`).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
except ImportError:  # pragma: no cover - direct-import path for alembic
    from database import Base

try:
    from .company import CompanyScoped
except ImportError:  # pragma: no cover
    from models.company import CompanyScoped

STATUSES = ("open", "filed", "done")
#: Who paid. Own pocket means the person is owed the money back.
PAID_BY = ("company_card", "cash", "own_pocket")


class Receipt(CompanyScoped, Base):
    __tablename__ = "receipts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    #: None means "No project".
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    #: The total printed on the receipt, VAT included, in `currency`.
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    paid_by: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(8), nullable=False, server_default="open")

    s3_key: Mapped[str] = mapped_column(String(500), nullable=False)
    thumb_key: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)

    #: The cost entry it was booked as, or attached to.
    actual_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("budget_actuals.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    closed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Set when the person who paid with their own money got it back.
    paid_back_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_back_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint("status IN ('open','filed','done')", name="ck_receipts_status"),
        CheckConstraint("paid_by IS NULL OR paid_by IN ('company_card','cash','own_pocket')", name="ck_receipts_paid_by"),
        CheckConstraint("amount > 0", name="ck_receipts_amount_positive"),
        Index("ix_receipts_company_status", "company_id", "status", "uploaded_at"),
        Index("ix_receipts_company_project", "company_id", "project_id"),
        Index("ix_receipts_company_uploader", "company_id", "uploaded_by"),
        Index("ix_receipts_company_sha", "company_id", "sha256"),
        Index("ix_receipts_actual", "actual_id"),
    )
