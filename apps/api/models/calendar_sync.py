"""What a person wants in their calendar, and the secret address of their feed (CAL1).

Three small tables, all per person and per company:

* `calendar_sync_prefs` — the global choice: which **categories** of entries
  FilmBill puts in this person's calendar. No row means "everything my role
  allows", so a person who never opens the screen gets the whole picture.
* `calendar_project_overrides` — one project, one person: `none` (nothing from
  this project) or `only` (just these categories). No row means "follow my
  global choice". The project's own row goes with the project (`CASCADE`).
* `calendar_feed_tokens` — the secret address of the ICS feed. Only a hash of
  the token is stored; the address is shown once, when it is made.

Nothing here is a business document and none of it grants access: every entry
is read through the same permissions as the screens (`services/calendar_scope.py`
decides what a person may choose, the feed re-checks on every request).
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
except ImportError:
    from database import Base
from .company import CompanyScoped


class CalendarSyncPrefs(CompanyScoped, Base):
    __tablename__ = "calendar_sync_prefs"
    __table_args__ = (UniqueConstraint("user_id", "company_id", name="uq_calendar_sync_prefs_user_company"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: A list of category names (`services/calendar_scope.CATEGORIES`).
    categories: Mapped[list] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CalendarProjectOverride(CompanyScoped, Base):
    __tablename__ = "calendar_project_overrides"
    __table_args__ = (
        UniqueConstraint("user_id", "project_id", name="uq_calendar_project_overrides_user_project"),
        CheckConstraint("mode IN ('none', 'only')", name="ck_calendar_project_overrides_mode"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    #: For `only`: the categories. For `none`: empty.
    categories: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CalendarFeedToken(CompanyScoped, Base):
    __tablename__ = "calendar_feed_tokens"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", name="uq_calendar_feed_tokens_user_company"),
        UniqueConstraint("token_hash", name="uq_calendar_feed_tokens_token_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: SHA-256 (hex) of the token. The token itself is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    #: The language the feed's own words (day types, "due") are written in:
    #: the person's screen language when they last saved the settings.
    language: Mapped[str] = mapped_column(String(8), nullable=False, server_default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_fetched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
