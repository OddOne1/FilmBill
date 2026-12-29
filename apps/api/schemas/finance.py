"""Request and response shapes for the finance overview (FIN1)."""

import uuid
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel

from ..core.money import Money

FinanceTab = Literal["categories", "items", "people", "customers", "projects"]


class FinanceRow(BaseModel):
    """One line of a tab. Every figure is the API's; the page only shows it."""

    key: str
    label: str
    #: A category's parent, in the tree order the rows come in.
    parent_key: Optional[str] = None
    depth: int = 0
    revenue: Money
    cost: Money
    #: Revenue minus cost.
    margin: Money
    #: Margin as a share of revenue; none when there is no revenue.
    margin_percent: Optional[Money] = None
    #: Only when quotes are included: what open quotes still offer.
    quoted: Optional[Money] = None
    #: Crew still to be paid, worked out in advance (days x day rate). None
    #: when nothing is planned in the period.
    planned: Optional[Money] = None
    #: People tab: days booked in the period.
    days: Optional[int] = None
    #: Not a real thing: "No category", "Adjustments and fees", and so on.
    special: bool = False
    #: A typed payee that is not a contact.
    not_a_contact: bool = False


class FinancePartial(BaseModel):
    """Invoices paid in part: not revenue yet, flagged so they are not missed."""

    count: int
    #: What was received so far, gross (what the customer paid).
    received: Money
    #: What is still open on them, gross.
    open: Money


class FinanceFlowPart(BaseModel):
    #: `profit`, `loss` and `other` have no label of their own: the page words them.
    kind: Literal["revenue", "cost", "deduction", "profit", "loss", "other"]
    key: str
    label: str
    amount: Money
    #: Share of the flow's total in percent, for drawing.
    share: Money


class FinanceFlow(BaseModel):
    """Where the money came from (`sources`) and went (`uses`). Both sides add
    up to `total`."""

    total: Money
    sources: list[FinanceFlowPart]
    uses: list[FinanceFlowPart]


class FinanceResponse(BaseModel):
    tab: FinanceTab
    currency: str
    #: Every currency that has figures in the period; one is shown at a time.
    currencies: list[str]
    include_quotes: bool
    revenue: Money
    cost: Money
    margin: Money
    margin_percent: Optional[Money] = None
    quoted: Optional[Money] = None
    planned: Optional[Money] = None
    partly_paid: Optional[FinancePartial] = None
    #: Only some projects are shown: a producer sees what was shared with them.
    limited: bool = False
    rows: list[FinanceRow]
    #: The same for every tab; none when there is nothing to draw.
    flow: Optional[FinanceFlow] = None
    #: Invoices or quotes that could not be read and were left out.
    unavailable: int = 0
    #: More documents matched than were read.
    truncated: bool = False


class FinanceDetailRow(BaseModel):
    kind: Literal["revenue", "quoted", "cost", "planned"]
    amount: Money
    on: date
    label: str
    #: invoice, credit_note, quote or cost.
    source: Literal["invoice", "credit_note", "quote", "cost", "planned"]
    source_id: uuid.UUID
    number: Optional[str] = None
    note: Optional[str] = None
    project_id: Optional[uuid.UUID] = None


class FinanceDetailResponse(BaseModel):
    tab: FinanceTab
    key: str
    label: str
    currency: str
    rows: list[FinanceDetailRow]


class FinanceProducer(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    #: Whether this producer may see the project's finances.
    shared: bool


class FinanceAccessResponse(BaseModel):
    producers: list[FinanceProducer]


class FinanceAccessWrite(BaseModel):
    """The producers who may see the project's finances: this list, exactly."""

    user_ids: list[uuid.UUID]
