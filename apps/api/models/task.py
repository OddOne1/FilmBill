"""Tasks of a project, and the log of the daily reminder that told people (N2).

A task is a small piece of work with **one creator, one owner and at most one
due date**. It belongs to a project (and optionally to one stop of it) or to
no project at all, a general task, and never
to a note or a document: the person who writes a note may *offer* to make a
task from it, but the two are separate rows.

* `status` is `open` or `done`. Ticking and unticking keep who did it
  (`done_by_id`, `done_at`), because staff may tick off each other's tasks
  and the screen says who did.
* `assigned_at` / `assigned_by_id` say when the owner last changed and who
  changed it; `changed_*` say who last ticked or reopened it. They exist for
  the daily reminder's "what changed for you" part and are overwritten, not a
  history. The history is the audit log.
* Deleting a task is real (it is working material, not a record), and writes
  an audit event.

`task_digest_log` makes the daily reminder idempotent: one row per person,
company, slot (time + zone + days ahead) and local day. A second beat run in
the same window finds the row and sends nothing.
"""

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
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

TASK_TITLE_MAX = 255
TASK_DETAILS_MAX = 4000
TASK_STATUSES = ("open", "done")


class ProjectTask(CompanyScoped, Base):
    __tablename__ = "project_tasks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    #: NULL for a general task: one that belongs to no project (PL2).
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=True
    )
    stop_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_stops.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(TASK_TITLE_MAX), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: The one person who is to do it. NULL only when that person's account was deleted.
    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: A calendar date, no time of day: "due on the 12th" means the 12th wherever you are.
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(8), nullable=False, server_default="open")
    done_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    done_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: Last tick or untick: when, by whom, and which of the two (`done` / `reopened`).
    changed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    changed_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    changed_kind: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    #: The starter list item this task came from (`permit` …), so adding the
    #: starter tasks twice does not make duplicates even after a rename.
    starter_key: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("status IN ('open', 'done')", name="ck_project_tasks_status"),
        Index("ix_project_tasks_company_project", "company_id", "project_id"),
        Index("ix_project_tasks_owner_open", "owner_id", "status"),
    )


class TaskDigestLog(CompanyScoped, Base):
    __tablename__ = "task_digest_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    #: `HH:MM|<zone>|<days ahead>` — one reminder per person per slot per local day.
    slot: Mapped[str] = mapped_column(String(96), nullable=False)
    local_date: Mapped[date] = mapped_column(Date, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")

    __table_args__ = (
        UniqueConstraint("user_id", "company_id", "slot", "local_date", name="uq_task_digest_log_slot_day"),
    )
