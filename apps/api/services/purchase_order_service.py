"""Purchase orders (PO1).

* **A draft moves no figure.** Only `issue` creates commitments, so
  `billing/budget/tracking.py` needs no change: an issued order is, to the
  budget, exactly what a commitment typed by hand always was.
* **`issue`** (one transaction, no commit here): takes the next number from the
  `purchase_order` series, freezes supplier and own-company data (rule 4), and
  creates one commitment per line, `reference` = the order number, linked by
  `purchase_order_line_id`. A rollback anywhere gives the number back (rule 5).
* **`cancel`** cancels the order's open commitments, with the reason. It is
  refused once anything is invoiced against one of them: an order that was
  part-invoiced was not withdrawn, it was fulfilled in part.
* An issued order is never edited (rule 3); revisions come in a later slice.

Refusals are `QuoteError` (422, the request is wrong) and `QuoteConflict`
(409, the state refuses), the same pair deliverables use, so the shared
router wrapper maps them. Every message names the order and says what to do
(rule 17f).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from ..core.money import multiply, quantize_amount
from ..models.company import Company
from ..models.party import Party
from ..models.project import Budget, BudgetCommitment, Project
from ..models.purchase_order import PO_DOCUMENT_TYPE, PurchaseOrder, PurchaseOrderLine
from . import audit
from . import budget_service
from . import budget_tracking_service as tracking
from . import number_series as numbering
from .permissions import scoped
from .quote_service import QuoteConflict, QuoteError, resolve_recipient

PO_AUDITED = ("status", "number", "revision", "party_id", "order_date", "payment_terms", "delivery_note", "notes_to_supplier", "cancel_reason")
PO_CREATED = "purchase_order.created"
PO_CHANGED = "purchase_order.changed"
PO_ISSUED = "purchase_order.issued"
PO_CANCELLED = "purchase_order.cancelled"


# ─── Reading ────────────────────────────────────────────────────────────────


def get(db: Session, membership, order_id: uuid.UUID) -> Optional[PurchaseOrder]:
    return scoped(db.query(PurchaseOrder), membership).filter(PurchaseOrder.id == order_id).first()


def project_of(db: Session, membership, project_id: uuid.UUID) -> Optional[Project]:
    return scoped(db.query(Project), membership).filter(Project.id == project_id).first()


def for_project(db: Session, membership, project_id: uuid.UUID) -> list[PurchaseOrder]:
    return (
        scoped(db.query(PurchaseOrder), membership)
        .filter(PurchaseOrder.project_id == project_id)
        .order_by(PurchaseOrder.created_at.desc())
        .all()
    )


def lines_of(db: Session, order_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[PurchaseOrderLine]]:
    out: dict[uuid.UUID, list[PurchaseOrderLine]] = {i: [] for i in order_ids}
    if order_ids:
        rows = (
            db.query(PurchaseOrderLine)
            .filter(PurchaseOrderLine.purchase_order_id.in_(order_ids))
            .order_by(PurchaseOrderLine.position, PurchaseOrderLine.id)
        )
        for row in rows:
            out[row.purchase_order_id].append(row)
    return out


def commitments_by_line(db: Session, line_ids: list[uuid.UUID]) -> dict[uuid.UUID, BudgetCommitment]:
    if not line_ids:
        return {}
    rows = db.query(BudgetCommitment).filter(BudgetCommitment.purchase_order_line_id.in_(line_ids)).all()
    return {r.purchase_order_line_id: r for r in rows}


def total_of(lines: list[PurchaseOrderLine]) -> Decimal:
    return sum((l.amount for l in lines), Decimal("0.00"))


def effective_status(row: PurchaseOrder, commitments: list[BudgetCommitment]) -> str:
    """`closed` is derived: issued, and every commitment settled by invoices."""
    if row.status == "issued" and commitments and all(c.status == "closed" for c in commitments):
        return "closed"
    return row.status


# ─── Checks ─────────────────────────────────────────────────────────────────


def _label(row: PurchaseOrder) -> str:
    return f"Order {row.number}" if row.number else "This draft order"


def _budget_of(db: Session, membership, budget_id: uuid.UUID) -> Budget:
    row = scoped(db.query(Budget), membership).filter(Budget.id == budget_id).first()
    if row is None:
        raise LookupError("budget")
    return row


def _check_budget_open(db: Session, budget: Budget, what: str) -> Budget:
    row = budget_service.lock_for_write(db, budget)
    try:
        budget_service.refuse_if_closed(row)
    except budget_service.BudgetError:
        raise QuoteConflict(f"The budget is closed, so {what}. Reopen the budget or order from a budget that is still open.") from None
    return row


def _supplier(db: Session, budget: Budget, party_id: uuid.UUID) -> Party:
    row = db.query(Party).filter(Party.id == party_id, Party.company_id == budget.company_id).first()
    if row is None:
        raise LookupError("party")
    return row


def _build_lines(db: Session, budget: Budget, lines: list) -> list[dict]:
    """Validated line values. An unknown section or line is a 404 (another budget's is not found)."""
    built = []
    for position, item in enumerate(lines):
        description = (item.description or "").strip()
        if not description:
            raise QuoteError(f"Line {position + 1} of this order has no description. Type what is ordered, for example “Camera package, 2 days”.")
        if item.quantity <= 0:
            raise QuoteError(f"Line {position + 1} of this order has no quantity. Enter a quantity above zero.")
        if item.unit_price < 0:
            raise QuoteError(f"Line {position + 1} of this order has a negative price. Enter the price per unit as zero or more.")
        amount = quantize_amount(multiply(item.quantity, item.unit_price))
        if amount <= 0:
            raise QuoteError(f"Line {position + 1} of this order comes to 0.00. An order line needs an amount above zero.")
        try:
            section = tracking.section_in_budget(db, budget, item.section_id)
            line = tracking.line_in_section(db, section, item.line_id)
        except tracking.TrackingNotFound:
            raise LookupError("section") from None
        except tracking.TrackingError as error:
            raise QuoteConflict(str(error)) from None
        built.append(
            {
                "position": position,
                "description": description[:500],
                "quantity": item.quantity,
                "unit": (item.unit or "").strip() or None,
                "unit_price": item.unit_price,
                "amount": amount,
                "section_id": section.id,
                "line_id": None if line is None else line.id,
            }
        )
    return built


def _snapshot(row: PurchaseOrder) -> dict:
    return audit.snapshot(row, PO_AUDITED)


# ─── Writing ────────────────────────────────────────────────────────────────


def create(
    db: Session, membership, project: Project, *, budget_id, party_id, order_date: Optional[date],
    delivery_note: Optional[str], payment_terms: Optional[str], notes_to_supplier: Optional[str],
    lines: list, actor: audit.Actor,
) -> PurchaseOrder:
    budget = _budget_of(db, membership, budget_id)
    if budget.project_id != project.id:
        raise LookupError("budget")
    _supplier(db, budget, party_id)
    _check_budget_open(db, budget, "no new order can be started on it")
    built = _build_lines(db, budget, lines)
    row = PurchaseOrder(
        company_id=project.company_id, project_id=project.id, budget_id=budget.id, party_id=party_id,
        order_date=order_date or date.today(), delivery_note=(delivery_note or "").strip() or None,
        payment_terms=(payment_terms or "").strip() or None, notes_to_supplier=(notes_to_supplier or "").strip() or None,
        status="draft", revision=1, created_by=actor.user_id,
    )
    db.add(row)
    db.flush()
    for values in built:
        db.add(PurchaseOrderLine(company_id=row.company_id, purchase_order_id=row.id, **values))
    db.flush()
    audit.record(db, actor, row, PO_CREATED, None, _snapshot(row), fields=PO_AUDITED)
    return row


def update(
    db: Session, membership, row: PurchaseOrder, *, party_id, order_date: date, delivery_note: Optional[str],
    payment_terms: Optional[str], notes_to_supplier: Optional[str], lines: list, actor: audit.Actor,
) -> PurchaseOrder:
    if row.status != "draft":
        raise QuoteConflict(f"{_label(row)} has been issued and cannot be changed. Cancel it and make a new order, or ask for a revision.")
    budget = _budget_of(db, membership, row.budget_id)
    _supplier(db, budget, party_id)
    _check_budget_open(db, budget, "this order cannot be changed")
    built = _build_lines(db, budget, lines)
    before = _snapshot(row)
    row.party_id, row.order_date = party_id, order_date
    row.delivery_note = (delivery_note or "").strip() or None
    row.payment_terms = (payment_terms or "").strip() or None
    row.notes_to_supplier = (notes_to_supplier or "").strip() or None
    for old in db.query(PurchaseOrderLine).filter(PurchaseOrderLine.purchase_order_id == row.id):
        db.delete(old)
    db.flush()
    for values in built:
        db.add(PurchaseOrderLine(company_id=row.company_id, purchase_order_id=row.id, **values))
    db.flush()
    audit.record(db, actor, row, PO_CHANGED, before, _snapshot(row), fields=PO_AUDITED)
    return row


def issue(db: Session, membership, row: PurchaseOrder, *, actor: audit.Actor) -> PurchaseOrder:
    """Number it, freeze it, set the money aside. One transaction, no commit."""
    locked = (
        db.query(PurchaseOrder).filter(PurchaseOrder.id == row.id).with_for_update().one()
    )
    if locked.status != "draft":
        raise QuoteConflict(f"{_label(locked)} has already been issued.")
    budget = _budget_of(db, membership, locked.budget_id)
    _check_budget_open(db, budget, "this order cannot be issued")
    lines = lines_of(db, [locked.id])[locked.id]
    if not lines:
        raise QuoteError("This draft order has no lines. Add at least one line, then issue it.")
    supplier = _supplier(db, budget, locked.party_id)
    company: Company = membership.company

    before = _snapshot(locked)
    plan = numbering.allocate_number(
        db, company_id=company.id, document_type=PO_DOCUMENT_TYPE, document_date=locked.order_date,
        entity_type="purchase_orders", entity_id=locked.id, actor=actor,
    )
    locked.number = plan.number
    locked.status = "issued"
    locked.issued_at = datetime.now(timezone.utc)
    locked.issued_by = actor.user_id
    locked.snapshot = {
        "supplier": resolve_recipient(db, company, supplier),
        "company": {
            "name": company.legal_name, "vat_id": company.vat_id,
            "street": company.address_street, "zip": company.address_zip,
            "city": company.address_city, "country": company.address_country,
        },
        "payment_terms": locked.payment_terms,
    }
    db.flush()
    for line in lines:
        try:
            tracking.create_commitment(
                db, membership, budget, actor=actor, section_id=line.section_id, line_id=line.line_id,
                party_id=locked.party_id, description=line.description, reference=locked.number,
                amount=line.amount, commitment_date=locked.order_date, purchase_order_line_id=line.id,
            )
        except tracking.TrackingError as error:
            raise QuoteConflict(str(error)) from None
    db.flush()
    audit.record(db, actor, locked, PO_ISSUED, before, _snapshot(locked), fields=PO_AUDITED)
    return locked


def cancel(db: Session, membership, row: PurchaseOrder, *, reason: str, actor: audit.Actor) -> PurchaseOrder:
    reason = (reason or "").strip()
    if not reason:
        raise QuoteError("Say why this order is cancelled. Type a short reason, for example “Supplier no longer needed”.")
    locked = db.query(PurchaseOrder).filter(PurchaseOrder.id == row.id).with_for_update().one()
    if locked.status == "cancelled":
        raise QuoteConflict(f"{_label(locked)} is already cancelled.")
    budget = _budget_of(db, membership, locked.budget_id)
    before = _snapshot(locked)
    if locked.status == "issued":
        _check_budget_open(db, budget, "this order cannot be cancelled")
        lines = lines_of(db, [locked.id])[locked.id]
        for commitment in commitments_by_line(db, [l.id for l in lines]).values():
            if commitment.status == "cancelled":
                continue
            try:
                tracking.cancel_commitment(db, commitment, actor=actor, reason=f"{locked.number} cancelled: {reason}")
            except tracking.TrackingError:
                raise QuoteConflict(
                    f"Part of {_label(locked)} is already invoiced, so it cannot be cancelled. "
                    "Close what is left on the budget instead, or void the invoice first."
                ) from None
    locked.status = "cancelled"
    locked.cancelled_at = datetime.now(timezone.utc)
    locked.cancel_reason = reason[:500]
    db.flush()
    audit.record(db, actor, locked, PO_CANCELLED, before, _snapshot(locked), reason=reason, fields=PO_AUDITED)
    return locked
