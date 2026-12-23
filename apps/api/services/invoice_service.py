"""Invoices and credit notes (I1).

An invoice and a credit note are **documents** like a quote: the same table,
the same lines, the same editor, the same engine, the same finalize. Almost
everything they do is `quote_service`'s, made type-aware there (`noun`,
`act`, the series by `doc.type`). This module holds only what is theirs:

* **Where they come from.** An invoice is made from a finalized, sent or
  accepted quote (everything copied at 100 %) or from nothing. A credit note
  is made from a finalized invoice, every line, group and adjustment copied
  **negated** — see `copy_tree`.
* **What finalize additionally checks.** An invoice needs a service date or
  period (§11 UStG) and gets its due date from its payment terms. A credit
  note needs a reason, must reduce the invoice, and may not credit more than
  is still creditable — checked **under the invoice's row lock**, so two
  credit notes finalized at the same moment cannot both pass.
* **Payments by hand** and the three numbers the screens show beside the
  gross: paid, credited and open. **The payment state is derived, never
  stored** (`derived_status`): an invoice is paid when nothing is open,
  cancelled when it is credited in full, overdue when its due date passed.
  A stored flag could disagree with the payments it summarises; a derived
  one cannot.

A finalized invoice is never changed (CLAUDE.md rule 3). To correct one, a
credit note is issued and, if needed, `copy_invoice` makes a new draft.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..core.i18n import localised
from ..models.document import (
    PAYMENT_METHODS,
    Document,
    DocumentAdjustment,
    DocumentGroup,
    DocumentLine,
    DocumentPayment,
)
from ..models.party import Party
from ..models.project import Project, ProjectDay
from . import audit, number_series as numbering, quote_service as q
from .permissions import scoped

INVOICE = q.INVOICE
CREDIT_NOTE = q.CREDIT_NOTE
QUOTE = q.QUOTE
BILLING_TYPES = (INVOICE, CREDIT_NOTE)

#: The quote states an invoice may be made from: it has a number and a PDF.
SOURCE_STATUSES = ("finalized", "sent", "accepted")
ZERO = Decimal("0")
CENT = Decimal("0.01")
MAX_NOTE = 2000

QuoteError = q.QuoteError
QuoteConflict = q.QuoteConflict
QuoteNotFound = q.QuoteNotFound


# ─── Reading ────────────────────────────────────────────────────────────────


def documents(db: Session, membership, doc_type: Optional[str] = None):
    wanted = (doc_type,) if doc_type else BILLING_TYPES
    return scoped(db.query(Document), membership).filter(Document.type.in_(wanted), Document.is_active.is_(True))


def get(db: Session, membership, doc_id: uuid.UUID, doc_type: Optional[str] = None) -> Optional[Document]:
    return documents(db, membership, doc_type).filter(Document.id == doc_id).first()


def gross_of(doc: Document) -> Decimal:
    """A finalized document's gross, from the totals stored at finalize."""
    return Decimal((doc.totals or {}).get("gross") or "0")


@dataclass
class Amounts:
    """The three numbers beside an invoice's gross. All positive; `credited`
    is the size of the finalized credit notes, not their (negative) sum."""

    gross: Decimal
    paid: Decimal
    credited: Decimal

    @property
    def open(self) -> Decimal:
        return self.gross - self.credited - self.paid


def amounts_for(db: Session, invoices: Iterable[Document]) -> dict[uuid.UUID, Amounts]:
    """Gross, paid and credited for many invoices in two queries."""
    ids = [d.id for d in invoices if d.type == INVOICE]
    out = {d.id: Amounts(gross_of(d), ZERO, ZERO) for d in invoices if d.type == INVOICE}
    if not ids:
        return out
    for row in db.query(DocumentPayment).filter(DocumentPayment.document_id.in_(ids), DocumentPayment.voided_at.is_(None)):
        out[row.document_id].paid += Decimal(row.amount)
    credit_notes = (
        db.query(Document)
        .filter(
            Document.source_document_id.in_(ids), Document.type == CREDIT_NOTE, Document.status != "draft",
            Document.is_active.is_(True),
        )
        .all()
    )
    for note in credit_notes:
        out[note.source_document_id].credited += -gross_of(note)
    return out


