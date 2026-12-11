"""The wire shapes for the stops of a project (multi-stop projects)."""

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..models.project import STOP_STATUSES

StopStatus = Literal["planning", "confirmed", "done", "cancelled"]
MoveKind = Literal["strip", "budget", "document"]

assert set(StopStatus.__args__) == set(STOP_STATUSES), (
    "schemas/project_stop.py lists different stop statuses from models/project.py"
)


class StopCounts(BaseModel):
    strips: int = 0
    budgets: int = 0
    quotes: int = 0
    #: Invoices and credit notes.
    invoices: int = 0
    call_sheets: int = 0


class StopResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    position: int
    status: str
    client_party_id: Optional[uuid.UUID] = None
    #: Resolved for the screen; empty means the project's customer applies.
    client_name: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    #: Derived from the stop's strips; both None while it has none.
    start_date: Optional[dt.date] = None
    end_date: Optional[dt.date] = None
    counts: StopCounts = Field(default_factory=StopCounts)
    created_at: dt.datetime
    updated_at: dt.datetime


class StopList(BaseModel):
    stops: list[StopResponse]
    #: What the project calls its stops, as stored (None = the app's default).
    stop_label: Optional[str] = None
    stop_label_plural: Optional[str] = None
    #: Project-level things that exist and could move into a first stop, so the
    #: dialog can say "2 budgets, 1 quote" without a second request.
    project_level: StopCounts = Field(default_factory=StopCounts)


class MoveIntoNew(BaseModel):
    """The first-stop choices: what already on the project moves into the new stop."""

    model_config = ConfigDict(extra="forbid")

    strips: bool = False
    budgets: bool = False
    quotes: bool = False
    invoices: bool = False


class StopCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    status: StopStatus = "planning"
    client_party_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    move: Optional[MoveIntoNew] = None


class StopUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    status: Optional[StopStatus] = None
    client_party_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    position: Optional[int] = Field(default=None, ge=0)


class StopMoveRequest(BaseModel):
    """Preview a move, or carry it out.

    `confirm` is false by default: a request without it changes nothing and
    returns the plan, which is what the confirmation window shows. The second,
    explicit request with `confirm: true` is the move.
    """

    model_config = ConfigDict(extra="forbid")

    kind: MoveKind
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    #: None = project level.
    to_stop_id: Optional[uuid.UUID] = None
    confirm: bool = False
    reason: Optional[str] = Field(default=None, max_length=500)


class StopMoveItem(BaseModel):
    kind: str
    id: uuid.UUID
    label: str
    from_stop_id: Optional[uuid.UUID] = None
    to_stop_id: Optional[uuid.UUID] = None
    #: A finalized document: its content is not touched by the move.
    finalized: bool = False
    #: Travels with a row that was asked for (another version, a credit note).
    follows: bool = False
    #: Already listed where it is going, so nothing changes for it.
    unchanged: bool = False


class StopMoveResponse(BaseModel):
    moved: bool
    to_stop_id: Optional[uuid.UUID] = None
    to_stop_name: Optional[str] = None
    items: list[StopMoveItem]
    notes: list[str] = Field(default_factory=list)
    changed: int = 0
