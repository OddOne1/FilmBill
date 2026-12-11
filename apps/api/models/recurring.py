"""Recurring invoices (D277).

One row per invoice that repeats. On `next_run` a daily task copies the
source invoice to a new **draft** (`invoice_service.copy_invoice`) with its
service period moved on, and tells the person who set it up. The system never
finalizes and never sends a recurring invoice: finalizing takes a gap-free
number and is the legal act, so a person does it.

`period_shift_months` is how far the service period of the last draft was
moved from the source's (0 before the first run), so a run that was missed
for months still bills the right period.
"""

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, func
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


class RecurringInvoice(CompanyScoped, Base):
    __tablename__ = "recurring_invoices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    #: The person who set it up: the drafts are made in their name and they are told.
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    every_months: Mapped[int] = mapped_column(Integer, nullable=False)
    next_run: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    runs: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    period_shift_months: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_run_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    #: Why the last run did not make a draft, in words for the person; null when it did.
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("company_id", "source_document_id", name="uq_recurring_invoices_source"),
        CheckConstraint("every_months >= 1 AND every_months <= 24", name="ck_recurring_invoices_months"),
        Index("ix_recurring_invoices_due", "is_active", "next_run"),
    )