def derived_status(doc: Document, amounts: Optional[Amounts], today: Optional[date] = None) -> str:
    """What a list shows. An invoice's payment state is worked out here from
    its payments and credit notes (never stored); a credit note and a draft
    show their stored status."""
    if doc.type != INVOICE or doc.status == "draft":
        return doc.status
    amounts = amounts or Amounts(gross_of(doc), ZERO, ZERO)
    today = today or date.today()
    if amounts.gross > 0 and amounts.credited >= amounts.gross:
        return "cancelled"
    if amounts.open <= 0:
        return "paid"
    if doc.due_date is not None and doc.due_date < today:
        return "overdue"
    if amounts.paid > 0:
        return "partially_paid"
    return doc.status


def payments_of(db: Session, doc: Document) -> list[DocumentPayment]:
    return (
        db.query(DocumentPayment)
        .filter(DocumentPayment.document_id == doc.id)
        .order_by(DocumentPayment.paid_on, DocumentPayment.created_at)
        .all()
    )


def credit_notes_of(db: Session, invoice: Document, *, finalized_only: bool = False) -> list[Document]:
    query = db.query(Document).filter(
        Document.company_id == invoice.company_id, Document.source_document_id == invoice.id,
        Document.type == CREDIT_NOTE, Document.is_active.is_(True),
    )
    if finalized_only:
        query = query.filter(Document.status != "draft")
    return query.order_by(Document.created_at).all()


def invoices_from(db: Session, quote_row: Document) -> list[Document]:
    return (
        db.query(Document)
        .filter(
            Document.company_id == quote_row.company_id, Document.source_document_id == quote_row.id,
            Document.type == INVOICE, Document.is_active.is_(True),
        )
        .order_by(Document.created_at)
        .all()
    )


def creditable(db: Session, invoice: Document, *, exclude: Optional[uuid.UUID] = None) -> Decimal:
    """What can still be credited on a finalized invoice: its gross less the
    credit notes already finalized (never less than zero)."""
    credited = sum((-gross_of(n) for n in credit_notes_of(db, invoice, finalized_only=True) if n.id != exclude), ZERO)
    return max(gross_of(invoice) - credited, ZERO)


# ─── Copying ────────────────────────────────────────────────────────────────


def _negated(value: Decimal) -> Decimal:
    return value if value == 0 else -value


def copy_tree(db: Session, src: Document, dst: Document, *, negate: bool = False) -> None:
    """Groups, lines and adjustments of `src` into `dst`, in their order.

    `negate` makes the credit-note copy: every quantity changes sign, a
    percentage discount stays as it is (it already mirrors), and a flat
    **amount** adjustment changes direction (a discount becomes a surcharge),
    because its value is always positive and its type decides the sign. The
    lines' tax codes are copied as the invoice charged them."""
    t = q.tree(db, src)
    group_map: dict[uuid.UUID, uuid.UUID] = {}
    for group in sorted(t.groups, key=lambda g: (g.parent_id is not None, g.position)):
        new = DocumentGroup(
            company_id=src.company_id, document_id=dst.id, parent_id=group_map.get(group.parent_id),
            title=group.title, description=group.description, position=group.position, is_addition=group.is_addition,
        )
        db.add(new)
        db.flush()
        group_map[group.id] = new.id
    for line in t.lines:
        db.add(
            DocumentLine(
                company_id=src.company_id, document_id=dst.id, group_id=group_map.get(line.group_id), position=line.position,
                item_id=line.item_id, name=line.name, description=line.description, serial_text=line.serial_text,
                kind=line.kind, quantity=_negated(line.quantity) if negate else line.quantity,
                period_value=line.period_value, period_unit=line.period_unit, factor=line.factor,
                unit_price=line.unit_price, discount_mode=line.discount_mode, discount_value=line.discount_value,
                tax_class=line.tax_class,
                # What the invoice charged: its effective code is this line's
                # proposed one on a credit note, so the credit never re-decides.
                tax_proposed_code=(q.effective_code(src, line) if negate else line.tax_proposed_code),
                tax_proposed_rule=(f"As on invoice {src.number}" if negate else line.tax_proposed_rule),
                tax_override_code=None if negate else line.tax_override_code,
                tax_override_reason=None if negate else line.tax_override_reason,
            )
        )
    for row in t.adjustments:
        kind = row.type
        if negate and row.mode == "amount":
            kind = "surcharge" if row.type == "discount" else "discount"
        db.add(
            DocumentAdjustment(
                company_id=src.company_id, document_id=dst.id, group_id=group_map.get(row.group_id), position=row.position,
                label=row.label, type=kind, mode=row.mode, value=row.value, base=row.base, kinds=row.kinds, role=row.role,
            )
        )
    db.flush()


