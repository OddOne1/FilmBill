"""Quotes on the wire (Q1). Money and quantities are strings (rule 1)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..core.money import Quantity

Language = Literal["de", "en"]
ViewMode = Literal["lines", "groups"]
PeriodUnit = Literal["day", "flat", "half_day", "hour", "km", "month", "night", "piece", "week"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


PaymentTermsChoice = Literal["net14", "net30", "blank"]


class QuoteCreate(_Strict):
    #: Q2: optional. Without a budget the quote starts empty.
    budget_id: Optional[uuid.UUID] = None
    party_id: uuid.UUID
    #: Q2: for a quote without a budget; with one, the budget's project.
    project_id: Optional[uuid.UUID] = None
    #: Multi-stop projects: list the quote under this stop. With a budget the
    #: budget's own stop is the default.
    stop_id: Optional[uuid.UUID] = None
    title: Optional[str] = Field(default=None, max_length=255)
    language: Optional[Language] = None
    view_mode: Optional[ViewMode] = None


class QuoteUpdate(_Strict):
    party_id: Optional[uuid.UUID] = None
    language: Optional[Language] = None
    view_mode: Optional[ViewMode] = None
    head_style: Optional[Literal["letter", "compact"]] = None
    valid_until: Optional[date] = None
    service_period_start: Optional[date] = None
    service_period_end: Optional[date] = None
    title: Optional[str] = None
    payment_terms_choice: Optional[PaymentTermsChoice] = None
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
    #: Q2: only on a quote that was not made from a budget.
    project_id: Optional[uuid.UUID] = None


class DiscountIn(_Strict):
    mode: Literal["percent", "amount"]
    value: Quantity


class LineCreate(_Strict):
    group_id: Optional[uuid.UUID] = None
    name: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = None
    serial_text: Optional[str] = None
    kind: Optional[str] = None
    quantity: Optional[Quantity] = None
    period_value: Optional[Quantity] = None
    period_unit: Optional[PeriodUnit] = None
    factor: Optional[Quantity] = None
    unit_price: Optional[Quantity] = None
    discount_mode: Optional[Literal["percent", "amount"]] = None
    discount_value: Optional[Quantity] = None
    tax_class: Optional[str] = None


class LineUpdate(_Strict):
    group_id: Optional[uuid.UUID] = None
    position: Optional[int] = None
    name: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = None
    serial_text: Optional[str] = None
    quantity: Optional[Quantity] = None
    period_value: Optional[Quantity] = None
    period_unit: Optional[PeriodUnit] = None
    factor: Optional[Quantity] = None
    unit_price: Optional[Quantity] = None
    discount_mode: Optional[Literal["percent", "amount"]] = None
    discount_value: Optional[Quantity] = None
    tax_override_code: Optional[str] = None
    tax_override_reason: Optional[str] = None


class GroupCreate(_Strict):
    title: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = None
    parent_id: Optional[uuid.UUID] = None


class GroupRemove(_Strict):
    #: Required when the group has lines or groups in it.
    lines: Optional[Literal["with_lines", "keep_lines"]] = None


class MoveRequest(_Strict):
    kind: Literal["line", "group"]
    id: uuid.UUID
    #: The group to move into; null is the quote itself.
    group_id: Optional[uuid.UUID] = None
    #: The place among that container's children, counted without the item.
    index: int = Field(ge=0, le=100000)


class PickIn(_Strict):
    source: Literal["item", "location"]
    id: uuid.UUID


class PickRequest(_Strict):
    group_id: Optional[uuid.UUID] = None
    days: Optional[Quantity] = None
    picks: list[PickIn] = Field(min_length=1, max_length=50)


class PickOption(BaseModel):
    source: Literal["item", "location"]
    id: uuid.UUID
    name: str
    kind: str
    period_unit: str
    unit_price: Optional[str] = None
    has_factor: bool
    sku: Optional[str] = None
    note: Optional[str] = None


class PickOptions(BaseModel):
    options: list[PickOption]


class GroupUpdate(_Strict):
    title: Optional[str] = None
    description: Optional[str] = None
    position: Optional[int] = None


class AdjustmentIn(_Strict):
    label: Optional[str] = None
    type: Optional[Literal["discount", "surcharge"]] = None
    mode: Optional[Literal["percent", "amount"]] = None
    value: Optional[Quantity] = None
    base: Optional[Literal["subtotal", "subtotal_incl_previous", "kinds"]] = None
    kinds: Optional[list[str]] = None
    group_id: Optional[uuid.UUID] = None


class Confirm(_Strict):
    confirm: bool = False


class FinalizeRequest(_Strict):
    document_date: Optional[date] = None
    valid_until: Optional[date] = None
    confirm_out_of_order: bool = False


class NoteRequest(_Strict):
    note: Optional[str] = None


class DecisionRequest(_Strict):
    decided_on: Optional[date] = None
    note: Optional[str] = None
    lock_budget: bool = False


class ReasonRequest(_Strict):
    reason: Optional[str] = None


# ─── Responses ──────────────────────────────────────────────────────────────


class QuoteDeleted(_Strict):
    """What is left to say about a deleted draft: where to go next."""

    id: uuid.UUID
    project_id: Optional[uuid.UUID] = None


class VatRow(BaseModel):
    code: str
    rate: Optional[str] = None
    net: str
    vat: Optional[str] = None
    gross: Optional[str] = None


class AdjustmentAmount(BaseModel):
    label: str
    amount: str


class ServiceTotals(BaseModel):
    """The whole service of a quote an invoice of a billing plan bills part of (P3)."""

    sum_positions: str
    adjustments: list[AdjustmentAmount] = []
    net: str
    vat: list[VatRow] = []
    vat_total: Optional[str] = None
    gross: Optional[str] = None


class BillingDeduction(BaseModel):
    number: Optional[str] = None
    date: Optional[str] = None
    label: Optional[str] = None
    rows: list[VatRow] = []
    #: What the earlier invoice billed in all, summed by the server (rule 2).
    gross: Optional[str] = None


class BillingBlock(BaseModel):
    """What kind of invoice of a billing plan this is and what it deducts (P3)."""

    kind: Literal["advance", "partial", "final", "credit"]
    label: Optional[str] = None
    share: Optional[str] = None
    #: A fixed net amount instead of a share (P3b).
    amount: Optional[str] = None
    position: Optional[int] = None
    count: Optional[int] = None
    deductions: list[BillingDeduction] = []


class Totals(BaseModel):
    sum_positions: str
    adjustments: list[AdjustmentAmount] = []
    net: str
    vat: list[VatRow] = []
    vat_total: Optional[str] = None
    gross: Optional[str] = None
    #: Only on an invoice of a billing plan (and a credit note of one): `net`,
    #: `vat` and `gross` above are what THIS document bills; the service is here.
    service_total: Optional[ServiceTotals] = None
    billing: Optional[BillingBlock] = None


class QuoteSummary(BaseModel):
    id: uuid.UUID
    chain_id: uuid.UUID
    number: Optional[str] = None
    version: int
    status: str
    display_status: str
    withdrawn: bool
    customer_name: Optional[str] = None
    project_id: Optional[uuid.UUID] = None
    project_name: Optional[str] = None
    #: Multi-stop projects: the stop this document is listed under (None =
    #: project level) and its name.
    stop_id: Optional[uuid.UUID] = None
    stop_name: Optional[str] = None
    budget_id: Optional[uuid.UUID] = None
    budget_name: Optional[str] = None
    net: Optional[str] = None
    gross: Optional[str] = None
    currency: str
    document_date: Optional[date] = None
    valid_until: Optional[date] = None
    created_at: datetime


class QuoteList(BaseModel):
    quotes: list[QuoteSummary]


class LineOut(BaseModel):
    id: uuid.UUID
    group_id: Optional[uuid.UUID] = None
    position: int
    name: str
    description: Optional[str] = None
    serial_text: Optional[str] = None
    kind: str
    quantity: Quantity
    period_value: Quantity
    period_unit: str
    factor: Quantity
    unit_price: Quantity
    discount_mode: Optional[str] = None
    discount_value: Optional[Quantity] = None
    net: str
    tax_code: Optional[str] = None
    tax_rate: Optional[str] = None
    tax_proposed_code: Optional[str] = None
    tax_proposed_rule: Optional[str] = None
    tax_override_code: Optional[str] = None
    tax_override_reason: Optional[str] = None
    from_budget: bool


class GroupOut(BaseModel):
    id: uuid.UUID
    parent_id: Optional[uuid.UUID] = None
    position: int
    title: str
    description: Optional[str] = None
    subtotal: str
    uniform_period: bool


class AdjustmentOut(BaseModel):
    id: uuid.UUID
    group_id: Optional[uuid.UUID] = None
    position: int
    label: str
    type: str
    mode: str
    value: Quantity
    base: str
    kinds: list[str] = []


class RecipientOut(BaseModel):
    name: Optional[str] = None
    lines: list[str] = []
    vat_id: Optional[str] = None
    vat_verified: bool = False
    business_status: Optional[str] = None
    tax_country: Optional[str] = None


class VersionOut(BaseModel):
    id: uuid.UUID
    version: int
    status: str
    display_status: str
    number: Optional[str] = None
    finalized_at: Optional[datetime] = None
    finalized_by_name: Optional[str] = None
    pdf_sha256: Optional[str] = None
    pdf_bytes: Optional[int] = None


class DispatchOut(BaseModel):
    method: str
    version: int
    at: datetime
    user_name: Optional[str] = None
    note: Optional[str] = None
    pdf_sha256: Optional[str] = None
    #: `emailed` only (Q3): who it went to.
    to: list[str] = []
    cc: list[str] = []


class EmailOut(BaseModel):
    """One email a quote's versions went out with (Q3), from the mail log.

    `detail` is the mail server's error and is given only for a failure;
    the server's reply to a success stays in the instance-level log."""

    id: uuid.UUID
    at: datetime
    version: int
    status: Literal["queued", "sent", "failed"]
    to: Optional[str] = None
    user_name: Optional[str] = None
    attempts: int = 0
    detail: Optional[str] = None


