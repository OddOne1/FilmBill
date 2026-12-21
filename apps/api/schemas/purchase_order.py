"""Purchase orders (PO1): request and response shapes. Money is a string on the wire."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..core.money import Money, Quantity


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


PurchaseOrderStatus = Literal["draft", "issued", "closed", "cancelled"]


class PurchaseOrderLineIn(_Strict):
    description: str = Field(max_length=500)
    quantity: Quantity
    unit: Optional[str] = Field(default=None, max_length=32)
    unit_price: Quantity
    #: Where on the budget the money is set aside.
    section_id: uuid.UUID
    line_id: Optional[uuid.UUID] = None


class PurchaseOrderCreate(_Strict):
    budget_id: uuid.UUID
    party_id: uuid.UUID
    order_date: Optional[date] = None
    delivery_note: Optional[str] = Field(default=None, max_length=5000)
    payment_terms: Optional[str] = Field(default=None, max_length=200)
    notes_to_supplier: Optional[str] = Field(default=None, max_length=5000)
    lines: list[PurchaseOrderLineIn] = Field(default_factory=list, max_length=200)


class PurchaseOrderUpdate(_Strict):
    """A draft, replaced whole: the lines sent are the lines it has afterwards."""

    party_id: uuid.UUID
    order_date: date
    delivery_note: Optional[str] = Field(default=None, max_length=5000)
    payment_terms: Optional[str] = Field(default=None, max_length=200)
    notes_to_supplier: Optional[str] = Field(default=None, max_length=5000)
    lines: list[PurchaseOrderLineIn] = Field(max_length=200)


class PurchaseOrderCancel(_Strict):
    reason: str = Field(max_length=500)


class PurchaseOrderLineOut(BaseModel):
    id: uuid.UUID
    position: int
    description: str
    quantity: Quantity
    unit: Optional[str] = None
    unit_price: Quantity
    amount: Money
    section_id: uuid.UUID
    section_name: Optional[str] = None
    line_id: Optional[uuid.UUID] = None
    line_description: Optional[str] = None
    #: The commitment this line created when the order was issued.
    commitment_id: Optional[uuid.UUID] = None


class PurchaseOrderOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    budget_id: uuid.UUID
    party_id: uuid.UUID
    supplier_name: Optional[str] = None
    number: Optional[str] = None
    revision: int
    status: PurchaseOrderStatus
    order_date: date
    delivery_note: Optional[str] = None
    payment_terms: Optional[str] = None
    notes_to_supplier: Optional[str] = None
    cancel_reason: Optional[str] = None
    issued_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    total: Money
    lines: list[PurchaseOrderLineOut]
    created_at: datetime


class PurchaseOrderList(BaseModel):
    orders: list[PurchaseOrderOut]