def _new_document(db: Session, membership, *, doc_type: str, party_row: Party, recipient: dict, language: str,
                  project_id, actor: audit.Actor, title: Optional[str], source: Optional[Document] = None) -> Document:
    company = membership.company
    new_id = uuid.uuid4()
    terms_choice, terms_text = q._payment_terms(recipient, language)
    doc = Document(
        id=new_id, company_id=company.id, type=doc_type, project_id=project_id, chain_id=new_id, version=1,
        stop_id=source.stop_id if source is not None else None,
        status="draft", language=language, currency=source.currency if source is not None else company.default_currency,
        party_id=party_row.id, recipient=recipient, title=title, reference=recipient.get("po_reference"),
        contact_user_id=actor.user_id, view_mode="lines", payment_terms_choice=terms_choice,
        payment_terms_text=terms_text, created_by=actor.user_id,
        source_document_id=source.id if source is not None else None,
    )
    db.add(doc)
    db.flush()
    return doc


# ─── The service date ───────────────────────────────────────────────────────


def project_window(db: Session, project: Optional[Project]) -> Optional[tuple[date, date]]:
    """First and last day on a project's calendar (its active production
    days), or `None` when the calendar holds nothing. One day gives a window
    of one day."""
    if project is None:
        return None
    first, last = (
        db.query(func.min(ProjectDay.date), func.max(ProjectDay.date))
        .filter(ProjectDay.project_id == project.id, ProjectDay.company_id == project.company_id, ProjectDay.is_active.is_(True))
        .one()
    )
    return (first, last) if first is not None and last is not None else None


def project_window_first_seen(db: Session, project: Optional[Project]):
    """When the first of the project's active calendar days was entered, or
    `None` when it has none. Used only to decide which of two sources of the
    service period existed first (D265)."""
    if project is None:
        return None
    return (
        db.query(func.min(ProjectDay.created_at))
        .filter(ProjectDay.project_id == project.id, ProjectDay.company_id == project.company_id, ProjectDay.is_active.is_(True))
        .scalar()
    )


def quote_period_comes_first(db: Session, quote_row: Document, project: Optional[Project]) -> bool:
    """Mathias, 2026-12-09: "whichever came first wins", the quote's own
    service period or the project's dates. The quote's side is when its chain
    began (a new version does not make the period newer); the project's side is
    when its first calendar day was entered. No project days: the quote wins."""
    first_day = project_window_first_seen(db, project)
    if first_day is None:
        return True
    began = db.query(func.min(Document.created_at)).filter(
        Document.chain_id == quote_row.chain_id, Document.company_id == quote_row.company_id
    ).scalar()
    return began is not None and began <= first_day


def default_service_period(db: Session, membership, doc: Document, project: Optional[Project]) -> None:
    """Give a new invoice a service date so that finalizing is not blocked.

    From a project's calendar when there is a project and it holds days (one
    day is one date); otherwise today's date in the company's timezone, and
    then `service_date_assumed` is set, so the user confirms it at finalize."""
    window = project_window(db, project)
    if window is not None:
        doc.service_period_start, doc.service_period_end = window
        doc.service_date_assumed = False
        return
    today = numbering.document_date_in_company_timezone(membership.company)
    doc.service_period_start = today
    doc.service_period_end = None
    doc.service_date_assumed = True


# ─── Create ─────────────────────────────────────────────────────────────────


@localised
def source_refusal(quote_row: Document) -> Optional[str]:
    """Why an invoice cannot be made from this quote now, or `None`."""
    if quote_row.type != QUOTE:
        return "Only a quote can be turned into an invoice."
    if quote_row.status == "draft":
        return "This quote is still a draft. Finalize it first, then create the invoice."
    if quote_row.status == "declined":
        return "This quote was declined, so there is nothing to invoice."
    if quote_row.withdrawn_at is not None:
        return "This quote was withdrawn, so there is nothing to invoice."
    if quote_row.superseded_at is not None:
        return f"A later version of this quote exists. Create the invoice from version {quote_row.version + 1} or later."
    return None


