"""Documents: quotes now, invoices next (Q1, SCOPE §5).

One `documents` table for every type (§5.1), with its lines, groups and
adjustments, and two append-only tables beside it. Company-scoped, none ever
deleted (migration 0043):

* `documents` — the header. `type` is a closed list with only `quote`
  enabled. Each **version** of a quote is its own row: v1, v2 … share
  `chain_id` (the first version's id) and, once numbered, the same `number`.
  `number` is NULL until finalize (rule 5). `recipient` is the resolved
  snapshot of the customer as it was printed — copied from the party on
  every draft change and frozen at finalize. `totals` holds the engine's
  numbers stored at finalize; a draft's are recomputed by the engine on every
  read. `status` is stored (`draft | finalized | sent | accepted |
  declined`); **expired** (past `valid_until`) and **superseded** (a later
  version is finalized) are derived and shown, never stored transitions.
  Withdrawing is a flag with a reason, not a state.
* `document_groups` / `document_lines` / `document_adjustments` — SCOPE
  §5.3/§5.4, **price side only**: there is no cost column anywhere in these
  tables, so a cost cannot reach a quote by any path.
* `document_versions` — for each finalized version: the stored PDF (key,
  sha256, size) and the full resolved snapshot. Append-only by trigger.
* `document_dispatches` — the internal output log (`downloaded`,
  `marked_sent`; `emailed` reserved for prompt 54). Append-only by trigger,
  never printed on the PDF.
* `document_texts` — the company's intro and closing text templates per
  document type × language. A missing row means the built-in default.
* `document_payments` (I1, migration 0046) — payments recorded by hand
  against a finalized invoice. Soft-voided with a reason, never deleted.

**Invoices and credit notes (I1)** live in the same table: `type` is
`invoice` or `credit_note`, `due_date` is the invoice's, and
`source_document_id` points at the quote an invoice was made from or the
invoice a credit note corrects. A credit note's lines carry negative
quantities. Nothing about an invoice's payment state is stored on the row:
paid, overdue and cancelled are derived from the payments and the credit
notes, so they cannot disagree with them.
"""

import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    false as sa_false,
    text as sql_text,
    DDL,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

try:
    from ..database import Base
    from ..core.money import AmountColumn, QtyColumn
except ImportError:  # pragma: no cover - direct-import path for alembic
    from database import Base
    from core.money import AmountColumn, QtyColumn

try:
    from .company import CompanyScoped
except ImportError:  # pragma: no cover
    from models.company import CompanyScoped


