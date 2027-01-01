"""Overtime sheet (TT2): the per-day calculation of overtime, approved before it is charged.

The time tracker only records hours. When a project charges overtime, a
**sheet** collects the days beyond the project's base hours, calculated with
the rules of the company's country (`region_packs/overtime/`, a copy of which
the sheet keeps in `rules`). Only an **approved** sheet can be added, as
invoice lines, to a draft invoice. A draft sheet may be thrown away; an
approved one is only reopened (audited), never deleted.

A line is one person, day, **kind** of charge and surcharge: `overtime` (the
hours and their surcharge), or only a surcharge on hours the day rate pays
(`night`, `saturday`), or on the day rate itself (`day`, Sunday and holiday).
So `overtime_sheet_lines` is unique per `(time_entry_id, kind, surcharge_percent)`. A day
that is on a sheet is not offered to another one (`time_tracking_service`), and
the constraint catches two people making the same sheet at once.
"""

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..core.money import AmountColumn
    from ..database import Base
except ImportError:  # pragma: no cover - direct-import path for alembic
    from core.money import AmountColumn
    from database import Base

try:
    from .company import CompanyScoped
except ImportError:  # pragma: no cover
    from models.company import CompanyScoped

SHEET_STATUSES: tuple[str, ...] = ("draft", "approved")


class OvertimeSheet(CompanyScoped, Base):
    __tablename__ = "overtime_sheets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    #: NULL = the project itself (no stops, or crew on no stop).
    stop_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_stops.id", ondelete="RESTRICT"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="draft")
    #: The rules (country file) and the project's hours as they were when the sheet was made.
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    base_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    agreed_factor: Mapped[Any] = mapped_column(Numeric(5, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    #: The draft invoice the charges were put on (NULL = not yet).
    invoice_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    invoiced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("status IN ('draft', 'approved')", name="ck_overtime_sheets_status"),
        Index("ix_overtime_sheets_company_project", "company_id", "project_id"),
        Index("ix_overtime_sheets_invoice", "invoice_id"),
    )


class OvertimeSheetLine(CompanyScoped, Base):
    __tablename__ = "overtime_sheet_lines"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sheet_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("overtime_sheets.id", ondelete="RESTRICT"), nullable=False
    )
    time_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("time_entries.id", ondelete="RESTRICT"), nullable=False
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crew_assignments.id", ondelete="RESTRICT"), nullable=False
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    #: The person as written on the sheet (a later rename does not change an approved sheet).
    person_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    worked_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    #: The minutes this line charges (for `day`: the project's daily hours).
    overtime_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    #: overtime | night | saturday | day
    kind: Mapped[str] = mapped_column(String(10), nullable=False, server_default="overtime")
    #: This person is a short engagement on this sheet: no night or weekend surcharge (KV §10 Z 4).
    exception: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    #: weekday | saturday | rest_day | holiday (by the rules of the sheet).
    day_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    surcharge_percent: Mapped[Any] = mapped_column(Numeric(7, 2), nullable=False)
    #: The normal hourly price (for a `day` line: the day price). NULL = still to be typed.
    hourly_rate: Mapped[Optional[Any]] = mapped_column(AmountColumn(), nullable=True)
    #: `hour` | `day` | NULL: where the suggestion came from.
    rate_source: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    included: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    over_limit: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    __table_args__ = (
        UniqueConstraint("time_entry_id", "kind", "surcharge_percent", name="uq_overtime_sheet_lines_entry_kind"),
        CheckConstraint("overtime_minutes > 0", name="ck_overtime_sheet_lines_minutes"),
        Index("ix_overtime_sheet_lines_sheet", "sheet_id"),
    )
