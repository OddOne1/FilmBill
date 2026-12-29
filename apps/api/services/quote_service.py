"""Quotes (Q1): made from a budget, edited as a draft, numbered at finalize.

Everything that decides something about a quote is here; the router does
lookups, permissions, response shapes and the commit.

Five things worth reading before changing this file.

**1. The budget is copied, then the quote is on its own.** `create` reads
the budget through `budget_service.engine_input(scope=baseline)` — the very
input the budget's own "as quoted" total is priced from, with every global
and catalog factor already resolved to a number — and writes lines, groups
and adjustments from it. Extras are not in that scope and are not copied
(D-row: extras are invoiced as changes later). Nothing of the cost side is
copied: `document_lines` has no cost column, so there is nowhere to put one.

**2. One engine.** Every number on a quote — line nets, group sums,
adjustments, net per tax category, VAT and gross — comes from `billing/calc`
(`calculate` + `apply_vat`), here, on every read of a draft and once at
finalize. The web app renders strings it is sent (CLAUDE.md rule 2).

**3. Tax is proposed per line by the tax engine** from the company, the
customer as resolved and the line's tax class (§6.3). A person may override
a line or the whole document; an override needs a reason and is audited, and
the "would have applied" proposal stays on the line for the yellow warning.

**4. Finalize is one transaction**: the number is taken from the quote
series under its row lock, the PDF is rendered with it and stored, the
snapshot is written, and only then is anything committed. A failure anywhere
rolls the number back with everything else (rule 5).

**5. A finalized quote is never re-rendered.** Its download is the stored
PDF, checked against the stored SHA-256 on every read.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterable, Optional, Sequence

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..billing import documents as design_engine
from ..billing.calc.vocabulary import WARN_COLLAPSED_PRICE_NOT_EXACT, WARN_MIXED_DAYS_IN_GROUP
from ..billing.calc import (
    CalcError,
    Group,
    apply_vat,
    calculate,
    display_row_for_group,
    document_from_data,
)
from ..billing.catalog.kinds import KIND_PRODUCT
from ..billing.documents import letter as design_engine_letter
from ..billing.documents.quote import QuoteAssets, render_quote
from ..billing.documents.quote import labels as quote_labels
from ..billing.documents.quote.epc import epc_payload
from ..billing.documents.salutation import greeting
from ..billing.parties.resolver import recipient_buyer_type, tax_inputs
from ..billing.tax import Override
from ..core.countries import countries
from ..core.rounding import quantize_qty
from ..core.i18n import localised
from ..models.audit import AuditEvent
from ..models.company import Company, CompanyBankAccount
from ..models.document import (
    DOCUMENT_LANGUAGES,
    DOCUMENT_TEXT_KINDS,
    PAYMENT_TERMS_CHOICES,
    HEAD_STYLES,
    TEXT_KINDS,
    VIEW_MODES,
    Document,
    DocumentAdjustment,
    DocumentDispatch,
    DocumentGroup,
    DocumentLine,
    DocumentText,
    DocumentVersion,
)
from ..models.number_series import NumberSeries
from ..models.party import PARTY_PERSON, Party
from ..models.project import Budget, BudgetLine, BudgetSection, Project, ProjectStop
from ..models.tax import TaxClass, TaxCode
from ..models.user import User
from . import audit, budget_service, document_design_service as design, party_service, s3_service
from . import number_series as numbering
from .document_fonts import bundled_fonts
from .document_pdf import pdf_from_rendered
from .permissions import scoped

QUOTE = "quote"
INVOICE = "invoice"
CREDIT_NOTE = "credit_note"
#: What a message calls each document type (I1): the editing functions below
#: serve quotes, invoices and credit notes, and a refusal must name the one
#: the person is looking at.
NOUNS = {QUOTE: "quote", INVOICE: "invoice", CREDIT_NOTE: "credit note"}
ZERO = Decimal("0")
ONE = Decimal("1")
POSITION_STEP = 10
MAX_TEXT = 5000
MAX_REASON = 2000

HEADER_AUDITED = (
    "party_id", "language", "view_mode", "head_style", "valid_until", "due_date", "service_period_start", "service_period_end",
    "title", "payment_terms_choice", "payment_terms_text", "intro_text", "closing_text", "notes_text",
    "extra_text", "reference", "contact_user_id", "contact_text", "tax_override_code", "tax_override_reason", "project_id",
)
LINE_FIELDS = (
    "name", "description", "serial_text", "quantity", "period_value", "period_unit", "factor", "unit_price",
    "discount_mode", "discount_value", "tax_override_code", "tax_override_reason", "group_id", "position",
)
ADJUSTMENT_FIELDS = ("label", "type", "mode", "value", "base", "kinds", "group_id", "position")


class QuoteError(ValueError):
    """A refusal a person can act on. The router answers 422."""


class QuoteConflict(QuoteError):
    """The quote's state forbids this (finalized, withdrawn …). A 409."""


class QuoteNotFound(LookupError):
    """Something named in the request is not this company's. A 404."""


# ─── Reading ────────────────────────────────────────────────────────────────


def quotes(db: Session, membership):
    return scoped(db.query(Document), membership).filter(Document.type == QUOTE, Document.is_active.is_(True))


def quote(db: Session, membership, quote_id: uuid.UUID) -> Optional[Document]:
    return quotes(db, membership).filter(Document.id == quote_id).first()


def project(db: Session, membership, project_id) -> Optional[Project]:
    return scoped(db.query(Project), membership).filter(Project.id == project_id).first()


def budget(db: Session, membership, budget_id) -> Optional[Budget]:
    return scoped(db.query(Budget), membership).filter(Budget.id == budget_id).first()


def party(db: Session, membership, party_id) -> Optional[Party]:
    return scoped(db.query(Party), membership).filter(Party.id == party_id).first()


def chain(db: Session, doc: Document) -> list[Document]:
    return (
        db.query(Document)
        .filter(Document.company_id == doc.company_id, Document.chain_id == doc.chain_id, Document.is_active.is_(True))
        .order_by(Document.version)
        .all()
    )


def display_status(doc: Document, today: Optional[date] = None) -> str:
    """What a list shows: the stored status, or the two derived ones.

    `superseded` (a later version of this quote is finalized) and `expired`
    (past `valid_until` while still open) are shown, never stored (D-row)."""
    if doc.superseded_at is not None:
        return "superseded"
    today = today or date.today()
    if doc.status in ("finalized", "sent") and doc.valid_until is not None and doc.valid_until < today:
        return "expired"
    return doc.status


def noun(doc: Document) -> str:
    return NOUNS.get(doc.type, "document")


def act(doc: Document, what: str) -> str:
    """An audit action named for the document's type: `quote.line_added`,
    `invoice.line_added`, `credit_note.line_added`."""
    return f"{doc.type}.{what}"


def editable(doc: Document) -> None:
    if doc.status != "draft":
        how = "Revise it to change it, or make a new version." if doc.type == QUOTE else (
            "Issue a credit note and a new invoice to correct it." if doc.type == INVOICE else "Issue a new credit note to correct it."
        )
        raise QuoteConflict(f"This {noun(doc)} is {doc.status} and cannot be changed. {how}")
    if doc.withdrawn_at is not None:
        raise QuoteConflict(f"This {noun(doc)} was withdrawn and cannot be changed.")


def lines_editable(db: Session, doc: Document, *, group_id: Optional[uuid.UUID] = None) -> None:
    """`editable`, and the lines of an invoice that belongs to a billing plan
    are fixed: they are the baseline's, and what is billed now is a share of
    them (P3). Changing them would change what the other invoices of the plan
    were calculated from. Two exceptions (SCOPE §8.1): the first invoice while
    it is a draft, and Section B of the final invoice, which is the group
    `group_id` names (`billing_plan_service.lines_refusal`)."""
    editable(doc)
    if doc.billing_item_id is not None and doc.type == INVOICE:
        from . import billing_plan_service as plans

        refusal = plans.lines_refusal(db, doc, group_id=group_id)
        if refusal:
            raise QuoteConflict(refusal)
    elif doc.billing_item_id is not None:
        raise QuoteConflict(
            f"This {noun(doc)} belongs to a billing plan, so its lines come from the quote and cannot be changed here. "
            "To bill something extra, make a separate invoice."
        )
    if doc.type == CREDIT_NOTE and doc.source_document_id is not None:
        source = db.get(Document, doc.source_document_id)
        if source is not None and source.billing_item_id is not None:
            raise QuoteConflict(
                "This credit note cancels an invoice of a billing plan in full, so its lines cannot be changed. "
                "To correct only part of it, cancel the invoice and make a new one."
            )