def create_from_quote(
    db: Session, membership, quote_row: Document, *, actor: audit.Actor, language: Optional[str] = None, billing_item=None
) -> Document:
    """A draft invoice with everything the quote has, at 100 %. The quote is
    not changed; a second invoice from it is allowed and warned about on the
    screen. With `billing_item` (P3) it is the invoice of one milestone of the
    quote's billing plan: the same lines, and a share or a balance on top."""
    refusal = source_refusal(quote_row)
    if refusal:
        raise QuoteConflict(refusal)
    if billing_item is None:
        from . import billing_plan_service as plans

        if plans.plan_of(db, quote_row) is not None:
            raise QuoteConflict(
                "This quote is billed through a billing plan. Make the invoice from the plan, "
                "or remove the plan first if this quote should be billed in one invoice."
            )
    party_row = q._check_customer(db.get(Party, quote_row.party_id))
    company = membership.company
    recipient = q.resolve_recipient(db, company, party_row)
    lang = q._language(language or quote_row.language, recipient, company)
    doc = _new_document(
        db, membership, doc_type=INVOICE, party_row=party_row, recipient=recipient, language=lang,
        project_id=quote_row.project_id, actor=actor, title=quote_row.title, source=quote_row,
    )
    # The quote's own choices travel with it.
    doc.reference = quote_row.reference or doc.reference
    doc.contact_user_id = quote_row.contact_user_id or doc.contact_user_id
    doc.contact_text = quote_row.contact_text
    doc.view_mode = quote_row.view_mode
    doc.head_style = quote_row.head_style
    doc.payment_terms_choice = quote_row.payment_terms_choice
    doc.payment_terms_text = quote_row.payment_terms_text
    doc.tax_override_code = quote_row.tax_override_code
    doc.tax_override_reason = quote_row.tax_override_reason
    # The quote's own service period travels with it, unless the project's
    # calendar existed before the quote did (D265). A quote without a period
    # gives the invoice its project's calendar window when the project has
    # days, else today's date, to be confirmed at finalize (never a block).
    project = db.get(Project, quote_row.project_id) if quote_row.project_id else None
    if project is not None and project.company_id != quote_row.company_id:
        project = None
    if quote_row.service_period_start is not None and quote_period_comes_first(db, quote_row, project):
        doc.service_period_start = quote_row.service_period_start
        doc.service_period_end = quote_row.service_period_end
    else:
        default_service_period(db, membership, doc, project)
    # The lines are the quote's, or — from the second invoice of a plan on —
    # those of the first invoice, whose fixed block may have changed while it
    # was a draft (SCOPE §8.1, baseline n+1).
    lines_from = quote_row
    if billing_item is not None and billing_item.position > 1:
        from . import billing_plan_service as plans

        items = plans.items_of(db, db.get(plans.BillingPlan, billing_item.plan_id))
        lines_from = plans.baseline_doc(db, quote_row, items, plans.invoices_by_item(db, items))
    copy_tree(db, lines_from, doc)
    if billing_item is not None:
        doc.billing_item_id = billing_item.id
        doc.billing_share = billing_item.percent  # None for the final invoice
        doc.title = f"{quote_row.title} – {billing_item.label}" if quote_row.title else billing_item.label
        doc.title = doc.title[:255]
        if billing_item.trigger == "date" and billing_item.due_on is not None:
            doc.due_date = billing_item.due_on
    q._fill_texts(db, doc)
    q.propose_lines(db, company, doc, q.active_lines(db, doc))
    created = {"from_quote": quote_row.number, "quote_version": quote_row.version, "customer": recipient["name"], "language": lang}
    if billing_item is not None:
        created["billing_item"] = billing_item.label
        created["share"] = q._s(billing_item.percent)
        created["amount"] = q._s(billing_item.amount)
        if lines_from is not quote_row:
            created["lines_from_invoice"] = lines_from.number
    audit.record(db, actor, doc, q.act(doc, "created"), None, created)
    return doc


def create(db: Session, membership, *, party_row: Party, language: Optional[str], project_row: Optional[Project],
           title: Optional[str], actor: audit.Actor) -> Document:
    """An invoice from nothing: a customer, and an empty draft."""
    q._check_customer(party_row)
    company = membership.company
    recipient = q.resolve_recipient(db, company, party_row)
    lang = q._language(language, recipient, company, project_row)
    subject = q._clean(title, what="subject", limit=255)
    doc = _new_document(
        db, membership, doc_type=INVOICE, party_row=party_row, recipient=recipient, language=lang,
        project_id=project_row.id if project_row is not None else None, actor=actor,
        title=subject or (project_row.name if project_row is not None else None),
    )
    default_service_period(db, membership, doc, project_row)
    q._fill_texts(db, doc, project_row)
    audit.record(
        db, actor, doc, q.act(doc, "created"), None,
        {"project": project_row.name if project_row is not None else None, "customer": recipient["name"], "language": lang},
    )
    return doc


