"""Invoices and credit notes (I1): request and response shapes.

They extend the quote's (`schemas/quote.py`) because the document is the same:
the editor sends and receives the same lines, groups and adjustments. What is
added is what an invoice has and a quote does not: a due date, its payments,
the three numbers beside its gross, and where it came from.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .quote import FinalizeCheck, Language, QuoteDetail, QuoteSummary, _Strict

PaymentMethod = Literal["bank_transfer", "cash", "card", "other"]
DocKind = Literal["invoice", "credit_note"]


class InvoiceCreate(_Strict):
    """A free invoice: a customer, and everything else to be typed."""

    party_id: uuid.UUID
    project_id: Optional[uuid.UUID] = None
    title: Optional[str] = Field(default=None, max_length=255)
    language: Optional[Language] = None


class InvoiceFromQuote(_Strict):
    language: Optional[Language] = None


class InvoiceUpdate(_Strict):
    party_id: Optional[uuid.UUID] = None
    language: Optional[Language] = None
    view_mode: Optional[Literal["lines", "groups"]] = None
    due_date: Optional[date] = None
    service_period_start: Optional[date] = None
    service_period_end: Optional[date] = None
    title: Optional[str] = None
    payment_terms_choice: Optional[Literal["net14", "net30", "blank"]] = None
    payment_terms_text: Optional[str] = None
    intro_text: Optional[str] = None
    closing_text: Optional[str] = None
    reference: Optional[str] = None
    contact_user_id: Optional[uuid.UUID] = None
    contact_text: Optional[str] = None
    tax_override_code: Optional[str] = None
    tax_override_reason: Optional[str] = None
    project_id: Optional[uuid.UUID] = None
    credit_reason: Optional[str] = None


class InvoiceFinalizeRequest(_Strict):
    document_date: Optional[date] = None
    due_date: Optional[date] = None
    confirm_out_of_order: bool = False
    #: The user's confirmation of a service date FilmBill chose (today's).
    confirm_service_date: bool = False


class PaymentIn(_Strict):
    paid_on: date
    amount: str = Field(max_length=32, pattern=r"^\d{1,16}(\.\d{1,2})?$")
    method: PaymentMethod = "bank_transfer"
    note: Optional[str] = Field(default=None, max_length=2000)


class PaymentVoid(_Strict):
    reason: Optional[str] = Field(default=None, max_length=2000)


class CreditNoteCreate(_Strict):
    reason: Optional[str] = Field(default=None, max_length=2000)


class PaymentOut(BaseModel):
    id: uuid.UUID
    paid_on: date
    amount: str
    method: str
    note: Optional[str] = None
    created_at: datetime
    created_by_name: Optional[str] = None
    voided: bool
    void_reason: Optional[str] = None


class DocumentRef(BaseModel):
    """A document the screen links to: the quote an invoice came from, an
    invoice made from a quote, a credit note of an invoice."""

    id: uuid.UUID
    type: DocKind | Literal["quote"]
    number: Optional[str] = None
    version: int = 1
    status: str
    display_status: str
    gross: Optional[str] = None
    document_date: Optional[date] = None


class InvoiceSummary(QuoteSummary):
    type: DocKind
    due_date: Optional[date] = None
    paid: Optional[str] = None
    credited: Optional[str] = None
    open: Optional[str] = None


class InvoiceList(BaseModel):
    documents: list[InvoiceSummary]


class InvoiceDetail(QuoteDetail):
    type: DocKind
    due_date: Optional[date] = None
    paid: Optional[str] = None
    credited: Optional[str] = None
    open: Optional[str] = None
    credit_reason: Optional[str] = None
    #: True while the service date is today's, chosen by FilmBill (see migration 0047).
    service_date_assumed: bool = False
    source: Optional[DocumentRef] = None
    payments: list[PaymentOut] = []
    credit_notes: list[DocumentRef] = []
    #: Why a credit note cannot be started now (also the disabled button's reason).
    credit_refusal: Optional[str] = None
    creditable: Optional[str] = None


class ServiceDateAssumed(BaseModel):
    #: The day FilmBill put on the invoice as its service date.
    day: date
    message: str


class InvoiceFinalizeCheck(FinalizeCheck):
    """The quote's finalize dialog contents plus the due date the invoice
    would carry."""

    due_date: Optional[date] = None
    #: Set when the service date is today's date, chosen by FilmBill: the
    #: finalize dialog asks for a confirmation before it will send.
    service_date_assumed: Optional[ServiceDateAssumed] = None
