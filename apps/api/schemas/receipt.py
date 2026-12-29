"""The wire shapes of receipts (RC1). Money is a string in both directions."""

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..core.money import Money, Quantity

ReceiptStatus = Literal["open", "filed", "done"]
ReceiptPaidBy = Literal["company_card", "cash", "own_pocket"]


class ReceiptCost(BaseModel):
    """The cost entry a filed receipt points at. Shown to people with budget rights."""

    budget_id: uuid.UUID
    budget_name: str
    actual_id: uuid.UUID
    amount: Money
    incurred_on: date
    voided: bool


class ReceiptOut(BaseModel):
    id: uuid.UUID
    project_id: Optional[uuid.UUID] = None
    project_name: Optional[str] = None
    amount: Money
    currency: str
    note: Optional[str] = None
    paid_by: Optional[ReceiptPaidBy] = None
    status: ReceiptStatus
    uploaded_at: datetime
    uploaded_by_name: Optional[str] = None
    is_own: bool
    #: Only for own money: the person was paid back.
    paid_back: bool = False
    paid_back_at: Optional[datetime] = None
    can_mark_paid_back: bool = False
    original_name: str
    content_type: str
    size_bytes: int
    thumb_url: Optional[str] = None
    #: How many of the receipts you can see hold exactly this file.
    same_file_count: int = 1
    cost: Optional[ReceiptCost] = None
    can_change: bool
    can_delete: bool


class ReceiptList(BaseModel):
    items: list[ReceiptOut] = Field(default_factory=list)
    total: int
    #: The company's currency, for the upload form.
    currency: str
    sees_all: bool
    can_book: bool


class ReceiptUpdate(BaseModel):
    """A PATCH: only what is sent changes."""

    model_config = ConfigDict(extra="forbid")

    project_id: Optional[uuid.UUID] = None
    amount: Optional[Money] = None
    note: Optional[str] = Field(default=None, max_length=2000)
    paid_by: Optional[ReceiptPaidBy] = None


class ReceiptBook(BaseModel):
    """A new cost entry from a receipt. `amount` is net (D84)."""

    budget_id: uuid.UUID
    section_id: uuid.UUID
    line_id: Optional[uuid.UUID] = None
    commitment_id: Optional[uuid.UUID] = None
    party_id: Optional[uuid.UUID] = None
    payee_text: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=500)
    reference: Optional[str] = Field(default=None, max_length=128)
    amount: Money
    incurred_on: date
    paid_on: Optional[date] = None


class ReceiptAttach(BaseModel):
    budget_id: uuid.UUID
    actual_id: uuid.UUID


class ReceiptPaidBack(BaseModel):
    paid_back: bool


class ReceiptVatOption(BaseModel):
    """The receipt's total split at one of the company's VAT rates. A suggestion: the person can type another net."""

    rate: Quantity
    net: Money
    vat: Money


class ReceiptVat(BaseModel):
    options: list[ReceiptVatOption] = Field(default_factory=list)


class ReceiptLink(BaseModel):
    url: str
    #: The browser can show it inside the page (not for HEIC).
    inline: bool