def copy_invoice(db: Session, membership, invoice: Document, *, actor: audit.Actor) -> Document:
    """A new draft invoice with the lines of a finalized one — the way to
    re-issue it after a credit note. Customer, texts and tax are decided
    afresh; nothing links the two but the audit entry."""
    if invoice.type != INVOICE:
        raise QuoteConflict("Only an invoice can be copied to a new draft.")
    if invoice.status == "draft":
        raise QuoteConflict("This invoice is still a draft. Change it directly.")
    party_row = q._check_customer(db.get(Party, invoice.party_id))
    company = membership.company
    recipient = q.resolve_recipient(db, company, party_row)
    doc = _new_document(
        db, membership, doc_type=INVOICE, party_row=party_row, recipient=recipient,
        language=invoice.language, project_id=invoice.project_id, actor=actor, title=invoice.title, source=None,
    )
    doc.stop_id = invoice.stop_id
    doc.reference = invoice.reference
    doc.contact_user_id = invoice.contact_user_id or doc.contact_user_id
    doc.contact_text = invoice.contact_text
    doc.view_mode = invoice.view_mode
    doc.head_style = invoice.head_style
    doc.payment_terms_choice = invoice.payment_terms_choice
    doc.payment_terms_text = invoice.payment_terms_text
    doc.service_period_start = invoice.service_period_start
    doc.service_period_end = invoice.service_period_end
    doc.tax_override_code = invoice.tax_override_code
    doc.tax_override_reason = invoice.tax_override_reason
    copy_tree(db, invoice, doc)
    q._fill_texts(db, doc)
    q.propose_lines(db, company, doc, q.active_lines(db, doc))
    audit.record(db, actor, doc, q.act(doc, "created"), None, {"copied_from_invoice": invoice.number, "customer": recipient["name"]})
    return doc


@localised
def credit_refusal(db: Session, invoice: Document) -> Optional[str]:
    """Why a credit note cannot be made from this invoice now, or `None`."""
    if invoice.type != INVOICE:
        return "Only an invoice can be credited."
    if invoice.status == "draft":
        return "This invoice is still a draft. Change or delete it instead of crediting it."
    left = creditable(db, invoice)
    if left <= 0:
        return "This invoice is already credited in full."
    if any(n.status == "draft" for n in credit_notes_of(db, invoice)):
        return "A draft credit note for this invoice already exists. Open it instead."
    if invoice.billing_item_id is not None:
        from . import billing_plan_service as plans

        later = plans.later_invoice_standing(db, invoice)
        if later is not None:
            # Two sentences, not one built from pieces, so each can be translated whole.
            if later.status == "draft":
                return "A draft invoice of the same billing plan builds on this invoice. Discard that draft first, then credit this one."
            return f"Invoice {later.number} of the same billing plan builds on this invoice. Cancel it with a credit note first, then credit this one."
    return None


def create_credit_note(db: Session, membership, invoice: Document, *, reason: Optional[str], actor: audit.Actor) -> Document:
    """A draft credit note: every line of the invoice negated, to the same
    customer as the invoice printed. Edit it to make the credit partial."""
    invoice = q._lock(db, invoice)
    refusal = credit_refusal(db, invoice)
    if refusal:
        raise QuoteConflict(refusal)
    reason = q._clean(reason, what="reason", limit=q.MAX_REASON)
    if not reason:
        raise QuoteError("Say why the invoice is credited. The reason is printed on the credit note and kept in the audit log.")
    party_row = db.get(Party, invoice.party_id)
    company = membership.company
    new_id = uuid.uuid4()
    doc = Document(
        id=new_id, company_id=company.id, type=CREDIT_NOTE, project_id=invoice.project_id, stop_id=invoice.stop_id,
        chain_id=new_id, version=1, status="draft", language=invoice.language, currency=invoice.currency,
        party_id=invoice.party_id, recipient=dict(invoice.recipient or {}), title=invoice.title,
        reference=invoice.reference, contact_user_id=actor.user_id, view_mode=invoice.view_mode,
        head_style=invoice.head_style,
        service_period_start=invoice.service_period_start, service_period_end=invoice.service_period_end,
        tax_override_code=invoice.tax_override_code, tax_override_reason=invoice.tax_override_reason,
        source_document_id=invoice.id, credit_reason=reason, created_by=actor.user_id,
    )
    if party_row is None:
        raise QuoteNotFound("party")
    db.add(doc)
    db.flush()
    copy_tree(db, invoice, doc, negate=True)
    q._fill_texts(db, doc)
    audit.record(
        db, actor, doc, q.act(doc, "created"), None,
        {"corrects": invoice.number, "customer": (invoice.recipient or {}).get("name")}, reason=reason,
    )
    audit.record(db, actor, invoice, q.act(invoice, "credit_note_started"), None, {"credit_note": "draft"}, reason=reason)
    return doc


