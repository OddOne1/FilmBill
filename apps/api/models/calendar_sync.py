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
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, String, Text, UniqueConstraint, func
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
        # One address per person, company and calendar (COMP2).
        UniqueConstraint("user_id", "company_id", "calendar", name="uq_calendar_feed_tokens_user_company_calendar"),
        UniqueConstraint("token_hash", name="uq_calendar_feed_tokens_token_hash"),
        CheckConstraint(
            "calendar IN ('choice', 'company', 'projects', 'people', 'equipment', 'mine')",
            name="ck_calendar_feed_tokens_calendar",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: SHA-256 (hex) of the token. The token itself is never stored.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    #: What the address shows: `choice` (what the person ticked in Settings →
    #: Calendars; the address CAL1 made) or one of the dashboard's calendars.
    calendar: Mapped[str] = mapped_column(String(16), nullable=False, server_default="choice")
    #: The language the feed's own words (day types, "due") are written in:
    #: the person's screen language when they last saved the settings.
    language: Mapped[str] = mapped_column(String(8), nullable=False, server_default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_fetched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class CalendarConnection(CompanyScoped, Base):
    """A calendar FilmBill pushes this person's entries into (CAL2).

    `google` holds an OAuth refresh token, `caldav` an app password; both are
    stored encrypted (`services/secrets_service`) and never leave the server.
    `calendar_url` is the CalDAV collection the entries are written to.
    """

    __tablename__ = "calendar_connections"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", "calendar_url", name="uq_calendar_connections_user_company_url"),
        CheckConstraint("provider IN ('google', 'caldav')", name="ck_calendar_connections_provider"),
        CheckConstraint("status IN ('active', 'needs_reconnect', 'error')", name="ck_calendar_connections_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    #: What the person sees: the Google address or the CalDAV user name.
    account: Mapped[str] = mapped_column(String(320), nullable=False)
    calendar_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    secret_enc: Mapped[str] = mapped_column(Text, nullable=False)
    #: The calendar's own name ("Work", "Dreh"), so a person with two calendars can tell them apart.
    label: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False, server_default="en")
    #: `active`: pushing. `needs_reconnect`: the provider refused our credentials.
    #: `error`: something else failed last time; the next run tries again.
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")
    #: A short sentence for the person (no secrets, no stack traces).
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    #: CAL3: FilmBill also reads when the person is busy in this calendar (days only, never titles).
    #: Off for calendars connected before this existed: nobody's calendar is read without their say.
    use_for_busy: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    #: All-day entries (birthdays, holidays) count as busy. Both switches default on (Mathias, 2026-12-12).
    all_day_busy: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    #: Tentative entries count as busy.
    tentative_busy: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    busy_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    #: A short sentence when the last read failed; empty when it worked.
    busy_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class ExternalBusy(CompanyScoped, Base):
    """One stretch of days a person is busy in their own calendar (CAL3).

    Days only: no title, no place, no guests. Replaced wholesale for a connection
    each time its calendar is read, and gone with the connection. The two flags
    are kept so the person's switches (all-day counts, tentative counts) apply
    when the rows are read, without another trip to the calendar.
    """

    __tablename__ = "external_busy"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calendar_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: First and last busy day (both inclusive), in the company's time zone.
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    tentative: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class CalendarEventLink(Base):
    """One entry FilmBill has written to one connected calendar.

    The link is how a later run knows what to update and what to delete. Not
    company-scoped on its own: it is reached only through its connection.
    """

    __tablename__ = "calendar_event_links"
    __table_args__ = (UniqueConstraint("connection_id", "uid", name="uq_calendar_event_links_connection_uid"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("calendar_connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    uid: Mapped[str] = mapped_column(String(255), nullable=False)
    #: SHA-256 of what was written (without the stamp), so an unchanged entry is not written again.
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    #: Last day of the entry: one that has aged out of the window is forgotten, not deleted from the calendar.
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    pushed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