def user_names(db: Session, ids: Iterable[Optional[uuid.UUID]]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {
        user.id: " ".join(p for p in (user.first_name, user.last_name) if p) or user.email
        for user in db.query(User).filter(User.id.in_(wanted))
    }


# ─── Budgets a quote can be made from ───────────────────────────────────────


def offerable(row: Budget) -> bool:
    """The primary budget or any locked one, never an archived one."""
    return bool(row.is_active) and (bool(row.is_primary) or row.locked_at is not None)


def extras_count(db: Session, row: Budget) -> int:
    """Extras on the budget (proposed or accepted) — never on the quote."""
    return sum(1 for line in budget_service.extra_lines(db, row) if line.extra_status in ("proposed", "accepted"))


def budget_quote_net(db: Session, row: Budget) -> Decimal:
    """The budget's quote total: the engine's net of its baseline."""
    result, _ = budget_service.calc_result(db, row, scope=budget_service.SCOPE_BASELINE)
    return result.net


# ─── The customer ───────────────────────────────────────────────────────────


_COUNTRY_NAMES = {c.get("alpha2"): c.get("name") for c in countries() if isinstance(c, dict)}


def _country_name(code: Optional[str]) -> Optional[str]:
    if not code:
        return None
    return (_COUNTRY_NAMES.get(code) or code).upper()


def resolve_recipient(db: Session, company: Company, party_row: Party) -> dict:
    """The customer as a document prints them, and what tax depends on.

    A plain dict, because it is what a finalized quote stores (rule 4)."""
    resolved = party_service.resolve(db, party_row)
    inputs = tax_inputs(resolved)
    buyer_type, reason = recipient_buyer_type(resolved)
    name = resolved.invoice_name.value or party_row.name
    lines: list[str] = [name]
    if resolved.owner_name.value:
        lines.append(str(resolved.owner_name.value))
    contact = resolved.contact_name.value
    if contact and contact != name and resolved.own_level == "person":
        lines.append(str(contact))
    address = resolved.billing_address.value
    country = None
    if address is not None:
        for part in (address.street, address.street2):
            if part:
                lines.append(part)
        city = " ".join(p for p in (address.zip, address.city) if p)
        if city:
            lines.append(city)
        country = address.country
        if country and country != company.address_country:
            lines.append(_country_name(country))
    return {
        "name": name,
        "lines": [line for line in lines if line],
        "has_address": address is not None and not address.is_empty(),
        "country": country,
        "vat_id": resolved.vat_id.value or None,
        "vat_verified": bool(resolved.vat_verified.value),
        "business_status": buyer_type,
        "business_reason": reason,
        "tax_country": inputs["buyer_country"],
        "tax_override": inputs["party_override"],
        "language": resolved.language.value,
        "customer_no": party_row.party_number,
        "po_reference": resolved.po_reference.value,
        "payment_terms_days": resolved.payment_terms_days.value,
        "payment_terms_text": resolved.payment_terms_text.value,
        "tax_id_evidence": inputs["tax_id_evidence"],
        # Structured, for the e-invoice (the printed `lines` above are for people).
        "address": (
            {"street": address.street, "street2": address.street2, "zip": address.zip, "city": address.city, "country": address.country}
            if address is not None
            else None
        ),
        "email": resolved.email.value or None,
        "einvoice_routing": dict(resolved.einvoice_routing.value or {}) or None,
        # Who the greeting names, when the customer is a person.
        "person": (
            {
                "salutation": party_row.salutation, "title": party_row.title, "name": party_row.name,
                "first_name": party_row.first_name, "last_name": party_row.last_name,
            }
            if party_row.type == PARTY_PERSON
            else None
        ),
    }


# ─── Tax ────────────────────────────────────────────────────────────────────


@dataclass
class TaxTables:
    codes: dict[str, TaxCode]
    class_by_code: dict[str, str]

    def rate(self, code: Optional[str]) -> Optional[Decimal]:
        row = self.codes.get(code or "")
        return row.rate if row is not None else None


def tax_tables(db: Session, company_id) -> TaxTables:
    codes = {row.code: row for row in db.query(TaxCode).filter(TaxCode.company_id == company_id)}
    by_id = {row.id: row.code for row in codes.values()}
    class_by_code = {
        by_id[row.code_id]: row.key
        for row in db.query(TaxClass).filter(TaxClass.company_id == company_id)
        if row.code_id in by_id
    }
    return TaxTables(codes=codes, class_by_code=class_by_code)


def supply_kind(kind: str) -> str:
    """Goods for a product sold, services for everything else (D-row)."""
    return "goods" if kind == KIND_PRODUCT else "services"


def _override(raw) -> Optional[Override]:
    if not raw:
        return None
    return Override(kind=raw.get("kind", ""), code=raw.get("code"))


def _proposals(db: Session, company: Company, recipient: dict, language: str, lines: Iterable[DocumentLine]):
    """The tax engine's proposal for each line, and its warnings as
    `(code, sentence)` pairs, deduplicated. Writes nothing."""
    from . import tax_service

    recipient = recipient or {}
    warnings: list[tuple[str, str]] = []
    cache: dict[tuple, Any] = {}
    out: list[tuple[DocumentLine, Any]] = []
    for line in lines:
        key = (line.tax_class or "standard", supply_kind(line.kind))
        if key not in cache:
            cache[key] = tax_service.propose(
                db,
                company=company,
                buyer_country=recipient.get("tax_country"),
                buyer_type=recipient.get("business_status") or "business",
                buyer_vat_verified=bool(recipient.get("vat_verified")),
                supply_kind=key[1],
                item_class=key[0],
                party_override=_override(recipient.get("tax_override")),
                lang=language,
            )
        proposal = cache[key]
        out.append((line, proposal))
        for warning in proposal.warnings:
            if warning.code != "legal_note_not_reviewed" and (warning.code, warning.text) not in warnings:
                warnings.append((warning.code, warning.text))
    return out, warnings


def propose_lines(db: Session, company: Company, doc: Document, lines: Iterable[DocumentLine]) -> list[str]:
    """Ask the tax engine for each line's code; store it with its rule.

    Returns the engine's warnings as sentences: an unverified VAT ID is a
    warning on the quote, never a block (D49) — and only where the engine
    says it matters (a business abroad), never for a domestic customer."""
    if doc.type == CREDIT_NOTE:
        # A credit note reverses what the invoice charged, so it keeps the
        # invoice's tax codes (copied with the lines); only a line added by
        # hand gets one proposed (I1).
        lines = [line for line in lines if not line.tax_proposed_code]
    proposals, warnings = _proposals(db, company, doc.recipient, doc.language, lines)
    for line, proposal in proposals:
        line.tax_proposed_code = None if proposal.blocking else proposal.code
        line.tax_proposed_rule = proposal.applied_rule
    db.flush()
    return [text for _, text in warnings]


def tax_warnings(db: Session, company: Company, doc: Document) -> list[tuple[str, str]]:
    """The tax engine's warnings for this quote as it stands, read-only."""
    return _proposals(db, company, doc.recipient, doc.language, active_lines(db, doc))[1]


def effective_code(doc: Document, line: DocumentLine) -> Optional[str]:
    return line.tax_override_code or doc.tax_override_code or line.tax_proposed_code


# ─── The tree, and the engine ───────────────────────────────────────────────


def active_groups(db: Session, doc: Document) -> list[DocumentGroup]:
    return (
        db.query(DocumentGroup)
        .filter(DocumentGroup.document_id == doc.id, DocumentGroup.is_active.is_(True))
        .order_by(DocumentGroup.position, DocumentGroup.id)
        .all()
    )


def active_lines(db: Session, doc: Document) -> list[DocumentLine]:
    return (
        db.query(DocumentLine)
        .filter(DocumentLine.document_id == doc.id, DocumentLine.is_active.is_(True))
        .order_by(DocumentLine.position, DocumentLine.id)
        .all()
    )


def active_adjustments(db: Session, doc: Document) -> list[DocumentAdjustment]:
    return (
        db.query(DocumentAdjustment)
        .filter(DocumentAdjustment.document_id == doc.id, DocumentAdjustment.is_active.is_(True))
        .order_by(DocumentAdjustment.position, DocumentAdjustment.id)
        .all()
    )


@dataclass
class Tree:
    groups: list[DocumentGroup]
    lines: list[DocumentLine]
    adjustments: list[DocumentAdjustment]
    lines_by_group: dict[Optional[uuid.UUID], list[DocumentLine]] = field(default_factory=dict)
    groups_by_parent: dict[Optional[uuid.UUID], list[DocumentGroup]] = field(default_factory=dict)
    adjustments_by_group: dict[Optional[uuid.UUID], list[DocumentAdjustment]] = field(default_factory=dict)


def tree(db: Session, doc: Document) -> Tree:
    t = Tree(groups=active_groups(db, doc), lines=active_lines(db, doc), adjustments=active_adjustments(db, doc))
    live = {g.id for g in t.groups}
    for g in t.groups:
        t.groups_by_parent.setdefault(g.parent_id if g.parent_id in live else None, []).append(g)
    for line in t.lines:
        t.lines_by_group.setdefault(line.group_id if line.group_id in live else None, []).append(line)
    for a in t.adjustments:
        t.adjustments_by_group.setdefault(a.group_id if a.group_id in live else None, []).append(a)
    return t


LINE = "line"
GROUP = "group"


def children_of(t: Tree, group_id: Optional[uuid.UUID]) -> list[tuple[str, Any]]:
    """A container's children in their one order (Q2).

    Lines and groups of one container share one position space: a group
    added after a line prints after it, and a line added at the end of the
    quote prints after the last group. Ties (only in rows written before Q2
    renumbered anything) put the line first and then go by id, so the order
    never depends on the order the database returns rows in."""
    items: list[tuple[str, Any]] = [(LINE, line) for line in t.lines_by_group.get(group_id, [])]
    items += [(GROUP, group) for group in t.groups_by_parent.get(group_id, [])]
    return sorted(items, key=lambda item: (item[1].position, 0 if item[0] == LINE else 1, str(item[1].id)))


@dataclass
class Node:
    kind: str
    row: Any
    depth: int
    group_id: Optional[uuid.UUID]


def walk(t: Tree) -> list[Node]:
    """The whole quote, depth first, in the one order (Q2).

    **The one function the editor, the preview, the PDF and the engine's
    input are built from.** Before Q2 the editor listed every group by its
    own `position` across the whole quote, while the PDF walked the tree —
    so a sub-group numbered 10 inside its parent sorted before a top-level
    group numbered 20 and showed under the wrong heading."""
    out: list[Node] = []

    def visit(group_id: Optional[uuid.UUID], depth: int) -> None:
        for kind, row in children_of(t, group_id):
            out.append(Node(kind=kind, row=row, depth=depth, group_id=group_id))
            if kind == GROUP:
                visit(row.id, depth + 1)

    visit(None, 0)
    return out


def has_lines(t: Tree, group_id: uuid.UUID) -> bool:
    """Does this group hold a line, itself or in a sub-group?"""
    if t.lines_by_group.get(group_id):
        return True
    return any(has_lines(t, child.id) for child in t.groups_by_parent.get(group_id, []))


def adjustment_labels(t: Tree, language: str) -> dict[uuid.UUID, str]:
    """The label each adjustment prints under (Q2).

    Two adjustments with the same label on one quote print their percentage
    as well — "Production fee 8 %", "Production fee 10 %" — or the customer
    reads the same line twice with two amounts. A label used once prints as
    typed."""
    counts: dict[str, int] = {}
    for row in t.adjustments:
        key = (row.label or "").strip().casefold()
        counts[key] = counts.get(key, 0) + 1
    out: dict[uuid.UUID, str] = {}
    for row in t.adjustments:
        label = row.label or ""
        if counts.get(label.strip().casefold(), 0) > 1 and row.mode == "percent":
            label = f"{label} {quote_labels.fmt_percent(row.value, language)}"
        out[row.id] = label
    return out


def _adjustment_payload(row: DocumentAdjustment, label: Optional[str] = None) -> dict:
    payload: dict[str, Any] = {
        "label": row.label if label is None else label, "type": row.type, "mode": row.mode, "value": row.value,
        "base": row.base,
    }
    if row.base == "kinds":
        payload["kinds"] = list(row.kinds or [])
    if row.role:
        payload["role"] = row.role
    return payload


def engine_data(doc: Document, t: Tree) -> dict:
    """The engine's input shape, in the one order (`children_of`). The tax
    ref of a line is its effective code; an adjustment carries the label it
    prints under."""
    labels = adjustment_labels(t, doc.language)
    addition_groups = {g.id for g in t.groups if g.is_addition}

    def line_payload(line: DocumentLine) -> dict:
        payload: dict[str, Any] = {
            "type": "line",
            "id": str(line.id),
            "label": line.name,
            "quantity": line.quantity,
            "period_value": line.period_value,
            "period_unit": line.period_unit,
            "factor": line.factor,
            "unit_price": line.unit_price,
            "tax_ref": effective_code(doc, line) or "",
            "kind": line.kind or "",
        }
        if doc.type == CREDIT_NOTE or line.group_id in addition_groups:
            # A credit note IS a correction: the engine refuses negative
            # quantities unless the line says so (SCOPE §5.3, A1). So is a
            # line of "Changes and additions" on a final invoice (P3b).
            payload["allow_negative"] = True
        if line.discount_mode:
            payload["discount"] = {"mode": line.discount_mode, "value": line.discount_value or ZERO}
        return payload

    def child_payloads(group_id) -> list[dict]:
        return [line_payload(row) if kind == LINE else group_payload(row) for kind, row in children_of(t, group_id)]

    def group_payload(group: DocumentGroup) -> dict:
        return {
            "type": "group",
            "id": str(group.id),
            "title": group.title,
            "description": group.description or "",
            "children": child_payloads(group.id),
            "adjustments": [_adjustment_payload(a, labels.get(a.id)) for a in t.adjustments_by_group.get(group.id, [])],
        }

    return {
        "id": str(doc.id),
        "title": doc.title or "",
        "children": child_payloads(None),
        "adjustments": [_adjustment_payload(a, labels.get(a.id)) for a in t.adjustments_by_group.get(None, [])],
    }


@dataclass
class Computed:
    """Everything the screen and the PDF need, from one engine run."""

    result: Any
    vat: Any
    rows: list[dict]
    totals: Optional[dict]
    problems: list[str]
    warnings: list[str]
    line_numbers: dict[str, dict]
    group_numbers: dict[str, dict]


_DISPLAY_ONLY_WARNINGS = frozenset({WARN_MIXED_DAYS_IN_GROUP, WARN_COLLAPSED_PRICE_NOT_EXACT})


def _s(value: Optional[Decimal]) -> Optional[str]:
    if value is None:
        return None
    # A credit note's zero VAT is -28 729.78 × 0 = -0.00 in Decimal; it is zero.
    return format(abs(value) if value == 0 else value, "f")


def compute(db: Session, doc: Document, *, t: Optional[Tree] = None, tables: Optional[TaxTables] = None) -> Computed:
    """Price the quote. The engine does the arithmetic; this labels it.

    `problems` block finalize (a line without a tax code, an inactive code,
    an adjustment with nothing to apply to); `warnings` do not."""
    t = t or tree(db, doc)
    tables = tables or tax_tables(db, doc.company_id)
    data = engine_data(doc, t)
    problems: list[str] = []
    warnings: list[str] = []
    try:
        parsed = document_from_data(data)
        result = calculate(parsed)
    except CalcError as error:
        raise QuoteError(str(error)) from None

    for line in t.lines:
        code = effective_code(doc, line)
        if not code:
            problems.append(f"The line “{line.name}” has no tax code. Choose one on the line.")
        elif code not in tables.codes:
            problems.append(f"The line “{line.name}” uses the tax code {code}, which your company does not have. Choose another.")
        elif not tables.codes[code].is_active:
            problems.append(f"The line “{line.name}” uses the tax code {code}, which is switched off. Choose another, or switch it on in Settings → Tax.")
    for warning in result.warnings:
        # How a group row shows its days is a question only the groups view
        # asks; `_print_rows` adds those warnings, per group, when it does.
        if getattr(warning, "code", None) in _DISPLAY_ONLY_WARNINGS:
            continue
        warnings.append(warning.message)

    vat = None
    totals = None
    rates = {code: row.rate for code, row in tables.codes.items()}
    if not problems:
        try:
            vat = apply_vat(result, rates)
        except CalcError as error:
            problems.append(f"The VAT cannot be computed yet: {error}")
    sum_positions = result.subtotal
    totals = {
        "sum_positions": _s(sum_positions),
        "adjustments": [{"label": a.label, "amount": _s(a.amount)} for a in result.adjustments],
        "net": _s(result.net),
        "net_by_tax_ref": {k: _s(v) for k, v in result.net_by_tax_ref.items()},
        "vat": (
            [
                {"code": row.tax_ref, "rate": _s(row.rate), "net": _s(row.net), "vat": _s(row.vat), "gross": _s(row.gross)}
                for row in vat.by_tax_ref
            ]
            if vat is not None
            else []
        ),
        "vat_total": _s(vat.vat) if vat is not None else None,
        "gross": _s(vat.gross) if vat is not None else None,
    }

    # P3: an invoice that belongs to a billing plan bills a share of the
    # service, or the balance after the earlier invoices. The service itself
    # stays in `service_total`; `net`, `vat` and `gross` are what THIS invoice
    # bills, which is what payments, lists and credit notes read.
    if vat is not None and doc.type in (INVOICE, CREDIT_NOTE):
        from . import billing_plan_service as plans

        def vat_rows(result_vat) -> list[dict]:
            return [
                {"code": row.tax_ref, "rate": _s(row.rate), "net": _s(row.net), "vat": _s(row.vat), "gross": _s(row.gross)}
                for row in result_vat.by_tax_ref
            ]

        billed_vat, billing = plans.billed(db, doc, vat, rates)
        if billing is not None:
            totals["service_total"] = {
                "sum_positions": totals["sum_positions"], "adjustments": totals["adjustments"], "net": totals["net"],
                "vat": totals["vat"], "vat_total": totals["vat_total"], "gross": totals["gross"],
            }
            vat = billed_vat
            totals.update(net=_s(vat.net), vat=vat_rows(vat), vat_total=_s(vat.vat), gross=_s(vat.gross), billing=billing)
            if vat.gross < 0 and doc.type == INVOICE:
                warnings.append("The earlier invoices of this plan bill more than the service. This invoice is a credit balance.")

    line_numbers: dict[str, dict] = {}
    for line_id, lr in result.lines.items():
        line_numbers[line_id] = {"net": _s(lr.net), "gross_before_discount": _s(lr.gross), "discount_amount": _s(lr.discount_amount)}
    group_numbers: dict[str, dict] = {}

    def walk_groups(children):
        for child in children:
            if getattr(child, "type", "") == "group":
                group_numbers[child.id] = {
                    "subtotal_before_adjustments": _s(child.subtotal_before_adjustments),
                    "subtotal": _s(child.subtotal),
                    "uniform_period": child.uniform_period,
                    "adjustments": [{"label": a.label, "amount": _s(a.amount)} for a in child.adjustments],
                }
                walk_groups(child.children)

    walk_groups(result.children)
    rows = _print_rows(doc, t, result, parsed, tables, warnings)
    return Computed(
        result=result, vat=vat, rows=rows, totals=totals, problems=problems, warnings=list(dict.fromkeys(warnings)),
        line_numbers=line_numbers, group_numbers=group_numbers,
    )


def _print_rows(doc: Document, t: Tree, result, parsed, tables: TaxTables, warnings: list[str]) -> list[dict]:
    """The items table as the PDF prints it, from the engine's numbers."""
    group_results: dict[str, Any] = {}
    parsed_groups: dict[str, Group] = {}

    def index(children, parsed_children):
        for child, node in zip(children, parsed_children):
            if getattr(child, "type", "") == "group":
                group_results[child.id] = child
                parsed_groups[child.id] = node
                index(child.children, node.children)

    index(result.children, parsed.children)
    rows: list[dict] = []

    def line_row(line: DocumentLine, depth: int) -> dict:
        code = effective_code(doc, line)
        discount = None
        if line.discount_mode and line.discount_value:
            discount = {"mode": line.discount_mode, "value": _s(line.discount_value)}
        return {
            "type": "line",
            "depth": depth,
            "name": line.name,
            "description": line.description or "",
            "serial": line.serial_text or "",
            "quantity": _s(line.quantity),
            "period_value": None if line.period_unit in ("flat", "piece") else _s(line.period_value),
            "period_unit": line.period_unit,
            "factor": _s(line.factor),
            "unit_price": _s(line.unit_price),
            "discount": discount,
            "vat_rate": _s(tables.rate(code)),
            "sum": result.lines[str(line.id)].net and _s(result.lines[str(line.id)].net) or "0.00",
        }

    def group_rows(group: DocumentGroup, depth: int) -> None:
        # An empty group is a heading over nothing: shown in the editor with
        # "No lines yet", never printed (Q2).
        if not has_lines(t, group.id):
            return
        gr = group_results[str(group.id)]
        rows.append({"type": "group", "depth": depth, "title": group.title, "description": group.description or "", "sum": _s(gr.subtotal)})
        for kind, row in children_of(t, group.id):
            if kind == LINE:
                rows.append(line_row(row, depth + 1))
            else:
                group_rows(row, depth + 1)
        for adjustment in gr.adjustments:
            rows.append({"type": "adjustment", "depth": depth + 1, "label": adjustment.label, "amount": _s(adjustment.amount)})

    def collapsed(group: DocumentGroup) -> None:
        gr = group_results[str(group.id)]
        display = display_row_for_group(parsed_groups[str(group.id)], gr)
        codes = set()

        def collect(g: DocumentGroup):
            for line in t.lines_by_group.get(g.id, []):
                codes.add(effective_code(doc, line))
            for child in t.groups_by_parent.get(g.id, []):
                collect(child)

        collect(group)
        rate = tables.rate(next(iter(codes))) if len(codes) == 1 else None
        for warning in display.warnings:
            warnings.append(f"{group.title}: {warning.message}")
        rows.append(
            {
                "type": "group_row",
                "depth": 0,
                "title": group.title,
                "description": group.description or "",
                "quantity": _s(display.quantity),
                "period_value": _s(display.period_value) if display.period_value is not None else None,
                "period_unit": display.period_unit or "day",
                "price": _s(display.price_per_period),
                "vat_rate": _s(rate),
                "sum": _s(display.total),
            }
        )

    for kind, row in children_of(t, None):
        if kind == LINE:
            rows.append(line_row(row, 0))
        elif doc.view_mode == "groups":
            if has_lines(t, row.id):
                collapsed(row)
        else:
            group_rows(row, 0)
    return rows


# ─── Texts ──────────────────────────────────────────────────────────────────

#: The built-in intro and closing texts. [Guessing] — written by Claude for
#: Q1, to be read by Mathias (SCOPE D-row). A company's own text in
#: `document_texts` replaces them.
DEFAULT_TEXTS: dict[tuple[str, str], str] = {
    ("de", "intro"): (
        "Sehr geehrte Damen und Herren,\n\n"
        "vielen Dank für Ihre Anfrage zum Projekt {project_name}. "
        "Gerne unterbreiten wir Ihnen folgendes Angebot:"
    ),
    ("de", "closing"): (
        "Wir freuen uns auf die Zusammenarbeit. Für Rückfragen stehen wir Ihnen gerne zur Verfügung.\n\n"
        "Mit freundlichen Grüßen\n{contact_name}"
    ),
    ("en", "intro"): (
        "Dear Sir or Madam,\n\n"
        "Thank you for your enquiry about {project_name}. "
        "We are pleased to offer the following:"
    ),
    ("en", "closing"): (
        "We look forward to working with you. If you have any questions, please get in touch.\n\n"
        "Kind regards\n{contact_name}"
    ),
    # Q3: the email a quote goes out with. [Guessing] — written by Claude.
    ("de", "email_subject"): "Angebot {number} – {project_name}",
    ("de", "email_body"): (
        "Guten Tag,\n\n"
        "anbei erhalten Sie unser Angebot {number} zum Projekt {project_name}. "
        "Es ist gültig bis {valid_until}.\n\n"
        "Bei Fragen melden wir uns gerne.\n\n"
        "Freundliche Grüße\n{sender_name}\n{company_name}"
    ),
    ("en", "email_subject"): "Quote {number} – {project_name}",
    ("en", "email_body"): (
        "Hello,\n\n"
        "please find our quote {number} for {project_name} attached. "
        "It is valid until {valid_until}.\n\n"
        "Please get in touch if you have any questions.\n\n"
        "Kind regards\n{sender_name}\n{company_name}"
    ),
}
#: I1: the built-in texts of an invoice and of a credit note. [Guessing] —
#: written by Claude for I1, to be read by Mathias (SCOPE D-row).
INVOICE_TEXTS: dict[tuple[str, str], str] = {
    ("de", "intro"): (
        "Sehr geehrte Damen und Herren,\n\n"
        "für unsere Leistungen im Projekt {project_name} erlauben wir uns, Ihnen Folgendes in Rechnung zu stellen:"
    ),
    ("de", "closing"): (
        "Wir danken für Ihren Auftrag und bitten um Überweisung des Rechnungsbetrags unter Angabe der Rechnungsnummer.\n\n"
        "Mit freundlichen Grüßen\n{contact_name}"
    ),
    ("en", "intro"): (
        "Dear Sir or Madam,\n\n"
        "for our services on {project_name} we invoice you as follows:"
    ),
    ("en", "closing"): (
        "Thank you for your order. Please transfer the invoice amount and quote the invoice number.\n\n"
        "Kind regards\n{contact_name}"
    ),
    # The email an invoice goes out with. [Guessing] — written by Claude.
    ("de", "email_subject"): "Rechnung {number} – {project_name}",
    ("de", "email_body"): (
        "Guten Tag,\n\n"
        "anbei erhalten Sie unsere Rechnung {number} zum Projekt {project_name}. "
        "{payment_request}\n\n"
        "Bei Fragen melden wir uns gerne.\n\n"
        "Freundliche Grüße\n{sender_name}\n{company_name}"
    ),
    ("en", "email_subject"): "Invoice {number} – {project_name}",
    ("en", "email_body"): (
        "Hello,\n\n"
        "please find our invoice {number} for {project_name} attached. "
        "{payment_request}\n\n"
        "Please get in touch if you have any questions.\n\n"
        "Kind regards\n{sender_name}\n{company_name}"
    ),
}
CREDIT_NOTE_TEXTS: dict[tuple[str, str], str] = {
    ("de", "intro"): (
        "Sehr geehrte Damen und Herren,\n\n"
        "zu unserer Rechnung stellen wir Ihnen folgende Korrektur aus:"
    ),
    ("de", "closing"): (
        "Der Betrag wird Ihnen gutgeschrieben bzw. erstattet.\n\n"
        "Mit freundlichen Grüßen\n{contact_name}"
    ),
    ("en", "intro"): (
        "Dear Sir or Madam,\n\n"
        "we are issuing the following correction to our invoice:"
    ),
    ("en", "closing"): (
        "The amount will be credited or refunded to you.\n\n"
        "Kind regards\n{contact_name}"
    ),
    # The email a credit note goes out with. [Guessing] — written by Claude.
    ("de", "email_subject"): "Gutschrift {number} – {project_name}",
    ("de", "email_body"): (
        "Guten Tag,\n\n"
        "anbei erhalten Sie unsere Gutschrift {number} zum Projekt {project_name}.\n\n"
        "Bei Fragen melden wir uns gerne.\n\n"
        "Freundliche Grüße\n{sender_name}\n{company_name}"
    ),
    ("en", "email_subject"): "Credit note {number} – {project_name}",
    ("en", "email_body"): (
        "Hello,\n\n"
        "please find our credit note {number} for {project_name} attached.\n\n"
        "Please get in touch if you have any questions.\n\n"
        "Kind regards\n{sender_name}\n{company_name}"
    ),
}
#: A purchase order to a supplier, and the email it goes out with.
#: [Guessing] — written by Claude.
PURCHASE_ORDER_TEXTS: dict[tuple[str, str], str] = {
    ("de", "intro"): "Guten Tag,\n\nwir bestellen wie folgt:",
    ("de", "closing"): "Bitte bestätigen Sie die Bestellung kurz.\n\nMit freundlichen Grüßen\n{contact_name}",
    ("en", "intro"): "Hello,\n\nwe would like to order the following:",
    ("en", "closing"): "Please confirm this order.\n\nKind regards\n{contact_name}",
    ("de", "email_subject"): "Bestellung {number} – {project_name}",
    ("de", "email_body"): (
        "Guten Tag,\n\n"
        "anbei erhalten Sie unsere Bestellung {number} zum Projekt {project_name}. "
        "Bitte bestätigen Sie sie kurz.\n\n"
        "Freundliche Grüße\n{sender_name}\n{company_name}"
    ),
    ("en", "email_subject"): "Purchase order {number} – {project_name}",
    ("en", "email_body"): (
        "Hello,\n\n"
        "please find our purchase order {number} for {project_name} attached. "
        "Please confirm it.\n\n"
        "Kind regards\n{sender_name}\n{company_name}"
    ),
}
#: What a purchase order's texts can name. There is no customer on an order and
#: no due date, so it has its own list.
PURCHASE_ORDER_VARIABLES = (
    "salutation", "supplier_name", "project_name", "contact_name", "company_name",
    "number", "document_date", "total_net", "total_vat", "total_gross",
)
DEFAULT_TEXTS_BY_TYPE = {
    QUOTE: DEFAULT_TEXTS, INVOICE: INVOICE_TEXTS, CREDIT_NOTE: CREDIT_NOTE_TEXTS, "purchase_order": PURCHASE_ORDER_TEXTS,
}
#: The two pages of a project's gear (DD6): no email goes with them.
GEAR_TEXT_TYPES = ("delivery_note", "equipment_list")
#: Pages made beside the documents (DD6): wording for their boxes, none for an email.
PAGE_TEXT_TYPES = (*GEAR_TEXT_TYPES, "order_confirmation", "dunning_letter", "overtime_sheet", "letter")
_DELIVERY_TEXTS = {
    ("de", "intro"): "{salutation},\n\nmit diesem Lieferschein übergeben wir Ihnen folgende Geräte zum Projekt {project_name}.",
    ("de", "closing"): "Bitte prüfen Sie die Lieferung auf Vollständigkeit und bestätigen Sie die Übernahme mit Ihrer Unterschrift.",
    ("en", "intro"): "{salutation},\n\nwith this delivery note we hand over the following equipment for {project_name}.",
    ("en", "closing"): "Please check that the delivery is complete and confirm receipt with your signature.",
}
DEFAULT_TEXTS_BY_TYPE["delivery_note"] = _DELIVERY_TEXTS
DEFAULT_TEXTS_BY_TYPE["order_confirmation"] = {
    ("de", "intro"): "{salutation},\n\nvielen Dank für Ihren Auftrag. Wir bestätigen ihn wie folgt.",
    ("de", "closing"): "Wir freuen uns auf die Zusammenarbeit.",
    ("en", "intro"): "{salutation},\n\nthank you for your order. We confirm it as follows.",
    ("en", "closing"): "We look forward to working with you.",
}
DEFAULT_TEXTS_BY_TYPE["dunning_letter"] = {
    # The built-in opening differs per reminder level (dunning_letter_service.INTRO); this is the first one's.
    ("de", "intro"): "{salutation},\n\nzur unten angeführten Rechnung konnten wir bisher keinen Zahlungseingang feststellen. "
    "Falls Sie bereits bezahlt haben, betrachten Sie dieses Schreiben bitte als gegenstandslos.",
    ("de", "closing"): "Freundliche Grüße",
    ("en", "intro"): "{salutation},\n\nwe have not yet received payment of the invoice below. "
    "If you have already paid, please disregard this letter.",
    ("en", "closing"): "Kind regards",
}
DEFAULT_TEXTS_BY_TYPE["overtime_sheet"] = {
    ("de", "intro"): "{salutation},\n\nim Folgenden die freigegebenen Überstunden.",
    ("de", "closing"): "Freundliche Grüße",
    ("en", "intro"): "{salutation},\n\nbelow are the approved overtime hours.",
    ("en", "closing"): "Kind regards",
}
DEFAULT_TEXTS_BY_TYPE["letter"] = {
    ("de", "intro"): "{salutation},",
    ("de", "closing"): "Freundliche Grüße\n{contact_name}",
    ("en", "intro"): "{salutation},",
    ("en", "closing"): "Kind regards\n{contact_name}",
}
# An equipment list starts as a bare list.
DEFAULT_TEXTS_BY_TYPE["equipment_list"] = {(language, kind): "" for language in ("de", "en") for kind in ("intro", "closing")}
# DD7: the email each of these goes out with.
for _type, _words in {
    "order_confirmation": (
        ("Auftragsbestätigung {number} – {project_name}", "anbei erhalten Sie unsere Auftragsbestätigung {number} zum Projekt {project_name}."),
        ("Order confirmation {number} – {project_name}", "please find our order confirmation {number} for {project_name} attached."),
    ),
    "delivery_note": (
        ("Lieferschein {number} – {project_name}", "anbei erhalten Sie den Lieferschein {number} zum Projekt {project_name}."),
        ("Delivery note {number} – {project_name}", "please find delivery note {number} for {project_name} attached."),
    ),
    "equipment_list": (
        ("Geräteliste – {project_name}", "anbei erhalten Sie die Geräteliste zum Projekt {project_name}."),
        ("Equipment list – {project_name}", "please find the equipment list for {project_name} attached."),
    ),
    "letter": (
        ("{subject}", "anbei erhalten Sie unser Schreiben."),
        ("{subject}", "please find our letter attached."),
    ),
}.items():
    for _language, (_subject, _sentence), _greeting in zip(("de", "en"), _words, ("Freundliche Grüße", "Kind regards")):
        DEFAULT_TEXTS_BY_TYPE[_type][(_language, "email_subject")] = _subject
        DEFAULT_TEXTS_BY_TYPE[_type][(_language, "email_body")] = (
            f"{{salutation}},\n\n{_sentence}\n\n{_greeting}\n{{sender_name}}\n{{company_name}}"
        )
# The note under the legal notes and the own text block say nothing until the
# company writes them: there is no sentence FilmBill could put there unasked.
for _texts in DEFAULT_TEXTS_BY_TYPE.values():
    _texts.update({(language, kind): "" for language in ("de", "en") for kind in ("notes", "extra")})
#: Filled in when a text is put into a document's box.
TEXT_VARIABLES = (
    "salutation", "customer_name", "first_name", "last_name", "customer_number",
    "project_name", "valid_until", "contact_name", "company_name",
)
#: Not known when a text is written, or changing until the document is
#: finalized: they stay in braces in the box and are filled in when it is printed.
PRINT_VARIABLES = ("number", "document_date", "reference", "service_period", "total_net", "total_vat", "total_gross")


#: A delivery note names no money and no validity.
GEAR_VARIABLES = (
    "salutation", "customer_name", "first_name", "last_name", "customer_number",
    "project_name", "contact_name", "company_name", "number", "document_date",
)


#: The pages that can be emailed on their own (DD7), so they have email wording too.
#: A reminder letter and an overtime sheet go with the reminder's and the invoice's email.
EMAIL_PAGE_TYPES = ("delivery_note", "equipment_list", "order_confirmation", "letter")


def text_kinds(document_type: str) -> tuple[str, ...]:
    """The boxes a document type has wording for."""
    if document_type in PAGE_TEXT_TYPES and document_type not in EMAIL_PAGE_TYPES:
        return DOCUMENT_TEXT_KINDS
    return TEXT_KINDS


def variables_for(kind: str, document_type: str = QUOTE) -> tuple[str, ...]:
    """The words in braces a text of this kind and document type can use.

    A quote knows `valid_until`. An invoice's email knows `due_date` instead;
    its intro and closing text are written when the draft is made, before any
    due date exists, so they know neither. A credit note has neither."""
    email = kind.startswith("email_")
    sender = ("sender_name",) if email else ()
    if document_type == "vault_file":
        return (
            "salutation", "customer_name", "first_name", "last_name", "customer_number", "contact_name",
            "company_name", "document_date", "file_name", "sender_name",
        )
    if document_type == "letter":
        return (
            "salutation", "customer_name", "first_name", "last_name", "customer_number", "contact_name",
            "company_name", "document_date", *(("subject", "sender_name") if email else ()),
        )
    if document_type in (*GEAR_TEXT_TYPES, "overtime_sheet"):
        return GEAR_VARIABLES + sender
    if document_type == "order_confirmation" and email:
        return (*GEAR_VARIABLES, *sender)
    if document_type in ("order_confirmation", "dunning_letter"):
        return tuple(n for n in TEXT_VARIABLES + PRINT_VARIABLES if n != "valid_until")
    if document_type == "purchase_order":
        return PURCHASE_ORDER_VARIABLES + (("sender_name",) if email else ())
    names = TEXT_VARIABLES + PRINT_VARIABLES + (("sender_name",) if email else ())
    if document_type == QUOTE:
        return names
    names = tuple(n for n in names if n != "valid_until")
    if document_type == INVOICE:
        names += ("due_date", "payment_request") if email else ("due_date",)
    return names


def text_templates(db: Session, company_id, language: str, kind: str, document_type: str = QUOTE) -> list[DocumentText]:
    """The company's templates for one box in one language, main one first."""
    return (
        db.query(DocumentText)
        .filter(
            DocumentText.company_id == company_id,
            DocumentText.document_type == document_type,
            DocumentText.language == language,
            DocumentText.kind == kind,
        )
        .order_by(DocumentText.is_main.desc(), DocumentText.name)
        .all()
    )


def built_in_text(language: str, kind: str, document_type: str = QUOTE) -> str:
    return DEFAULT_TEXTS_BY_TYPE.get(document_type, DEFAULT_TEXTS)[(language, kind)]


def text_template(db: Session, company_id, language: str, kind: str, document_type: str = QUOTE) -> str:
    """What a new document starts with: the main template, else the built-in text."""
    rows = text_templates(db, company_id, language, kind, document_type)
    if rows and rows[0].is_main:
        return rows[0].body
    return built_in_text(language, kind, document_type)


def page_text_options(db: Session, company_id, language: str, document_type: str, values: dict[str, str]) -> list[dict]:
    """The intro and closing texts a DD6 page can take, filled in, the main one first."""
    out = []
    for kind in ("intro", "closing"):
        rows = text_templates(db, company_id, language, kind, document_type)
        entries = [(r.id, r.name, r.body, r.is_main) for r in rows]
        if not (rows and rows[0].is_main):
            entries.insert(0, (None, None, built_in_text(language, kind, document_type), True))
        out.extend(
            {"kind": kind, "id": id_, "name": name, "body": fill_text(body, values, tuple(values)), "is_main": main}
            for id_, name, body, main in entries
        )
    return out


def text_options(db: Session, doc: Document) -> list[dict]:
    """The texts each box of this document can take, filled in, in the
    document's language. The main one comes first; `name` is None for the
    built-in text, which is the main one while no template is."""
    values = text_values(db, doc)
    out = []
    for kind in DOCUMENT_TEXT_KINDS:
        rows = text_templates(db, doc.company_id, doc.language, kind, doc.type)
        entries = [(row.id, row.name, row.body, row.is_main) for row in rows]
        if not (rows and rows[0].is_main):
            built_in = built_in_text(doc.language, kind, doc.type)
            if built_in or rows:
                entries.insert(0, (None, None, built_in, True))
        out.extend(
            {"kind": kind, "id": id_, "name": name, "body": fill_text(body, values), "is_main": is_main}
            for id_, name, body, is_main in entries
        )
    return out


#: The words that lead into a project's name in the built-in texts. A document
#: with neither project nor title drops them, or a sentence reads "zum Projekt .".
_PROJECT_PHRASES = tuple(
    f"{lead} {{project_name}}" for lead in (" zum Projekt", " im Projekt", " about", " for", " on", " –")
)


def fill_text(template: str, values: dict[str, str], variables: tuple[str, ...] = TEXT_VARIABLES) -> str:
    """Replace the known variables; any other brace is printed as typed."""
    out = template
    if "project_name" in variables and not values.get("project_name"):
        for phrase in _PROJECT_PHRASES:
            out = out.replace(phrase, "")
    for key in variables:
        out = out.replace("{" + key + "}", values.get(key) or "")
    return out


def text_values(
    db: Session, doc: Document, project_row: Optional[Project] = None, *, recipient: Optional[dict] = None
) -> dict[str, str]:
    from . import project_stop_service

    project_row = project_row or (db.get(Project, doc.project_id) if doc.project_id else None)
    stop_row = db.get(ProjectStop, doc.stop_id) if doc.stop_id else None
    recipient = recipient if recipient is not None else (doc.recipient or {})
    person = recipient.get("person") or {}
    return {
        "salutation": greeting(person, doc.language),
        "first_name": person.get("first_name") or "",
        "last_name": person.get("last_name") or "",
        "customer_number": recipient.get("customer_no") or "",
        "company_name": db.get(Company, doc.company_id).display_name,
        "customer_name": recipient.get("name") or "",
        # A quote without a project (Q2) names its subject instead. A document
        # listed under a stop names the stop too ("Series – Stop 3 – Köln").
        "project_name": (
            project_stop_service.display_name(project_row.name, stop_row.name if stop_row is not None else None)
            if project_row is not None
            else (doc.title or "")
        ),
        "valid_until": quote_labels.fmt_date(doc.valid_until, doc.language),
        "due_date": quote_labels.fmt_date(doc.due_date, doc.language) if doc.due_date else "",
        "contact_name": contact_name(db, doc) or "",
    }


def contact_name(db: Session, doc: Document) -> Optional[str]:
    if doc.contact_text:
        return doc.contact_text
    if doc.contact_user_id:
        return user_names(db, [doc.contact_user_id]).get(doc.contact_user_id)
    return None


#: The wording each payment-terms choice prints, per language (Q2). Kept
#: here with the other default texts, never in the PDF template. [Guessing]
#: — written by Claude for Q2, to be read by Mathias (SCOPE D-row). `blank`
#: prints no wording of its own: only the free text, if there is one.
PAYMENT_TERMS_WORDING: dict[tuple[str, str], str] = {
    ("de", "net14"): "Zahlbar innerhalb von 14 Tagen ab Rechnungsdatum ohne Abzug.",
    ("de", "net30"): "Zahlbar innerhalb von 30 Tagen ab Rechnungsdatum ohne Abzug.",
    ("en", "net14"): "Payable within 14 days of the invoice date, net, without deduction.",
    ("en", "net30"): "Payable within 30 days of the invoice date, net, without deduction.",
}


def payment_terms_printed(choice: Optional[str], text: Optional[str], language: str) -> Optional[str]:
    """What the PDF prints: the chosen wording, then the free text on the
    next line. `None` when there is nothing to print (blank and no text)."""
    parts = [PAYMENT_TERMS_WORDING.get((language, choice or "blank")), (text or "").strip() or None]
    printed = "\n".join(p for p in parts if p)
    return printed or None


def _payment_terms(recipient: dict, language: str) -> tuple[str, Optional[str]]:
    """A new quote's `(choice, text)`.

    Settings → Company has no default payment terms, so a new quote starts
    `blank` (Q2) — unless the customer has terms of their own, which Q1
    already printed and Q2 keeps: 14 or 30 days become that choice; other
    days or a typed text become the free text under `blank`."""
    if recipient.get("payment_terms_text"):
        return "blank", recipient["payment_terms_text"]
    days = recipient.get("payment_terms_days")
    if days in (14, 30):
        return f"net{days}", None
    if days:
        if language == "de":
            return "blank", f"Zahlbar innerhalb von {days} Tagen ab Rechnungsdatum ohne Abzug."
        return "blank", f"Payable within {days} days of the invoice date without deduction."
    return "blank", None


# ─── Create ─────────────────────────────────────────────────────────────────


def _language(value: Optional[str], recipient: dict, company: Company, project_row: Optional[Project] = None) -> str:
    """The language a new document starts in: the one asked for, else the
    project's main language, else the contact's, else the company's."""
    if value in DOCUMENT_LANGUAGES:
        return value
    if value:
        raise QuoteError("Choose German or English as the quote's language.")
    if project_row is not None and project_row.language in DOCUMENT_LANGUAGES:
        return project_row.language
    party_language = (recipient.get("language") or "")[:2]
    if party_language in DOCUMENT_LANGUAGES:
        return party_language
    company_language = (company.default_language or "")[:2]
    return company_language if company_language in DOCUMENT_LANGUAGES else "de"


def _check_customer(party_row: Optional[Party]) -> Party:
    if party_row is None:
        raise QuoteNotFound("party")
    if not party_row.is_active:
        raise QuoteError(f"{party_row.name} is archived. Restore the contact or choose another customer.")
    if not party_row.is_customer:
        raise QuoteError(f"{party_row.name} is not a customer. Mark the contact as a customer, or choose another.")
    return party_row


def copy_from_budget(db: Session, doc: Document, budget_row: Budget) -> None:
    """Lines, groups and adjustments from the budget's baseline input.

    Price side only. `unit_cost` is in the engine input and deliberately
    not read here."""
    data, _ = budget_service.engine_input(db, budget_row, scope=budget_service.SCOPE_BASELINE)
    section_ids = [s.id for s in db.query(BudgetSection).filter(BudgetSection.budget_id == budget_row.id)]
    line_rows = (
        {str(row.id): row for row in db.query(BudgetLine).filter(BudgetLine.section_id.in_(section_ids))}
        if section_ids
        else {}
    )
    tables = tax_tables(db, doc.company_id)

    def add_adjustments(items: list, group_id):
        for position, adjustment in enumerate(items):
            db.add(
                DocumentAdjustment(
                    company_id=doc.company_id, document_id=doc.id, group_id=group_id,
                    position=(position + 1) * POSITION_STEP, label=adjustment["label"], type=adjustment["type"],
                    mode=adjustment["mode"], value=adjustment["value"], base=adjustment.get("base") or "subtotal",
                    kinds=list(adjustment.get("kinds") or []) or None, role=adjustment.get("role"),
                )
            )

    def add_line(payload: dict, group_id, position: int):
        source = line_rows.get(payload["id"])
        discount = payload.get("discount") or {}
        tax_ref = payload.get("tax_ref") or ""
        db.add(
            DocumentLine(
                company_id=doc.company_id, document_id=doc.id, group_id=group_id, position=position,
                item_id=source.item_id if source is not None else None,
                source_line_id=uuid.UUID(payload["id"]),
                name=payload.get("label") or "",
                description=None,
                kind=payload.get("kind") or "other",
                quantity=quantize_qty(Decimal(payload["quantity"])),
                period_value=quantize_qty(Decimal(payload["period_value"])),
                period_unit=payload.get("period_unit") or "day",
                factor=quantize_qty(Decimal(payload["factor"])),
                unit_price=quantize_qty(Decimal(payload["unit_price"])),
                discount_mode=discount.get("mode"),
                discount_value=discount.get("value"),
                tax_class=tables.class_by_code.get(tax_ref, "standard"),
            )
        )

    def add_group(payload: dict, parent_id, position: int):
        group = DocumentGroup(
            company_id=doc.company_id, document_id=doc.id, parent_id=parent_id, title=payload.get("title") or "",
            description=payload.get("description") or None, position=position,
            source_section_id=uuid.UUID(payload["id"]),
        )
        db.add(group)
        db.flush()
        walk(payload.get("children") or [], group.id)
        add_adjustments(payload.get("adjustments") or [], group.id)

    def walk(children: list, parent_id):
        for index, child in enumerate(children):
            position = (index + 1) * POSITION_STEP
            if child.get("type") == "group":
                add_group(child, parent_id, position)
            else:
                add_line(child, parent_id, position)

    walk(data.get("children") or [], None)
    add_adjustments(data.get("adjustments") or [], None)
    db.flush()


def create(
    db: Session,
    membership,
    *,
    budget_row: Optional[Budget],
    party_row: Party,
    language: Optional[str],
    view_mode: Optional[str],
    actor: audit.Actor,
    project_row: Optional[Project] = None,
    title: Optional[str] = None,
    stop_id=None,
) -> Document:
    """A quote from a budget (Q1), or from nothing (Q2).

    From a budget, the project is the budget's and the lines are its price
    side. Without one, the customer is chosen, the project is optional, and
    the quote starts empty."""
    if budget_row is not None and not offerable(budget_row):
        raise QuoteError(
            f"{budget_row.name} is a draft that is not the primary budget. Make it primary or lock it, "
            "then create the quote."
            if budget_row.is_active
            else f"{budget_row.name} is archived. Restore it first."
        )
    _check_customer(party_row)
    if view_mode is not None and view_mode not in VIEW_MODES:
        raise QuoteError("Choose Lines or Groups only as the view.")
    company = membership.company
    if budget_row is not None:
        if project_row is not None and project_row.id != budget_row.project_id:
            raise QuoteError("This budget belongs to another project. Choose the budget's own project, or leave the project out.")
        project_row = db.get(Project, budget_row.project_id)
    recipient = resolve_recipient(db, company, party_row)
    from . import project_stop_service

    stop_row = None
    if stop_id is not None:
        if project_row is None:
            raise QuoteError("A stop belongs to a project. Choose the project, then the stop.")
        try:
            stop_row = project_stop_service.usable_stop(db, membership, project_row, stop_id)
        except LookupError:
            raise QuoteNotFound("Stop not found") from None
        except project_stop_service.StopError as error:
            raise QuoteError(str(error)) from None
    elif budget_row is not None:
        # A quote made from a budget is listed where the budget is.
        stop_row = db.get(ProjectStop, budget_row.stop_id) if budget_row.stop_id else None
    lang = _language(language, recipient, company, project_row)
    subject = _clean(title, what="subject", limit=255)
    terms_choice, terms_text = _payment_terms(recipient, lang)
    new_id = uuid.uuid4()
    doc = Document(
        id=new_id,
        company_id=company.id,
        type=QUOTE,
        project_id=project_row.id if project_row is not None else None,
        stop_id=stop_row.id if stop_row is not None else None,
        source_budget_id=budget_row.id if budget_row is not None else None,
        chain_id=new_id,
        version=1,
        status="draft",
        language=lang,
        currency=budget_row.currency if budget_row is not None else company.default_currency,
        party_id=party_row.id,
        recipient=recipient,
        valid_until=date.today() + timedelta(days=int(company.quote_valid_days or 30)),
        title=subject or (
            project_stop_service.display_name(project_row.name, stop_row.name if stop_row is not None else None)
            if project_row is not None
            else None
        ),
        reference=recipient.get("po_reference"),
        contact_user_id=actor.user_id,
        view_mode=view_mode or "lines",
        payment_terms_choice=terms_choice,
        payment_terms_text=terms_text,
        budget_net_at_copy=budget_quote_net(db, budget_row) if budget_row is not None else None,
        created_by=actor.user_id,
    )
    db.add(doc)
    db.flush()
    if budget_row is not None:
        copy_from_budget(db, doc, budget_row)
    _fill_texts(db, doc, project_row)
    propose_lines(db, company, doc, active_lines(db, doc))
    audit.record(
        db, actor, doc, act(doc, "created"), None,
        {
            "budget": budget_row.name if budget_row is not None else None,
            "project": project_row.name if project_row is not None else None,
            "customer": recipient["name"], "language": lang,
        },
    )
    return doc


def _fill_texts(
    db: Session, doc: Document, project_row: Optional[Project] = None, *, kinds: Sequence[str] = DOCUMENT_TEXT_KINDS
) -> None:
    values = text_values(db, doc, project_row)
    for kind in kinds:
        text = fill_text(text_template(db, doc.company_id, doc.language, kind, doc.type), values)
        setattr(doc, f"{kind}_text", text or None)


def _untouched_texts(db: Session, doc: Document) -> dict[str, str]:
    """The boxes still holding a saved or built-in text, with that text."""
    values = text_values(db, doc)
    found: dict[str, str] = {}
    for kind in DOCUMENT_TEXT_KINDS:
        offered = [text_template(db, doc.company_id, doc.language, kind, doc.type)]
        offered += [t.body for t in text_templates(db, doc.company_id, doc.language, kind, doc.type)]
        current = getattr(doc, f"{kind}_text") or ""
        for body in offered:
            if fill_text(body, values) == current:
                found[kind] = body
                break
    return found


# ─── Edit (draft only) ──────────────────────────────────────────────────────


def _clean(value: Optional[str], *, what: str, limit: int = MAX_TEXT) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if len(text) > limit:
        raise QuoteError(f"The {what} is {len(text)} characters long; the limit is {limit}. Shorten it.")
    return text or None


def _check_code(db: Session, company_id, code: Optional[str]) -> Optional[str]:
    if not code:
        return None
    row = db.query(TaxCode).filter(TaxCode.company_id == company_id, TaxCode.code == code).first()
    if row is None:
        raise QuoteError(f"Your company has no tax code {code}. Choose one from the list.")
    if not row.is_active:
        raise QuoteError(f"The tax code {code} is switched off. Switch it on in Settings → Tax, or choose another.")
    return code


def update_header(db: Session, membership, doc: Document, changes: dict, *, actor: audit.Actor) -> Document:
    editable(doc)
    before = audit.snapshot(doc, HEADER_AUDITED)
    company = membership.company
    new_language = "language" in changes and changes["language"] != doc.language
    new_party = "party_id" in changes and changes["party_id"] != doc.party_id
    if new_language and changes["language"] not in DOCUMENT_LANGUAGES:
        raise QuoteError(f"Choose German or English as the {noun(doc)}'s language.")
    # A box still holding a saved or built-in text is refilled after a change
    # of language or customer; one changed by hand stays as it is.
    untouched = _untouched_texts(db, doc) if (new_language or new_party) else {}
    if new_language:
        doc.language = changes["language"]
    if "party_id" in changes and changes["party_id"] != doc.party_id:
        row = _check_customer(party(db, membership, changes["party_id"]))
        doc.party_id = row.id
        doc.recipient = resolve_recipient(db, company, row)
    if "view_mode" in changes:
        if changes["view_mode"] not in VIEW_MODES:
            raise QuoteError("Choose Lines or Groups only as the view.")
        doc.view_mode = changes["view_mode"]
    if "head_style" in changes:
        if changes["head_style"] not in HEAD_STYLES:
            raise QuoteError("Choose Letter or Compact as the head.")
        doc.head_style = changes["head_style"]
    for name in ("valid_until", "due_date", "service_period_start", "service_period_end"):
        if name in changes:
            setattr(doc, name, changes[name])
    if doc.service_period_start and doc.service_period_end and doc.service_period_end < doc.service_period_start:
        raise QuoteError("The service period ends before it starts. Correct the dates.")
    if "project_id" in changes and changes["project_id"] != doc.project_id:
        if doc.source_budget_id is not None:
            raise QuoteError("This quote was made from a budget, so it stays in the budget's project.")
        if changes["project_id"] is None:
            doc.project_id = None
        else:
            row = project(db, membership, changes["project_id"])
            if row is None:
                raise QuoteNotFound("project")
            doc.project_id = row.id
    if "payment_terms_choice" in changes:
        if changes["payment_terms_choice"] not in PAYMENT_TERMS_CHOICES:
            raise QuoteError("Choose 14 days, 30 days or blank as the payment terms.")
        doc.payment_terms_choice = changes["payment_terms_choice"]
    for name, what, limit in (
        ("title", "subject", 255), ("payment_terms_text", "payment terms", MAX_TEXT), ("intro_text", "intro text", MAX_TEXT),
        ("closing_text", "closing text", MAX_TEXT), ("notes_text", "note", MAX_TEXT), ("extra_text", "own text", MAX_TEXT),
        ("reference", "reference", 255), ("contact_text", "contact", 255),
    ):
        if name in changes:
            setattr(doc, name, _clean(changes[name], what=what, limit=limit))
    if "contact_user_id" in changes:
        wanted = changes["contact_user_id"]
        if wanted is not None:
            from ..models.company import CompanyMembership

            member = (
                db.query(CompanyMembership)
                .filter(CompanyMembership.company_id == doc.company_id, CompanyMembership.user_id == wanted)
                .first()
            )
            if member is None:
                raise QuoteNotFound("user")
        doc.contact_user_id = wanted
    if "tax_override_code" in changes:
        code = _check_code(db, doc.company_id, changes["tax_override_code"])
        reason = _clean(changes.get("tax_override_reason"), what="reason", limit=MAX_REASON)
        if code and not reason:
            raise QuoteError(f"Say why the whole {noun(doc)} uses a different tax code. The reason is kept in the audit log.")
        doc.tax_override_code = code
        doc.tax_override_reason = reason if code else None
    refill = {k: body for k, body in untouched.items() if f"{k}_text" not in changes}
    if new_language:
        _fill_texts(db, doc, kinds=list(refill))
    elif refill:
        # The same text as before, with the new customer's names.
        values = text_values(db, doc)
        for kind, body in refill.items():
            setattr(doc, f"{kind}_text", fill_text(body, values) or None)
    propose_lines(db, company, doc, active_lines(db, doc))
    after = audit.snapshot(doc, HEADER_AUDITED)
    action = act(doc, "tax_override") if before.get("tax_override_code") != after.get("tax_override_code") else act(doc, "updated")
    audit.record(db, actor, doc, action, before, after, reason=doc.tax_override_reason if action == act(doc, "tax_override") else None, fields=HEADER_AUDITED)
    db.flush()
    return doc


def _group_of(db: Session, doc: Document, group_id) -> Optional[DocumentGroup]:
    if group_id is None:
        return None
    row = (
        db.query(DocumentGroup)
        .filter(DocumentGroup.id == group_id, DocumentGroup.document_id == doc.id, DocumentGroup.is_active.is_(True))
        .first()
    )
    if row is None:
        raise QuoteNotFound("group")
    return row


def line_of(db: Session, doc: Document, line_id) -> DocumentLine:
    row = (
        db.query(DocumentLine)
        .filter(DocumentLine.id == line_id, DocumentLine.document_id == doc.id, DocumentLine.is_active.is_(True))
        .first()
    )
    if row is None:
        raise QuoteNotFound("line")
    return row


def adjustment_of(db: Session, doc: Document, adjustment_id) -> DocumentAdjustment:
    row = (
        db.query(DocumentAdjustment)
        .filter(
            DocumentAdjustment.id == adjustment_id,
            DocumentAdjustment.document_id == doc.id,
            DocumentAdjustment.is_active.is_(True),
        )
        .first()
    )
    if row is None:
        raise QuoteNotFound("adjustment")
    return row


def _next_position(rows: Iterable) -> int:
    return max((r.position for r in rows), default=0) + POSITION_STEP


def _apply_line(db: Session, doc: Document, line: DocumentLine, changes: dict) -> None:
    if "name" in changes:
        name = _clean(changes["name"], what="name", limit=500)
        if not name:
            raise QuoteError("This line needs a name. Type what the customer is charged for.")
        line.name = name
    for name, what in (("description", "description"), ("serial_text", "serial text")):
        if name in changes:
            setattr(line, name, _clean(changes[name], what=what))
    for name in ("quantity", "period_value", "factor", "unit_price"):
        if name in changes and changes[name] is not None:
            setattr(line, name, quantize_qty(Decimal(changes[name])))
    if "period_unit" in changes and changes["period_unit"]:
        line.period_unit = changes["period_unit"]
    if "discount_mode" in changes or "discount_value" in changes:
        mode = changes.get("discount_mode", line.discount_mode)
        value = changes.get("discount_value", line.discount_value)
        if mode and value is not None and Decimal(value) != 0:
            line.discount_mode, line.discount_value = mode, quantize_qty(Decimal(value))
        else:
            line.discount_mode, line.discount_value = None, None
    if "group_id" in changes:
        group = _group_of(db, doc, changes["group_id"])
        line.group_id = group.id if group is not None else None
    if "position" in changes and changes["position"] is not None:
        line.position = int(changes["position"])
    if "tax_override_code" in changes:
        code = _check_code(db, doc.company_id, changes["tax_override_code"])
        reason = _clean(changes.get("tax_override_reason"), what="reason", limit=MAX_REASON)
        if code and code != line.tax_proposed_code and not reason:
            raise QuoteError(
                f"Say why “{line.name}” uses {code} instead of {line.tax_proposed_code or 'the proposed code'}. "
                "The reason is kept in the audit log."
            )
        line.tax_override_code = code if code != line.tax_proposed_code or reason else None
        line.tax_override_reason = reason if line.tax_override_code else None


def _check_priced(db: Session, doc: Document) -> None:
    """Run the engine once so a bad edit is refused with its sentence."""
    compute(db, doc)


def add_line(db: Session, membership, doc: Document, body: dict, *, actor: audit.Actor) -> DocumentLine:
    lines_editable(db, doc, group_id=body.get("group_id"))
    group = _group_of(db, doc, body.get("group_id"))
    line = DocumentLine(
        company_id=doc.company_id, document_id=doc.id, group_id=group.id if group else None,
        position=end_position(db, doc, group.id if group else None), name="", kind=body.get("kind") or "other",
        quantity=ONE, period_value=ONE, period_unit=body.get("period_unit") or "day", factor=ONE, unit_price=ZERO,
        tax_class=body.get("tax_class") or "standard",
    )
    db.add(line)
    _apply_line(db, doc, line, {k: v for k, v in body.items() if k in LINE_FIELDS} | {"name": body.get("name")})
    db.flush()
    propose_lines(db, membership.company, doc, [line])
    _check_priced(db, doc)
    audit.record(db, actor, line, act(doc, "line_added"), None, audit.snapshot(line, LINE_FIELDS), fields=LINE_FIELDS, company_id=doc.company_id)
    return line


def update_line(db: Session, membership, doc: Document, line: DocumentLine, changes: dict, *, actor: audit.Actor) -> DocumentLine:
    lines_editable(db, doc, group_id=line.group_id)
    if "group_id" in changes and changes["group_id"] != line.group_id:
        lines_editable(db, doc, group_id=changes["group_id"])
    before = audit.snapshot(line, LINE_FIELDS)
    _apply_line(db, doc, line, changes)
    db.flush()
    _check_priced(db, doc)
    after = audit.snapshot(line, LINE_FIELDS)
    action = act(doc, "tax_override") if before.get("tax_override_code") != after.get("tax_override_code") else act(doc, "line_updated")
    audit.record(db, actor, line, action, before, after, reason=line.tax_override_reason if action == act(doc, "tax_override") else None, fields=LINE_FIELDS)
    return line


def remove_line(db: Session, doc: Document, line: DocumentLine, *, actor: audit.Actor) -> None:
    lines_editable(db, doc, group_id=line.group_id)
    line.is_active = False
    db.flush()
    audit.record(db, actor, line, act(doc, "line_removed"), {"name": line.name}, None)


def update_group(db: Session, doc: Document, group_id, changes: dict, *, actor: audit.Actor) -> DocumentGroup:
    lines_editable(db, doc)
    group = _group_of(db, doc, group_id)
    before = {"title": group.title, "description": group.description, "position": group.position}
    if "title" in changes:
        group.title = _clean(changes["title"], what="group title", limit=255) or ""
    if "description" in changes:
        group.description = _clean(changes["description"], what="group description")
    if "position" in changes and changes["position"] is not None:
        group.position = int(changes["position"])
    db.flush()
    audit.record(db, actor, group, act(doc, "group_updated"), before, {"title": group.title, "description": group.description, "position": group.position})
    return group


def _apply_adjustment(db: Session, doc: Document, row: DocumentAdjustment, body: dict) -> None:
    if "label" in body:
        label = _clean(body["label"], what="label", limit=255)
        if not label:
            raise QuoteError("This discount or surcharge needs a label the customer can read.")
        row.label = label
    for name in ("type", "mode", "base"):
        if name in body and body[name]:
            setattr(row, name, body[name])
    if "value" in body and body["value"] is not None:
        row.value = quantize_qty(Decimal(body["value"]))
    if "kinds" in body:
        row.kinds = list(body["kinds"] or []) or None
    if "group_id" in body:
        group = _group_of(db, doc, body["group_id"])
        row.group_id = group.id if group else None


def add_adjustment(db: Session, doc: Document, body: dict, *, actor: audit.Actor) -> DocumentAdjustment:
    lines_editable(db, doc, group_id=body.get("group_id"))
    row = DocumentAdjustment(
        company_id=doc.company_id, document_id=doc.id, label="", type="discount", mode="percent", value=ZERO,
        base="subtotal", position=_next_position(active_adjustments(db, doc)),
    )
    db.add(row)
    _apply_adjustment(db, doc, row, body | {"label": body.get("label")})
    db.flush()
    _check_priced(db, doc)
    audit.record(db, actor, row, act(doc, "adjustment_added"), None, audit.snapshot(row, ADJUSTMENT_FIELDS), fields=ADJUSTMENT_FIELDS)
    return row


def update_adjustment(db: Session, doc: Document, row: DocumentAdjustment, body: dict, *, actor: audit.Actor) -> DocumentAdjustment:
    lines_editable(db, doc, group_id=row.group_id)
    if "group_id" in body and body["group_id"] != row.group_id:
        lines_editable(db, doc, group_id=body["group_id"])
    before = audit.snapshot(row, ADJUSTMENT_FIELDS)
    _apply_adjustment(db, doc, row, body)
    db.flush()
    _check_priced(db, doc)
    audit.record(db, actor, row, act(doc, "adjustment_updated"), before, audit.snapshot(row, ADJUSTMENT_FIELDS), fields=ADJUSTMENT_FIELDS)
    return row


def remove_adjustment(db: Session, doc: Document, row: DocumentAdjustment, *, actor: audit.Actor) -> None:
    lines_editable(db, doc, group_id=row.group_id)
    row.is_active = False
    db.flush()
    audit.record(db, actor, row, act(doc, "adjustment_removed"), {"label": row.label}, None)


# ─── Groups, removing and moving (Q2) ───────────────────────────────────────

#: Why a group cannot go somewhere, in the words the editor shows.
MAX_DEPTH = 2


def end_position(db: Session, doc: Document, group_id: Optional[uuid.UUID]) -> int:
    """After the last child — line OR group — of a container (Q2).

    "Add line" in a group puts the line under the group's last line or
    sub-group; at the bottom of the quote, after the last group. Before Q2
    a line went after the last LINE of its container, and with lines printed
    before groups an ungrouped line landed at the very top of the quote."""
    return _next_position(children_rows(tree(db, doc), group_id))


def children_rows(t: Tree, group_id: Optional[uuid.UUID]) -> list:
    return [row for _, row in children_of(t, group_id)]


def add_group(db: Session, doc: Document, body: dict, *, actor: audit.Actor) -> DocumentGroup:
    lines_editable(db, doc)
    parent = _group_of(db, doc, body.get("parent_id"))
    if parent is not None and parent.parent_id is not None:
        raise QuoteError(
            f"“{parent.title}” is already inside a group. Groups go two levels deep at most; "
            f"add the new group to a top-level group or to the {noun(doc)}."
        )
    group = DocumentGroup(
        company_id=doc.company_id, document_id=doc.id, parent_id=parent.id if parent else None,
        title=_clean(body.get("title"), what="group title", limit=255) or "",
        description=_clean(body.get("description"), what="group description"),
        position=end_position(db, doc, parent.id if parent else None),
    )
    db.add(group)
    db.flush()
    audit.record(
        db, actor, group, act(doc, "group_added"), None,
        {"title": group.title, "parent": parent.title if parent else None, "position": group.position},
    )
    return group


def _renumber(rows: list) -> None:
    for index, row in enumerate(rows):
        row.position = (index + 1) * POSITION_STEP


def group_contents(t: Tree, group_id: uuid.UUID) -> tuple[list[DocumentLine], list[DocumentGroup], list[DocumentAdjustment]]:
    """Everything inside a group, its sub-groups' contents included."""
    lines = list(t.lines_by_group.get(group_id, []))
    groups: list[DocumentGroup] = []
    adjustments = list(t.adjustments_by_group.get(group_id, []))
    for child in t.groups_by_parent.get(group_id, []):
        groups.append(child)
        more_lines, more_groups, more_adjustments = group_contents(t, child.id)
        lines += more_lines
        groups += more_groups
        adjustments += more_adjustments
    return lines, groups, adjustments


REMOVE_WITH_LINES = "with_lines"
REMOVE_KEEP_LINES = "keep_lines"


def remove_group(db: Session, doc: Document, group_id, mode: Optional[str], *, actor: audit.Actor) -> dict:
    """Remove a group, softly, in the caller's transaction (Q2).

    A group with nothing in it goes without a question. A group with lines
    or sub-groups needs `mode`: `with_lines` removes everything inside it;
    `keep_lines` moves its lines and sub-groups up one level, in their order,
    to where the group stood. The group's own discounts and surcharges belong
    to the group and go with it either way."""
    lines_editable(db, doc)
    group = _group_of(db, doc, group_id)
    t = tree(db, doc)
    lines, groups, adjustments = group_contents(t, group.id)
    own_adjustments = t.adjustments_by_group.get(group.id, [])
    if (lines or groups) and mode not in (REMOVE_WITH_LINES, REMOVE_KEEP_LINES):
        raise QuoteError(
            f"“{group.title or 'This group'}” has {len(lines)} line{'s' if len(lines) != 1 else ''} in it. "
            "Choose whether to delete the lines too or keep them."
        )
    if mode == REMOVE_KEEP_LINES and (lines or groups):
        siblings = children_rows(t, group.parent_id)
        at = siblings.index(group)
        moved = children_rows(t, group.id)
        for row in moved:
            if isinstance(row, DocumentLine):
                row.group_id = group.parent_id
            else:
                row.parent_id = group.parent_id
        _renumber(siblings[:at] + moved + siblings[at + 1:])
        removed_lines: list[DocumentLine] = []
        removed_adjustments = list(own_adjustments)
    else:
        for row in groups:
            row.is_active = False
        for row in lines:
            row.is_active = False
        removed_lines = lines
        removed_adjustments = adjustments
    for row in removed_adjustments:
        row.is_active = False
    group.is_active = False
    db.flush()
    _check_priced(db, doc)
    audit.record(
        db, actor, group, act(doc, "group_removed"),
        {"title": group.title, "lines": len(lines), "groups": len(groups)},
        {
            "mode": mode or "empty",
            "removed_lines": [l.name for l in removed_lines],
            "removed_adjustments": [a.label for a in removed_adjustments],
        },
    )
    return {"removed_lines": len(removed_lines)}


def move(
    db: Session, doc: Document, *, kind: str, item_id, to_group_id, index: int, actor: audit.Actor
) -> None:
    """Move one line or group to `index` among the children of `to_group_id`
    (None: the quote itself), counted without the item itself (Q2).

    One transaction, one audit entry. Positions are renumbered by the server
    in both containers, so they stay plain 10, 20, 30 … A group moves with
    everything inside it."""
    lines_editable(db, doc)
    if kind not in (LINE, GROUP):
        raise QuoteError("Choose a line or a group to move.")
    item = line_of(db, doc, item_id) if kind == LINE else _group_of(db, doc, item_id)
    target = _group_of(db, doc, to_group_id)
    t = tree(db, doc)
    if kind == GROUP:
        if target is not None:
            ancestors = []
            cursor = target
            while cursor is not None:
                ancestors.append(cursor.id)
                cursor = next((g for g in t.groups if g.id == cursor.parent_id), None)
            if item.id in ancestors:
                raise QuoteError(f"“{item.title}” cannot go inside itself or inside one of its own groups.")
            if t.groups_by_parent.get(item.id):
                raise QuoteError(
                    f"“{item.title}” has groups inside it, so it stays at the top level. Groups go two levels deep at most."
                )
            if target.parent_id is not None:
                raise QuoteError(
                    f"“{target.title}” is already inside a group, so no group can go into it. Groups go two levels deep at most."
                )
    source_id = item.group_id if kind == LINE else item.parent_id
    before = {"group": source_id, "position": item.position}
    source = [row for row in children_rows(t, source_id) if row is not item]
    if (target.id if target else None) == source_id:
        destination = source
    else:
        destination = [row for row in children_rows(t, target.id if target else None) if row is not item]
    index = max(0, min(int(index), len(destination)))
    destination.insert(index, item)
    if kind == LINE:
        item.group_id = target.id if target else None
    else:
        item.parent_id = target.id if target else None
    _renumber(destination)
    if destination is not source:
        _renumber(source)
    db.flush()
    _check_priced(db, doc)
    names = {g.id: g.title for g in t.groups}
    audit.record(
        db, actor, item, act(doc, "moved"),
        {"from": names.get(before["group"]) if before["group"] else None, "position": before["position"]},
        {"kind": kind, "name": item.name if kind == LINE else item.title,
         "to": target.title if target else None, "index": index, "position": item.position},
    )


# ─── Picking from the catalog, the crew roles and the locations (Q2) ────────

PICK_ITEM = "item"
PICK_LOCATION = "location"
MAX_PICKS = 50

#: What kind of line a location becomes. A location has no price in
#: FilmBill, so it arrives at 0 for somebody to type the price in.
_LOCATION_KIND = {"shoot": "space_rental", "hotel": "travel"}


def _location_use(location) -> str:
    uses = list(location.uses or [])
    for use in ("shoot", "hotel"):
        if use in uses:
            return use
    return uses[0] if uses else "other"


def _location_text(location) -> Optional[str]:
    parts = [location.street, " ".join(p for p in (location.zip, location.city) if p)]
    text = ", ".join(p for p in parts if p)
    return text or None


def _item_unit(db: Session, item) -> str:
    from ..models.catalog import Unit

    if item.unit_id is not None:
        unit = db.query(Unit).filter(Unit.id == item.unit_id).first()
        if unit is not None and unit.period_unit:
            return unit.period_unit
    return "day"


def pick_options(db: Session, membership, doc: Document, q: Optional[str], *, limit: int = 30) -> list[dict]:
    """What "Add from catalog" offers: catalog items (equipment, spaces,
    services and the crew roles, which are the catalog's labor items, with
    their rates) and locations, by name in either language or by SKU.

    Names are shown in the quote's language, falling back to the other."""
    from ..models.catalog import Item
    from ..models.location import Location
    from . import item_names

    text = (q or "").strip()
    items = scoped(db.query(Item), membership).filter(Item.is_active.is_(True))
    if text:
        like = f"%{text}%"
        items = items.filter(or_(Item.name_en.ilike(like), Item.name_de.ilike(like), Item.sku.ilike(like)))
    out: list[dict] = []
    for item in items.order_by(Item.name_en, Item.id).limit(limit).all():
        unit = _item_unit(db, item)
        price = budget_service.rate_for(db, item, rate_type=budget_service.RATE_BILL, period_unit=unit)
        out.append(
            {
                "source": PICK_ITEM, "id": item.id, "name": item_names.item_name(item, doc.language),
                "kind": item.kind, "period_unit": unit, "unit_price": _s(price) if price is not None else None,
                "has_factor": item.rental_factor_group_id is not None, "sku": item.sku,
                "note": None if price is not None else "No price in the catalog. Type it on the quote.",
            }
        )
    locations = scoped(db.query(Location), membership).filter(Location.is_active.is_(True))
    if text:
        locations = locations.filter(Location.name.ilike(f"%{text}%"))
    for location in locations.order_by(Location.name, Location.id).limit(limit).all():
        use = _location_use(location)
        out.append(
            {
                "source": PICK_LOCATION, "id": location.id, "name": location.name,
                "kind": _LOCATION_KIND.get(use, "other"), "period_unit": "night" if use == "hotel" else "day",
                "unit_price": None, "has_factor": False, "sku": None,
                "note": "Locations have no price in FilmBill. Type it on the quote.",
            }
        )
    return out


def _picked_line(db: Session, membership, doc: Document, pick: dict, days: Decimal) -> dict:
    """The line a pick becomes: copied now, independent from then on."""
    from ..billing.catalog import FactorError, explain_factor
    from ..models.catalog import Item
    from ..models.location import Location
    from . import item_names

    if pick["source"] == PICK_ITEM:
        item = scoped(db.query(Item), membership).filter(Item.id == pick["id"], Item.is_active.is_(True)).first()
        if item is None:
            raise QuoteNotFound("item")
        unit = _item_unit(db, item)
        period = days if unit not in ("flat", "piece") else ONE
        price = budget_service.rate_for(db, item, rate_type=budget_service.RATE_BILL, period_unit=unit)
        discount = None
        if item.rental_factor_group_id is not None and period == period.to_integral_value() and period >= 1:
            # The same lookup the budget uses for a catalog factor (D71). The
            # table says how many days are BILLED (SCOPE §4.3: "5 days billed
            # as 2.8"), so the quote shows what that is: a discount in percent.
            # There is no Factor column on a quote any more (D241).
            try:
                billed, _, _ = explain_factor(budget_service.factor_table(db, item), int(period))
                percent = quantize_qty((ONE - billed / period) * 100)
                discount = percent if percent > 0 else None
            except FactorError:
                discount = None
        return {
            "item_id": item.id,
            "name": item_names.item_name(item, doc.language)[:500],
            "description": item.description_customer, "kind": item.kind or "other",
            "quantity": ONE, "period_value": period, "period_unit": unit, "factor": ONE,
            "discount_value": discount,
            "unit_price": price if price is not None else ZERO,
            "tax_class": item.default_tax_class or "standard",
        }
    if pick["source"] == PICK_LOCATION:
        location = scoped(db.query(Location), membership).filter(
            Location.id == pick["id"], Location.is_active.is_(True)
        ).first()
        if location is None:
            raise QuoteNotFound("location")
        use = _location_use(location)
        return {
            "name": location.name[:500], "description": _location_text(location),
            "kind": _LOCATION_KIND.get(use, "other"), "quantity": ONE, "period_value": days,
            "period_unit": "night" if use == "hotel" else "day", "factor": ONE, "unit_price": ZERO,
            "tax_class": "standard",
        }
    raise QuoteError("Pick something from the catalog or the locations.")


def add_picked(
    db: Session, membership, doc: Document, *, group_id, picks: list[dict], days: Optional[Decimal], actor: audit.Actor
) -> list[DocumentLine]:
    """Copy each pick into a line at the end of the group, in the order
    picked. A later catalog change moves no quote: name and price are copies.
    A catalog item's line only remembers which item it came from, so that
    Finance can count it under that item's category."""
    lines_editable(db, doc, group_id=group_id)
    if not picks:
        raise QuoteError("Pick at least one thing to add.")
    if len(picks) > MAX_PICKS:
        raise QuoteError(f"Add at most {MAX_PICKS} lines at once.")
    days = quantize_qty(Decimal(days)) if days is not None else ONE
    if days <= 0:
        raise QuoteError("The number of days must be more than zero.")
    group = _group_of(db, doc, group_id)
    group_key = group.id if group else None
    position = end_position(db, doc, group_key)
    lines: list[DocumentLine] = []
    for pick in picks:
        values = _picked_line(db, membership, doc, pick, days)
        line = DocumentLine(
            company_id=doc.company_id, document_id=doc.id, group_id=group_key, position=position,
            item_id=values.get("item_id"),
            name=values["name"] or "—", description=values["description"], kind=values["kind"],
            quantity=quantize_qty(values["quantity"]), period_value=quantize_qty(values["period_value"]),
            period_unit=values["period_unit"], factor=quantize_qty(values["factor"]),
            unit_price=quantize_qty(values["unit_price"]), tax_class=values["tax_class"],
            discount_mode="percent" if values.get("discount_value") is not None else None,
            discount_value=values.get("discount_value"),
        )
        position += POSITION_STEP
        db.add(line)
        lines.append(line)
    db.flush()
    propose_lines(db, membership.company, doc, lines)
    _check_priced(db, doc)
    for line, pick in zip(lines, picks):
        audit.record(
            db, actor, line, act(doc, "line_added"), None,
            audit.snapshot(line, LINE_FIELDS) | {"picked_from": pick["source"]}, company_id=doc.company_id,
        )
    return lines


# ─── A budget from a quote (Q2 Part 5) ──────────────────────────────────────

#: What every budget line made from a quote says in its notes: its cost was
#: not planned. FilmBill has no "cost not planned yet" state on a budget line
#: (there is no open-positions feature), so the cost stays 0.00 and the line
#: says so in words rather than looking like a free line.
COST_NOT_PLANNED = "Cost not planned yet."
UNGROUPED_SECTION = "Lines without a group"


@localised
def budget_from_quote_refusal(db: Session, membership, doc: Document) -> Optional[str]:
    """Why "Create budget from this quote" is off, or None when it is on."""
    if not membership.can("budgets.edit"):
        return "Making a budget needs the budget editing permission. Ask an owner or admin."
    if doc.source_budget_id is not None:
        return "This quote was made from a budget, so it already has one."
    if doc.linked_budget_id is not None:
        return "A budget was already made from this quote."
    if doc.withdrawn_at is not None:
        return "This quote was withdrawn. Make a new quote instead."
    if doc.project_id is None:
        return "This quote has no project. Choose a project in the details first; the budget is made in it."
    existing = (
        db.query(Budget)
        .filter(Budget.company_id == doc.company_id, Budget.project_id == doc.project_id, Budget.is_active.is_(True))
        .count()
    )
    if existing:
        return "This project already has a budget."
    return None


def create_budget_from_quote(db: Session, membership, doc: Document, *, actor: audit.Actor) -> Budget:
    """A one-way copy of the quote's price side into a new budget.

    Groups become sections, lines become budget lines with the price side
    filled (name, amount, days, unit, factor, price, discount, tax code),
    adjustments become the budget's adjustments. **The cost side stays
    empty**: 0.00, and the line says "Cost not planned yet." Nothing is
    copied back, ever; the quote keeps its number, its PDF and its lines."""
    from ..models.project import BudgetAdjustment
    from ..core.rounding import quantize_amount

    refusal = budget_from_quote_refusal(db, membership, doc)
    if refusal is not None:
        raise QuoteConflict(refusal)
    computed = compute(db, doc)
    t = tree(db, doc)
    project_row = db.get(Project, doc.project_id)
    number = doc.number or "draft"
    budget_row = Budget(
        company_id=doc.company_id, project_id=doc.project_id,
        name=(f"From quote {number}" if doc.number else f"From the draft quote {doc.title or ''}".strip())[:255],
        currency=doc.currency, notes=f"Made from quote {number} ({doc.title or project_row.name}). The cost side is not planned yet.",
        is_primary=False, is_active=True,
    )
    db.add(budget_row)
    db.flush()
    budget_service.set_primary(db, membership, budget_row)

    def add_section(name: str, parent_id, position: int) -> BudgetSection:
        section = BudgetSection(
            company_id=doc.company_id, budget_id=budget_row.id, name=(name or "—")[:255], parent_id=parent_id,
            position=position, is_active=True,
        )
        db.add(section)
        db.flush()
        return section

    def add_line(line: DocumentLine, section_id, position: int) -> None:
        notes = COST_NOT_PLANNED + (f"\n{line.description}" if line.description else "")
        db.add(
            BudgetLine(
                company_id=doc.company_id, section_id=section_id, position=position, description=line.name[:500],
                kind=line.kind or "other", quantity=line.quantity, period_value=line.period_value,
                period_unit=line.period_unit, factor=line.factor, factor_source="manual",
                unit_price=quantize_amount(line.unit_price), unit_cost=ZERO,
                discount_mode=line.discount_mode, discount_value=line.discount_value,
                tax_ref=effective_code(doc, line) or "", tags=[], allow_negative=False, notes=notes, is_active=True,
            )
        )

    def add_adjustments(rows: list[DocumentAdjustment], section_id) -> None:
        for index, row in enumerate(rows):
            db.add(
                BudgetAdjustment(
                    company_id=doc.company_id, budget_id=budget_row.id, section_id=section_id,
                    position=(index + 1) * POSITION_STEP, label=row.label, type=row.type, mode=row.mode,
                    value=row.value, base=row.base, kinds=list(row.kinds or []), role=row.role, is_active=True,
                )
            )

    def copy_group(group: DocumentGroup, parent_id, position: int) -> None:
        section = add_section(group.title, parent_id, position)
        for index, (kind, row) in enumerate(children_of(t, group.id)):
            if kind == LINE:
                add_line(row, section.id, (index + 1) * POSITION_STEP)
            else:
                copy_group(row, section.id, (index + 1) * POSITION_STEP)
        add_adjustments(t.adjustments_by_group.get(group.id, []), section.id)

    top = children_of(t, None)
    loose = [row for kind, row in top if kind == LINE]
    if loose:
        # A budget has no lines outside a section; the quote's ungrouped
        # lines get one section of their own, which adds nothing to a total.
        section = add_section(UNGROUPED_SECTION, None, 0)
        for index, line in enumerate(loose):
            add_line(line, section.id, (index + 1) * POSITION_STEP)
    for index, (kind, row) in enumerate(top):
        if kind == GROUP:
            copy_group(row, None, (index + 1) * POSITION_STEP)
    add_adjustments(t.adjustments_by_group.get(None, []), None)
    db.flush()
    doc.linked_budget_id = budget_row.id
    db.flush()
    audit.record(
        db, actor, budget_row, budget_service.BUDGET_CREATED, None,
        audit.snapshot(budget_row, budget_service.BUDGET_AUDITED),
        reason=f"Made from quote {number}", fields=budget_service.BUDGET_AUDITED,
    )
    audit.record(
        db, actor, doc, "quote.budget_created", None,
        {"budget": budget_row.name, "quote_net": computed.totals["net"] if computed.totals else None},
    )
    return budget_row


def linked_budget_info(db: Session, doc: Document) -> Optional[dict]:
    """The budget made from this quote, its quote total now, and a sentence
    when the two differ. Information, never a block."""
    if doc.linked_budget_id is None:
        return None
    row = db.get(Budget, doc.linked_budget_id)
    if row is None or row.company_id != doc.company_id:
        return None
    net = budget_quote_net(db, row)
    quote_net = (doc.totals or {}).get("net") if doc.status != "draft" else None
    if quote_net is None:
        try:
            quote_net = compute(db, doc).totals["net"]
        except QuoteError:
            quote_net = None
    note = None
    if quote_net is not None and Decimal(quote_net) != net:
        note = (
            f"The budget now totals {quote_labels.fmt_money(net, doc.currency, 'en')}; "
            f"this quote says {quote_labels.fmt_money(Decimal(quote_net), doc.currency, 'en')}."
        )
    return {"id": row.id, "name": row.name, "net": _s(net), "note": note, "project_id": row.project_id}


# ─── Refresh from the budget ────────────────────────────────────────────────


def refresh_check(db: Session, membership, doc: Document) -> dict:
    """What a refresh would throw away: the edits made since the copy."""
    editable(doc)
    source = budget(db, membership, doc.source_budget_id) if doc.source_budget_id else None
    if source is None:
        raise QuoteError("This quote was not made from a budget, so there is nothing to refresh from.")
    lines = db.query(DocumentLine).filter(DocumentLine.document_id == doc.id).all()
    added = [l.name for l in lines if l.is_active and l.source_line_id is None]
    removed = [l.name for l in lines if not l.is_active and l.source_line_id is not None]
    overridden = [l.name for l in lines if l.is_active and l.tax_override_code]
    edited = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.company_id == doc.company_id,
            AuditEvent.action.in_(("quote.line_updated", "quote.group_updated", "quote.adjustment_updated", "quote.adjustment_added", "quote.adjustment_removed")),
            AuditEvent.entity_id.in_([l.id for l in lines] + [g.id for g in db.query(DocumentGroup).filter(DocumentGroup.document_id == doc.id)] + [a.id for a in db.query(DocumentAdjustment).filter(DocumentAdjustment.document_id == doc.id)]),
        )
        .count()
    )
    return {
        "budget_name": source.name,
        "budget_net": format(budget_quote_net(db, source), "f"),
        "added_lines": added,
        "removed_lines": removed,
        "tax_overrides": overridden,
        "edits": edited,
    }


