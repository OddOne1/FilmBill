"""Receipts: upload, list, book as a cost, mark done (RC1).

Who sees what (`docs/design/purchasing-and-actuals.md` §4, Mathias 2026-12-23):

* `costs.capture` (everybody but the tax advisor, crew included) uploads, and
  may change or delete their own receipts while open.
* `receipts.view` (every role) sees their own; `receipts.view_all` (budget
  people and the tax advisor) sees every receipt of the company.
* `budgets.edit` books them: a new cost entry, an existing one, or "done"
  without one.

A receipt a person may not see does not exist for them (404). Booking goes
through `budget_tracking_service.create_actual`, the one path a cost entry is
made by, so nothing here computes a figure.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.money import DecimalParseError, quantize_amount, to_decimal
from ..models.project import Budget, BudgetActual, Project
from ..models.receipt import PAID_BY, Receipt
from . import audit, budget_service, s3_service, vault_service
from . import budget_tracking_service as tracking
from .permissions import scoped

ALLOWED_EXTS = ("pdf", "jpg", "png", "webp", "heic")
ALLOWED_WORDS = "a photo (JPG, PNG, WebP or HEIC) or a PDF"
MAX_FILE_BYTES = vault_service.MAX_FILE_BYTES


class ReceiptError(ValueError):
    """The request is wrong: 422 with the sentence."""


class ReceiptConflict(ReceiptError):
    """The receipt's state refuses it: 409 with the sentence."""


class ReceiptNotFound(ReceiptError):
    """Not in this company, or not visible to this person: 404."""


def sees_all(membership) -> bool:
    return membership.can("receipts.view_all")


def sees_cost(membership) -> bool:
    """The cost entry a receipt was booked as is budget data: `receipts.view_all` alone does not show it."""
    return membership.can("budgets.view")


def can_book(membership) -> bool:
    return membership.can("budgets.edit")


# ─── Reading ────────────────────────────────────────────────────────────────


def visible(db: Session, membership):
    query = scoped(db.query(Receipt), membership).filter(Receipt.deleted_at.is_(None))
    if not sees_all(membership):
        query = query.filter(Receipt.uploaded_by == membership.user.id)
    return query


def get(db: Session, membership, receipt_id: uuid.UUID, *, lock: bool = False) -> Receipt:
    query = visible(db, membership).filter(Receipt.id == receipt_id)
    if lock:
        query = query.with_for_update()
    row = query.first()
    if row is None:
        raise ReceiptNotFound("Receipt not found")
    return row


def is_own(membership, row: Receipt) -> bool:
    return row.uploaded_by == membership.user.id


def may_change(membership, row: Receipt) -> bool:
    """Amount, project, note, who paid, delete: only while open, and not once the money was paid back."""
    if row.status != "open" or row.paid_back_at is not None or not membership.can("costs.capture"):
        return False
    return is_own(membership, row) or can_book(membership)


def same_file_counts(db: Session, membership, rows: list[Receipt]) -> dict[str, int]:
    """For each file among `rows`, how many visible receipts hold exactly it."""
    hashes = {r.sha256 for r in rows}
    if not hashes:
        return {}
    found = (
        visible(db, membership)
        .filter(Receipt.sha256.in_(hashes))
        .with_entities(Receipt.sha256, func.count(Receipt.id))
        .group_by(Receipt.sha256)
        .all()
    )
    return dict(found)


# ─── Checking what was typed ────────────────────────────────────────────────


def parse_amount(value) -> Decimal:
    try:
        amount = to_decimal(value, what="An amount")
    except DecimalParseError as error:
        raise ReceiptError("The amount is not a number. Enter it like 24.90.") from error
    if amount <= 0:
        raise ReceiptError("The amount must be more than zero. Enter the total on the receipt.")
    if quantize_amount(amount) != amount or amount >= Decimal("10000000000000000"):
        raise ReceiptError("The amount has too many digits. Enter it with at most two decimals.")
    return amount


def _paid_by(value: Optional[str]) -> str:
    if not value or value not in PAID_BY:
        raise ReceiptError("Choose who paid: company card, cash or own money.")
    return value


def _project(db: Session, membership, project_id: Optional[uuid.UUID]) -> Optional[uuid.UUID]:
    if project_id is None:
        return None
    row = scoped(db.query(Project), membership).filter(Project.id == project_id).first()
    if row is None:
        raise ReceiptNotFound("Project not found")
    return row.id


AUDITED = ("project_id", "amount", "currency", "note", "paid_by", "status", "actual_id", "paid_back_at")


def _snapshot(row: Receipt) -> dict:
    return audit.snapshot(row, AUDITED)


# ─── Adding, changing, removing ─────────────────────────────────────────────


