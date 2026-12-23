"""Crew confirm links (CL1): a no-login page where one crew member answers a booking.

Two company-scoped tables (migration 0067):

* `crew_links` — **one live link per crew assignment**, stable across every
  mail and message about the job. The address is a bearer secret: its SHA-256
  is the lookup key and the token itself is stored **encrypted**
  (`secrets_service`), so a producer can copy the link again later. Rotating
  `jwt_secret` makes every stored token undecryptable; the producer then makes
  a new link. A link grants one person's answer on one job and nothing else.
* `crew_link_events` — what happened to a link: created, asked by email,
  copied, reminded, answered, stopped. Never updated (a trigger refuses
  UPDATE and TRUNCATE). A row may go with its link when the project it belongs
  to is deleted for real (`ON DELETE CASCADE` from the assignment), which is
  the one narrow exception, like `call_sheet_events`.

Nothing here changes a booking by itself: the service applies the answer
through the same status path a producer uses (`crew_assignment_service`).
"""

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    DDL,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    event,
    func,
    text,
)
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


EVENT_KINDS: tuple[str, ...] = (
    "created",
    "sent_email",
    "copied",
    "reminded",
    "answered_yes",
    "answered_no",
    "change_requested",
    "acknowledged",
    "updates_on",
    "updates_off",
    "rotated",
    # The producer's "you're booked" and "not this time" emails (migration 0075).
    "told_booked",
    "told_filled",
)


class CrewLink(CompanyScoped, Base):
    __tablename__ = "crew_links"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crew_assignments.id", ondelete="CASCADE"), nullable=False
    )
    #: SHA-256 of the token; how the public page finds the row.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    #: The token, encrypted with `secrets_service`, so "Copy link" works any time.
    token_enc: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Whether the person gets the automatic emails of approved call sheets (CL4).
    updates_on: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    #: Diagnostic only. A mail scanner opens links, so this is never shown as "read".
    last_opened_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index(
            "uq_crew_links_assignment_live",
            "assignment_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index("ix_crew_links_assignment", "assignment_id"),
    )


class CrewLinkEvent(CompanyScoped, Base):
    __tablename__ = "crew_link_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    link_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crew_links.id", ondelete="CASCADE"), nullable=False
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    #: The producer who did it; empty for the crew member's own actions.
    actor: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: What the terms were when this happened (days, call and wrap, location, role).
    terms_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: For a call sheet acknowledgement (CL4): the revision.
    revision_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")

    __table_args__ = (
        CheckConstraint(
            "kind IN (" + ", ".join(f"'{k}'" for k in EVENT_KINDS) + ")",
            name="ck_crew_link_events_kind",
        ),
        Index("ix_crew_link_events_link", "link_id", "at"),
    )


#: No percent sign anywhere in these strings: SQLAlchemy's `DDL` formats them.
NO_UPDATE_FUNCTION = """
CREATE OR REPLACE FUNCTION crew_link_events_no_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is append-only; '
                  || TG_OP || ' is not permitted on it',
        ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""

NO_UPDATE_TRIGGERS = """
CREATE TRIGGER crew_link_events_no_update
    BEFORE UPDATE ON crew_link_events
    FOR EACH ROW EXECUTE FUNCTION crew_link_events_no_update();
CREATE TRIGGER crew_link_events_no_truncate
    BEFORE TRUNCATE ON crew_link_events
    FOR EACH STATEMENT EXECUTE FUNCTION crew_link_events_no_update();
"""

event.listen(
    CrewLinkEvent.__table__,
    "after_create",
    DDL(NO_UPDATE_FUNCTION).execute_if(dialect="postgresql"),
)
event.listen(
    CrewLinkEvent.__table__,
    "after_create",
    DDL(NO_UPDATE_TRIGGERS).execute_if(dialect="postgresql"),
)