# ─── Edit ───────────────────────────────────────────────────────────────────


def update_header(db: Session, membership, doc: Document, changes: dict, *, actor: audit.Actor) -> Document:
    """The quote's header edit, minus what a quote has and these do not
    (`valid_until`), plus what they have (`due_date`)."""
    changes = {k: v for k, v in changes.items() if k != "valid_until"}
    if doc.type == CREDIT_NOTE:
        if "party_id" in changes and changes["party_id"] != doc.party_id:
            raise QuoteError("A credit note goes to the customer of the invoice it corrects. Issue a new invoice to change the customer.")
        changes.pop("party_id", None)
    if "credit_reason" in changes:
        reason = q._clean(changes.pop("credit_reason"), what="reason", limit=q.MAX_REASON)
        if not reason:
            raise QuoteError("A credit note needs its reason. Say why the invoice is credited.")
        doc.credit_reason = reason
    typed_service_date = "service_period_start" in changes or "service_period_end" in changes
    done = q.update_header(db, membership, doc, changes, actor=actor)
    if typed_service_date:
        doc.service_date_assumed = False  # somebody chose it: nothing left to confirm
    return done


# ─── Finalize ───────────────────────────────────────────────────────────────


def due_date_for(doc: Document, when: date) -> Optional[date]:
    """The due date a finalized invoice carries: the one typed on the draft,
    else the payment terms' days after the document date, else none."""
    if doc.due_date is not None:
        return doc.due_date
    days = {"net14": 14, "net30": 30}.get(doc.payment_terms_choice)
    return when + timedelta(days=days) if days else None


def _extra_checks(db: Session, membership, doc: Document, when: date) -> list[q.Check]:
    checks: list[q.Check] = []
    if doc.type == INVOICE:
        if doc.service_period_start is None:
            checks.append(
                q.Check(
                    "no_service_date",
                    "This invoice has no service date or period. Add it under Service from — an invoice must state when the service was provided.",
                    blocking=True,
                )
            )
        due = doc.due_date
        if due is not None and due < when:
            checks.append(q.Check("due_before_date", "The due date is before the invoice date. Choose a later due date.", blocking=True))
        if not (membership.company.vat_id or "").strip():
            checks.append(q.Check("company_vat_id_missing", "Your company has no VAT ID. An invoice normally shows it; add it in Settings → Company."))
        if doc.billing_item_id is not None:
            from . import billing_plan_service as plans

            if plans.lines_state(db, doc).get("plan_baseline_changed"):
                checks.append(
                    q.Check(
                        "plan_baseline_changed",
                        "You changed the lines of this first invoice, so its service differs from the quote. "
                        "Finalizing it locks these lines: the later invoices of the plan are made from them, not from the quote.",
                    )
                )
        if q.active_lines(db, doc) and Decimal((q.compute(db, doc).totals or {}).get("gross") or "0") == 0:
            # Allowed on purpose (a free replacement, a goodwill invoice): never a block, always a second look.
            checks.append(
                q.Check(
                    "zero_total",
                    "This invoice totals 0. It is still numbered and cannot be changed afterwards. If that is not intended, check the prices and quantities first.",
                )
            )
        siblings = [d for d in invoices_from(db, db.get(Document, doc.source_document_id)) if d.id != doc.id and d.status != "draft"] if doc.source_document_id else []
        for other in siblings:
            checks.append(q.Check("quote_already_invoiced", f"Invoice {other.number} was already made from the same quote. Check that this is not billed twice."))
    if doc.type == CREDIT_NOTE:
        invoice = db.get(Document, doc.source_document_id) if doc.source_document_id else None
        if invoice is None or invoice.status == "draft":
            checks.append(q.Check("no_invoice", "The invoice this credit note corrects is missing.", blocking=True))
        else:
            if not (doc.credit_reason or "").strip():
                checks.append(q.Check("no_reason", "This credit note has no reason. Say why the invoice is credited.", blocking=True))
            gross = Decimal((q.compute(db, doc).totals or {}).get("gross") or "0")
            if gross >= 0:
                checks.append(
                    q.Check(
                        "not_a_credit",
                        "This credit note does not reduce the invoice: its total is not negative. Keep the lines negative.",
                        blocking=True,
                    )
                )
            left = creditable(db, invoice, exclude=doc.id)
            if -gross > left:
                money = lambda v: q.quote_labels.fmt_money(v, doc.currency, "en")  # noqa: E731
                checks.append(
                    q.Check(
                        "over_credited",
                        f"This credit note is {money(-gross)}, but only {money(left)} of invoice {invoice.number} "
                        f"({money(gross_of(invoice))}) is left to credit. Reduce the lines.",
                        blocking=True,
                    )
                )
            paid = sum((Decimal(p.amount) for p in payments_of(db, invoice) if p.voided_at is None), ZERO)
            if paid > 0:
                checks.append(
                    q.Check(
                        "invoice_has_payments",
                        f"Payments of {q.quote_labels.fmt_money(paid, doc.currency, 'en')} are recorded on invoice {invoice.number}. "
                        "The customer may be owed a refund.",
                    )
                )
    if doc.type in (INVOICE, CREDIT_NOTE):
        # E-invoice: missing data never stops an invoice — it is finalized as a
        # PDF/A-3 without the structured part and says so. A customer that
        # receives XRechnung is the exception: without the data there is no
        # invoice they can process, so it is a block.
        from . import einvoice_service

        check = einvoice_service.preflight(db, doc)
        if check.message:
            checks.append(q.Check("einvoice_incomplete", check.message, blocking=check.wants_xrechnung))
    return checks


