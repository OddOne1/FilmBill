"""Request and response shapes for the company year plan (YP1)."""

import uuid
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

from ..core.money import Money

YearPlanRowKind = Literal["invoices", "accepted_quotes", "billing", "sent_quotes", "project_costs", "entry"]
YearPlanDirection = Literal["in", "out"]
YearPlanFrequency = Literal["once", "monthly", "quarterly", "yearly", "salary14"]


class YearPlanItem(BaseModel):
    """One thing behind an automatic figure."""

    label: str
    net: Money
    gross: Money


class YearPlanCell(BaseModel):
    month: int
    net: Money
    gross: Money
    #: Somebody typed over the automatic figure.
    edited: bool
    auto_net: Money
    auto_gross: Money
    items: list[YearPlanItem]


class YearPlanRow(BaseModel):
    key: str
    #: The page words every kind but `entry`, which has its own `label`.
    kind: YearPlanRowKind
    direction: YearPlanDirection
    label: str
    entry_id: Optional[uuid.UUID] = None
    cells: list[YearPlanCell]
    total_net: Money
    total_gross: Money


class YearPlanTotals(BaseModel):
    """Twelve months, January first, and the year."""

    net: list[Money]
    gross: list[Money]
    total_net: Money
    total_gross: Money


class YearPlanBalance(BaseModel):
    """What is in the account at the end of each month."""

    net: list[Money]
    gross: list[Money]


class YearPlanEntryData(BaseModel):
    """A fixed cost or income typed by hand."""

    direction: YearPlanDirection
    label: str = Field(max_length=200)
    currency: str = Field(min_length=3, max_length=3)
    #: Without tax, per payment.
    amount: Money
    tax_rate: Money = Field(default="0", validate_default=True)
    frequency: YearPlanFrequency
    #: Any day of the month; only the month counts.
    first_month: date
    last_month: Optional[date] = None
    #: `salary14`: the months of the two extra payments.
    extra_month_1: Optional[int] = None
    extra_month_2: Optional[int] = None


class YearPlanEntry(YearPlanEntryData):
    id: uuid.UUID
    tax_rate: Money


class YearPlanResponse(BaseModel):
    year: int
    currency: str
    currencies: list[str]
    starting_balance: Money
    include_sent_quotes: bool
    project_tax_rate: Optional[Money] = None
    #: 1-12 in this year, 0 before it starts, 13 after it ended.
    current_month: int
    rows: list[YearPlanRow]
    total_in: YearPlanTotals
    total_out: YearPlanTotals
    result: YearPlanTotals
    balance: YearPlanBalance
    #: Sent and not yet accepted quotes expected this year.
    sent_net: Money
    sent_gross: Money
    #: Every typed row, also those with nothing in this year.
    entries: list[YearPlanEntry]


class YearPlanSettingsWrite(BaseModel):
    year: int
    currency: str = Field(min_length=3, max_length=3)
    starting_balance: Money
    include_sent_quotes: bool
    project_tax_rate: Optional[Money] = None


class YearPlanCellWrite(BaseModel):
    year: int
    currency: str = Field(min_length=3, max_length=3)
    row_key: str = Field(max_length=48)
    month: int = Field(ge=1, le=12)
    #: Empty brings the automatic figure back.
    net: Optional[Money] = None
    #: Empty keeps the tax of the automatic figure.
    gross: Optional[Money] = None
