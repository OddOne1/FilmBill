"""Receipts (RC1, docs/design/purchasing-and-actuals.md §4).

**Permissions.** `receipts.view` (every role) reads your own,
`receipts.view_all` reads all of the company's (budget people and the tax
advisor). `costs.capture` (everybody but the tax advisor) uploads and changes
your own while open. `budgets.edit` books and ticks "paid back". A receipt the
caller may not see is 404, as is another company's (rule 6).

**Virus scan (D361).** With the scan on, an uploaded receipt is checked by
ClamAV before anything is stored, the same scanner and the same refusals as the
document vault (D369). Receipts stored before are not rescanned.

**No DELETE of the stored file.** `DELETE /receipts/{id}` hides the receipt;
the bytes stay.
"""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal
from typing import Optional

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ..billing.calc import net_from_gross
from ..database import get_db
from ..middleware.company import Membership, require
from ..models.project import Budget, BudgetActual, Project
from ..models.receipt import Receipt
from ..models.tax import TaxCode
from ..models.user import User
from ..schemas.receipt import (
    ReceiptAttach,
    ReceiptBook,
    ReceiptCost,
    ReceiptLink,
    ReceiptList,
    ReceiptOut,
    ReceiptPaidBack,
    ReceiptUpdate,
    ReceiptVat,
    ReceiptVatOption,
)
from ..services import audit
from ..services import budget_service, vault_service, virus_scan_service
from ..services import receipt_service as service
from ..services.permissions import scoped
from .files import proxy_url_for

router = APIRouter(tags=["receipts"])
log = logging.getLogger(__name__)

can_read = require("receipts.view")
can_capture = require("costs.capture")
can_book = require("budgets.edit")

STORE_DOWN = "The document store did not answer. Try again in a moment; nothing was saved."


def _run(db: Session, call):
    """Run a write, map the refusals, commit only on success."""
    try:
        result = call()
    except service.ReceiptNotFound as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from None
    except service.ReceiptConflict as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    except service.ReceiptError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except budget_service.BudgetError as error:
        db.rollback()
        missing = isinstance(error, service.tracking.TrackingNotFound)
        raise HTTPException(status_code=404 if missing else 409, detail=str(error)) from None
    except (BotoCoreError, ClientError):
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=STORE_DOWN) from None
    db.commit()
    return result


def _actor(request: Request, membership: Membership) -> audit.Actor:
    return audit.actor_from(request, membership=membership)


def _outs(db: Session, membership: Membership, rows: list[Receipt]) -> list[ReceiptOut]:
    project_ids = {r.project_id for r in rows if r.project_id}
    projects = {p.id: p.name for p in scoped(db.query(Project), membership).filter(Project.id.in_(project_ids))} if project_ids else {}
    user_ids = {r.uploaded_by for r in rows if r.uploaded_by}
    people = {u.id: u.name for u in db.query(User).filter(User.id.in_(user_ids))} if user_ids else {}
    costs: dict[uuid.UUID, ReceiptCost] = {}
    actual_ids = {r.actual_id for r in rows if r.actual_id}
    if actual_ids and service.sees_cost(membership):
        actuals = scoped(db.query(BudgetActual), membership).filter(BudgetActual.id.in_(actual_ids)).all()
        budgets = {
            b.id: b.name for b in scoped(db.query(Budget), membership).filter(Budget.id.in_({a.budget_id for a in actuals}))
        }
        for a in actuals:
            costs[a.id] = ReceiptCost(
                budget_id=a.budget_id, budget_name=budgets.get(a.budget_id, ""), actual_id=a.id, amount=a.amount,
                incurred_on=a.incurred_on, voided=a.voided_at is not None,
            )
    copies = service.same_file_counts(db, membership, rows)
    out = []
    for r in rows:
        changeable = service.may_change(membership, r)
        out.append(
            ReceiptOut(
                id=r.id, project_id=r.project_id, project_name=projects.get(r.project_id), amount=r.amount, currency=r.currency,
                note=r.note, paid_by=r.paid_by, status=r.status, uploaded_at=r.uploaded_at,
                uploaded_by_name=people.get(r.uploaded_by), is_own=service.is_own(membership, r),
                paid_back=r.paid_back_at is not None, paid_back_at=r.paid_back_at,
                can_mark_paid_back=r.paid_by == "own_pocket" and service.can_book(membership),
                original_name=r.original_name, content_type=r.content_type, size_bytes=r.size_bytes,
                thumb_url=proxy_url_for(r.thumb_key, expires_hours=vault_service.LINK_MINUTES / 60.0) if r.thumb_key else None,
                same_file_count=copies.get(r.sha256, 1), cost=costs.get(r.actual_id), can_change=changeable, can_delete=changeable,
            )
        )
    return out


