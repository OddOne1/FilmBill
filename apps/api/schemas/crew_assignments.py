"""Crew on the calendar (B2c-1): assignments, days, clashes, availability.

`day_rate` and every rate here is cost data: null, with `rates_visible:
false`, for a member without `budgets.view`. Clashes are warnings — every
response that can produce one lists them, and nothing is refused for one.
"""

import datetime as dt
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .location import LocationRef

from ..core.money import Money

AssignmentStatus = Literal["scheduled", "booked", "declined", "cancelled"]
DayState = Literal["free", "scheduled", "booked", "unavailable"]


class CrewClashResponse(BaseModel):
    """One thing a person's days run into. `message` is the sentence to show."""

    kind: Literal["assignment", "unavailable"]
    party_id: uuid.UUID
    party_name: str
    dates: list[dt.date]
    message: str
    assignment_id: Optional[uuid.UUID] = None
    project_id: Optional[uuid.UUID] = None
    project_name: Optional[str] = None
    project_number: Optional[str] = None
    block_id: Optional[uuid.UUID] = None
    strip_name: Optional[str] = None
    status: Optional[AssignmentStatus] = None
    unavailability_id: Optional[uuid.UUID] = None
    reason: Optional[str] = None
    start_date: Optional[dt.date] = None
    end_date: Optional[dt.date] = None


class CrewAssignmentDayResponse(BaseModel):
    date: dt.date
    #: This person's own call and wrap on the day, if set.
    call_time: Optional[dt.time] = None
    wrap_time: Optional[dt.time] = None
    #: Own, else the day's, else the strip's default.
    effective_call_time: Optional[dt.time] = None
    effective_wrap_time: Optional[dt.time] = None
    #: E-fixes. What an empty own field shows, greyed: the day's time, else
    #: the strip's default, with `"day"` / `"strip"` saying which; both null
    #: when nothing is set anywhere ("not set").
    inherited_call_time: Optional[dt.time] = None
    inherited_call_source: Optional[Literal["day", "strip"]] = None
    inherited_wrap_time: Optional[dt.time] = None
    inherited_wrap_source: Optional[Literal["day", "strip"]] = None
    #: The project day's type on that date (`shoot`, `travel` …), null for a
    #: date in the strip's range with no day row.
    day_type: Optional[str] = None


class CrewAssignmentResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    block_id: uuid.UUID
    party_id: uuid.UUID
    party_name: str
    #: UI-2: linked to a login — the booking row's "Team" chip.
    is_team_member: bool = False
    role_item_id: Optional[uuid.UUID] = None
    role_name: Optional[str] = None
    status: AssignmentStatus
    rates_visible: bool = False
    day_rate: Optional[Money] = None
    status_note: Optional[str] = None
    booked_on: Optional[dt.datetime] = None
    booked_by_name: Optional[str] = None
    days: list[CrewAssignmentDayResponse] = []
    clashes: list[CrewClashResponse] = []
    #: L1b. Where this person sleeps during this strip — their hotel stays
    #: in the project that overlap the strip's days, each with a Route link;
    #: only for a caller who may see hotels (`hotel_visible`).
    hotel_visible: bool = False
    hotel_stays: list["CrewHotelStay"] = []
    created_at: dt.datetime


class CrewHotelStay(BaseModel):
    """L1b. A stay as a crew row shows it. `route_link`: directions from the
    hotel to the effective location of the person's first day on this strip
    inside the stay — a link built by the server; nothing is fetched.
    E-fixes: `route_back_link` the other way, and `route_missing` the
    sentence why there is no route (never silent)."""

    stay_id: uuid.UUID
    hotel: LocationRef
    check_in: dt.date
    check_out: dt.date
    nights: int = 0
    route_link: Optional[str] = None
    route_back_link: Optional[str] = None
    route_missing: Optional[str] = None


CrewAssignmentResponse.model_rebuild()


class CrewBookingResponse(BaseModel):
    """One person on one strip as the Bookings views show it (Crew & Roles
    rework): who, where, as which role, on which days, and what each day is.
    No rates. `day_types[i]` belongs to `dates[i]` (null where the strip has
    no day row for it). Declined and cancelled entries are not listed."""

    id: uuid.UUID
    party_id: uuid.UUID
    party_name: str
    project_id: uuid.UUID
    project_name: str
    project_number: str
    block_id: uuid.UUID
    strip_name: str
    role_item_id: Optional[uuid.UUID] = None
    role_name: Optional[str] = None
    status: AssignmentStatus
    status_note: Optional[str] = None
    dates: list[dt.date] = []
    day_types: list[Optional[str]] = []
    clashes: list["CrewClashResponse"] = []


class PartyBookingsResponse(BaseModel):
    """A person's bookings in date order (first day) and their own "not
    available" periods, for the contact's Bookings tab."""

    party_id: uuid.UUID
    bookings: list[CrewBookingResponse] = []
    unavailability: list["UnavailabilityResponse"] = []


class CrewStripCounts(BaseModel):
    scheduled: int = 0
    booked: int = 0
    declined: int = 0
    #: How many of the people on the strip have at least one clash.
    with_clashes: int = 0


