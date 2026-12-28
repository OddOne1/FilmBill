"""Payment reminders (dunning), first slice (D276).

Two tables and nothing else: the company's timing (`dunning_settings`, one row
per company, made on first read) and one row per reminder an invoice's
customer was actually sent (`dunning_notices`, written by the mail worker once
the mail server accepted the message, never before).

A reminder is an **email with the invoice's own stored PDF attached**, and
since DD6c a reminder letter beside it. Neither has a number of its own or
charges a fee. What was said in
it about interest is stored here as a figure, so the invoice's history shows
what the customer was told. The invoice's reminder level is derived (the
highest notice), never stored on the invoice.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
except ImportError:  # pragma: no cover - direct-import path for alembic
    from database import Base

try:
    from .company import CompanyScoped
except ImportError:  # pragma: no cover
    from models.company import CompanyScoped


class DunningSettings(CompanyScoped, Base):
    __tablename__ = "dunning_settings"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    #: Days after the due date at which level 1, 2 and 3 become due.
    level1_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="7")
    level2_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="21")
    level3_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="35")
    #: Yearly interest in percent, or null for "do not mention interest".
    interest_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 3), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("company_id", name="uq_dunning_settings_company"),
        CheckConstraint(
            "level1_days >= 1 AND level1_days < level2_days AND level2_days < level3_days AND level3_days <= 365",
            name="ck_dunning_settings_days",
        ),
        CheckConstraint("interest_rate IS NULL OR (interest_rate >= 0 AND interest_rate <= 100)", name="ck_dunning_settings_rate"),
    )


class DunningNotice(CompanyScoped, Base):
    __tablename__ = "dunning_notices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    recipients: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    #: What was open and how late it was when the reminder went out.
    open_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    days_overdue: Mapped[int] = mapped_column(Integer, nullable=False)
    #: The interest the text named (null when none was mentioned) and the yearly rate it used.
    interest_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    interest_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 3), nullable=True)
    #: DD6c: the letter that went with it, and the day it asked to be paid by.
    pay_by: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    letter_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    letter_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        CheckConstraint("level >= 1 AND level <= 3", name="ck_dunning_notices_level"),
        Index("ix_dunning_notices_document", "company_id", "document_id"),
    )
