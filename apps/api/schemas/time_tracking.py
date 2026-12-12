"""Time tracker (TT1): requests and responses. Hours travel as whole minutes
(`*_minutes`); the screen writes them as h:mm. Prices travel as strings."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class TimeEntryResponse(BaseModel):
    id: uuid.UUID
    assignment_id: uuid.UUID
    work_date: dt.date
    start_time: dt.time
    end_time: dt.time
    break_minutes: int
    worked_minutes: int
    #: Beyond the project's base hours; 0 on an all-in project.
    overtime_minutes: int
    #: Overtime not yet offered in a draft quote.
    open_overtime_minutes: int
    note: Optional[str] = None


class TimePerson(BaseModel):
    assignment_id: uuid.UUID
    party_id: uuid.UUID
    name: str
    role_name: Optional[str] = None
    strip_name: Optional[str] = None
    stop_id: Optional[uuid.UUID] = None
    stop_name: Optional[str] = None


class TimeDayRow(BaseModel):
    person: TimePerson
    #: The call and wrap already planned for this person that day; the
    #: screen offers them as the starting point.
    planned_call: Optional[dt.time] = None
    planned_wrap: Optional[dt.time] = None
    entry: Optional[TimeEntryResponse] = None


class TimeDay(BaseModel):
    date: dt.date
    base_hours: Decimal
    overtime_all_in: bool
    default_break_minutes: int
    rows: list[TimeDayRow]


class TimeSummaryRow(BaseModel):
    person: TimePerson
    days: int
    worked_minutes: int
    overtime_minutes: int
    open_overtime_minutes: int


class TimeSummary(BaseModel):
    base_hours: Decimal
    overtime_all_in: bool
    rows: list[TimeSummaryRow]


class TimeEntryWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignment_id: uuid.UUID
    work_date: dt.date
    start_time: dt.time
    end_time: dt.time
    #: Left out = the project's default break (or the entry's own, when it exists).
    break_minutes: Optional[int] = Field(default=None, ge=0, le=1440)
    note: Optional[str] = Field(default=None, max_length=500)


class OvertimeDay(BaseModel):
    date: dt.date
    minutes: int


class OvertimePersonResponse(BaseModel):
    person: TimePerson
    minutes: int
    days: list[OvertimeDay]
    #: A suggestion, never a price the customer sees without the person confirming it.
    hourly_rate: Optional[Decimal] = None
    #: `hour` = the role's own hourly rate, `day` = derived from its day rate.
    rate_source: Optional[str] = None


class OvertimeGroupResponse(BaseModel):
    stop_id: Optional[uuid.UUID] = None
    stop_name: Optional[str] = None
    customer_id: Optional[uuid.UUID] = None
    customer_name: Optional[str] = None
    people: list[OvertimePersonResponse]


class OvertimeOpen(BaseModel):
    base_hours: Decimal
    overtime_factor: Decimal
    groups: list[OvertimeGroupResponse]


class OvertimeLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignment_id: uuid.UUID
    hourly_rate: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


class OvertimeQuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: The stop the overtime belongs to; null = the project level.
    stop_id: Optional[uuid.UUID] = None
    lines: list[OvertimeLine] = Field(min_length=1)
    title: Optional[str] = Field(default=None, max_length=255)


class OvertimeQuoteResponse(BaseModel):
    quote_id: uuid.UUID
    title: Optional[str] = None
    people: int
    minutes: int
