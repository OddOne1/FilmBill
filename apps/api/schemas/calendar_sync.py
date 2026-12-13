"""Calendar sync (CAL1): what goes into a person's calendar and the address of their feed."""

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["strips", "days", "my_bookings", "due_dates"]


class CalendarFeedInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    created_at: dt.datetime
    last_fetched_at: Optional[dt.datetime] = None


class CalendarProjectChoice(BaseModel):
    project_id: uuid.UUID
    project_name: str
    mode: Literal["none", "only"]
    categories: list[Category]


class CalendarSettings(BaseModel):
    #: What this person may choose from (their role decides), in screen order.
    available: list[Category]
    #: Their global choice, limited to `available`.
    categories: list[Category]
    feed: Optional[CalendarFeedInfo] = None
    #: Projects with an own choice.
    projects: list[CalendarProjectChoice]
    #: How many entries the feed holds now, per category, after the global
    #: choice and every project choice.
    preview: dict[str, int]
    total: int


class CalendarCategoriesWrite(BaseModel):
    categories: list[Category] = Field(default_factory=list)


class CalendarFeedCreated(BaseModel):
    #: The only time the address is shown.
    url: str
    created_at: dt.datetime


class ProjectCalendarSync(BaseModel):
    project_id: uuid.UUID
    mode: Literal["follow", "none", "only"]
    #: For `only`: the chosen categories. Empty otherwise.
    categories: list[Category]
    available: list[Category]
    #: The person's global choice, which `follow` uses.
    global_categories: list[Category]
    #: What this project puts in the calendar now.
    effective: list[Category]
    #: Entries this project puts in the feed now, per category.
    preview: dict[str, int]


class ProjectCalendarSyncWrite(BaseModel):
    mode: Literal["follow", "none", "only"]
    categories: list[Category] = Field(default_factory=list)