def refresh_from_budget(db: Session, membership, doc: Document, *, actor: audit.Actor) -> Document:
    check = refresh_check(db, membership, doc)
    source = budget(db, membership, doc.source_budget_id)
    for model in (DocumentLine, DocumentAdjustment, DocumentGroup):
        db.query(model).filter(model.document_id == doc.id, model.is_active.is_(True)).update(
            {model.is_active: False}, synchronize_session=False
        )
    db.flush()
    copy_from_budget(db, doc, source)
    doc.budget_net_at_copy = budget_quote_net(db, source)
    propose_lines(db, membership.company, doc, active_lines(db, doc))
    audit.record(db, actor, doc, "quote.refreshed_from_budget", None, {"budget": source.name, "lost": check})
    return doc


# ─── Snapshot and rendering ─────────────────────────────────────────────────


def company_block(db: Session, company: Company) -> dict:
    bank = (
        db.query(CompanyBankAccount)
        .filter(CompanyBankAccount.company_id == company.id)
        .order_by(CompanyBankAccount.is_default.desc(), CompanyBankAccount.created_at)
        .first()
    )
    return {
        "name": company.legal_name,
        "legal_form": company.legal_form,
        "street": company.address_street,
        "zip": company.address_zip,
        "city": company.address_city,
        "country": company.address_country,
        "email": company.email,
        "phone": company.phone,
        "website": company.website,
        "vat_id": company.vat_id,
        "tax_number": company.tax_number,
        "register_number": company.register_number,
        "register_court": company.register_court,
        "managing_directors": company.managing_directors,
        "bank": (
            {"bank_name": bank.bank_name, "iban": bank.iban, "bic": bank.bic} if bank is not None else None
        ),
    }


