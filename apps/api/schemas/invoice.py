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


class InvoiceOvertimeSheet(BaseModel):
    """An approved overtime sheet on an invoice, which can be attached to its mail (DD6d)."""

    id: uuid.UUID
    title: str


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
    head_style: Optional[Literal["letter", "compact"]] = None
    due_date: Optional[date] = None
    service_period_start: Optional[date] = None
    service_period_end: Optional[date] = None
    title: Optional[str] = None
    payment_terms_choice: Optional[Literal["net14", "net30", "blank"]] = None
    payment_terms_text: Optional[str] = None
    intro_text: Optional[str] = None
    closing_text: Optional[str] = None
    notes_text: Optional[str] = None
    extra_text: Optional[str] = None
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
    #: Needed only when the amount is more than what is open (rounding, a currency difference).
    overpayment_reason: Optional[str] = Field(default=None, max_length=500)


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


class EInvoiceInfo(_Strict):
    """What a finalized invoice or credit note carries as structured data."""

    #: `PDF/A-3b` when the stored PDF is an archival PDF; None before this existed.
    pdf_conformance: Optional[str] = None
    #: The structured XML is inside the PDF (Factur-X / ZUGFeRD, EN 16931).
    embedded: bool = False
    #: A separate XRechnung file exists (the customer has a Leitweg-ID).
    xrechnung: bool = False
    #: Why there is no XML inside the PDF, when there is not.
    note: Optional[str] = None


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
    #: The milestone this invoice bills, when it belongs to a billing plan (P3).
    plan_quote: Optional[DocumentRef] = None
    plan_item_label: Optional[str] = None
    plan_kind: Optional[Literal["advance", "partial", "final"]] = None
    #: Editing a plan invoice's lines (P3b). Where a plan invoice is in its plan.
    plan_position: Optional[int] = None
    plan_count: Optional[int] = None
    #: Why the lines (Section A) cannot be changed, said beside the controls; `None` when they can.
    lines_locked_reason: Optional[str] = None
    #: A draft final invoice: "Changes and additions" can be added to it.
    additions_open: bool = False
    additions_group_id: Optional[uuid.UUID] = None
    #: The first invoice's service differs from the quote's (SCOPE §8.1, baseline n+1).
    plan_baseline_changed: bool = False
    plan_quote_net: Optional[str] = None
    #: E-invoice output of a finalized document; None while it is a draft.
    e_invoice: Optional[EInvoiceInfo] = None


class BillingItemIn(_Strict):
    label: str = Field(max_length=255)
    kind: Literal["advance", "partial", "final"]
    #: Percent of the service, as a string like every number ("30", "12.5").
    #: None for the final invoice, which bills what is left.
    percent: Optional[str] = None
    #: A fixed NET amount instead of a percentage ("5000", "1250.50"); one of the two.
    amount: Optional[str] = None
    trigger: Literal["manual", "on_acceptance", "date", "on_delivery"] = "manual"
    due_on: Optional[date] = None
    #: Multi-stop projects: list this milestone's invoice under a stop of the quote's project.
    stop_id: Optional[uuid.UUID] = None


class BillingPlanIn(_Strict):
    items: list[BillingItemIn] = Field(max_length=20)


class BillingSplitIn(_Strict):
    #: The plan as it stands in the editor. Its final invoice is replaced; the
    #: invoices before it stay and the rest is split. Empty: the usual 50 / 50.
    items: list[BillingItemIn] = Field(default_factory=list, max_length=20)


class BillingSplitShare(BaseModel):
    stop_id: uuid.UUID
    stop_name: str
    #: "group": a group of the quote named like the stop. "quotes": the stop's own quotes.
    source: Literal["group", "quotes"]
    #: The group's title, or the number of quotes counted.
    source_name: str
    #: The net the share is proportional to.
    net: str
    #: This stop's share of what is left, in percent.
    share_percent: str


class BillingSplitOut(BaseModel):
    items: list[BillingItemIn]
    shares: list[BillingSplitShare]
    notes: list[str] = []


class BillingItemPatch(_Strict):
    label: Optional[str] = Field(default=None, max_length=255)
    percent: Optional[str] = None
    amount: Optional[str] = None
    trigger: Optional[Literal["manual", "on_acceptance", "date", "on_delivery"]] = None
    due_on: Optional[date] = None
    #: Send null to take the milestone off its stop.
    stop_id: Optional[uuid.UUID] = None


class BillingItemOut(BaseModel):
    id: uuid.UUID
    position: int
    label: str
    kind: Literal["advance", "partial", "final"]
    percent: Optional[str] = None
    amount: Optional[str] = None
    trigger: str
    due_on: Optional[date] = None
    stop_id: Optional[uuid.UUID] = None
    stop_name: Optional[str] = None
    #: The invoice made for this milestone, if any.
    invoice: Optional[DocumentRef] = None
    #: Why no invoice can be made for it now (also the disabled button's reason).
    blocked_reason: Optional[str] = None
    #: Net and gross this milestone bills, worked out by the server.
    net: Optional[str] = None
    gross: Optional[str] = None


class BillingPlanOut(BaseModel):
    """A quote's billing plan, or the suggestion for one when it has none."""

    exists: bool
    id: Optional[uuid.UUID] = None
    items: list[BillingItemOut] = []
    #: The list can be replaced as a whole (no invoice exists for it yet).
    replaceable: bool = True
    #: Why no plan can be made or changed on this quote now, or `None`.
    refusal: Optional[str] = None
    #: A 50 / 50 plan in the quote's language, offered before there is a plan.
    suggestion: list[BillingItemIn] = []
    service_net: Optional[str] = None
    service_gross: Optional[str] = None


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
