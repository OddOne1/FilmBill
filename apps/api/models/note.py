"""Notes on a project, a stop or a day, and who was @mentioned in them (N1).

A note is a message between team members, not a document: it is never printed,
never put on a call sheet and never mailed to a customer. It is working
material of the project and goes with it on delete.

* `project_id` is always set. `stop_id` and `day_id` are mutually exclusive
  (check constraint): a day belongs to a strip belongs to a stop, so the stop
  of a day note is *derived* and never stored twice.
* `day_date` keeps the date a day note was written for. If the day is removed
  (`day_id` is set to NULL by the database) the note stays on the project and
  still says which day it was about.
* `parent_id` makes a reply, one level deep: the parent must be a top-level
  note of the same project, and a reply takes its parent's scope.
* The body is plain text. A mention is `@[<user id>]` in the body; the
  `note_mentions` rows say who was told, so an edit notifies only the people it
  adds.
* Deleting is soft (`deleted_at`): the thread keeps its shape, the text is no
  longer sent to anyone.
"""

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func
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

NOTE_BODY_MAX = 4000


class ProjectNote(CompanyScoped, Base):
    __tablename__ = "project_notes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False
    )
    stop_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_stops.id", ondelete="SET NULL"), nullable=True
    )
    day_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_days.id", ondelete="SET NULL"), nullable=True
    )
    day_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_notes.id", ondelete="SET NULL"), nullable=True
    )
    author_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    #: Visible to owner, admin, accountant and producer only (staff do not see it).
    management_only: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    edited_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("stop_id IS NULL OR day_id IS NULL", name="ck_project_notes_one_scope"),
        Index("ix_project_notes_company_project_created", "company_id", "project_id", "created_at"),
        Index("ix_project_notes_parent", "parent_id"),
    )


class NoteMention(CompanyScoped, Base):
    __tablename__ = "note_mentions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_notes.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    notified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("note_id", "user_id", name="uq_note_mentions_note_user"),)


class NoteAttachment(CompanyScoped, Base):
    """A vault document attached to a note (V3b). The note stores a link, never a copy.

    The document keeps its own folder's access: a reader of the note who may
    not open the folder sees "a file you cannot open", never its name. A
    document moved to the trash stays attached and reads "File removed";
    restoring it brings it back.
    """

    __tablename__ = "note_attachments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_notes.id", ondelete="RESTRICT"), nullable=False
    )
    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=False
    )
    added_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("note_id", "file_id", name="uq_note_attachments_note_file"),
        Index("ix_note_attachments_file", "file_id"),
    )