def add(
    db: Session, membership, *, filename: str, body: bytes, project_id: Optional[uuid.UUID], amount,
    note: Optional[str], paid_by: Optional[str], actor: audit.Actor,
) -> Receipt:
    if not body:
        raise ReceiptError("That file is empty. Choose a file with content.")
    if len(body) > MAX_FILE_BYTES:
        raise ReceiptError(f"That file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB. Send a smaller file.")
    try:
        ext, content_type = vault_service.sniff(filename, body)
    except ValueError:
        ext, content_type = "", ""
    if ext not in ALLOWED_EXTS:
        raise ReceiptError(f"This file cannot be a receipt. Upload {ALLOWED_WORDS}.")
    value = parse_amount(amount)
    project = _project(db, membership, project_id)
    payer = _paid_by(paid_by)
    digest = hashlib.sha256(body).hexdigest()
    mine = (
        scoped(db.query(Receipt), membership)
        .filter(Receipt.deleted_at.is_(None), Receipt.uploaded_by == membership.user.id, Receipt.sha256 == digest)
        .first()
    )
    if mine is not None:
        raise ReceiptConflict(
            f"You already uploaded this file on {mine.uploaded_at:%d.%m.%Y}. Open that receipt in the list instead."
        )
    receipt_id = uuid.uuid4()
    prefix = f"receipts/{membership.company_id}/{receipt_id}"
    key = f"{prefix}/file.{ext}"
    thumb = vault_service.make_thumbnail(ext, body)
    thumb_key = f"{prefix}/thumb.webp" if thumb else None
    s3_service.put_object(key, body, content_type=content_type)
    if thumb and thumb_key:
        s3_service.put_object(thumb_key, thumb, content_type="image/webp")
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip() or f"receipt.{ext}"
    row = Receipt(
        id=receipt_id, company_id=membership.company_id, project_id=project, amount=value,
        currency=membership.company.default_currency, note=(note or "").strip() or None, paid_by=payer,
        status="open", s3_key=key, thumb_key=thumb_key, sha256=digest, size_bytes=len(body),
        content_type=content_type, original_name=name[:255], uploaded_by=membership.user.id,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, "receipt.added", after=_snapshot(row), fields=AUDITED)
    return row


def update(db: Session, membership, row: Receipt, changes: dict, *, actor: audit.Actor) -> Receipt:
    """A PATCH. Who paid and the note stay editable for whoever books, so a
    mistake found after booking can still be put right."""
    late = {"note", "paid_by"}
    if row.paid_back_at is not None and (set(changes) - {"note"}):
        raise ReceiptConflict("This receipt is marked as paid back. Remove that tick first, then change it.")
    if not may_change(membership, row) and not (can_book(membership) and set(changes) <= late):
        raise ReceiptConflict("This receipt is already closed, so it cannot be changed. Move it back to open first.")
    before = _snapshot(row)
    if "amount" in changes:
        row.amount = parse_amount(changes["amount"])
    if "project_id" in changes:
        row.project_id = _project(db, membership, changes["project_id"])
    if "note" in changes:
        row.note = (changes["note"] or "").strip() or None
    if "paid_by" in changes:
        row.paid_by = _paid_by(changes["paid_by"])
    db.flush()
    audit.record(db, actor, row, "receipt.changed", before=before, after=_snapshot(row), fields=AUDITED)
    return row


def remove(db: Session, membership, row: Receipt, *, actor: audit.Actor) -> None:
    if row.paid_back_at is not None:
        raise ReceiptConflict("This receipt is marked as paid back, so it cannot be deleted.")
    if not may_change(membership, row):
        raise ReceiptConflict("This receipt is already booked or done, so it cannot be deleted.")
    row.deleted_at = datetime.now(timezone.utc)
    row.deleted_by = membership.user.id
    db.flush()
    audit.record(db, actor, row, "receipt.deleted", before=_snapshot(row), fields=AUDITED)


# ─── Booking ────────────────────────────────────────────────────────────────


def _require_open(row: Receipt) -> None:
    if row.status != "open":
        raise ReceiptConflict("This receipt is already booked or done. Move it back to open first.")
    # Receipts from before "who paid" was required.
    if row.paid_by is None:
        raise ReceiptConflict("This receipt does not say who paid. Choose who paid and save it first.")


def _budget_for(db: Session, membership, row: Receipt, budget_id: uuid.UUID) -> Budget:
    budget = scoped(db.query(Budget), membership).filter(Budget.id == budget_id).first()
    if budget is None:
        raise ReceiptNotFound("Budget not found")
    if not budget.is_active:
        raise ReceiptConflict(f"The budget “{budget.name}” is archived. Restore it first under Show archived on the project's Budgets tab.")
    if row.project_id is not None and budget.project_id != row.project_id:
        raise ReceiptConflict("This budget belongs to another project. Change the receipt's project first, or pick a budget of its project.")
    if budget.currency != row.currency:
        raise ReceiptConflict(f"This receipt is in {row.currency} and the budget is in {budget.currency}. Pick a budget in {row.currency}.")
    budget = budget_service.lock_for_write(db, budget)
    budget_service.refuse_if_closed(budget)
    return budget