class TaxCodeOption(BaseModel):
    code: str
    name: str
    rate: str
    category: str


class TreeNode(BaseModel):
    """One row of the quote in the one order the preview and the PDF use."""

    kind: Literal["line", "group"]
    id: uuid.UUID
    depth: int
    group_id: Optional[uuid.UUID] = None


class LinkedBudget(BaseModel):
    id: uuid.UUID
    name: str
    net: str
    note: Optional[str] = None
    project_id: uuid.UUID


class QuoteInvoiceRef(BaseModel):
    """An invoice made from this quote (I1)."""

    id: uuid.UUID
    number: Optional[str] = None
    status: str
    display_status: str
    gross: Optional[str] = None
    document_date: Optional[date] = None


class QuoteDetail(QuoteSummary):
    language: str
    view_mode: str
    head_style: Literal["letter", "compact"] = "letter"
    party_id: uuid.UUID
    recipient: RecipientOut
    title: Optional[str] = None
    service_period_start: Optional[date] = None
    service_period_end: Optional[date] = None
    payment_terms_choice: PaymentTermsChoice
    payment_terms_text: Optional[str] = None
    #: What the PDF prints for the payment terms, in the quote's language.
    payment_terms_printed: Optional[str] = None
    intro_text: Optional[str] = None
    closing_text: Optional[str] = None
    notes_text: Optional[str] = None
    extra_text: Optional[str] = None
    reference: Optional[str] = None
    contact_user_id: Optional[uuid.UUID] = None
    contact_text: Optional[str] = None
    contact_name: Optional[str] = None
    tax_override_code: Optional[str] = None
    tax_override_reason: Optional[str] = None
    withdrawn_reason: Optional[str] = None
    #: Whether the person looking can delete this document now: a draft, or (owner/admin) a
    #: withdrawn quote or a never-sent invoice. `discard_finalized` says it has a number, so the
    #: confirmation can say what that means; `discard_refusal` is why an owner/admin cannot (D286).
    can_discard: bool = False
    discard_finalized: bool = False
    discard_refusal: Optional[str] = None
    decided_on: Optional[date] = None
    decision_note: Optional[str] = None
    finalized_at: Optional[datetime] = None
    groups: list[GroupOut]
    lines: list[LineOut]
    adjustments: list[AdjustmentOut]
    totals: Optional[Totals] = None
    problems: list[str]
    warnings: list[str]
    tax_codes: list[TaxCodeOption]
    versions: list[VersionOut]
    dispatches: list[DispatchOut]
    budget_locked: Optional[bool] = None
    #: Q2: the quote in the one order of the preview and the PDF.
    tree: list[TreeNode]
    #: Q2 Part 5: the budget made from this quote, and why making one is off.
    linked_budget: Optional[LinkedBudget] = None
    budget_from_quote_reason: Optional[str] = None
    #: Q3: the quote's emails, newest first, and whether any is still queued
    #: (the page refreshes itself while one is).
    emails: list[EmailOut] = []
    email_pending: bool = False
    #: I1: the invoices made from this quote, and why one cannot be made now
    #: (also the disabled button's reason). Empty on an invoice or credit note.
    invoices: list[QuoteInvoiceRef] = []
    invoice_refusal: Optional[str] = None
    #: D266: why this quote cannot be revised now (also the disabled button's reason); empty when it can.
    revise_refusal: Optional[str] = None


