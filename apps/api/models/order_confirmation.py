"""Order confirmations (DD6b): the accepted quote, confirmed to the customer.

It states the quote's own lines and prices, copied from the quote as it was
finalized, so it is also the record of what was ordered (the baseline, SCOPE
§8). It is numbered and stored when made and never changes; a wrong one is
cancelled with a reason and a new one made (rules 3 and 5).
"""

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
    from .company import CompanyScoped
except ImportError:  # pragma: no cover - direct-import path for alembic
    from database import Base
    from models.company import CompanyScoped

OC_DOCUMENT_TYPE = "order_confirmation"


class OrderConfirmation(CompanyScoped, Base):
    __tablename__ = "order_confirmations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    number: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="issued")
    document_date: Mapped[date] = mapped_column(Date, nullable=False)
    #: Everything the page prints, as it was (rule 4).
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    pdf_key: Mapped[str] = mapped_column(String(512), nullable=False)
    pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    pdf_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    layout_snapshot: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    issued_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    __table_args__ = (
        Index("uq_order_confirmations_number", "company_id", "number", unique=True),
        # One standing confirmation per quote; a cancelled one makes room.
        Index("uq_order_confirmations_open", "quote_id", unique=True, postgresql_where=text("status = 'issued'")),
        Index("ix_order_confirmations_quote", "company_id", "quote_id"),
    )
