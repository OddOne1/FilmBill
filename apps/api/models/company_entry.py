"""Company entries (PL4): something that happens outside every project.

"Office closed", a maintenance day, somebody taking a camera home. An entry
has a title, a first and a last day (whole days), and optionally people and
equipment. Whoever and whatever is on it counts as not available on those
days: the crew clash warnings and the equipment overbooking warnings read
entries too. Like every warning here, they warn and never block.

Removing an entry sets `is_active` false. Its people and equipment rows are
rewritten on each save; what was there before is in the audit log.
"""

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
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

ENTRY_TITLE_MAX = 200
ENTRY_NOTE_MAX = 4000


class CompanyEntry(CompanyScoped, Base):
    __tablename__ = "company_entries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(ENTRY_TITLE_MAX), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_company_entries_range"),
        Index("ix_company_entries_company_start", "company_id", "start_date"),
    )


class CompanyEntryPerson(CompanyScoped, Base):
    __tablename__ = "company_entry_people"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company_entries.id", ondelete="CASCADE"), nullable=False
    )
    party_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("parties.id", ondelete="CASCADE"), nullable=False, index=True
    )

    __table_args__ = (UniqueConstraint("entry_id", "party_id", name="uq_company_entry_people"),)


class CompanyEntryGear(CompanyScoped, Base):
    __tablename__ = "company_entry_gear"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company_entries.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    __table_args__ = (
        UniqueConstraint("entry_id", "device_id", name="uq_company_entry_gear"),
        CheckConstraint("quantity >= 1", name="ck_company_entry_gear_quantity"),
    )
