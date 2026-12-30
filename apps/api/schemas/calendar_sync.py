"""Calendar sync (CAL1): what goes into a person's calendar and the address of their feed."""

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["strips", "days", "my_bookings", "crew", "equipment", "entries", "due_dates"]
#: What an address shows: `choice` (the person's own choices) or one of the dashboard's calendars.
FeedCalendar = Literal["choice", "company", "projects", "people", "equipment", "mine"]


class CalendarFeedInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    calendar: FeedCalendar = "choice"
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
    #: The addresses of the dashboard's calendars this person has made.
    calendar_feeds: list[CalendarFeedInfo] = []
    #: The dashboard calendars this person may make an address for.
    feed_calendars: list[FeedCalendar] = []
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


class CalendarConnectionOut(BaseModel):
    id: uuid.UUID
    provider: Literal["google", "caldav"]
    #: The Google address or the CalDAV user name.
    account: str
    #: The calendar's own name on its server (CalDAV); none for Google's main calendar.
    label: Optional[str] = None
    status: Literal["active", "needs_reconnect", "error"]
    #: A sentence for the person, never a technical message.
    last_error: Optional[str] = None
    last_synced_at: Optional[dt.datetime] = None
    #: Entries FilmBill has written to this calendar.
    entries: int
    #: CAL3: FilmBill also reads when the person is busy here (days only, never titles).
    use_for_busy: bool
    #: All-day entries count as busy; tentative entries count as busy.
    all_day_busy: bool
    tentative_busy: bool
    busy_synced_at: Optional[dt.datetime] = None
    #: A sentence when the last read failed.
    busy_error: Optional[str] = None
    #: How many stretches of busy days FilmBill is holding for this calendar.
    busy_entries: int

    model_config = ConfigDict(from_attributes=True)


class CalendarConnections(BaseModel):
    connections: list[CalendarConnectionOut]
    #: False until the server has a Google client (then the screen says so instead of a dead button).
    google_available: bool
    #: What must be entered as "Authorized redirect URI" in the Google project.
    google_redirect_uri: str


class GoogleStart(BaseModel):
    url: str


class CalendarBusyIn(BaseModel):
    """What a person chooses about reading their busy days; a field left out stays as it is."""

    use_for_busy: Optional[bool] = None
    all_day_busy: Optional[bool] = None
    tentative_busy: Optional[bool] = None


class CalendarImportEntry(BaseModel):
    """One upcoming entry of one of the person's calendars (CAL4). Read live, never stored."""

    key: str
    connection_id: uuid.UUID
    #: The calendar's own name, or its account.
    calendar: str
    title: str
    start_date: dt.date
    #: Last day, inclusive.
    end_date: dt.date
    all_day: bool
    #: "09:00" in the company's time zone; empty for an all-day entry.
    starts_at: str
    ends_at: str
    location: str


class CalendarImportList(BaseModel):
    entries: list[CalendarImportEntry]
    #: A sentence for each calendar that could not be read, so the list is not taken for the whole.
    problems: list[str]
    #: How many calendars the person has connected (none: the screen says how to connect one).
    calendars: int


class SyncQueued(BaseModel):
    queued: bool


class CaldavDiscoverIn(BaseModel):
    server_url: str = Field(max_length=500)
    username: str = Field(max_length=320)
    password: str = Field(max_length=500)


class CaldavCalendar(BaseModel):
    name: str
    url: str


class CaldavDiscovered(BaseModel):
    calendars: list[CaldavCalendar]


class CaldavConnectIn(BaseModel):
    username: str = Field(max_length=320)
    password: str = Field(max_length=500)
    #: One of the addresses `discover` answered with.
    calendar_url: str = Field(max_length=1000)
    name: Optional[str] = Field(default=None, max_length=200)


class CaldavPasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=500)