#: Company fields the footer and letterhead print, and the sentence naming each.
FOOTER_FIELDS = (
    ("street", "address"), ("city", "city"), ("vat_id", "VAT ID"), ("register_number", "company register number"),
    ("register_court", "register court"), ("managing_directors", "managing directors"), ("bank", "bank account"),
)


def missing_company_fields(block: dict) -> list[str]:
    return [label for key, label in FOOTER_FIELDS if not block.get(key)]


def legal_notes(tables: TaxTables, totals: dict, language: str) -> list[str]:
    notes = []
    for row in totals.get("vat") or []:
        code = tables.codes.get(row["code"])
        if code is None:
            continue
        note = (code.legal_notes or {}).get(language)
        if note and code.category != "S" and note not in notes:
            notes.append(note)
    return notes


def print_data(
    db: Session,
    doc: Document,
    *,
    draft: bool,
    number: Optional[str] = None,
    document_date: Optional[date] = None,
    computed: Optional[Computed] = None,
    recipient: Optional[dict] = None,
) -> dict:
    """Everything the PDF prints, as plain data. Stored as the snapshot at
    finalize. Price side only: no cost, no margin, by construction.

    `recipient` is the customer as finalize is about to freeze them; the
    finalize dialog passes today's, the stored draft's is used otherwise."""
    company = db.get(Company, doc.company_id)
    project_row = db.get(Project, doc.project_id) if doc.project_id else None
    tables = tax_tables(db, doc.company_id)
    computed = computed or compute(db, doc, tables=tables)
    recipient = recipient if recipient is not None else (doc.recipient or {})
    data = {
        "schema": 1,
        "type": doc.type,
        "language": doc.language,
        "currency": doc.currency,
        "draft": draft,
        "number": None if draft else (number or doc.number),
        "version": doc.version,
        "title": doc.title or (project_row.name if project_row else ""),
        "document_date": (document_date or doc.document_date or date.today()).isoformat(),
        "valid_until": doc.valid_until.isoformat() if doc.valid_until and doc.type == QUOTE else None,
        "due_date": doc.due_date.isoformat() if doc.due_date else None,
        "service_period": (
            [doc.service_period_start.isoformat(), (doc.service_period_end or doc.service_period_start).isoformat()]
            if doc.service_period_start
            else None
        ),
        "customer_no": recipient.get("customer_no"),
        "project": project_row.name if project_row else None,
        "reference": doc.reference,
        "contact": contact_name(db, doc),
        "recipient": {
            "name": recipient.get("name"),
            "lines": recipient.get("lines") or [],
            "vat_id": recipient.get("vat_id"),
            "vat_verified": bool(recipient.get("vat_verified")),
            "business_status": recipient.get("business_status"),
            "tax_country": recipient.get("tax_country"),
        },
        "company": company_block(db, company),
        "intro_text": doc.intro_text,
        "closing_text": doc.closing_text,
        "notes_text": doc.notes_text,
        "extra_text": doc.extra_text,
        # One string, as Q1 snapshots have it, so a stored Q1 snapshot and a
        # Q2 one print through the same template.
        "payment_terms": payment_terms_printed(doc.payment_terms_choice, doc.payment_terms_text, doc.language),
        "view_mode": doc.view_mode,
        # Only when compact: a letter head prints as it always has.
        **({"head_style": "compact"} if doc.head_style == "compact" else {}),
        "rows": computed.rows,
        "totals": {k: v for k, v in (computed.totals or {}).items() if k != "net_by_tax_ref"},
        "legal_notes": legal_notes(tables, computed.totals or {}, doc.language),
        "tax": {
            "override_code": doc.tax_override_code,
            "override_reason": doc.tax_override_reason,
        },
    }
    fill_placeholders(data, text_values(db, doc, project_row, recipient=recipient))
    # The payment QR (EPC/GiroCode): the text a banking app reads, snapshotted with the invoice so the
    # stored PDF and a later re-render agree. Only on a numbered invoice, in euro, with a valid IBAN.
    data["payment_qr"] = None
    bank = (data["company"] or {}).get("bank") or {}
    if doc.type == INVOICE and data["number"]:
        data["payment_qr"] = epc_payload(
            name=company.legal_name,
            iban=bank.get("iban"),
            bic=bank.get("bic"),
            amount=Decimal((data["totals"] or {}).get("gross") or "0"),
            currency=doc.currency,
            remittance=quote_labels.label("epc_remittance", doc.language, number=data["number"]),
        )
    # I1: what an invoice came from and what a credit note corrects, as the
    # source stood when this one was finalized (the snapshot keeps it).
    source = db.get(Document, doc.source_document_id) if doc.source_document_id else None
    if source is not None and source.company_id == doc.company_id and doc.type in (INVOICE, CREDIT_NOTE):
        data["corrects" if doc.type == CREDIT_NOTE else "quote_ref"] = {
            "number": source.number,
            "date": source.document_date.isoformat() if source.document_date else None,
            "reason": doc.credit_reason if doc.type == CREDIT_NOTE else None,
        }
    if doc.type in (INVOICE, CREDIT_NOTE) and not draft:
        from . import einvoice_service

        data["einvoice"] = einvoice_service.block(db, doc, data, computed, tables, recipient)
    return data


