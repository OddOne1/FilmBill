"""Delivery notes (DD6): what was handed over, on paper with two signatures.

A delivery note is numbered and stored the moment it is made; there is no
draft (the screen previews it first) and nothing about it changes afterwards.
A wrong one is cancelled with a reason, keeps its number, and a new one is
made (rules 3 and 5). It states quantities only, no prices.
"""

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
    from .company import CompanyScoped
except ImportError:  # pragma: no cover - direct-import path for alembic
    from database import Base
    from models.company import CompanyScoped

DN_STATUSES = ("issued", "cancelled")
DN_DOCUMENT_TYPE = "delivery_note"


class DeliveryNote(CompanyScoped, Base):
    __tablename__ = "delivery_notes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    #: The contact it was handed to.
    party_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("parties.id", ondelete="RESTRICT"), nullable=False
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
        Index("uq_delivery_notes_number", "company_id", "number", unique=True),
        Index("ix_delivery_notes_project", "company_id", "project_id"),
        Index("ix_delivery_notes_party", "company_id", "party_id"),
    )
