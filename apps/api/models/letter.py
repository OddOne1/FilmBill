"""Plain letters (DD6e): free text to a contact on the company's letterhead.

A letter has no number. It is stored as it was made and is not edited; one made
by mistake can be deleted, which the audit log records.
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


class Letter(CompanyScoped, Base):
    __tablename__ = "letters"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    party_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("parties.id", ondelete="RESTRICT"), nullable=False
    )
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    document_date: Mapped[date] = mapped_column(Date, nullable=False)
    #: Everything the page prints, as it was.
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    pdf_key: Mapped[str] = mapped_column(String(512), nullable=False)
    pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    pdf_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    layout_snapshot: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_letters_party", "company_id", "party_id"),)