def print_values(data: dict) -> dict[str, str]:
    """The placeholders only the printed document can fill."""
    totals = data.get("totals") or {}
    currency, language = data.get("currency") or "EUR", data.get("language")
    money = lambda value: quote_labels.fmt_money(value, currency, language)  # noqa: E731
    period = [quote_labels.fmt_date(day, language) for day in (data.get("service_period") or [])[:2] if day]
    values = {
        "document_date": quote_labels.fmt_date(data.get("document_date"), language),
        "reference": data.get("reference") or "",
        "service_period": " – ".join(dict.fromkeys(period)),
        "due_date": quote_labels.fmt_date(data.get("due_date"), language),
    }
    if totals.get("net") is not None and totals.get("gross") is not None:
        values["total_net"] = money(totals["net"])
        values["total_gross"] = money(totals["gross"])
        values["total_vat"] = money(Decimal(str(totals["gross"])) - Decimal(str(totals["net"])))
    # A draft has no number yet: it stays in braces until there is one.
    if data.get("number"):
        values["number"] = data["number"]
    return values


def fill_placeholders(data: dict, values: dict[str, str]) -> None:
    """Fill what is still in braces in the printed texts, whether it came with
    a saved text or was typed into the box."""
    values = {**values, **print_values(data)}
    for key in (*(f"{kind}_text" for kind in DOCUMENT_TEXT_KINDS), "payment_terms"):
        if data.get(key):
            data[key] = fill_text(data[key], values, tuple(values))


