"""Purchase orders (PO1): request and response shapes. Money is a string on the wire."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..core.money import Money, Quantity
from .quote import EmailOut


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
    #: One of the company's tax codes, or none for a net-only line.
    tax_code_id: Optional[uuid.UUID] = None


class PurchaseOrderCreate(_Strict):
    budget_id: uuid.UUID
    party_id: uuid.UUID
    order_date: Optional[date] = None
    delivery_note: Optional[str] = Field(default=None, max_length=5000)
    payment_terms: Optional[str] = Field(default=None, max_length=200)
    notes_to_supplier: Optional[str] = Field(default=None, max_length=5000)
    #: Null follows the company's preset text; "" prints nothing.
    intro_text: Optional[str] = Field(default=None, max_length=5000)
    closing_text: Optional[str] = Field(default=None, max_length=5000)
    lines: list[PurchaseOrderLineIn] = Field(default_factory=list, max_length=200)


class PurchaseOrderUpdate(_Strict):
    """A draft, replaced whole: the lines sent are the lines it has afterwards."""

    party_id: uuid.UUID
    order_date: date
    delivery_note: Optional[str] = Field(default=None, max_length=5000)
    payment_terms: Optional[str] = Field(default=None, max_length=200)
    notes_to_supplier: Optional[str] = Field(default=None, max_length=5000)
    #: Null follows the company's preset text; "" prints nothing.
    intro_text: Optional[str] = Field(default=None, max_length=5000)
    closing_text: Optional[str] = Field(default=None, max_length=5000)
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
    tax_code_id: Optional[uuid.UUID] = None
    tax_code: Optional[str] = None
    tax_rate: Optional[Quantity] = None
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
    intro_text: Optional[str] = None
    closing_text: Optional[str] = None
    cancel_reason: Optional[str] = None
    issued_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    #: Net, as always: what is set aside on the budget.
    total: Money
    #: VAT and gross, from the calc engine. Both null while any line names no
    #: tax code, because then nobody has said what VAT applies.
    vat: Optional[Money] = None
    gross: Optional[Money] = None
    lines: list[PurchaseOrderLineOut]
    created_at: datetime
    #: What became of each email of this order, newest first (DD5b).
    emails: list[EmailOut] = []
    email_pending: bool = False


class PurchaseOrderTaxCode(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    rate: Quantity


class PurchaseOrderList(BaseModel):
    orders: list[PurchaseOrderOut]
    #: The company's active tax codes, for the order form's dropdown. Sent
    #: here because the tax settings route needs a permission an orderer may lack.
    tax_codes: list[PurchaseOrderTaxCode] = Field(default_factory=list)