DOCUMENT_TYPES: tuple[str, ...] = ("quote", "invoice", "credit_note")
DOCUMENT_STATUSES: tuple[str, ...] = ("draft", "finalized", "sent", "accepted", "declined")
DOCUMENT_LANGUAGES: tuple[str, ...] = ("de", "en")
VIEW_MODES: tuple[str, ...] = ("lines", "groups")
HEAD_STYLES: tuple[str, ...] = ("letter", "compact")
#: Q2: the payment terms a document prints, chosen from a short list; the
#: free text is printed under the chosen wording, or alone with `blank`.
PAYMENT_TERMS_CHOICES: tuple[str, ...] = ("net14", "net30", "blank")
DISPATCH_METHODS: tuple[str, ...] = ("downloaded", "marked_sent", "emailed")
#: The texts a document copies when it is made (`notes` prints under the legal
#: notes, `extra` in the layout's own text block), then the email texts.
DOCUMENT_TEXT_KINDS: tuple[str, ...] = ("intro", "closing", "notes", "extra")
TEXT_KINDS: tuple[str, ...] = DOCUMENT_TEXT_KINDS + ("email_subject", "email_body")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Document(CompanyScoped, Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    type: Mapped[str] = mapped_column(String(24), nullable=False)
    #: Q2 (migration 0044): optional — a rough quote often comes before any
    #: project or budget exists.
    project_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=True
    )
    #: Multi-stop projects: the stop this document is LISTED under; NULL = the
    #: project level. Moving it changes only this link, never the document's
    #: content, number or stored PDF, and writes an audit event.
    stop_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_stops.id", ondelete="RESTRICT"), nullable=True
    )
    source_budget_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("budgets.id", ondelete="RESTRICT"), nullable=True
    )
    #: The first version's id; every later version points at it.
    chain_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    series_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("number_series.id", ondelete="RESTRICT"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    party_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("parties.id", ondelete="RESTRICT"), nullable=False
    )
    #: The resolved customer as printed: name, address, VAT ID, business
    #: status, tax treatment. Refreshed on draft changes, frozen at finalize.
    recipient: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    document_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    valid_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    service_period_start: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    service_period_end: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    title: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    #: Q2: `net14 | net30 | blank`, and the free text printed under it (or
    #: alone). Two columns, never one string; 0044 moved every Q1 text into
    #: `payment_terms_text` with the choice `blank`, word for word.
    payment_terms_choice: Mapped[str] = mapped_column(String(8), nullable=False, server_default="blank")
    payment_terms_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    intro_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    closing_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Printed under the automatic legal notes, never instead of them.
    notes_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: Printed by the layout's own text block.
    extra_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    contact_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: The contact printed on the document, as typed (wins over the user's name).
    contact_text: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    view_mode: Mapped[str] = mapped_column(String(8), nullable=False, server_default="lines")
    #: How the head is printed: `letter` with the envelope window, or `compact`
    #: with the addresses moved up, for a document that is sent by email.
    head_style: Mapped[str] = mapped_column(String(8), nullable=False, server_default="letter")
    #: A per-document tax override: every line takes this code (§6.3).
    tax_override_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    tax_override_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: The budget's quote total (net) when the lines were copied, for the
    #: finalize warning "the budget changed since the quote was created".
    budget_net_at_copy: Mapped[Optional[Any]] = mapped_column(QtyColumn(), nullable=True)
    #: Q2 Part 5: the budget made FROM this quote (a quote without a source
    #: budget). A one-way copy: nothing the budget does changes the quote.
    linked_budget_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("budgets.id", ondelete="RESTRICT"), nullable=True
    )
    #: The engine's numbers, stored at finalize. NULL on a draft.
    totals: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finalized_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    decision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    withdrawn_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    withdrawn_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: I1 (migration 0046). An invoice's due date (a quote has `valid_until`).
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    #: I1. The quote an invoice was made from, or the invoice a credit note
    #: corrects. A plain link: nothing the source does changes this document.
    source_document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=True
    )
    #: I1. Why a credit note was issued; mandatory for one.
    credit_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: I1 (migration 0047). True while the invoice's service date is today's
    #: date, chosen by the system because nobody entered one. Finalizing needs
    #: the user's confirmation of it; typing a service date clears it.
    service_date_assumed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    #: P3 (migration 0048). The billing-plan milestone this invoice bills, and
    #: the share of the service it bills, in percent. `billing_share` is set on
    #: an advance or partial invoice and on a credit note of one; a final
    #: invoice has an item and no share (it bills the balance).
    billing_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("billing_plan_items.id", ondelete="RESTRICT", use_alter=True, name="fk_documents_billing_item"),
        nullable=True,
    )
    billing_share: Mapped[Optional[Any]] = mapped_column(QtyColumn(), nullable=True)
    #: Set on a version when a LATER version of the same chain is finalized.
    superseded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(_in("type", DOCUMENT_TYPES), name="ck_documents_type"),
        CheckConstraint(_in("status", DOCUMENT_STATUSES), name="ck_documents_status"),
        CheckConstraint(_in("language", DOCUMENT_LANGUAGES), name="ck_documents_language"),
        CheckConstraint(_in("view_mode", VIEW_MODES), name="ck_documents_view_mode"),
        CheckConstraint(_in("head_style", HEAD_STYLES), name="ck_documents_head_style"),
        CheckConstraint(_in("payment_terms_choice", PAYMENT_TERMS_CHOICES), name="ck_documents_payment_terms_choice"),
        CheckConstraint("version >= 1", name="ck_documents_version"),
        CheckConstraint("status = 'draft' OR number IS NOT NULL", name="ck_documents_numbered"),
        UniqueConstraint("chain_id", "version", name="uq_documents_chain_version"),
        Index("ix_documents_company_type_status", "company_id", "type", "status"),
        Index("ix_documents_project", "project_id"),
        Index("ix_documents_stop", "stop_id"),
        Index("ix_documents_number", "company_id", "number"),
        Index("ix_documents_budget", "source_budget_id"),
        Index("ix_documents_linked_budget", "linked_budget_id"),
        Index("ix_documents_source_document", "source_document_id"),
        Index("ix_documents_billing_item", "billing_item_id"),
        CheckConstraint(
            "billing_share IS NULL OR (billing_share > 0 AND billing_share <= 100)", name="ck_documents_billing_share"
        ),
    )


class DocumentGroup(CompanyScoped, Base):
    __tablename__ = "document_groups"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_groups.id", ondelete="RESTRICT"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, server_default="")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    source_section_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    #: Section B of a final invoice of a billing plan ("Changes and additions",
    #: P3b): the one group whose lines can still be edited there.
    is_addition: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")

    __table_args__ = (Index("ix_document_groups_document", "document_id"),)