def _theme(db: Session, company_id) -> dict:
    return design.theme_content(design.default_theme_row(db, company_id))


def _assets(db: Session, company_id, layout: Optional[dict] = None) -> QuoteAssets:
    logo = design._branding_logo(db, company_id)
    return QuoteAssets(
        logo_data_uri=logo.data_uri if logo is not None else None,
        layout_images=design.letter_images(db, company_id, layout),
    )


def render_with_snapshot(
    db: Session, company_id, data: dict, snapshot: Optional[dict] = None
) -> tuple[design_engine.Rendered, Optional[dict]]:
    """The page, and what to store about the layout it was printed with.

    With a `snapshot` (a finalized version's `layout_snapshot`) the page is
    printed in exactly that layout and theme, so the screen preview of a
    finalized document is the layout its PDF was made with and not today's.
    A version from before letter mode has none and is printed in the
    default. Without one, the company's layout for this type and language."""
    try:
        if snapshot:
            choice = design.LetterChoice(
                layout=snapshot["layout"], theme=snapshot["theme"], source=snapshot.get("source") or "default",
                layout_id=snapshot.get("layout_id"), layout_version=snapshot.get("layout_version"),
            )
        else:
            choice = design.letter_choice(db, company_id, data.get("type") or QUOTE, data.get("language"))
        rendered = render_quote(data, choice.theme, bundled_fonts(), _assets(db, company_id, choice.layout), layout=choice.layout)
    except design_engine.LayoutRefused as error:
        raise QuoteError(f"The layout cannot print this document. {' '.join(error.problems)}") from error
    except design.DesignError as error:
        raise QuoteError(str(error)) from error
    return rendered, choice.snapshot()