class PreviewResponse(BaseModel):
    html: str
    warnings: list[str]


class FinalizeCheckItem(BaseModel):
    code: str
    message: str
    blocking: bool


class OutOfOrder(BaseModel):
    message: str
    latest_number: Optional[str] = None
    latest_date: Optional[str] = None


class FinalizeCheck(BaseModel):
    number: Optional[str] = None
    document_date: date
    valid_until: Optional[date] = None
    out_of_order: Optional[OutOfOrder] = None
    checks: list[FinalizeCheckItem]
    totals: Optional[Totals] = None


class RefreshCheck(BaseModel):
    budget_name: str
    budget_net: str
    added_lines: list[str]
    removed_lines: list[str]
    tax_overrides: list[str]
    edits: int


class DecisionResponse(BaseModel):
    quote: QuoteDetail
    expired_when_accepted: bool
    locked_budget: Optional[str] = None


class BudgetOption(BaseModel):
    id: uuid.UUID
    name: str
    is_primary: bool
    locked: bool
    extras_count: int
    net: str
    currency: str


class QuoteOptions(BaseModel):
    budgets: list[BudgetOption]
    default_party_id: Optional[uuid.UUID] = None
    default_language: Language


TextKind = Literal["intro", "closing", "notes", "extra", "email_subject", "email_body"]


