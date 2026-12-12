"""Time tracker: what each crew member actually worked, per day (TT1).

A **time entry** is one person's start and end on one day of one crew
assignment (a person on a strip). It is working material of the project, not
a document and not money: the hours are derived from the times, and the only
money that comes out of it is an overtime quote, which is a draft like any
other.

* `worked_minutes` is stored (derived by `services/time_tracking_service.py`
  whenever the times change) so that sums are one query; the times stay the
  source of truth.
* The stop an entry belongs to is **derived** through its assignment's strip
  (`project_blocks.stop_id`), like crew and gear. No second place for the fact.
* `quote_id` + `quoted_overtime_minutes` say how much of this entry's overtime
  is already offered in a draft quote, so the same hour is never charged twice.
  A quote that was discarded stops counting (the join in the service).
"""

import uuid
from datetime import date, datetime, time
from typing import Optional

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Time, UniqueConstraint, func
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


class TimeEntry(CompanyScoped, Base):
    __tablename__ = "time_entries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crew_assignments.id", ondelete="RESTRICT"), nullable=False
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    #: An end at or before the start means the shift ends after midnight.
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    break_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    worked_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    #: The overtime quote this entry's overtime was last offered in, and how
    #: many minutes of it. NULL / 0 = not offered.
    quote_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    quoted_overtime_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("assignment_id", "work_date", name="uq_time_entries_assignment_date"),
        CheckConstraint("break_minutes >= 0", name="ck_time_entries_break"),
        CheckConstraint("worked_minutes > 0 AND worked_minutes <= 1440", name="ck_time_entries_worked"),
        CheckConstraint("quoted_overtime_minutes >= 0", name="ck_time_entries_quoted"),
        Index("ix_time_entries_company_project_date", "company_id", "project_id", "work_date"),
        Index("ix_time_entries_quote", "quote_id"),
    )
