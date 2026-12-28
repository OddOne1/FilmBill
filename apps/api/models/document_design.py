"""Document themes, layouts and images (D1).

Company-scoped tables, none ever deleted (`is_active` archives a theme
or a layout and removes an image):

* `document_themes` — the palette, the two font roles and the seven named
  text styles (`billing/documents/theme.py`). One DEFAULT per company, by a
  partial unique index; the name is unique among the active themes.
* `document_layouts` — the page and the rows (`billing/documents/model.py`),
  validated by the engine on every write. `kind` is `sheet` (call sheets),
  `letter` (quotes, invoices, credit notes) or `email` (DD4: the blocks of the
  mail they are sent with, `billing/documents/mail`). `version`
  counts saves. `theme_id` NULL means "the company's default theme".
* `document_layout_assignments` (DD1) — which letter or email layout a company
  uses for a document type and language (`email_quote` … are the mails). NULL language means "any language"; at
  most one active row per company, type and language. No row means the
  built-in default layout (`billing/documents/letter/default.py`).
* `document_theme_favourites` (DD2) — the theme a company prefers for one
  document type. A layout's own theme wins over it; it wins over the
  company's default theme. At most one active row per company and type.
* `document_assets` — images for logos and free text: PNG, JPEG or WebP,
  decoded and re-encoded by the server; never an SVG (an SVG can name
  outside URLs). The bytes live in the bucket; the row says what they are.
"""

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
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


LAYOUT_KINDS: tuple[str, ...] = ("sheet", "letter", "email")
#: The document types a theme can be the favourite for.
FAVOURITE_TYPES: tuple[str, ...] = ("quote", "invoice", "credit_note", "call_sheet")


class DocumentTheme(CompanyScoped, Base):
    __tablename__ = "document_themes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_key: Mapped[str] = mapped_column(String(120), nullable=False)
    palette: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    fonts: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    text_styles: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index(
            "uq_document_themes_company_name_active",
            "company_id",
            "name_key",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        Index(
            "uq_document_themes_company_default",
            "company_id",
            unique=True,
            postgresql_where=text("is_default AND is_active"),
        ),
    )


class DocumentLayout(CompanyScoped, Base):
    __tablename__ = "document_layouts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_key: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="sheet")
    theme_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_themes.id", ondelete="RESTRICT"), nullable=True
    )
    page: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    rows: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("kind IN ('sheet', 'letter', 'email')", name="ck_document_layouts_kind"),
        Index(
            "uq_document_layouts_company_name_active",
            "company_id",
            "kind",
            "name_key",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        Index("ix_document_layouts_theme", "theme_id"),
    )


class DocumentAsset(CompanyScoped, Base):
    __tablename__ = "document_assets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="image")
    s3_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    alt_text: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    original_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    uploaded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint("kind IN ('image')", name="ck_document_assets_kind"),
        CheckConstraint(
            "content_type IN ('image/png', 'image/jpeg', 'image/webp')", name="ck_document_assets_content_type"
        ),
        Index("ix_document_assets_company_active", "company_id", "is_active"),
    )


class DocumentLayoutAssignment(CompanyScoped, Base):
    __tablename__ = "document_layout_assignments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    #: `de`, `en`, or NULL for every language without a row of its own.
    language: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    layout_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_layouts.id", ondelete="RESTRICT"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "doc_type IN ('quote', 'invoice', 'credit_note', 'purchase_order', 'delivery_note', 'equipment_list', 'order_confirmation', 'dunning_letter', 'overtime_sheet', 'letter', "
            "'email_quote', 'email_invoice', 'email_credit_note', 'email_reminder', "
            "'email_call_sheet', 'email_crew', 'email_purchase_order', 'email_order_confirmation', "
            "'email_delivery_note', 'email_equipment_list', 'email_letter')",
            name="ck_document_layout_assignments_type",
        ),
        Index(
            "uq_document_layout_assignments_active",
            "company_id",
            "doc_type",
            text("coalesce(language, '')"),
            unique=True,
            postgresql_where=text("is_active"),
        ),
        Index("ix_document_layout_assignments_layout", "layout_id"),
    )


class DocumentThemeFavourite(CompanyScoped, Base):
    __tablename__ = "document_theme_favourites"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    theme_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_themes.id", ondelete="RESTRICT"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "doc_type IN ('quote', 'invoice', 'credit_note', 'call_sheet', 'purchase_order', "
            "'delivery_note', 'equipment_list', 'order_confirmation', 'dunning_letter', 'overtime_sheet', 'letter')",
            name="ck_document_theme_favourites_type",
        ),
        Index(
            "uq_document_theme_favourites_active",
            "company_id",
            "doc_type",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        Index("ix_document_theme_favourites_theme", "theme_id"),
    )