class DocumentLine(CompanyScoped, Base):
    """A priced row. Price side only: there is no cost column, by design."""

    __tablename__ = "document_lines"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    group_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_groups.id", ondelete="RESTRICT"), nullable=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("items.id", ondelete="SET NULL"), nullable=True
    )
    source_line_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True)
    #: Snapshot of the item's name and description at copy time; editable.
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    serial_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False, server_default="other")
    quantity: Mapped[Any] = mapped_column(QtyColumn(), nullable=False)
    period_value: Mapped[Any] = mapped_column(QtyColumn(), nullable=False)
    period_unit: Mapped[str] = mapped_column(String(16), nullable=False, server_default="day")
    factor: Mapped[Any] = mapped_column(QtyColumn(), nullable=False)
    unit_price: Mapped[Any] = mapped_column(QtyColumn(), nullable=False)
    discount_mode: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    discount_value: Mapped[Optional[Any]] = mapped_column(QtyColumn(), nullable=True)
    #: The item's tax class, which the tax engine reads (`standard` …).
    tax_class: Mapped[str] = mapped_column(String(64), nullable=False, server_default="standard")
    #: What the tax engine proposed, and by which rule.
    tax_proposed_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    tax_proposed_rule: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    #: A person's override for this line, with its mandatory reason.
    tax_override_code: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    tax_override_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    __table_args__ = (
        CheckConstraint("discount_mode IS NULL OR discount_mode IN ('percent', 'amount')", name="ck_document_lines_discount_mode"),
        Index("ix_document_lines_document", "document_id"),
    )


class DocumentAdjustment(CompanyScoped, Base):
    __tablename__ = "document_adjustments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    group_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("document_groups.id", ondelete="RESTRICT"), nullable=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[Any] = mapped_column(QtyColumn(), nullable=False)
    base: Mapped[str] = mapped_column(String(32), nullable=False, server_default="subtotal")
    kinds: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)
    role: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")

    __table_args__ = (Index("ix_document_adjustments_document", "document_id"),)


class DocumentVersion(CompanyScoped, Base):
    """A finalized version: the stored PDF and the snapshot. Append-only."""

    __tablename__ = "document_versions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    number: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    pdf_key: Mapped[str] = mapped_column(String(512), nullable=False)
    pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    pdf_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: E-invoice (migration 0050), invoices and credit notes only; all NULL on
    #: a quote and on anything finalized before it. The archival PDF flavour
    #: the stored file was converted to (`PDF/A-3b`).
    pdf_conformance: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    #: The profile of the XML embedded in the PDF (`en16931`) and where the
    #: same bytes are kept, with their hash, so the XML can be downloaded
    #: without opening the PDF.
    einvoice_profile: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    einvoice_xml_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    einvoice_xml_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: The separate XRechnung file, for a customer with a Leitweg-ID.
    xrechnung_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    xrechnung_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    #: Why this invoice carries no XML, when it does not (data was missing).
    einvoice_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: DD1 (migration 0066): the layout and theme this version was printed
    #: with — `{source: "default"|"assigned", layout_id, layout_version,
    #: layout, theme}` — so "why does this PDF look like that" has an answer
    #: (hard rule 4). NULL for everything finalized before letter mode.
    layout_snapshot: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    __table_args__ = (
        UniqueConstraint("document_id", name="uq_document_versions_document"),
        Index("ix_document_versions_number", "company_id", "number"),
    )


class DocumentDispatch(CompanyScoped, Base):
    """The internal output log. Append-only; never printed."""

    __tablename__ = "document_dispatches"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    pdf_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    #: `emailed` only (Q3): `{"to": [...], "cc": [...], "bcc_sender": bool}`.
    recipients: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint(_in("method", DISPATCH_METHODS), name="ck_document_dispatches_method"),
        Index("ix_document_dispatches_document", "document_id", "at"),
    )


PAYMENT_METHODS: tuple[str, ...] = ("bank_transfer", "cash", "card", "other")


BILLING_KINDS: tuple[str, ...] = ("advance", "partial", "final")
BILLING_TRIGGERS: tuple[str, ...] = ("manual", "on_acceptance", "date", "on_delivery")


class BillingPlan(CompanyScoped, Base):
    """How a finalized quote is billed in more than one invoice (P3).

    One active plan per quote. The plan is data about the quote, not part of
    it: the quote is never changed. Never deleted — a plan that is no longer
    wanted is retired with `is_active = False`, and only while none of its
    invoices is finalized."""

    __tablename__ = "billing_plans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_billing_plans_quote", "quote_id"),
        Index("uq_billing_plans_active_quote", "quote_id", unique=True, postgresql_where=text("is_active")),
    )


