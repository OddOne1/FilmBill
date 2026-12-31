"""Call sheets, their released revisions and their log (C1).

Three company-scoped tables (migration 0038), none ever deleted:

* `call_sheets` — one sheet for ONE strip and a chosen set of its days
  (`days`, ISO dates), in one `language`. It holds **its own copy** of the
  layout (`page`, `rows`, D1's schema) taken from a template when it was
  made, so editing the template later never changes the sheet and editing
  the sheet never changes the template; `source_layout_id` only says where
  it came from. `overrides` is what a person typed over the bound data
  (`services/callsheet_service.py`). `draft_version` counts saves and
  refuses a save over somebody else's newer one. Archived, never deleted.
* `call_sheet_revisions` — every sheet that went out: number 1, 2, 3 … per
  sheet, the **full resolved document** as it was printed (`snapshot`), the
  stored PDF (`pdf_key`, its sha256 and size) and the change sentences
  against the previous revision. **Append-only**, by a trigger written like
  `audit_events`' and `party_vat_checks`': UPDATE, DELETE and TRUNCATE raise.
* `call_sheet_events` — the release log: created, released, downloaded,
  marked sent (by hand: via, recipients, a note), reopened as a draft,
  duplicated. Append-only too.
"""

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    DDL,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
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


CALL_SHEET_LANGUAGES: tuple[str, ...] = ("en", "de")
EVENT_KINDS: tuple[str, ...] = (
    "created", "released", "downloaded", "marked_sent", "reopened_draft", "duplicated", "approved", "approval_stopped",
)
SENT_VIA: tuple[str, ...] = ("email", "whatsapp", "print", "in_person", "other")


class CallSheet(CompanyScoped, Base):
    __tablename__ = "call_sheets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    block_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_blocks.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False, server_default="en")
    days: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    theme_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_themes.id", ondelete="RESTRICT"), nullable=True
    )
    page: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    rows: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    source_layout_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_layouts.id", ondelete="SET NULL"), nullable=True
    )
    include_scheduled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    overrides: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    #: C2. This sheet's own weather settings; NULL follows the project's.
    weather_settings: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB(none_as_null=True), nullable=True)
    #: C2. The forecast last fetched for this sheet, per position
    #: (`services/weather_service.py`). A cache, not content: writing it moves
    #: neither `draft_version` nor `updated_at`. A released revision has its
    #: own copy in `snapshot`.
    weather: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB(none_as_null=True), nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    draft_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("language IN ('en', 'de')", name="ck_call_sheets_language"),
        Index("ix_call_sheets_company_project", "company_id", "project_id"),
        Index("ix_call_sheets_block", "block_id"),
    )


class CallSheetRevision(CompanyScoped, Base):
    __tablename__ = "call_sheet_revisions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_sheet_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_sheets.id", ondelete="RESTRICT"), nullable=False
    )
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    released_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: The sheet's `draft_version` this revision was released from.
    draft_version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    pdf_key: Mapped[str] = mapped_column(String(512), nullable=False)
    pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    pdf_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    changes: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")

    __table_args__ = (
        UniqueConstraint("call_sheet_id", "number", name="uq_call_sheet_revisions_number"),
        CheckConstraint("number >= 1", name="ck_call_sheet_revisions_number"),
        Index("ix_call_sheet_revisions_sheet", "call_sheet_id"),
    )


class CallSheetEvent(CompanyScoped, Base):
    __tablename__ = "call_sheet_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    call_sheet_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_sheets.id", ondelete="RESTRICT"), nullable=False
    )
    revision_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("call_sheet_revisions.id", ondelete="RESTRICT"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    actor: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")

    __table_args__ = (
        CheckConstraint(
            "kind IN ('created', 'released', 'downloaded', 'marked_sent', 'reopened_draft', 'duplicated', "
            "'approved', 'approval_stopped')",
            name="ck_call_sheet_events_kind",
        ),
        Index("ix_call_sheet_events_sheet", "call_sheet_id", "at"),
    )


#: The append-only triggers, written like `audit_events`' and
#: `party_vat_checks`'. **No percent sign anywhere in these strings**:
#: SQLAlchemy's `DDL` formats them, and a stray one is an error at create time.
APPEND_ONLY_FUNCTION = """
CREATE OR REPLACE FUNCTION call_sheet_history_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is append-only; '
                  || TG_OP || ' is not permitted on it',
        ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""


#: The one exception to "append-only", and it is narrow: an event row may be
#: deleted while its sheet has NEVER been released (no revision points at it).
#: Such a sheet can be deleted by a person; its events are only "created" and
#: "duplicated", nothing the crew was ever sent. The first release makes the
#: whole history permanent, and revisions themselves are never deletable. The
#: audit log keeps what the sheet was. No percent sign here either.
EVENTS_GUARD_FUNCTION = """
CREATE OR REPLACE FUNCTION call_sheet_events_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' AND NOT EXISTS (
        SELECT 1 FROM call_sheet_revisions r WHERE r.call_sheet_id = OLD.call_sheet_id
    ) THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is append-only; '
                  || TG_OP || ' is not permitted on it',
        ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""


def _triggers(table: str) -> str:
    row_function = "call_sheet_events_guard" if table == "call_sheet_events" else "call_sheet_history_append_only"
    return f"""
CREATE TRIGGER {table}_no_update_delete
    BEFORE UPDATE OR DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION {row_function}();

CREATE TRIGGER {table}_no_truncate
    BEFORE TRUNCATE ON {table}
    FOR EACH STATEMENT EXECUTE FUNCTION call_sheet_history_append_only();
"""


APPEND_ONLY_TABLES = ("call_sheet_revisions", "call_sheet_events")
APPEND_ONLY_TRIGGER_NAMES = tuple(
    name for table in APPEND_ONLY_TABLES for name in (f"{table}_no_update_delete", f"{table}_no_truncate")
)

event.listen(
    CallSheetRevision.__table__,
    "after_create",
    DDL(APPEND_ONLY_FUNCTION + _triggers("call_sheet_revisions")).execute_if(dialect="postgresql"),
)
event.listen(
    CallSheetEvent.__table__,
    "after_create",
    DDL(APPEND_ONLY_FUNCTION + EVENTS_GUARD_FUNCTION + _triggers("call_sheet_events")).execute_if(dialect="postgresql"),
)