def _close(db: Session, membership, row: Receipt, status: str, actual_id: Optional[uuid.UUID], *, actor, action: str) -> None:
    before = _snapshot(row)
    row.status = status
    row.actual_id = actual_id
    row.closed_by = membership.user.id
    row.closed_at = datetime.now(timezone.utc)
    db.flush()
    audit.record(db, actor, row, action, before=before, after=_snapshot(row), fields=AUDITED)


def book(
    db: Session, membership, row: Receipt, *, budget_id: uuid.UUID, section_id: uuid.UUID, line_id: Optional[uuid.UUID],
    commitment_id: Optional[uuid.UUID], party_id: Optional[uuid.UUID], payee_text: Optional[str], description: Optional[str],
    reference: Optional[str], amount: Decimal, incurred_on: date, paid_on: Optional[date], actor: audit.Actor,
) -> Receipt:
    """A new cost entry from this receipt. `amount` is NET (D84)."""
    _require_open(row)
    budget = _budget_for(db, membership, row, budget_id)
    actual = tracking.create_actual(
        db, membership, budget, actor=actor, section_id=section_id, line_id=line_id, commitment_id=commitment_id,
        party_id=party_id, payee_text=payee_text, description=description or row.note, reference=reference,
        amount=amount, incurred_on=incurred_on, paid_on=paid_on,
    )
    row.project_id = budget.project_id
    _close(db, membership, row, "filed", actual.id, actor=actor, action="receipt.booked")
    return row


def attach(db: Session, membership, row: Receipt, *, budget_id: uuid.UUID, actual_id: uuid.UUID, actor: audit.Actor) -> Receipt:
    """Belongs to a cost that is already entered: nothing new is booked."""
    _require_open(row)
    budget = _budget_for(db, membership, row, budget_id)
    actual = (
        scoped(db.query(BudgetActual), membership)
        .filter(BudgetActual.id == actual_id, BudgetActual.budget_id == budget.id)
        .first()
    )
    if actual is None:
        raise ReceiptNotFound("Cost entry not found")
    if actual.voided_at is not None:
        raise ReceiptConflict("That cost entry was voided. Pick another one.")
    row.project_id = budget.project_id
    _close(db, membership, row, "filed", actual.id, actor=actor, action="receipt.attached")
    return row


def done(db: Session, membership, row: Receipt, *, actor: audit.Actor) -> Receipt:
    """Dealt with, and no budget carries it (office supplies, for instance)."""
    _require_open(row)
    _close(db, membership, row, "done", None, actor=actor, action="receipt.done")
    return row


def reopen(db: Session, membership, row: Receipt, *, actor: audit.Actor) -> Receipt:
    """Back to open. A cost entry it was booked as stays in the budget."""
    if row.status == "open":
        raise ReceiptConflict("This receipt is already open.")
    before = _snapshot(row)
    row.status = "open"
    row.actual_id = None
    row.closed_by = None
    row.closed_at = None
    db.flush()
    audit.record(db, actor, row, "receipt.reopened", before=before, after=_snapshot(row), fields=AUDITED)
    return row


# ─── Paid back ──────────────────────────────────────────────────────────────


def set_paid_back(db: Session, membership, row: Receipt, paid_back: bool, *, actor: audit.Actor) -> Receipt:
    """The tick for a person who paid with their own money. Open or closed: paying
    them back has nothing to do with booking the cost."""
    if row.paid_by != "own_pocket":
        raise ReceiptConflict("Only a receipt paid with own money can be paid back.")
    if (row.paid_back_at is not None) == paid_back:
        return row
    before = _snapshot(row)
    row.paid_back_at = datetime.now(timezone.utc) if paid_back else None
    row.paid_back_by = membership.user.id if paid_back else None
    db.flush()
    action = "receipt.paid_back" if paid_back else "receipt.paid_back_undone"
    audit.record(db, actor, row, action, before=before, after=_snapshot(row), fields=AUDITED)
    return row


# ─── The project delete ─────────────────────────────────────────────────────


def project_blocker(db: Session, project: Project) -> Optional[str]:
    n = db.query(func.count(Receipt.id)).filter(Receipt.project_id == project.id, Receipt.deleted_at.is_(None)).scalar()
    if n:
        return (
            f"This project has receipts ({n}). "
            "Delete them or move them to another project first, or archive the project instead."
        )
    return None