def render_data(db: Session, company_id, data: dict, snapshot: Optional[dict] = None) -> design_engine.Rendered:
    return render_with_snapshot(db, company_id, data, snapshot)[0]


def render_version(db: Session, company_id, version: DocumentVersion) -> design_engine.Rendered:
    """A finalized version's page for the screen: in the layout its PDF was
    made with. A version from before letter mode has no stored layout and was
    printed in the default, so that is what it is shown in, whatever the
    company has assigned since."""
    snapshot = version.layout_snapshot
    if not snapshot:
        data = version.snapshot or {}
        snapshot = design.LetterChoice(
            layout=design_engine_letter.default_layout(data.get("type") or QUOTE),
            theme=design.theme_content(design.default_theme_row(db, company_id)),
            source="default",
        ).snapshot()
    return render_data(db, company_id, version.snapshot, snapshot)


def render_draft(db: Session, doc: Document) -> tuple[design_engine.Rendered, Computed]:
    computed = compute(db, doc)
    data = print_data(db, doc, draft=True, computed=computed)
    return render_data(db, doc.company_id, data), computed


# ─── Finalize ───────────────────────────────────────────────────────────────


def _lock(db: Session, doc: Document) -> Document:
    """The row, locked until commit and read again after the wait.

    The request already loaded this row; without `populate_existing` the
    session hands back that copy, and a second click that waited on the lock
    would still see the old state and crash on a unique constraint instead
    of being told what happened."""
    return (
        db.query(Document)
        .filter(Document.id == doc.id, Document.company_id == doc.company_id)
        .with_for_update()
        .populate_existing()
        .one()
    )


@dataclass
class Check:
    code: str
    message: str
    blocking: bool = False


def finalize_check(db: Session, membership, doc: Document, document_date: Optional[date]) -> dict:
    """The finalize dialog's contents: the number it would get, and the
    checklist. Reads; takes no number."""
    editable(doc)
    company = membership.company
    when = document_date or numbering.document_date_in_company_timezone(company)
    checks: list[Check] = []
    computed = compute(db, doc)
    for problem in computed.problems:
        checks.append(Check("tax_problem", problem, blocking=True))
    if not active_lines(db, doc):
        checks.append(Check("no_lines", f"This {noun(doc)} has no lines. Add at least one.", blocking=True))

    number = doc.number
    out_of_order = None
    if doc.number is None:
        series = numbering.active_series(db, company_id=company.id, document_type=doc.type)
        if series is None:
            checks.append(Check("no_series", f"Your company has no active number series for {noun(doc)}s. Add one in Settings → Company → Number series.", blocking=True))
        else:
            plan = numbering.plan_number(db, series, when)
            number = plan.number
            for warning in plan.warnings:
                if warning.code == numbering.OUT_OF_ORDER:
                    out_of_order = {
                        "message": warning.message,
                        "latest_number": warning.latest_number,
                        "latest_date": warning.latest_document_date.isoformat() if warning.latest_document_date else None,
                    }

    # Refresh the customer: the snapshot the quote will carry is today's.
    party_row = db.get(Party, doc.party_id)
    recipient = (
        resolve_recipient(db, company, party_row) if party_row and doc.type != CREDIT_NOTE else (doc.recipient or {})
    )
    if not recipient.get("has_address"):
        checks.append(Check("customer_address_missing", f"The customer has no billing address. Add one on the customer, or the {noun(doc)} goes out without it."))
    # Asked of the tax engine with the customer as of now: it warns about an
    # unverified VAT ID only where one would change the tax (D49).
    for code, text in _proposals(db, company, recipient, doc.language, active_lines(db, doc))[1]:
        checks.append(Check("vat_id_not_verified" if code == "buyer_vat_id_not_verified" else f"tax_{code}", text))
    missing = missing_company_fields(company_block(db, company))
    if missing:
        checks.append(Check("company_footer_incomplete", f"Your company's details are missing: {', '.join(missing)}. Add them in Settings → Company; the {noun(doc)} prints without them."))
    if doc.type != CREDIT_NOTE and payment_terms_printed(doc.payment_terms_choice, doc.payment_terms_text, doc.language) is None:
        checks.append(Check("no_payment_terms", f"No payment terms on this {noun(doc)}."))
    lines = active_lines(db, doc)
    overrides = [l.name for l in lines if l.tax_override_code]
    if doc.tax_override_code or overrides:
        names = ", ".join(overrides) if overrides else "every line"
        checks.append(Check("tax_overrides", f"This {noun(doc)} uses a tax code other than the proposed one on: {names}."))
    if doc.source_budget_id and doc.type == QUOTE:
        source = db.get(Budget, doc.source_budget_id)
        if source is not None and doc.budget_net_at_copy is not None:
            now = budget_quote_net(db, source)
            if now != doc.budget_net_at_copy:
                quote_net = Decimal(computed.totals["net"])
                checks.append(
                    Check(
                        "budget_changed",
                        f"The budget changed since the quote was made. The budget total is now "
                        f"{quote_labels.fmt_money(now, doc.currency, 'en')}, the quote "
                        f"{quote_labels.fmt_money(quote_net, doc.currency, 'en')}.",
                    )
                )
    for warning in computed.warnings:
        checks.append(Check("calc_warning", warning))
    return {
        "number": number,
        "document_date": when.isoformat(),
        "valid_until": doc.valid_until.isoformat() if doc.valid_until else None,
        "out_of_order": out_of_order,
        "checks": [{"code": c.code, "message": c.message, "blocking": c.blocking} for c in checks],
        "totals": computed.totals,
    }


def finalize(
    db: Session,
    membership,
    doc: Document,
    *,
    document_date: Optional[date],
    valid_until: Optional[date],
    confirm_out_of_order: bool,
    actor: audit.Actor,
) -> Document:
    """Number, render, store, snapshot — one transaction, no commit here."""
    locked = _lock(db, doc)
    editable(locked)
    company = membership.company
    when = document_date or numbering.document_date_in_company_timezone(company)
    if locked.type == QUOTE and valid_until is not None:
        locked.valid_until = valid_until
    if locked.type == QUOTE and locked.valid_until is not None and locked.valid_until < when:
        raise QuoteError("The quote would be valid until a date before its own date. Choose a later valid-until date.")
    check = finalize_check(db, membership, locked, when)
    blocking = [c["message"] for c in check["checks"] if c["blocking"]]
    if blocking:
        raise QuoteError(" ".join(blocking))
    if check["out_of_order"] and not confirm_out_of_order:
        raise QuoteConflict(
            check["out_of_order"]["message"]
            + f" Confirm that this {noun(locked)} is meant to be dated earlier, then finalize again."
        )

    # The customer as of now, frozen with the quote.
    party_row = db.get(Party, locked.party_id)
    if party_row is not None and locked.type != CREDIT_NOTE:
        # A credit note keeps the recipient the invoice printed (I1).
        locked.recipient = resolve_recipient(db, company, party_row)
        propose_lines(db, company, locked, active_lines(db, locked))

    if locked.number is None:
        plan = numbering.allocate_number(
            db, company_id=company.id, document_type=locked.type, document_date=when,
            entity_type="documents", entity_id=locked.id, actor=actor,
        )
        series = numbering.active_series(db, company_id=company.id, document_type=locked.type)
        locked.number = plan.number
        locked.series_id = series.id if series is not None else None
        if check["out_of_order"]:
            audit.record(
                db, actor, locked, act(locked, "backdated_confirmed"), None,
                {"document_date": when, "number": plan.number, "latest_number": check["out_of_order"]["latest_number"]},
                reason=check["out_of_order"]["message"],
            )
    locked.document_date = when
    computed = compute(db, locked)
    data = print_data(db, locked, draft=False, number=locked.number, document_date=when, computed=computed)
    rendered, layout_snapshot = render_with_snapshot(db, locked.company_id, data)
    e_invoice = None
    if locked.type in (INVOICE, CREDIT_NOTE):
        # E-invoice: a PDF/A-3 with the structured data inside (and XRechnung
        # beside it for customers that need it).
        from . import einvoice_service

        e_invoice = einvoice_service.render(rendered, data)
        pdf = e_invoice.pdf
    else:
        pdf = pdf_from_rendered(rendered)
    digest = hashlib.sha256(pdf).hexdigest()
    folder = {QUOTE: "quotes", INVOICE: "invoices", CREDIT_NOTE: "credit-notes"}[locked.type]
    stem = f"documents/{locked.company_id}/{folder}/{locked.chain_id}/v{locked.version}-{digest[:16]}"
    key = f"{stem}.pdf"
    s3_service.put_object(key, pdf, content_type="application/pdf")
    version_row = DocumentVersion(
        company_id=locked.company_id, document_id=locked.id, version=locked.version, number=locked.number,
        snapshot=data, pdf_key=key, pdf_sha256=digest, pdf_bytes=len(pdf), created_by=actor.user_id,
        layout_snapshot=layout_snapshot,
    )
    if e_invoice is not None:
        version_row.pdf_conformance = e_invoice.conformance
        version_row.einvoice_note = e_invoice.note
        if e_invoice.xml is not None:
            version_row.einvoice_profile = "en16931"
            version_row.einvoice_xml_key = f"{stem}-factur-x.xml"
            version_row.einvoice_xml_sha256 = hashlib.sha256(e_invoice.xml).hexdigest()
            s3_service.put_object(version_row.einvoice_xml_key, e_invoice.xml, content_type="application/xml")
        if e_invoice.xrechnung is not None:
            version_row.xrechnung_key = f"{stem}-xrechnung.xml"
            version_row.xrechnung_sha256 = hashlib.sha256(e_invoice.xrechnung).hexdigest()
            s3_service.put_object(version_row.xrechnung_key, e_invoice.xrechnung, content_type="application/xml")
    db.add(version_row)
    locked.totals = computed.totals
    locked.status = "finalized"
    locked.finalized_at = datetime.now(timezone.utc)
    locked.finalized_by = actor.user_id
    for earlier in chain(db, locked):
        if earlier.version < locked.version and earlier.superseded_at is None:
            earlier.superseded_at = locked.finalized_at
    db.flush()
    audit.record(
        db, actor, locked, act(locked, "finalized"), {"status": "draft"},
        {"status": "finalized", "number": locked.number, "version": locked.version, "sha256": digest, "net": computed.totals["net"], "gross": computed.totals["gross"]}
        | (
            {
                "pdf": e_invoice.conformance,
                "e_invoice": "factur-x (EN 16931)" if e_invoice.xml is not None else "none",
                "xrechnung": e_invoice.xrechnung is not None,
            }
            if e_invoice is not None
            else {}
        ),
    )
    return locked


# ─── Outputs and decisions ──────────────────────────────────────────────────


def stored_version(db: Session, doc: Document) -> DocumentVersion:
    row = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).first()
    if row is None:
        raise QuoteConflict(f"This {noun(doc)} is a draft and has no stored PDF yet. Download the draft PDF, or finalize it.")
    return row


class StoredPdfMismatch(RuntimeError):
    """The stored bytes no longer match the hash written at finalize."""


def stored_pdf(db: Session, doc: Document, *, actor: audit.Actor, log_download: bool = True) -> tuple[bytes, DocumentVersion]:
    """The PDF stored at finalize — never a new render — and a dispatch row.
    The review window looks at the file before anything is sent (`log_download`
    false): looking is not a download, so it writes no row."""
    version = stored_version(db, doc)
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=version.pdf_key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != version.pdf_sha256:
        raise StoredPdfMismatch(version.pdf_key)
    if log_download:
        db.add(
            DocumentDispatch(
                company_id=doc.company_id, document_id=doc.id, version=doc.version, method="downloaded",
                pdf_sha256=version.pdf_sha256, user_id=actor.user_id,
            )
        )
        db.flush()
    return body, version


def _open(doc: Document, what: str) -> None:
    if doc.status == "draft":
        raise QuoteConflict(f"This {noun(doc)} is a draft. Finalize it before it can be {what}.")
    if doc.withdrawn_at is not None:
        raise QuoteConflict(f"This {noun(doc)} was withdrawn.")
    if doc.superseded_at is not None:
        raise QuoteConflict(f"A later version of this quote exists. Open version {doc.version + 1} or later.")


def mark_sent(db: Session, doc: Document, note: Optional[str], *, actor: audit.Actor) -> DocumentDispatch:
    _open(doc, "marked as sent")
    version = stored_version(db, doc)
    note = _clean(note, what="note", limit=MAX_REASON)
    entry = DocumentDispatch(
        company_id=doc.company_id, document_id=doc.id, version=doc.version, method="marked_sent",
        pdf_sha256=version.pdf_sha256, note=note, user_id=actor.user_id,
    )
    db.add(entry)
    before = doc.status
    if doc.status == "finalized":
        doc.status = "sent"
    doc.sent_at = doc.sent_at or datetime.now(timezone.utc)
    db.flush()
    audit.record(db, actor, doc, act(doc, "marked_sent"), {"status": before}, {"status": doc.status}, reason=note)
    return entry


def decide(
    db: Session,
    membership,
    doc: Document,
    *,
    accepted: bool,
    decided_on: Optional[date],
    note: Optional[str],
    lock_budget: bool,
    actor: audit.Actor,
) -> dict:
    """Mark accepted or declined. Accepting may lock the budget (offered,
    never forced) under the budget's own rules and audit."""
    _open(doc, "accepted or declined")
    if doc.status in ("accepted", "declined"):
        raise QuoteConflict(f"This quote is already marked {doc.status}.")
    before = doc.status
    expired = display_status(doc) == "expired"
    doc.status = "accepted" if accepted else "declined"
    doc.decided_on = decided_on or date.today()
    doc.decision_note = _clean(note, what="note", limit=MAX_REASON)
    db.flush()
    audit.record(
        db, actor, doc, "quote.accepted" if accepted else "quote.declined",
        {"status": before}, {"status": doc.status, "decided_on": doc.decided_on, "expired": expired}, reason=doc.decision_note,
    )
    locked_budget = None
    if accepted and lock_budget and doc.source_budget_id:
        if not membership.can("budgets.edit"):
            raise QuoteNotFound("budget")
        row = budget(db, membership, doc.source_budget_id)
        if row is None:
            raise QuoteNotFound("budget")
        if row.locked_at is None:
            snapshot_before = audit.snapshot(row, budget_service.BUDGET_AUDITED)
            budget_service.lock(db, row)
            audit.record(
                db, actor, row, budget_service.BUDGET_LOCKED, snapshot_before,
                audit.snapshot(row, budget_service.BUDGET_AUDITED),
                reason=f"Quote {doc.number} accepted", fields=budget_service.BUDGET_AUDITED,
            )
        locked_budget = row.name
    return {"expired_when_accepted": expired and accepted, "locked_budget": locked_budget}