def _one(db: Session, membership: Membership, row: Receipt) -> ReceiptOut:
    return _outs(db, membership, [row])[0]


def _get(db: Session, membership: Membership, receipt_id: uuid.UUID, *, lock: bool = False) -> Receipt:
    try:
        return service.get(db, membership, receipt_id, lock=lock)
    except service.ReceiptNotFound as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(error)) from None


async def _scan(db: Session, membership: Membership, request: Request, filename: str, body: bytes) -> None:
    """Refuse the upload unless the scanner said the file is clean. A scanner that does not answer refuses it too: a
    file that was not checked must not look as if it was."""
    if not virus_scan_service.enabled():
        return
    try:
        result = await run_in_threadpool(virus_scan_service.scan, body)
    except virus_scan_service.ScanUnavailable as error:
        log.error("virus scan unavailable, receipt upload of %r refused: %s", filename, error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"“{filename}” was not saved because the virus scanner is not answering. Nothing was stored. "
            "Try again in a minute; if it keeps happening, ask an admin to check the scanner.",
        ) from None
    if not result.clean:
        audit.record(
            db, _actor(request, membership), membership.company, "receipt.upload_blocked",
            after={"name": filename, "signature": result.signature, "size_bytes": len(body)},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"“{filename}” was not saved: the virus scanner found {result.signature} in it. Nothing was stored. "
            "Check the file on the computer it came from, and ask an admin if you are unsure.",
        )


@router.get("/receipts", response_model=ReceiptList)
def list_receipts(
    state: Optional[str] = Query(default=None, alias="status", pattern="^(open|closed)$", description="open, or closed (booked and done)."),
    project_id: Optional[uuid.UUID] = Query(default=None),
    no_project: bool = Query(default=False),
    unpaid: bool = Query(default=False, description="Own money that has not been paid back, open or closed."),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_read),
):
    query = service.visible(db, membership)
    if state == "open":
        query = query.filter(Receipt.status == "open")
    elif state == "closed":
        query = query.filter(Receipt.status != "open")
    if project_id is not None:
        query = query.filter(Receipt.project_id == project_id)
    elif no_project:
        query = query.filter(Receipt.project_id.is_(None))
    if unpaid:
        query = query.filter(Receipt.paid_by == "own_pocket", Receipt.paid_back_at.is_(None))
    total = query.count()
    rows = query.order_by(Receipt.uploaded_at.desc(), Receipt.id).offset(offset).limit(limit).all()
    return ReceiptList(
        items=_outs(db, membership, rows), total=total, currency=membership.company.default_currency,
        sees_all=service.sees_all(membership), can_book=service.can_book(membership),
    )


@router.post("/receipts", response_model=ReceiptOut, status_code=status.HTTP_201_CREATED)
async def upload_receipt(
    request: Request,
    file: UploadFile = File(...),
    amount: str = Form(...),
    project_id: Optional[str] = Form(default=None, description="Empty or missing means no project."),
    note: Optional[str] = Form(default=None, max_length=2000),
    paid_by: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_capture),
):
    try:
        project = uuid.UUID(project_id) if project_id else None
    except ValueError:
        raise HTTPException(status_code=422, detail="That project was not found. Choose a project from the list.") from None
    chunks: list[bytes] = []
    size = 0
    while chunk := await file.read(1024 * 1024):
        size += len(chunk)
        if size > service.MAX_FILE_BYTES:
            raise HTTPException(
                status_code=422,
                detail=f"That file is larger than {service.MAX_FILE_BYTES // (1024 * 1024)} MB. Send a smaller file.",
            )
        chunks.append(chunk)
    body = b"".join(chunks)
    filename = file.filename or "receipt"
    if body:
        await _scan(db, membership, request, filename, body)
    row = _run(
        db,
        lambda: service.add(
            db, membership, filename=filename, body=body, project_id=project, amount=amount,
            note=note, paid_by=paid_by, actor=_actor(request, membership),
        ),
    )
    return _one(db, membership, row)