def finalize_check(db: Session, membership, doc: Document, document_date: Optional[date]) -> dict:
    result = q.finalize_check(db, membership, doc, document_date)
    when = date.fromisoformat(result["document_date"])
    for check in _extra_checks(db, membership, doc, when):
        result["checks"].append({"code": check.code, "message": check.message, "blocking": check.blocking})
    result["due_date"] = due_date_for(doc, when).isoformat() if doc.type == INVOICE and due_date_for(doc, when) else None
    result["service_date_assumed"] = None
    if doc.type == INVOICE and doc.service_date_assumed and doc.service_period_start is not None:
        day = doc.service_period_start
        result["service_date_assumed"] = {
            "day": day.isoformat(),
            "message": (
                f"No service date was entered, so FilmBill used today's date, {day.strftime('%d.%m.%Y')}. "
                "The invoice will state that the service was provided on this day."
            ),
        }
    return result


def finalize(
    db: Session,
    membership,
    doc: Document,
    *,
    document_date: Optional[date],
    due_date: Optional[date],
    confirm_out_of_order: bool,
    actor: audit.Actor,
    confirm_service_date: bool = False,
) -> Document:
    """Number, render, store, snapshot — one transaction, no commit here.

    For a credit note the invoice's row is locked first, so the over-credit
    check below and the number it takes are one decision."""
    locked = q._lock(db, doc)
    q.editable(locked)
    if locked.billing_item_id is not None and locked.type == INVOICE:
        from . import billing_plan_service as plans

        plans.prune_empty_additions(db, locked)
    if locked.type == CREDIT_NOTE and locked.source_document_id:
        q._lock(db, db.get(Document, locked.source_document_id))
    company = membership.company
    when = document_date or numbering.document_date_in_company_timezone(company)
    if locked.type == INVOICE:
        if due_date is not None:
            locked.due_date = due_date
        locked.due_date = due_date_for(locked, when)
        # `q.finalize` locks the row again with `populate_existing`, which
        # would throw an unflushed value away and print no due date.
        db.flush()
    checked = finalize_check(db, membership, locked, when)
    blocking = [c["message"] for c in checked["checks"] if c["blocking"]]
    if blocking:
        raise QuoteError(" ".join(blocking))
    assumed = checked.get("service_date_assumed")
    if assumed and not confirm_service_date:
        raise QuoteConflict(
            assumed["message"] + " Confirm this date, or change it under Service from, then finalize again."
        )
    done = q.finalize(
        db, membership, locked, document_date=when, valid_until=None,
        confirm_out_of_order=confirm_out_of_order, actor=actor,
    )
    if assumed:
        audit.record(
            db, actor, done, q.act(done, "service_date_confirmed"), None,
            {"service_date": assumed["day"], "number": done.number}, reason=assumed["message"],
        )
    return done


# ─── Payments ───────────────────────────────────────────────────────────────


