"""Call sheets (C1): the sheet, its resolved data, revisions and the log.

The layout is D1's shape (`schemas/document_design`); the resolved data per
block is an open object whose shape each block type defines
(`billing/documents/sheet_blocks.py`), so it is typed loosely here and the
web app reads the fields it shows.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .document_design import LayoutPage, LayoutRow

Language = Literal["en", "de"]
SentVia = Literal["email", "whatsapp", "print", "in_person", "other"]
HideWhat = Literal["row", "phone", "email"]


class CallSheetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: uuid.UUID
    #: ISO dates of the strip; omitted = every day of the strip that is not off.
    days: Optional[list[dt.date]] = Field(default=None, max_length=120)
    #: A company sheet layout to start from; omitted = the standard call sheet.
    layout_id: Optional[uuid.UUID] = None
    #: Omitted = the project's main language, else English.
    language: Optional[Language] = None
    include_scheduled: bool = False
    name: Optional[str] = Field(default=None, max_length=120)


class WeatherSettings(BaseModel):
    """C2. How much weather a call sheet prints."""

    model_config = ConfigDict(extra="forbid")

    #: One line per day, or also every 3 hours / every hour from call to wrap.
    detail: Literal["day", "3h", "1h"]
    show: list[Literal["sky", "temp", "rain", "wind", "sun"]] = Field(min_length=1, max_length=5)
    #: Days after a block's day that get their own line.
    outlook_days: int = Field(ge=0, le=15)


class ProjectWeatherUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Null goes back to the app's defaults.
    settings: Optional[WeatherSettings] = None


class ProjectWeatherResponse(BaseModel):
    own: Optional[WeatherSettings] = None
    effective: WeatherSettings
    #: False: this server has no weather server set up.
    configured: bool


class WeatherRefresh(BaseModel):
    configured: bool
    updated: bool
    failed: bool


class CallSheetUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, max_length=120)
    days: Optional[list[dt.date]] = Field(default=None, max_length=120)
    language: Optional[Language] = None
    include_scheduled: Optional[bool] = None
    theme_id: Optional[uuid.UUID] = None
    #: C2. Sent as null: follow the project again. Left out: unchanged.
    weather_settings: Optional[WeatherSettings] = None
    expected_version: Optional[int] = None


class CallSheetRows(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page: Optional[LayoutPage] = None
    rows: list[LayoutRow] = Field(default_factory=list, max_length=120)
    expected_version: Optional[int] = None


class CallSheetDuplicate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)


class OverrideSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(max_length=64)
    #: A person's id, a row id, a location id, or `numbers` for emergency numbers.
    key: str = Field(max_length=120)
    field: str = Field(max_length=32)
    #: Text, a time `HH:MM`, `TBD`, or true/false for a hide flag.
    value: Any = None
    expected_version: Optional[int] = None


class OverrideReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(max_length=64)
    key: str = Field(max_length=120)
    #: Omitted = every value typed over on that line.
    field: Optional[str] = Field(default=None, max_length=32)
    expected_version: Optional[int] = None


class HideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_id: str = Field(max_length=64)
    key: str = Field(max_length=120)
    what: HideWhat
    hidden: bool
    expected_version: Optional[int] = None


class StripDay(BaseModel):
    date: dt.date
    type: str


class ApprovalSummary(BaseModel):
    """CL1: where a revision stands with its approval. Absent when nobody approved it (or it was stopped)."""

    #: `pending` (waiting for its time, can be stopped) or `live` (took effect).
    state: Literal["pending", "live"]
    send_mode: Literal["now", "at", "none"]
    approved_at: dt.datetime
    approved_by_name: Optional[str] = None
    #: When the mails are queued (pending only).
    due_at: Optional[dt.datetime] = None
    mails_queued: int = 0
    mails_sent: int = 0
    mails_failed: int = 0


class RevisionSummary(BaseModel):
    number: int
    released_at: dt.datetime
    released_by_name: Optional[str] = None
    note: Optional[str] = None
    changes: list[str]
    pdf_bytes: int
    pdf_sha256: str
    approval: Optional[ApprovalSummary] = None


class ApprovalPerson(BaseModel):
    assignment_id: uuid.UUID
    party_id: uuid.UUID
    name: str
    role_name: Optional[str] = None
    #: Where the mail goes (only for people who will be mailed).
    address: Optional[str] = None
    #: Why a person is not mailed: `no_link`, `updates_off` or `expired`.
    reason: Optional[Literal["no_link", "updates_off", "expired"]] = None


class ApprovalPreview(BaseModel):
    """What the Approve window shows. Reads only."""

    to: list[ApprovalPerson]
    no_email: list[ApprovalPerson]
    no_updates: list[ApprovalPerson]
    subject: str
    body: str
    language: Language
    grace_minutes: int
    changes: list[str]
    attachment_name: str
    attachment_bytes: int
    approval: Optional[ApprovalSummary] = None


class ApprovalRequest(BaseModel):
    send: Literal["now", "at", "none"] = "now"
    send_at: Optional[dt.datetime] = None
    subject: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=6000)


class CallSheetSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    block_id: uuid.UUID
    strip_name: str
    name: str
    language: Language
    days: list[dt.date]
    include_scheduled: bool
    is_active: bool
    draft_version: int
    latest_revision: Optional[RevisionSummary] = None
    #: CL1: the newest revision whose approval has taken effect: what the crew pages show.
    approved_revision: Optional[int] = None
    #: The draft was edited after the latest release (data changes in the
    #: system are not counted here; `GET …/changes` compares those too).
    draft_changed: bool
    created_at: dt.datetime
    updated_at: dt.datetime


class CallSheetDeleted(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID


class CallSheetList(BaseModel):
    call_sheets: list[CallSheetSummary]


class CallSheetResponse(CallSheetSummary):
    page: LayoutPage
    rows: list[LayoutRow]
    overrides: dict[str, Any]
    theme_id: Optional[uuid.UUID] = None
    source_layout_id: Optional[uuid.UUID] = None
    schema_version: int
    strip_days: list[StripDay]
    #: C2. The sheet's own weather settings (null: the project's) and what applies.
    weather_settings: Optional[WeatherSettings] = None
    weather_effective: WeatherSettings


class ResolvedWarning(BaseModel):
    message: str
    block_id: Optional[str] = None


class ResolvedResponse(BaseModel):
    language: Language
    days: list[dt.date]
    data: dict[str, dict[str, Any]]
    warnings: list[ResolvedWarning]


class CallSheetPreviewRequest(BaseModel):
    """What the editor has on screen, unsaved; omitted = the saved sheet."""

    model_config = ConfigDict(extra="forbid")

    page: Optional[LayoutPage] = None
    rows: Optional[list[LayoutRow]] = Field(default=None, max_length=120)
    theme_id: Optional[uuid.UUID] = None


class CallSheetPreviewResponse(BaseModel):
    html: str
    warnings: list[str]


class ReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Optional[str] = Field(default=None, max_length=2000)
    expected_version: Optional[int] = None


class RevisionDetail(RevisionSummary):
    snapshot: dict[str, Any]


class RevisionList(BaseModel):
    revisions: list[RevisionSummary]


class ChangesResponse(BaseModel):
    #: The revision the draft is compared with; null before the first release.
    base_revision: Optional[int] = None
    sentences: list[str]
    #: The blocks the sentences are about, so the editor can mark them.
    changed_blocks: list[str]


class PdfLink(BaseModel):
    url: str


class MarkSentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    via: SentVia
    recipients: str = Field(max_length=2000)
    note: Optional[str] = Field(default=None, max_length=2000)


class CallSheetEventResponse(BaseModel):
    kind: Literal[
        "created", "released", "downloaded", "marked_sent", "reopened_draft", "duplicated", "approved", "approval_stopped"
    ]
    at: dt.datetime
    actor_name: Optional[str] = None
    revision_number: Optional[int] = None
    payload: dict[str, Any]


class CallSheetEmailRequest(BaseModel):
    """One message per address, so the list may be a whole crew; there is no Cc."""

    model_config = ConfigDict(extra="forbid")

    to: list[str] = Field(max_length=100)
    cc: list[str] = Field(default_factory=list, max_length=30)
    subject: str = Field(max_length=1000)
    body: str = Field(max_length=20000)
    copy_to_me: bool = False
    send_again: bool = False


class EmailQueued(BaseModel):
    """How many messages were handed to the mail worker (one per address)."""

    queued: int


class EventList(BaseModel):
    events: list[CallSheetEventResponse]
