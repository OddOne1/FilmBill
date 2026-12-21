"""Approved call sheet revisions and what was mailed because of them (CL1, slice 4).

A released revision is immutable (append-only, by trigger). **Approval is a
separate fact about it**, so it lives in its own table and the revision is never
touched:

* `call_sheet_approvals` — one row per approval of one revision: who, when, how
  it goes out (`now` after a grace period, `at` a chosen time, or `none`: only
  approve, the producer sends it) and the wording used. It is **stopped**
  (`stopped_at`) while it still waits; once it has taken effect (`queued_at`:
  the mails were handed to the worker, or the page was opened to the crew) there
  is no stop. One live (not stopped) approval per revision.
* `call_sheet_deliveries` — one row per person and revision that was mailed
  because of an approval. `UNIQUE (revision_id, link_id)`: **a person is
  mailed a revision once**, however many times an approval runs, is retried,
  or the person says yes later. This table is mutable on purpose (queued →
  sent / failed); the release log (`call_sheet_events`) stays append-only.
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func, text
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

SEND_MODES: tuple[str, ...] = ("now", "at", "none")
DELIVERY_STATES: tuple[str, ...] = ("queued", "sent", "failed")


class CallSheetApproval(CompanyScoped, Base):
    __tablename__ = "call_sheet_approvals"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_sheet_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_sheets.id", ondelete="RESTRICT"), nullable=False
    )
    revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_sheet_revisions.id", ondelete="RESTRICT"), nullable=False
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    send_mode: Mapped[str] = mapped_column(String(8), nullable=False)
    #: When the mails go out: approved_at + the grace period (`now`) or the chosen time (`at`).
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    subject: Mapped[str] = mapped_column(String(300), nullable=False, server_default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    #: The approval took effect: the mails were handed to the worker, or (mode `none`) it was approved only.
    queued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint("send_mode IN ('now', 'at', 'none')", name="ck_call_sheet_approvals_mode"),
        Index("ix_call_sheet_approvals_sheet", "call_sheet_id"),
        Index(
            "uq_call_sheet_approvals_live", "revision_id", unique=True, postgresql_where=text("stopped_at IS NULL")
        ),
        Index("ix_call_sheet_approvals_pending", "due_at", postgresql_where=text("queued_at IS NULL AND stopped_at IS NULL")),
    )


class CallSheetDelivery(CompanyScoped, Base):
    __tablename__ = "call_sheet_deliveries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    approval_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_sheet_approvals.id", ondelete="RESTRICT"), nullable=False
    )
    revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_sheet_revisions.id", ondelete="RESTRICT"), nullable=False
    )
    link_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("crew_links.id", ondelete="CASCADE"), nullable=False)
    address: Mapped[str] = mapped_column(String(320), nullable=False)
    state: Mapped[str] = mapped_column(String(8), nullable=False, server_default="queued")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("revision_id", "link_id", name="uq_call_sheet_deliveries_once"),
        CheckConstraint("state IN ('queued', 'sent', 'failed')", name="ck_call_sheet_deliveries_state"),
        Index("ix_call_sheet_deliveries_approval", "approval_id"),
    )
