"""Time tracker (TT1): requests and responses. Hours travel as whole minutes
(`*_minutes`); the screen writes them as h:mm. Prices travel as strings."""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal, Optional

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
    #: Overtime not yet on an overtime sheet.
    open_overtime_minutes: int
    #: The overtime sheet this day's overtime is on; null = none.
    sheet_id: Optional[uuid.UUID] = None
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


class OvertimeRulesInfo(BaseModel):
    """The law (or agreement) a sheet is calculated with; `confirmed` false = nobody has compared the file with the source yet."""

    pack: str
    name: str
    confirmed: bool
    normal_daily_minutes: int
    max_daily_minutes: int
    overtime_surcharge_percent: Decimal
    rest_day_surcharge_percent: Decimal
    #: The surcharge above lasts this long after the normal day, then the later one applies; null = flat.
    overtime_first_minutes: Optional[int] = None
    overtime_later_surcharge_percent: Optional[Decimal] = None
    #: "HH:MM"; overtime inside this window takes at least the night surcharge; null = no night rule.
    night_start: Optional[str] = None
    night_end: Optional[str] = None
    night_overtime_surcharge_percent: Optional[Decimal] = None
    #: Surcharges on normal hours (OT4); null = the rules have none.
    night_surcharge_percent: Optional[Decimal] = None
    night_weekend_surcharge_percent: Optional[Decimal] = None
    saturday_surcharge_percent: Optional[Decimal] = None
    saturday_from: Optional[str] = None
    saturday_after_minutes: Optional[int] = None
    rest_day_rate_surcharge_percent: Optional[Decimal] = None
    source: str = ""


class OvertimeOpenGroup(BaseModel):
    """Days with overtime that are on no sheet yet, for one stop (null = the project level)."""

    stop_id: Optional[uuid.UUID] = None
    stop_name: Optional[str] = None
    people: int
    days: int
    #: Overtime minutes; a day that only owes a surcharge counts in `days` with none.
    minutes: int
    #: How many of the days carry a night, Saturday, Sunday or holiday surcharge.
    surcharge_days: int = 0


class SheetSummary(BaseModel):
    id: uuid.UUID
    title: str
    stop_id: Optional[uuid.UUID] = None
    stop_name: Optional[str] = None
    status: str
    line_count: int
    total: Decimal
    currency: str
    approved_at: Optional[dt.datetime] = None
    #: The draft invoice the lines are on; null = not yet.
    invoice_id: Optional[uuid.UUID] = None
    invoice_title: Optional[str] = None


class OvertimeOpen(BaseModel):
    #: Why no sheet can be made right now, in a sentence; null = one can.
    blocked_reason: Optional[str] = None
    tracking: bool
    all_in: bool
    base_hours: Decimal
    overtime_factor: Decimal
    rules: Optional[OvertimeRulesInfo] = None
    groups: list[OvertimeOpenGroup]
    sheets: list[SheetSummary]


class SheetLineResponse(BaseModel):
    id: uuid.UUID
    assignment_id: uuid.UUID
    work_date: dt.date
    person_name: str
    role_name: Optional[str] = None
    worked_minutes: int
    overtime_minutes: int
    #: overtime | night | saturday | day: what this line charges.
    kind: str
    #: weekday | saturday | rest_day | holiday
    day_kind: str
    #: Short engagement: this person gets no night or weekend surcharge on this sheet.
    exception: bool
    surcharge_percent: Decimal
    hourly_rate: Optional[Decimal] = None
    #: `hour` = the role's own hourly rate, `day` = its day rate / base hours, null = typed by a person.
    rate_source: Optional[str] = None
    #: Overtime: price with the surcharge; other kinds: the surcharge alone. Per day for `day`. Null while the price is missing.
    unit_price: Optional[Decimal] = None
    included: bool
    over_limit: bool


class SheetCharge(BaseModel):
    """One future invoice line: a person at one surcharge."""

    assignment_id: uuid.UUID
    person_name: str
    role_name: Optional[str] = None
    surcharge_percent: Decimal
    #: overtime | night | saturday | day
    kind: str
    minutes: int
    #: Hours, or days for `day`.
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


class SheetDetail(SheetSummary):
    base_hours: Decimal
    agreed_factor: Decimal
    rules: OvertimeRulesInfo
    lines: list[SheetLineResponse]
    charges: list[SheetCharge]


class SheetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: The stop the sheet is for; null = the project level.
    stop_id: Optional[uuid.UUID] = None


class SheetRate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignment_id: uuid.UUID
    #: Which price: per hour, or per day (the Sunday and holiday surcharge).
    per: Literal["hour", "day"] = "hour"
    #: The normal price; null clears it.
    hourly_rate: Optional[Decimal] = Field(default=None, ge=0, max_digits=18, decimal_places=2)


class SheetException(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignment_id: uuid.UUID
    short_engagement: bool


class SheetLineEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    included: bool


class InvoiceTarget(BaseModel):
    id: uuid.UUID
    title: Optional[str] = None
    stop_id: Optional[uuid.UUID] = None
    #: The final invoice of a billing plan: the lines go under "Changes and additions".
    plan_final: bool


class SheetInvoiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID


class SheetInvoiced(BaseModel):
    invoice_id: uuid.UUID
    lines: int
    sheet: SheetDetail