class DocumentTextOut(BaseModel):
    document_type: str
    language: Language
    kind: TextKind
    body: str
    #: The built-in text: nothing of the company's own is stored for it.
    is_default: bool
    #: The variables this text can use (the email texts know more).
    variables: list[str] = []
    #: The template's id and name; null for the built-in text.
    id: Optional[uuid.UUID] = None
    name: Optional[str] = None
    #: What a new document of this language starts with.
    is_main: bool = True


class DocumentTextList(BaseModel):
    texts: list[DocumentTextOut]
    variables: list[str]


class DocumentTextIn(_Strict):
    body: str = Field(max_length=5000)


class DocumentTextCreate(_Strict):
    document_type: Literal["quote", "invoice", "credit_note", "purchase_order", "delivery_note", "equipment_list", "order_confirmation", "dunning_letter", "overtime_sheet", "letter"]
    language: Language
    kind: TextKind
    name: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=5000)


class DocumentTextUpdate(_Strict):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    body: Optional[str] = Field(default=None, min_length=1, max_length=5000)
    #: Make this the one a new document of its language starts with.
    is_main: Optional[Literal[True]] = None


class TextOption(BaseModel):
    """A text one box of a document can take, already filled in."""

    kind: TextKind
    id: Optional[uuid.UUID] = None
    #: Null for the built-in text.
    name: Optional[str] = None
    body: str
    is_main: bool


class TextOptions(BaseModel):
    options: list[TextOption]
    #: The placeholders this document's boxes can use.
    variables: list[str] = []


class DocumentTextPreviewIn(_Strict):
    body: str = Field(max_length=5000)
    language: Language
    kind: TextKind = "intro"
    document_type: Literal["quote", "invoice", "credit_note", "purchase_order", "delivery_note", "equipment_list", "order_confirmation", "dunning_letter", "overtime_sheet", "letter"] = "quote"


class DocumentTextPreview(BaseModel):
    text: str


class EmailSuggestion(BaseModel):
    address: str
    label: str


class EarlierSend(BaseModel):
    at: datetime
    to: list[str]
    user_name: Optional[str] = None


class EmailDraft(BaseModel):
    """What the composer shows before anything is sent (Q3)."""

    to: list[str]
    suggestions: list[EmailSuggestion]
    subject: str
    body: str
    attachment_name: str
    attachment_bytes: int
    #: The attachment is large enough that the sender must tick a box before it goes (a stored document of 15 to 20 MB).
    needs_approval: bool = False
    reply_to: str
    from_name: str
    earlier: list[EarlierSend]
    warnings: list[str]


class SendEmailRequest(_Strict):
    to: list[str] = Field(max_length=30)
    cc: list[str] = Field(default_factory=list, max_length=30)
    subject: str = Field(max_length=1000)
    body: str = Field(max_length=20000)
    copy_to_me: bool = False
    send_again: bool = False
    #: A stored document of 15 to 20 MB goes only when the sender says so (D367). Other pages ignore it.
    confirm_large: bool = False
    #: DD6d: approved overtime sheets of this invoice to attach beside it.
    overtime_sheet_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
