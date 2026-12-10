"""A person's dashboard layout, one per person per company (D-DASH).

The dashboard is a page of widgets and the layout says which, in which order
and how wide. It is **per person and per company**: somebody who is a producer
in one company and crew in another has two dashboards, and the widgets they may
use differ with the role.

**No row until a person customizes.** A person who never pressed *Customize*
has no row and is shown the default layout for their role, which lives in code
(`services/dashboard_service.py`). That way an improvement to the defaults
reaches everybody who never changed theirs. *Reset to default* deletes the row.

The layout holds **types, sizes and settings only, never text**: titles are
looked up by type on the screen, in the person's display language, so
switching language or renaming a widget needs no change to stored data.

Not a business document, so nothing here is audited: it is a person's own
screen arrangement, and it grants no access (every widget reads through an
endpoint that checks the permission itself).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
except ImportError:
    from database import Base
from .company import CompanyScoped


class UserDashboard(CompanyScoped, Base):
    __tablename__ = "user_dashboards"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", name="uq_user_dashboards_user_company"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: `{"widgets": [{"id", "type", "size", "settings"}]}`. The order of the
    #: list is the order on the page.
    layout: Mapped[dict] = mapped_column(JSONB, nullable=False)
    #: So the format can move on without guessing what an old row means.
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class DashboardSnooze(CompanyScoped, Base):
    """One to-do a person hid for a week (DASH2): `item_key` is
    `kind:entity-id`, `until` the last day it stays hidden. Rows past their
    day are ignored and cleared on the next hide."""

    __tablename__ = "dashboard_snoozes"
    __table_args__ = (
        UniqueConstraint("user_id", "company_id", "item_key", name="uq_dashboard_snoozes_user_company_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_key: Mapped[str] = mapped_column(String(200), nullable=False)
    until: Mapped[date] = mapped_column(Date, nullable=False)
