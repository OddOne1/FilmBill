"""The planner page (PL1)."""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .dashboard import CalendarEvent

PlannerLayer = Literal["days", "crew", "gear", "due", "tasks", "entries"]


class PlannerProject(BaseModel):
    id: uuid.UUID
    name: str
    project_number: str
    status: str


class PlannerSetup(BaseModel):
    """What the page can offer this person."""

    projects: list[PlannerProject]
    layers: list[PlannerLayer]
    #: PL4: whether this person may add and change company entries.
    can_edit_entries: bool = False


class PlannerEvents(BaseModel):
    events: list[CalendarEvent]
    #: True when there is more than one answer can hold.
    truncated: bool


class EntryGear(BaseModel):
    device_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=100000)


class EntryWrite(BaseModel):
    """A company entry as saved: everything it holds, not only what changed."""

    title: str = Field(max_length=200)
    start_date: dt.date
    end_date: dt.date
    note: Optional[str] = Field(default=None, max_length=4000)
    people: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    equipment: list[EntryGear] = Field(default_factory=list, max_length=200)


class EntryMove(BaseModel):
    """PL5: how many days later (negative: earlier) the whole entry moves."""

    days: int = Field(ge=-366, le=366)


class EntryPerson(BaseModel):
    id: uuid.UUID
    name: str


class EntryItem(BaseModel):
    device_id: uuid.UUID
    name: str
    quantity: int
    owned: int


class EntryResponse(BaseModel):
    id: uuid.UUID
    title: str
    start_date: dt.date
    end_date: dt.date
    note: Optional[str] = None
    #: Empty for somebody who may not see crew names, or equipment.
    people: list[EntryPerson]
    equipment: list[EntryItem]


class EntrySaved(BaseModel):
    entry: EntryResponse
    #: What the people and equipment already have on these days. Never a refusal.
    warnings: list[str]


class EntryDevice(BaseModel):
    id: uuid.UUID
    name: str
    owned: int


class EntryOptions(BaseModel):
    """Who and what can be put on an entry."""

    people: list[EntryPerson]
    equipment: list[EntryDevice]