class CrewNewPerson(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party_id: uuid.UUID
    #: A catalog labor item. The day rate is copied from the person's
    #: effective rate in it.
    role_item_id: Optional[uuid.UUID] = None
    #: Omitted: every day of the strip that is not `off`.
    dates: Optional[list[dt.date]] = None


class CrewAssignmentsCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    people: list[CrewNewPerson] = Field(min_length=1, max_length=100)


class CrewAssignmentsCreated(BaseModel):
    assignments: list[CrewAssignmentResponse]
    #: Every clash of every new assignment, for one warning list.
    clashes: list[CrewClashResponse] = []


class CrewDayWish(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: dt.date
    call_time: Optional[dt.time] = None
    wrap_time: Optional[dt.time] = None


class CrewAssignmentUpdate(BaseModel):
    """Only the fields sent change. `days` replaces the ticked days (with
    their own call and wrap); a day left out is unticked."""

    model_config = ConfigDict(extra="forbid")

    role_item_id: Optional[uuid.UUID] = None
    day_rate: Optional[Money] = None
    days: Optional[list[CrewDayWish]] = None


class CrewStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["scheduled", "booked", "declined", "cancelled"]
    #: How a booking was confirmed ("by phone"), or why. Required to reopen
    #: a booking.
    note: Optional[str] = Field(default=None, max_length=2000)


class CrewBulkStatusChange(CrewStatusChange):
    assignment_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class CrewBulkSkipped(BaseModel):
    assignment_id: uuid.UUID
    party_name: str
    reason: str


class CrewBulkStatusResult(BaseModel):
    changed: int
    skipped: list[CrewBulkSkipped] = []
    assignments: list[CrewAssignmentResponse] = []


class ProjectCrewStrip(BaseModel):
    block_id: uuid.UUID
    strip_name: str
    type: str
    start_date: dt.date
    end_date: dt.date
    counts: CrewStripCounts
    assignments: list[CrewAssignmentResponse] = []


class ProjectCrewResponse(BaseModel):
    project_id: uuid.UUID
    rates_visible: bool
    strips: list[ProjectCrewStrip] = []


class AvailabilityEntry(BaseModel):
    kind: Literal["assignment", "unavailable"]
    status: Optional[AssignmentStatus] = None
    assignment_id: Optional[uuid.UUID] = None
    project_id: Optional[uuid.UUID] = None
    project_name: Optional[str] = None
    block_id: Optional[uuid.UUID] = None
    strip_name: Optional[str] = None
    unavailability_id: Optional[uuid.UUID] = None
    reason: Optional[str] = None
    #: UI-3 part 6: that day's own type on the strip (a travel day inside a
    #: shoot strip says "travel") — the planner colours the cell with it.
    day_type: Optional[str] = None
    #: The role the person is on the strip as, in the company's language.
    role_name: Optional[str] = None


class AvailabilityDay(BaseModel):
    date: dt.date
    state: DayState
    #: More than one thing on the day: a clash.
    clash: bool = False
    entries: list[AvailabilityEntry] = []


class AvailabilityPerson(BaseModel):
    party_id: uuid.UUID
    name: str
    roles: list[str] = []
    #: The effective rate in the role filtered by, else the lowest; null
    #: without `budgets.view`.
    rate: Optional[Money] = None
    days: list[AvailabilityDay] = []
    #: Counts over the range: how many days are free.
    free_days: int = 0
    #: R2. Linked to a login: the picker's "Team" chip.
    is_team_member: bool = False


class AvailabilityResponse(BaseModel):
    range_start: dt.date
    range_end: dt.date
    rates_visible: bool
    people: list[AvailabilityPerson] = []
    #: UI-2: how many people matched before `limit` cut the list.
    total: int = 0
    days_in_range: int = 0


class RoleAvailabilityDay(BaseModel):
    date: dt.date
    #: People booked / only scheduled on this day as this role (a person
    #: counts once). A person booked as another role does not count here.
    booked: int = 0
    scheduled: int = 0
    #: Holders of the role with nothing on this day: no booking in any role
    #: and no "not available" period.
    available: int = 0
    #: The most common production-day type among those bookings, for the
    #: cell's colour; null when nobody is booked.
    day_type: Optional[str] = None


class RoleAvailabilityRow(BaseModel):
    """One role title in the roles planner. `item_id` is null for the row
    "No role": bookings made without one (no capacity, no availability)."""

    item_id: Optional[uuid.UUID] = None
    name: str = ""
    #: How many active crew contacts hold the role.
    capacity: int = 0
    #: How many of them have nothing on ANY day of the range (no booking in
    #: any role, no "not available" period): "2 of 3 free" for a strip.
    free_throughout: int = 0
    days: list[RoleAvailabilityDay] = []


class RoleAvailabilityResponse(BaseModel):
    range_start: dt.date
    range_end: dt.date
    days_in_range: int = 0
    roles: list[RoleAvailabilityRow] = []


class UnavailabilityResponse(BaseModel):
    id: uuid.UUID
    party_id: uuid.UUID
    start_date: dt.date
    end_date: dt.date
    reason: Optional[str] = None
    note: Optional[str] = None
    created_at: dt.datetime


class UnavailabilityList(BaseModel):
    party_id: uuid.UUID
    periods: list[UnavailabilityResponse] = []


class UnavailabilityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: dt.date
    end_date: dt.date
    reason: Optional[str] = Field(default=None, max_length=255)
    note: Optional[str] = None


class UnavailabilityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: Optional[dt.date] = None
    end_date: Optional[dt.date] = None
    reason: Optional[str] = Field(default=None, max_length=255)
    note: Optional[str] = None


class RolePerson(BaseModel):
    party_id: uuid.UUID
    name: str


class RoleBookingsResponse(BaseModel):
    """A role's Bookings tab: the people who hold the role (so the free ones
    show too), their open bookings as that or any other role, and their own
    "not available" periods. No rates. A booking of one of them as a
    different role is still theirs: the question this answers is "who is
    free for a DoP", and somebody on a shoot as a gaffer is not."""

    item_id: uuid.UUID
    people: list[RolePerson] = []
    bookings: list[CrewBookingResponse] = []
    unavailability: list["UnavailabilityResponse"] = []


PartyBookingsResponse.model_rebuild()
RoleBookingsResponse.model_rebuild()
