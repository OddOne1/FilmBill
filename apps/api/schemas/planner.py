"""The planner page (PL1)."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel

from .dashboard import CalendarEvent

PlannerLayer = Literal["days", "crew", "gear", "due", "tasks"]


class PlannerProject(BaseModel):
    id: uuid.UUID
    name: str
    project_number: str
    status: str


class PlannerSetup(BaseModel):
    """What the page can offer this person."""

    projects: list[PlannerProject]
    layers: list[PlannerLayer]


class PlannerEvents(BaseModel):
    events: list[CalendarEvent]
    #: True when there is more than one answer can hold.
    truncated: bool