@localised
def discard_refusal(doc: Document) -> Optional[str]:
    """Why this document cannot be deleted by anybody, or `None` for a draft.
    A draft has no number, so deleting it leaves no gap. A finalized document
    is only deleted under `finalized_refusal`'s conditions, by an owner or
    admin: a withdrawn quote, or an invoice that was never sent."""
    if doc.status == "draft":
        return None
    if doc.type == QUOTE:
        return "This quote is finalized and cannot be deleted. Withdraw it first; an owner or admin can then delete the withdrawn quote."
    if doc.type == INVOICE:
        return (
            f"Invoice {doc.number} is finalized. Only an owner or admin can delete it, and only while it was never sent. "
            "Cancel it with a credit note instead."
        )
    return f"Credit note {doc.number} is finalized and cannot be deleted, because it has to be kept as a record."


def finalized_refusal(db: Session, doc: Document) -> Optional[str]:
    """Why a document that already has a number cannot be deleted even by an
    owner or admin, or `None` when it can (D286).

    A withdrawn quote can: it never became a tax record. A finalized invoice
    can while it was never sent to anybody: no email, not marked as sent, no
    payment, no credit note, no reminder, nothing built on it. Once it was
    sent it is part of the books (§11 UStG) and is cancelled with a credit
    note. A credit note is never deleted."""
    if doc.status == "draft" or not doc.is_active:
        return None
    if doc.type == CREDIT_NOTE:
        return f"Credit note {doc.number} is kept as a record and cannot be deleted."
    if doc.type == QUOTE:
        if doc.withdrawn_at is None:
            return "This quote is finalized. Withdraw it first; then an owner or admin can delete it."
        from ..models.document import BillingPlan

        if db.query(BillingPlan.id).filter(BillingPlan.quote_id == doc.id, BillingPlan.is_active.is_(True)).first():
            return "This quote has a billing plan. Take the plan away first, then delete the quote."
        other = (
            db.query(Document.number)
            .filter(Document.chain_id == doc.chain_id, Document.id != doc.id, Document.is_active.is_(True))
            .first()
        )
        if other is not None:
            return "This quote has another version (a revision). Delete that one first."
        return None
    # An invoice.
    from ..models.document import DocumentPayment
    from ..models.dunning import DunningNotice
    from ..models.recurring import RecurringInvoice

    sent = (
        db.query(DocumentDispatch.id)
        .filter(DocumentDispatch.document_id == doc.id, DocumentDispatch.method.in_(("emailed", "marked_sent")))
        .first()
    )
    if sent is not None:
        return (
            f"Invoice {doc.number} was sent to the customer. A sent invoice is part of your records "
            "(§11 UStG) and cannot be deleted. Cancel it with a credit note instead."
        )
    if db.query(DocumentPayment.id).filter(DocumentPayment.document_id == doc.id).first() is not None:
        return f"Invoice {doc.number} has a payment recorded and cannot be deleted. Cancel it with a credit note instead."
    if db.query(DunningNotice.id).filter(DunningNotice.document_id == doc.id).first() is not None:
        return f"Invoice {doc.number} has a payment reminder and cannot be deleted. Cancel it with a credit note instead."
    if db.query(RecurringInvoice.id).filter(RecurringInvoice.source_document_id == doc.id, RecurringInvoice.is_active.is_(True)).first():
        return f"Invoice {doc.number} is the template of a repeating invoice. Stop the repeat first, then delete it."
    if doc.billing_item_id is not None:
        from . import billing_plan_service as plans

        later = plans.later_invoice_standing(db, doc)
        if later is not None:
            which = f"Invoice {later.number}" if later.number else "A draft invoice"
            return f"{which} of the same billing plan builds on this invoice. Delete that one first."
    return None


def delete_refusal(db: Session, doc: Document, *, allow_finalized: bool) -> Optional[str]:
    """The one answer for the screen and for the route: can this person delete
    this document now, and if not, why."""
    if doc.status == "draft":
        return None
    if not allow_finalized:
        return discard_refusal(doc)
    return finalized_refusal(db, doc)


def discard_draft(db: Session, doc: Document, *, actor: audit.Actor, allow_finalized: bool = False) -> Document:
    """Delete a draft quote, invoice or credit note, or, for an owner or admin
    (`allow_finalized`), a withdrawn quote or a never-sent invoice.

    Soft, like every other removal in the documents: the row is switched off
    (`is_active`) and drops out of every list, so the audit log can still name
    what was deleted. The one exception is a draft revision (version 2 and up). A draft invoice's milestone and a credit note's invoice
    are free again, because both look only at active documents. A finalized
    document's number stays used until numbering is reset (D286)."""
    doc = _lock(db, doc)
    refusal = delete_refusal(db, doc, allow_finalized=allow_finalized)
    if refusal:
        raise QuoteConflict(refusal)
    if not doc.is_active:
        raise QuoteConflict(f"This {noun(doc)} was already deleted.")
    standing = (
        db.query(Document.id)
        .filter(Document.source_document_id == doc.id, Document.is_active.is_(True))
        .first()
    )
    if standing is not None:
        raise QuoteConflict(f"Another document was made from this {noun(doc)}. Delete that one first.")
    before = {"status": doc.status, "title": doc.title, "customer": (doc.recipient or {}).get("name"), "version": doc.version}
    if doc.status != "draft":
        before.update({"number": doc.number, "document_date": doc.document_date, "withdrawn": doc.withdrawn_at is not None})
        doc.is_active = False
        db.flush()
        audit.record(
            db, actor, doc, act(doc, "deleted_after_finalize"), before, None,
            reason=f"{noun(doc).capitalize()} {doc.number} deleted by an owner or admin; its number stays used until numbering is reset",
        )
        return doc
    if doc.version > 1:
        # A draft revision of a finalized quote (same chain, same number). It
        # really goes, lines and all, so that Revise can use its version
        # number again; the unique (chain, version) pair would refuse a copy.
        audit.record(db, actor, doc, act(doc, "discarded"), before, None, reason="Draft revision deleted")
        from . import purge

        purge.execute(db, purge.plan(db, Document.__table__, [doc.id]))
        db.expunge(doc)
        return doc
    doc.is_active = False
    db.flush()
    audit.record(db, actor, doc, act(doc, "discarded"), before, None, reason="Draft deleted")
    return doc


def withdraw(db: Session, doc: Document, reason: Optional[str], *, actor: audit.Actor) -> Document:
    """A sent quote is withdrawn, not deleted: a flag with a reason."""
    if doc.withdrawn_at is not None:
        raise QuoteConflict("This quote was already withdrawn.")
    reason = _clean(reason, what="reason", limit=MAX_REASON)
    if not reason:
        raise QuoteError("Say why the quote is withdrawn. The reason is kept in the audit log.")
    doc.withdrawn_at = datetime.now(timezone.utc)
    doc.withdrawn_reason = reason
    db.flush()
    audit.record(db, actor, doc, "quote.withdrawn", None, {"status": doc.status}, reason=reason)
    return doc


_VERSION_SUFFIX = re.compile(r"^(?P<base>.*?)\s+V(?P<n>\d+)$", re.DOTALL)


def _next_version_title(db: Session, doc: Document) -> str:
    """The subject of a copy: the source's subject with V2, V3 … after it.

    A subject already ending in "V2" is the same family, so copying it gives
    V3, not "… V2 V2". The number is one above the highest V in the whole
    company with this subject, so copying the original twice gives V2 and
    then V3 rather than two quotes both called V2."""
    title = (doc.title or doc.number or "Quote").strip()
    match = _VERSION_SUFFIX.match(title)
    base = match.group("base").strip() if match else title
    highest = int(match.group("n")) if match else 1
    prefix = f"{base} V"
    for (other,) in (
        db.query(Document.title)
        .filter(Document.company_id == doc.company_id, Document.type == QUOTE, Document.title.startswith(prefix, autoescape=True))
        .all()
    ):
        found = _VERSION_SUFFIX.match(other or "")
        if found and found.group("base").strip() == base:
            highest = max(highest, int(found.group("n")))
    suffix = f" V{highest + 1}"
    return base[: 255 - len(suffix)] + suffix


def _clone(
    db: Session, membership, doc: Document, *, actor: audit.Actor, chain_id=None, version: int = 1,
    number: Optional[str] = None, title: Optional[str] = None,
) -> Document:
    """A draft with everything the quote has: customer, texts, lines, groups,
    adjustments. By default its own quote (own chain, version 1, no number);
    with `chain_id`, `version` and `number` it is the next revision of `doc`."""
    new_id = uuid.uuid4()
    copy = Document(
        id=new_id, chain_id=chain_id or new_id, version=version, number=number,
        series_id=doc.series_id if number else None,
        company_id=doc.company_id, type=doc.type, project_id=doc.project_id, stop_id=doc.stop_id,
        source_budget_id=doc.source_budget_id, status="draft",
        language=doc.language, currency=doc.currency, party_id=doc.party_id, recipient=dict(doc.recipient or {}),
        valid_until=doc.valid_until if number else date.today() + timedelta(days=int(membership.company.quote_valid_days or 30)),
        service_period_start=doc.service_period_start, service_period_end=doc.service_period_end,
        title=title if title is not None else _next_version_title(db, doc),
        payment_terms_choice=doc.payment_terms_choice, payment_terms_text=doc.payment_terms_text,
        intro_text=doc.intro_text, closing_text=doc.closing_text, linked_budget_id=doc.linked_budget_id,
        notes_text=doc.notes_text, extra_text=doc.extra_text,
        reference=doc.reference, contact_user_id=doc.contact_user_id, contact_text=doc.contact_text,
        view_mode=doc.view_mode, head_style=doc.head_style, tax_override_code=doc.tax_override_code, tax_override_reason=doc.tax_override_reason,
        budget_net_at_copy=doc.budget_net_at_copy, created_by=actor.user_id,
    )
    db.add(copy)
    db.flush()
    t = tree(db, doc)
    group_map: dict[uuid.UUID, uuid.UUID] = {}
    for group in sorted(t.groups, key=lambda g: (g.parent_id is not None, g.position)):
        new = DocumentGroup(
            company_id=doc.company_id, document_id=copy.id, parent_id=group_map.get(group.parent_id),
            title=group.title, description=group.description, position=group.position, source_section_id=group.source_section_id,
        )
        db.add(new)
        db.flush()
        group_map[group.id] = new.id
    for line in t.lines:
        db.add(
            DocumentLine(
                company_id=doc.company_id, document_id=copy.id, group_id=group_map.get(line.group_id), position=line.position,
                item_id=line.item_id, source_line_id=line.source_line_id, name=line.name, description=line.description,
                serial_text=line.serial_text, kind=line.kind, quantity=line.quantity, period_value=line.period_value,
                period_unit=line.period_unit, factor=line.factor, unit_price=line.unit_price, discount_mode=line.discount_mode,
                discount_value=line.discount_value, tax_class=line.tax_class, tax_proposed_code=line.tax_proposed_code,
                tax_proposed_rule=line.tax_proposed_rule, tax_override_code=line.tax_override_code,
                tax_override_reason=line.tax_override_reason,
            )
        )
    for row in t.adjustments:
        db.add(
            DocumentAdjustment(
                company_id=doc.company_id, document_id=copy.id, group_id=group_map.get(row.group_id), position=row.position,
                label=row.label, type=row.type, mode=row.mode, value=row.value, base=row.base, kinds=row.kinds, role=row.role,
            )
        )
    db.flush()
    return copy


def new_version(db: Session, membership, doc: Document, *, actor: audit.Actor) -> Document:
    """A complete new quote from a finalized one, with "V2", "V3" … in its subject.

    The copy is its own quote, a draft with no number; it takes the next number
    of the series when it is finalized, like any other quote. The original is
    not touched and does not become "superseded" — the two are independent."""
    doc = _lock(db, doc)
    if doc.status == "draft":
        raise QuoteConflict("This quote is still a draft. Change it directly; a copy is made from a finalized quote.")
    copy = _clone(db, membership, doc, actor=actor)
    audit.record(db, actor, copy, "quote.new_version", None, {"copied_from": doc.number, "copied_from_id": str(doc.id), "title": copy.title})
    return copy


@localised
def revise_refusal(db: Session, doc: Document) -> Optional[str]:
    """Why this quote cannot be revised now, or `None`. A revision keeps the
    number and replaces the quote the customer has; it is only honest while
    nothing else stands on that quote (SCOPE §5.5, D266)."""
    if doc.type != QUOTE:
        return "Only a quote can be revised. Correct an invoice with a credit note."
    if doc.status == "draft":
        return "This quote is still a draft. Change it directly."
    if doc.withdrawn_at is not None:
        return "This quote was withdrawn. Make a new version instead."
    if doc.superseded_at is not None or (
        db.query(Document.id).filter(Document.chain_id == doc.chain_id, Document.version > doc.version).first() is not None
    ):
        later = db.query(func.max(Document.version)).filter(Document.chain_id == doc.chain_id).scalar()
        return f"A later version of this quote exists (version {later}). Open it to change it."
    if doc.status in ("accepted", "declined"):
        return f"This quote was {doc.status}, and a revision would change what was decided. Make a new version instead."
    from . import billing_plan_service as plans, invoice_service as inv

    made = inv.invoices_from(db, doc)
    if made:
        if made[0].number:
            return f"Invoice {made[0].number} was made from this quote, so it can no longer change. Make a new version instead."
        return "A draft invoice was made from this quote, so it can no longer change. Make a new version instead."
    if plans.plan_of(db, doc) is not None:
        return "This quote has a billing plan. Remove the plan first, or make a new version instead."
    return None


def revise(db: Session, membership, doc: Document, reason: Optional[str], *, actor: audit.Actor) -> Document:
    """Revise (SCOPE §5.5): a draft **revision** of a finalized quote, same
    number, next version. It is fully editable; finalizing it replaces the
    earlier version for the customer, which stays in the history with its PDF
    (the earlier version is marked superseded at that moment, not before)."""
    doc = _lock(db, doc)
    refusal = revise_refusal(db, doc)
    if refusal:
        raise QuoteConflict(refusal)
    reason = (reason or "").strip()
    if not reason:
        raise QuoteError("Say why the quote is revised. It is shown in its history.")
    if len(reason) > 500:
        raise QuoteError("The reason is longer than 500 characters. Shorten it.")
    copy = _clone(db, membership, doc, actor=actor, chain_id=doc.chain_id, version=doc.version + 1, number=doc.number, title=doc.title)
    audit.record(
        db, actor, copy, "quote.revised", None,
        {"revises": doc.number, "from_version": doc.version, "to_version": copy.version, "revises_id": str(doc.id)},
        reason=reason,
    )
    return copy




# ─── Lists ──────────────────────────────────────────────────────────────────


def search(
    db: Session,
    membership,
    *,
    q: Optional[str] = None,
    status: Optional[str] = None,
    project_id=None,
    budget_id=None,
    without_budget: bool = False,
    latest_only: bool = True,
) -> list[Document]:
    query = quotes(db, membership)
    if project_id is not None:
        query = query.filter(Document.project_id == project_id)
    if budget_id is not None:
        query = query.filter(Document.source_budget_id == budget_id)
    if without_budget:
        query = query.filter(Document.source_budget_id.is_(None))
    if q:
        like = f"%{q.strip()}%"
        query = query.outerjoin(Project, Project.id == Document.project_id).filter(
            or_(Document.number.ilike(like), Document.title.ilike(like), Project.name.ilike(like), Document.recipient["name"].astext.ilike(like))
        )
    rows = query.order_by(Document.created_at.desc(), Document.version.desc()).all()
    if latest_only:
        latest: dict[uuid.UUID, Document] = {}
        for row in rows:
            if row.chain_id not in latest or row.version > latest[row.chain_id].version:
                latest[row.chain_id] = row
        rows = [r for r in rows if latest[r.chain_id] is r]
    if status:
        rows = [r for r in rows if display_status(r) == status or (status == "withdrawn" and r.withdrawn_at is not None)]
    return rows


def dispatches(db: Session, doc_ids: list[uuid.UUID]) -> list[DocumentDispatch]:
    if not doc_ids:
        return []
    return (
        db.query(DocumentDispatch)
        .filter(DocumentDispatch.document_id.in_(doc_ids))
        .order_by(DocumentDispatch.at, DocumentDispatch.id)
        .all()
    )


def versions(db: Session, doc_ids: list[uuid.UUID]) -> dict[uuid.UUID, DocumentVersion]:
    if not doc_ids:
        return {}
    return {row.document_id: row for row in db.query(DocumentVersion).filter(DocumentVersion.document_id.in_(doc_ids))}


def series_of(db: Session, company_id) -> Optional[NumberSeries]:
    return numbering.active_series(db, company_id=company_id, document_type=QUOTE)
