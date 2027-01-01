"""The document vault (V1)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .quote import EmailOut


class FolderOut(BaseModel):
    id: uuid.UUID
    parent_id: Optional[uuid.UUID] = None
    kind: Literal["company_root", "project_root", "stop_root", "folder"]
    name: str
    #: Set on a folder the project template made; the screen shows its translated name.
    template_key: Optional[str] = None
    project_id: Optional[uuid.UUID] = None
    stop_id: Optional[uuid.UUID] = None
    restricted: bool
    #: What the caller may do here: `view`, `edit` or `manage`.
    level: Literal["view", "edit", "manage"]
    #: True when the caller may open this folder but not the one above it (a
    #: folder shared with them by name): the screen lists it as an entry point.
    entry_point: bool = False
    file_count: int = 0
    expired_count: int = 0
    soon_count: int = 0
    position: int = 0


class FolderList(BaseModel):
    folders: list[FolderOut]
    #: No company folder exists yet, and the caller may make it (`POST /vault/open`).
    needs_setup: bool = False
    can_set_up: bool = False


class PathItem(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    template_key: Optional[str] = None
    #: False for an ancestor of a folder shared with the caller by name: shown as a name only.
    openable: bool = True


class FileVersionOut(BaseModel):
    version_no: int
    size_bytes: int
    content_type: str
    original_name: str
    valid_from: Optional[date] = None
    expires_on: Optional[date] = None
    note: Optional[str] = None
    uploaded_by: Optional[str] = None
    uploaded_at: datetime
    #: The app can show this version itself (a PDF or a picture); the others can only be downloaded.
    previewable: bool = False


class FileOut(BaseModel):
    id: uuid.UUID
    folder_id: uuid.UUID
    name: str
    kind: str
    party_id: Optional[uuid.UUID] = None
    party_name: Optional[str] = None
    tags: list[str] = []
    notes: Optional[str] = None
    version_no: int
    size_bytes: int
    content_type: str
    valid_from: Optional[date] = None
    expires_on: Optional[date] = None
    expiry_state: Literal["none", "ok", "soon", "expired"] = "none"
    #: A short-lived link to a thumbnail of a picture; None for anything else.
    thumb_url: Optional[str] = None
    #: Marked as no longer needed: no reminders, no counts.
    no_longer_needed: bool = False
    #: The person told when it runs out.
    owner_user_id: Optional[uuid.UUID] = None
    owner_name: Optional[str] = None
    #: In a project: the last shoot day this document does not cover (it runs out before), else None.
    ends_before_shoot: Optional[date] = None
    #: A browser can show this file in the page (PDF, JPG, PNG, WebP).
    previewable: bool = False
    uploaded_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None
    #: Where it lives, for search results and the trash.
    folder_name: Optional[str] = None
    project_id: Optional[uuid.UUID] = None
    can_edit: bool = False
    #: Whether this person may download the file or have it mailed: edit rights on the folder (D366). Without it the file can be looked at, not taken.
    can_download: bool = False


class FileDetail(FileOut):
    versions: list[FileVersionOut] = []
    path: list[PathItem] = []
    #: The emails this document went out with, newest first (V3).
    emails: list[EmailOut] = []
    #: How many notes carry this document (V3b), counting only notes this person can read.
    attached_notes: int = 0


class DuplicateOut(BaseModel):
    file_id: uuid.UUID
    name: str
    folder_id: uuid.UUID
    folder_name: str


class UploadOut(BaseModel):
    file: FileDetail
    #: Files holding exactly the same bytes that the caller may open: a warning, never a refusal.
    duplicates: list[DuplicateOut] = []


class AccessEntryOut(BaseModel):
    id: uuid.UUID
    user_id: Optional[uuid.UUID] = None
    user_name: Optional[str] = None
    role: Optional[str] = None
    level: Literal["view", "edit"]


class FolderDetail(BaseModel):
    folder: FolderOut
    path: list[PathItem]
    children: list[FolderOut]
    files: list[FileOut]
    #: How many members can open this folder, owner and admin included.
    audience: int
    #: Only for someone who may manage access; None otherwise.
    access: Optional[list[AccessEntryOut]] = None
    can_edit: bool
    can_manage: bool


class FolderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parent_id: uuid.UUID
    name: str = Field(min_length=0, max_length=200)


class FolderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=0, max_length=200)


class AccessEntryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: Optional[uuid.UUID] = None
    role: Optional[str] = None
    level: Literal["view", "edit"] = "view"


class AccessPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restricted: bool
    entries: list[AccessEntryIn] = []


class FileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, max_length=255)
    kind: Optional[str] = None
    party_id: Optional[uuid.UUID] = None
    notes: Optional[str] = Field(default=None, max_length=4000)
    tags: Optional[list[str]] = None
    #: Moves the document to another folder (both folders need edit rights).
    folder_id: Optional[uuid.UUID] = None
    no_longer_needed: Optional[bool] = None
    #: Who is told when it runs out; null means nobody.
    owner_user_id: Optional[uuid.UUID] = None


class VersionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid_from: Optional[date] = None
    expires_on: Optional[date] = None
    note: Optional[str] = Field(default=None, max_length=2000)


class LinkOut(BaseModel):
    url: str
    expires_in_seconds: int
    #: True when a browser can show it in the page; the link to download is separate.
    inline: bool


class SearchOut(BaseModel):
    files: list[FileOut]


class KindOut(BaseModel):
    id: uuid.UUID
    key: str
    #: A company's own name; None for a standard kind, whose name the screen translates.
    name: Optional[str] = None
    is_system: bool
    has_expiry: bool
    reminder_days: list[int]
    remind_after: bool
    notify_admins: bool
    is_active: bool
    #: Documents (not in the trash) of this kind.
    in_use: int = 0
    #: Of those, the ones whose current version has a valid-until date: the ones its reminders are about.
    in_use_dated: int = 0


class KindList(BaseModel):
    kinds: list[KindOut]
    #: The reminder days a document falls back to when it has no kind (after its kind was deleted).
    default_reminder_days: list[int] = []


class KindCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=0, max_length=80)
    has_expiry: bool = True
    reminder_days: list[int] = Field(default_factory=lambda: [60, 30, 14, 7], max_length=8)
    remind_after: bool = True
    notify_admins: bool = False


class KindUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, max_length=80)
    has_expiry: Optional[bool] = None
    reminder_days: Optional[list[int]] = Field(default=None, max_length=8)
    remind_after: Optional[bool] = None
    notify_admins: Optional[bool] = None
    is_active: Optional[bool] = None


class PersonOut(BaseModel):
    user_id: uuid.UUID
    name: str
    role: str


class PeopleOut(BaseModel):
    people: list[PersonOut]
    roles: list[str]


class TrashOut(BaseModel):
    files: list[FileOut]


class ScannerStatus(BaseModel):
    """Whether uploads are checked for viruses, and whether the scanner answers right now (D369)."""

    enabled: bool
    reachable: bool
    version: Optional[str] = None