@router.get("/receipts/{receipt_id}", response_model=ReceiptOut)
def receipt_detail(receipt_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_read)):
    return _one(db, membership, _get(db, membership, receipt_id))


@router.get("/receipts/{receipt_id}/link", response_model=ReceiptLink)
def receipt_link(
    receipt_id: uuid.UUID,
    download: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_read),
):
    """A link to the file that works for five minutes."""
    row = _get(db, membership, receipt_id)
    return ReceiptLink(
        url=proxy_url_for(row.s3_key, expires_hours=vault_service.LINK_MINUTES / 60.0, download_filename=row.original_name if download else None),
        inline=row.s3_key.rsplit(".", 1)[-1] in vault_service.INLINE_EXTS,
    )


@router.get("/receipts/{receipt_id}/vat", response_model=ReceiptVat)
def receipt_vat(receipt_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_book)):
    """The total split at each VAT rate the company has, for the person booking to pick from."""
    row = _get(db, membership, receipt_id)
    found = scoped(db.query(TaxCode), membership).filter(TaxCode.is_active.is_(True)).with_entities(TaxCode.rate).distinct()
    rates = sorted({Decimal(rate) for (rate,) in found} | {Decimal(0)}, reverse=True)
    options = []
    for rate in rates:
        net = net_from_gross(row.amount, rate)
        options.append(ReceiptVatOption(rate=rate, net=net, vat=row.amount - net))
    return ReceiptVat(options=options)


@router.post("/receipts/{receipt_id}/paid-back", response_model=ReceiptOut)
def set_paid_back(
    receipt_id: uuid.UUID, body: ReceiptPaidBack, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_book),
):
    row = _get(db, membership, receipt_id, lock=True)
    _run(db, lambda: service.set_paid_back(db, membership, row, body.paid_back, actor=_actor(request, membership)))
    return _one(db, membership, row)


@router.patch("/receipts/{receipt_id}", response_model=ReceiptOut)
def update_receipt(
    receipt_id: uuid.UUID, body: ReceiptUpdate, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_capture),
):
    row = _get(db, membership, receipt_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    _run(db, lambda: service.update(db, membership, row, changes, actor=_actor(request, membership)))
    return _one(db, membership, row)


@router.delete("/receipts/{receipt_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_receipt(receipt_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_capture)):
    row = _get(db, membership, receipt_id, lock=True)
    _run(db, lambda: service.remove(db, membership, row, actor=_actor(request, membership)))


@router.post("/receipts/{receipt_id}/book", response_model=ReceiptOut)
def book_receipt(
    receipt_id: uuid.UUID, body: ReceiptBook, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_book),
):
    row = _get(db, membership, receipt_id, lock=True)
    _run(db, lambda: service.book(db, membership, row, actor=_actor(request, membership), **body.model_dump()))
    return _one(db, membership, row)


@router.post("/receipts/{receipt_id}/attach", response_model=ReceiptOut)
def attach_receipt(
    receipt_id: uuid.UUID, body: ReceiptAttach, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_book),
):
    row = _get(db, membership, receipt_id, lock=True)
    _run(db, lambda: service.attach(db, membership, row, budget_id=body.budget_id, actual_id=body.actual_id, actor=_actor(request, membership)))
    return _one(db, membership, row)


@router.post("/receipts/{receipt_id}/done", response_model=ReceiptOut)
def mark_done(receipt_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_book)):
    row = _get(db, membership, receipt_id, lock=True)
    _run(db, lambda: service.done(db, membership, row, actor=_actor(request, membership)))
    return _one(db, membership, row)


@router.post("/receipts/{receipt_id}/reopen", response_model=ReceiptOut)
def reopen_receipt(receipt_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_book)):
    row = _get(db, membership, receipt_id, lock=True)
    _run(db, lambda: service.reopen(db, membership, row, actor=_actor(request, membership)))
    return _one(db, membership, row)