def record_payment(
    db: Session, doc: Document, *, paid_on: date, amount: Decimal, method: str, note: Optional[str], actor: audit.Actor,
    today: Optional[date] = None, overpayment_reason: Optional[str] = None,
) -> DocumentPayment:
    """A payment against a finalized invoice, up to what is still open. More
    than that is recorded only with a reason (Mathias, 2026-12-10: rounding
    between currencies and the like); the reason goes on the payment's note and
    into the audit log, and the invoice then shows what was overpaid."""
    doc = q._lock(db, doc)
    if doc.type != INVOICE:
        raise QuoteConflict("Payments are recorded on invoices. A credit note reduces the invoice instead.")
    if doc.status == "draft":
        raise QuoteConflict("This invoice is a draft. Finalize it before recording a payment.")
    if method not in PAYMENT_METHODS:
        raise QuoteError("Choose bank transfer, cash, card or other as the payment method.")
    amount = Decimal(amount).quantize(CENT)
    if amount <= 0:
        raise QuoteError("The payment must be more than zero.")
    if paid_on > (today or date.today()):
        raise QuoteError("The payment date is in the future. Record the payment when it has been received.")
    figures = amounts_for(db, [doc])[doc.id]
    if figures.open <= 0:
        raise QuoteConflict("This invoice has nothing open: it is paid or credited in full.")
    over_note = None
    over = None
    if amount > figures.open:
        money = lambda v: q.quote_labels.fmt_money(v, doc.currency, "en")  # noqa: E731
        over = amount - figures.open
        why = q._clean(overpayment_reason, what="reason", limit=500)
        if not why:
            raise QuoteError(
                f"The payment is {money(amount)}, but only {money(figures.open)} of this invoice is open. "
                "If the customer really paid more, for example because of rounding between currencies, "
                "record it again and say why under “Reason for paying more”."
            )
        over_note = f"Overpaid by {money(over)}: {why}"
    typed_note = q._clean(note, what="note", limit=MAX_NOTE)
    row = DocumentPayment(
        company_id=doc.company_id, document_id=doc.id, paid_on=paid_on, amount=amount, method=method,
        note=" · ".join(t for t in (typed_note, over_note) if t) or None, created_by=actor.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db, actor, row, q.act(doc, "payment_recorded"), None,
        {"invoice": doc.number, "amount": amount, "paid_on": paid_on, "method": method, **({"overpaid_by": over} if over else {})},
        reason=row.note, company_id=doc.company_id,
    )
    return row


def void_payment(db: Session, doc: Document, payment_id: uuid.UUID, reason: Optional[str], *, actor: audit.Actor) -> DocumentPayment:
    doc = q._lock(db, doc)
    row = (
        db.query(DocumentPayment)
        .filter(DocumentPayment.id == payment_id, DocumentPayment.document_id == doc.id, DocumentPayment.company_id == doc.company_id)
        .first()
    )
    if row is None:
        raise QuoteNotFound("payment")
    if row.voided_at is not None:
        raise QuoteConflict("This payment was already voided.")
    reason = q._clean(reason, what="reason", limit=q.MAX_REASON)
    if not reason:
        raise QuoteError("Say why the payment is voided. The reason is kept in the audit log.")
    from datetime import datetime, timezone

    row.voided_at = datetime.now(timezone.utc)
    row.voided_by = actor.user_id
    row.void_reason = reason
    db.flush()
    audit.record(
        db, actor, row, q.act(doc, "payment_voided"), {"amount": row.amount, "paid_on": row.paid_on}, {"voided": True},
        reason=reason, company_id=doc.company_id,
    )
    return row


# ─── Lists ──────────────────────────────────────────────────────────────────


def search(
    db: Session,
    membership,
    *,
    doc_type: Optional[str] = None,
    q_text: Optional[str] = None,
    status: Optional[str] = None,
    project_id=None,
    party_id=None,
    source_id=None,
) -> list[tuple[Document, Optional[Amounts]]]:
    query = documents(db, membership, doc_type)
    if project_id is not None:
        query = query.filter(Document.project_id == project_id)
    if party_id is not None:
        query = query.filter(Document.party_id == party_id)
    if source_id is not None:
        query = query.filter(Document.source_document_id == source_id)
    if q_text:
        like = f"%{q_text.strip()}%"
        query = query.outerjoin(Project, Project.id == Document.project_id).filter(
            or_(Document.number.ilike(like), Document.title.ilike(like), Project.name.ilike(like), Document.recipient["name"].astext.ilike(like))
        )
    rows = query.order_by(Document.created_at.desc()).all()
    figures = amounts_for(db, rows)
    pairs = [(row, figures.get(row.id)) for row in rows]
    if status:
        pairs = [(row, a) for row, a in pairs if derived_status(row, a) == status]
    return pairs
