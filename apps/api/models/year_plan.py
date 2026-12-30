"""The company year plan (YP1): money in and out, month by month.

Only what a person typed is stored here: the starting balance and the
switches of a year, the fixed costs and extra income, and the single figures
somebody overwrote. Everything else in the plan is read from invoices, quotes,
billing plans, repeat invoices and budgets when the page is opened
(`year_plan_service`), so it never goes stale.
"""

import uuid
import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Index, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
    from ..core.money import AmountColumn
except ImportError:  # pragma: no cover - direct-import path for alembic
    from database import Base
    from core.money import AmountColumn

try:
    from .company import CompanyScoped
except ImportError:  # pragma: no cover
    from models.company import CompanyScoped

DIRECTIONS = ("in", "out")
#: `salary14` is monthly plus two extra payments in two chosen months.
FREQUENCIES = ("once", "monthly", "quarterly", "yearly", "salary14")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class YearPlan(CompanyScoped, Base):
    """The settings of one year in one currency."""

    __tablename__ = "year_plans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    #: What is in the account on 1 January. May be negative.
    starting_balance: Mapped[Any] = mapped_column(AmountColumn(), nullable=False, server_default="0")
    include_sent_quotes: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    #: Percent added to project costs in the view with taxes. Cost entries are
    #: stored net, so there is nothing to read it from; empty adds nothing.
    project_tax_rate: Mapped[Optional[Any]] = mapped_column(Numeric(5, 2), nullable=True)

    __table_args__ = (UniqueConstraint("company_id", "year", "currency", name="uq_year_plans_company_year"),)


class YearPlanEntry(CompanyScoped, Base):
    """A fixed cost or an income typed by hand. Runs from `first_month` to
    `last_month` (open-ended when empty), across years."""

    __tablename__ = "year_plan_entries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    direction: Mapped[str] = mapped_column(String(3), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    #: NET, per payment.
    amount: Mapped[Any] = mapped_column(AmountColumn(), nullable=False)
    tax_rate: Mapped[Any] = mapped_column(Numeric(5, 2), nullable=False, server_default="0")
    frequency: Mapped[str] = mapped_column(String(12), nullable=False)
    first_month: Mapped[date] = mapped_column(Date, nullable=False)
    last_month: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    extra_month_1: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extra_month_2: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: Removed entries stay for the audit log and leave every figure.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(_in("direction", DIRECTIONS), name="ck_year_plan_entries_direction"),
        CheckConstraint(_in("frequency", FREQUENCIES), name="ck_year_plan_entries_frequency"),
        CheckConstraint("amount > 0", name="ck_year_plan_entries_amount_positive"),
        Index("ix_year_plan_entries_company", "company_id", "currency"),
    )


class YearPlanCell(CompanyScoped, Base):
    """One month of one row overwritten by hand. Removing it brings the
    automatic figure back."""

    __tablename__ = "year_plan_cells"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    #: `invoices`, `accepted_quotes`, `billing`, `sent_quotes`,
    #: `project_costs` or `entry:<id>`.
    row_key: Mapped[str] = mapped_column(String(48), nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    net: Mapped[Any] = mapped_column(AmountColumn(), nullable=False)
    gross: Mapped[Any] = mapped_column(AmountColumn(), nullable=False)

    __table_args__ = (
        UniqueConstraint("company_id", "year", "currency", "row_key", "month", name="uq_year_plan_cells_place"),
        CheckConstraint("month >= 1 AND month <= 12", name="ck_year_plan_cells_month"),
    )
