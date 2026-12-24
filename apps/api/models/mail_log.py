"""One row per mail the instance tried to send, or decided not to (M1).

**What it is for.** Three different reasons a person sees no mail — the
message went out through a different server than the one they were watching,
the server refused it, or the system decided not to send at all — looked
identical before this table: the API always answered "code sent" and the only
record was a worker log line. Each row here says which of those happened.

**What it never holds:** a body, a code, a link token or a credential.
`subject` is stored with any code replaced by `••••••`, `transport` names the
server (`smtp host:port security` or `ses region`) and never a user name or a
password, and a `reset_code` row never carries the backup address in clear
(services/mail_log.py masks it). That is the whole reason a row is written by
one helper only — `services.mail_log.record_mail`.

**Instance level, admin only.** Mail settings belong to the installation,
not to a company, so the log does too; `company_id` is there for the
document mail of prompt 54 and is null for every account mail. Rows older
than 90 days are pruned by a beat task (`mail_log.prune`).

Not append-only, unlike `audit_events`: a queued row becomes `sent` or
`failed` when the worker finishes, and a retry updates the same row.
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
except ImportError:  # pragma: no cover
    from database import Base


class MailLog(Base):
    __tablename__ = "mail_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    #: services.mail_log.MAIL_KINDS
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    to_address: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    from_address: Mapped[Optional[str]] = mapped_column(String(320), nullable=True)
    #: With any code replaced by `••••••`.
    subject: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    #: services.mail_log.MAIL_STATUSES
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    #: `smtp host:port security` or `ses region`. Never a credential.
    transport: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    #: The server's reply line, the exception text or the reason it was not
    #: sent; at most 500 characters.
    detail: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    task_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, unique=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    company_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    #: The document a `document` mail carries (Q3), so a quote can list its
    #: own mail without anyone reading the instance-level log.
    document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    #: The same for a purchase order's mail to its supplier (DD5b).
    purchase_order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True, index=True
    )
