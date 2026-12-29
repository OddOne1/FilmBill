"""The document vault: folders, files and their versions (V1, docs/design/document-vault.md).

Four tables, all company-scoped, none hard-deleted by an endpoint:

* `vault_folders` — a tree. A folder is a **company root**, a **project root**,
  a **stop root** or an ordinary folder below one of them. Every folder of a
  project carries that project's id (and a stop's folders the stop's id), so a
  project's folders are one indexed query and the project delete can see them.
  A folder is *open* (it follows the role baseline) or `restricted` (only the
  people and roles listed in `vault_folder_access` may open it).
* `vault_folder_access` — who a restricted folder is shared with, and how far:
  `view` or `edit`. One row per person or per role.
* `vault_files` — one row per document. What the file *is* (its bytes) lives in
  its versions; "current" is the highest version number, so there is no
  circular key between a file and its current version.
* `vault_file_versions` — every upload. The stored bytes of a version never
  change (a replacement is a new version); only its dates and note may be
  corrected.

There is no `vault_kinds` table yet: a file's `kind` is one of `KINDS` below
and V2 turns the list into data a company can edit. Expiry dates are stored on
the version from the start; the reminders are V2.
"""

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
except ImportError:  # pragma: no cover - direct-import path for alembic
    from database import Base

try:
    from .company import CompanyScoped
except ImportError:  # pragma: no cover
    from models.company import CompanyScoped

#: Folder kinds. A root is made by the system and cannot be renamed, moved or
#: archived by hand (a project root's name follows the project).
FOLDER_KINDS = ("company_root", "project_root", "stop_root", "folder")
ROOT_KINDS = ("company_root", "project_root", "stop_root")

ACCESS_LEVELS = ("view", "edit")

#: (key, has_expiry). The seeded kinds of the design; V2 makes them data.
KINDS: tuple[tuple[str, bool], ...] = (
    ("permit", True),
    ("contract", False),
    ("insurance", True),
    ("location_agreement", True),
    ("release", False),
    ("risk_assessment", False),
    ("quote_received", True),
    ("photo", False),
    ("reference", False),
    ("other", False),
)
KIND_KEYS = tuple(k for k, _ in KINDS)
KINDS_WITH_EXPIRY = frozenset(k for k, e in KINDS if e)


class VaultFolder(CompanyScoped, Base):
    __tablename__ = "vault_folders"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vault_folders.id", ondelete="RESTRICT"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, server_default="folder")
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    #: Set on a folder the project template made, until somebody renames it;
    #: the screen shows the translated name for a key, so the template folders
    #: read in the person's language.
    template_key: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=True
    )
    stop_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_stops.id", ondelete="SET NULL"), nullable=True
    )
    restricted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("kind IN ('company_root','project_root','stop_root','folder')", name="ck_vault_folders_kind"),
        Index("ix_vault_folders_company_parent", "company_id", "parent_id"),
        Index("ix_vault_folders_company_project", "company_id", "project_id"),
        # One company root per company, one root per project and per stop.
        Index(
            "uq_vault_folders_company_root", "company_id", unique=True,
            postgresql_where=text("kind = 'company_root'"),
        ),
        Index(
            "uq_vault_folders_project_root", "project_id", unique=True,
            postgresql_where=text("kind = 'project_root'"),
        ),
        Index(
            "uq_vault_folders_stop_root", "stop_id", unique=True,
            postgresql_where=text("kind = 'stop_root'"),
        ),
    )


class VaultFolderAccess(CompanyScoped, Base):
    __tablename__ = "vault_folder_access"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    folder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vault_folders.id", ondelete="CASCADE"), nullable=False
    )
    #: Exactly one of the two: a person, or everybody holding a company role.
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    role: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    level: Mapped[str] = mapped_column(String(8), nullable=False, server_default="view")
    granted_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("level IN ('view','edit')", name="ck_vault_folder_access_level"),
        CheckConstraint(
            "(user_id IS NOT NULL AND role IS NULL) OR (user_id IS NULL AND role IS NOT NULL)",
            name="ck_vault_folder_access_subject",
        ),
        Index(
            "uq_vault_folder_access_user", "folder_id", "user_id", unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
        Index(
            "uq_vault_folder_access_role", "folder_id", "role", unique=True,
            postgresql_where=text("role IS NOT NULL"),
        ),
    )


class VaultFile(CompanyScoped, Base):
    __tablename__ = "vault_files"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    folder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vault_folders.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, server_default="other")
    #: Who the document concerns (the supplier of a quote, the owner of a
    #: location): a contact, optional.
    party_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("parties.id", ondelete="SET NULL"), nullable=True
    )
    tags: Mapped[Optional[list]] = mapped_column(ARRAY(String).with_variant(JSON, "sqlite"), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: The person warned about an expiry (V2); the uploader by default.
    owner_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    #: In the trash: set by a delete, cleared by a restore.
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (Index("ix_vault_files_company_folder", "company_id", "folder_id"),)


class VaultFileVersion(CompanyScoped, Base):
    __tablename__ = "vault_file_versions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vault_files.id", ondelete="RESTRICT"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    s3_key: Mapped[str] = mapped_column(String(500), nullable=False)
    thumb_key: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    valid_from: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    expires_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    uploaded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("file_id", "version_no", name="uq_vault_file_versions_no"),
        CheckConstraint("version_no >= 1", name="ck_vault_file_versions_no"),
        CheckConstraint("expires_on IS NULL OR valid_from IS NULL OR expires_on >= valid_from", name="ck_vault_file_versions_dates"),
        Index("ix_vault_file_versions_sha", "company_id", "sha256"),
    )
