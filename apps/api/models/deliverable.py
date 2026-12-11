"""Deliverables and their review rounds (B3, D284).

A project's **deliverables** are what the customer is getting: "Main film
60 s", "Social cut 15 s", "Stills package". Each has a due date and a status,
and goes through **review rounds** (version sent, feedback, approved or
changes wanted). Nothing here is money, and nothing is a document: it is the
production's own tracking, shown on the project.

Status words (stored): `planned`, `in_progress`, `in_review`, `approved`,
`delivered`. The status moves by the actions, not by typing: sending a round
makes it `in_review`, closing it with changes `in_progress`, with approval
`approved`, and marking it delivered `delivered`.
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

DELIVERABLE_STATUSES = ("planned", "in_progress", "in_review", "approved", "delivered")
ROUND_OUTCOMES = ("open", "changes", "approved")


class Deliverable(CompanyScoped, Base):
    __tablename__ = "deliverables"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    #: Free text: "ProRes 422 HQ, 1920x1080", "Instagram 9:16, 15 s".
    format: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="planned")
    delivered_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("status IN ('planned','in_progress','in_review','approved','delivered')", name="ck_deliverables_status"),
        Index("ix_deliverables_project", "company_id", "project_id"),
    )


class DeliverableRound(CompanyScoped, Base):
    __tablename__ = "deliverable_rounds"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    deliverable_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("deliverables.id", ondelete="RESTRICT"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    sent_on: Mapped[date] = mapped_column(Date, nullable=False)
    feedback_due: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False, server_default="open")
    closed_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    #: What was sent (the version, a link) when the round opens; what the customer said when it closes.
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    feedback: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("deliverable_id", "number", name="uq_deliverable_rounds_number"),
        CheckConstraint("number >= 1", name="ck_deliverable_rounds_number"),
        CheckConstraint("outcome IN ('open','changes','approved')", name="ck_deliverable_rounds_outcome"),
    )
