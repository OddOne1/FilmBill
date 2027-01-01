"""Crew confirm links (CL1): the public page and the producer's side of it."""

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field

#: `available` is a yes that nobody has booked yet; `yes` is booked.
State = Literal["ask", "available", "yes", "no", "cancelled", "expired"]


# ─── The public page ────────────────────────────────────────────────────────


class CrewLinkDay(BaseModel):
    date: dt.date
    call_time: Optional[dt.time] = None
    wrap_time: Optional[dt.time] = None
    location: Optional[str] = None
    day_type: str


class CrewLinkSheet(BaseModel):
    """A call sheet the producer APPROVED, with this person on it: the latest revision only."""

    sheet_id: uuid.UUID
    name: str
    revision: int
    released_at: dt.datetime
    approved_at: dt.datetime
    #: The person pressed "Got it" for this revision.
    acknowledged: bool


class CrewLinkPage(BaseModel):
    """Everything the page may show. No rate, no budget, no other person."""

    state: State
    language: Literal["en", "de"]
    person_name: str
    company_name: str
    company_phone: Optional[str] = None
    contact_name: Optional[str] = None
    #: Only while there is a job to show (not cancelled, not expired).
    project_name: Optional[str] = None
    strip_name: Optional[str] = None
    role_name: Optional[str] = None
    location: Optional[str] = None
    map_url: Optional[str] = None
    google_map_url: Optional[str] = None
    days: list[CrewLinkDay] = []
    #: What the person must send back with their answer.
    terms_hash: Optional[str] = None
    #: The producer changed the job after the person was asked.
    changed: bool = False
    answered_at: Optional[dt.datetime] = None
    reason: Optional[str] = None
    change_requested: bool = False
    updates_on: bool = False
    #: Only for a booked person: the latest approved call sheet(s) with this person on them.
    call_sheets: list[CrewLinkSheet] = []


class CrewLinkAnswer(BaseModel):
    answer: Literal["yes", "no"]
    terms_hash: str = Field(min_length=1, max_length=64)
    reason: Optional[str] = Field(default=None, max_length=500)


class CrewLinkChangeRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=500)


class CrewLinkUpdates(BaseModel):
    on: bool


# ─── The producer's side ────────────────────────────────────────────────────


class CrewLinkInfo(BaseModel):
    url: str
    expires_at: dt.datetime
    #: A ready sentence with the link, in the person's language, to paste into a messenger.
    message: str


class CrewLinkChip(BaseModel):
    assignment_id: uuid.UUID
    party_id: uuid.UUID
    status: str
    has_link: bool
    #: When the person was last told about the job, and how: `email` or `copied`.
    asked_at: Optional[dt.datetime] = None
    asked_via: Optional[Literal["email", "copied"]] = None
    answer: Optional[Literal["yes", "no"]] = None
    answered_at: Optional[dt.datetime] = None
    reason: Optional[str] = None
    change_requested: bool = False
    updates_on: bool = False
    expired: bool = False
    #: The job changed after the person was last asked.
    changed: bool = False
    #: The latest approved call sheet revision with this person on it, and whether they pressed "Got it" for it.
    call_sheet_revision: Optional[int] = None
    call_sheet_acknowledged: bool = False
    #: The outcome they were emailed: "you're booked", or "not this time".
    told: Optional[Literal["booked", "filled"]] = None
    told_at: Optional[dt.datetime] = None


class CrewLinkChips(BaseModel):
    chips: list[CrewLinkChip]


class AskSuggestion(BaseModel):
    address: str
    label: Optional[str] = None


class AskCompose(BaseModel):
    to: list[str]
    suggestions: list[AskSuggestion]
    subject: str
    body: str
    link: str
    language: Literal["en", "de"]
    warnings: list[str] = []


class AskRequest(BaseModel):
    to: list[str] = Field(max_length=10)
    subject: str = Field(max_length=300)
    body: str = Field(max_length=6000)
    kind: Literal["ask", "remind", "booked", "filled"] = "ask"


class AskQueued(BaseModel):
    queued: int