class BillingPlanItem(CompanyScoped, Base):
    """One milestone of a plan: an advance, a partial or the final invoice.

    `percent` is the share of the service this invoice bills; the final item
    has none, because it bills what is left. Once an invoice exists for an
    item, the item is not changed any more."""

    __tablename__ = "billing_plan_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing_plans.id", ondelete="RESTRICT"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    percent: Mapped[Optional[Any]] = mapped_column(QtyColumn(), nullable=True)
    #: A fixed NET amount instead of a share (P3b); exactly one of `percent`
    #: and `amount` is set on an advance or a partial, neither on the final.
    amount: Mapped[Optional[Any]] = mapped_column(AmountColumn(), nullable=True)
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, server_default="manual")
    due_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    #: Multi-stop projects: the stop the invoice of this milestone is listed
    #: under. NULL = the quote's own place (a plan on an overall quote bills
    #: part of it per stop).
    stop_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project_stops.id", ondelete="RESTRICT"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(_in("kind", BILLING_KINDS), name="ck_billing_plan_items_kind"),
        CheckConstraint(_in("trigger", BILLING_TRIGGERS), name="ck_billing_plan_items_trigger"),
        CheckConstraint(
            "(kind = 'final' AND percent IS NULL AND amount IS NULL) OR (kind <> 'final' AND "
            "((percent > 0 AND percent < 100 AND amount IS NULL) OR (amount > 0 AND percent IS NULL)))",
            name="ck_billing_plan_items_percent",
        ),
        UniqueConstraint("plan_id", "position", name="uq_billing_plan_items_position"),
        Index("ix_billing_plan_items_plan", "plan_id"),
        Index("ix_billing_plan_items_stop", "stop_id"),
    )


class DocumentPayment(CompanyScoped, Base):
    """A payment recorded by hand against a finalized invoice (I1).

    Never deleted: a wrong one is voided with a reason, and the audit log
    keeps both events. `amount` is positive; the invoice's open amount is
    its gross minus the credit notes minus the payments not voided."""

    __tablename__ = "document_payments"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False
    )
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Any] = mapped_column(AmountColumn(), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False, server_default="bank_transfer")
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    void_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_document_payments_amount"),
        CheckConstraint(_in("method", PAYMENT_METHODS), name="ck_document_payments_method"),
        Index("ix_document_payments_document", "document_id"),
    )


class DocumentText(CompanyScoped, Base):
    """A company's text template for one box of a document type, in one
    language. Several can exist; the `is_main` one is what a new document
    starts with, and without one the built-in text is used."""

    __tablename__ = "document_texts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_type: Mapped[str] = mapped_column(String(24), nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    name: Mapped[str] = mapped_column(String(80), nullable=False, server_default="Standard")
    is_main: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_false())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("company_id", "document_type", "language", "kind", "name", name="uq_document_texts_name"),
        Index(
            "uq_document_texts_main", "company_id", "document_type", "language", "kind",
            unique=True, postgresql_where=sql_text("is_main"),
        ),
        CheckConstraint(_in("language", DOCUMENT_LANGUAGES), name="ck_document_texts_language"),
        CheckConstraint(_in("kind", TEXT_KINDS), name="ck_document_texts_kind"),
    )


#: Append-only, like `call_sheet_revisions`. **No percent sign** in these
#: strings: SQLAlchemy's `DDL` formats them.
APPEND_ONLY_FUNCTION = """
CREATE OR REPLACE FUNCTION document_history_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION USING
        MESSAGE = TG_TABLE_NAME || ' is append-only; '
                  || TG_OP || ' is not permitted on it',
        ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;
"""


def _triggers(table: str) -> str:
    return f"""
CREATE TRIGGER {table}_no_update_delete
    BEFORE UPDATE OR DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION document_history_append_only();

CREATE TRIGGER {table}_no_truncate
    BEFORE TRUNCATE ON {table}
    FOR EACH STATEMENT EXECUTE FUNCTION document_history_append_only();
"""


APPEND_ONLY_TABLES = ("document_versions", "document_dispatches")

event.listen(
    DocumentVersion.__table__,
    "after_create",
    DDL(APPEND_ONLY_FUNCTION + _triggers("document_versions")).execute_if(dialect="postgresql"),
)
event.listen(
    DocumentDispatch.__table__,
    "after_create",
    DDL(APPEND_ONLY_FUNCTION + _triggers("document_dispatches")).execute_if(dialect="postgresql"),
)
