"""Purchase orders (PO1).

**Permissions.** `budgets.view` reads, `budgets.edit` writes, the same as the
costs the orders turn into: staff hold neither and get 404. Another company's
project, budget, order or supplier is a 404 too (rule 6). **No DELETE route**:
a draft that is not wanted is cancelled, an issued one is cancelled with a
reason, and both stay in the history.

Nothing here computes money (rule 2): a line's amount is the service's
`quantity × unit_price` rounded once, and the order total is their sum.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..models.party import Party
from ..models.project import BudgetLine, BudgetSection
from ..models.tax import TaxCode
from ..models.purchase_order import PurchaseOrder
from ..schemas.purchase_order import (
    PurchaseOrderCancel,
    PurchaseOrderCreate,
    PurchaseOrderLineOut,
    PurchaseOrderList,
    PurchaseOrderOut,
    PurchaseOrderUpdate,
    PurchaseOrderTaxCode,
)
from ..schemas.quote import EarlierSend, EmailDraft, EmailOut, EmailSuggestion, SendEmailRequest, TextOptions
from ..services import purchase_order_email_service as order_mail
from ..services import purchase_order_print as order_print
from ..services import purchase_order_service as service
from ..services import quote_service
from ..services.document_pdf import pdf_from_rendered
from ..services.permissions import scoped
from . import quotes as base

router = APIRouter(tags=["budgets"])

can_view = require("budgets.view")
can_edit = require("budgets.edit")


def _out(db: Session, rows: list[PurchaseOrder]) -> list[PurchaseOrderOut]:
    lines = service.lines_of(db, [r.id for r in rows])
    all_lines = [l for ls in lines.values() for l in ls]
    commitments = service.commitments_by_line(db, [l.id for l in all_lines])
    suppliers = {
        p.id: p.name for p in db.query(Party).filter(Party.id.in_({r.party_id for r in rows}))
    } if rows else {}
    sections = {
        s.id: s.name for s in db.query(BudgetSection).filter(BudgetSection.id.in_({l.section_id for l in all_lines}))
    } if all_lines else {}
    budget_lines = {
        b.id: b.description for b in db.query(BudgetLine).filter(BudgetLine.id.in_({l.line_id for l in all_lines if l.line_id}))
    } if any(l.line_id for l in all_lines) else {}
    code_ids = {l.tax_code_id for l in all_lines if l.tax_code_id}
    codes = {c.id: c for c in db.query(TaxCode).filter(TaxCode.id.in_(code_ids))} if code_ids else {}
    mail = order_mail.mail_rows(db, [r.id for r in rows])
    mail_names = quote_service.user_names(db, [m.user_id for m in mail])
    emails: dict[uuid.UUID, list[EmailOut]] = {}
    revisions = {r.id: r.revision for r in rows}
    for m in mail:
        emails.setdefault(m.purchase_order_id, []).append(
            EmailOut(
                id=m.id, at=m.created_at, version=revisions[m.purchase_order_id],
                status=m.status if m.status in ("queued", "sent", "failed") else "failed",
                to=m.to_address, user_name=mail_names.get(m.user_id), attempts=m.attempts,
                detail=m.detail if m.status == "failed" else None,
            )
        )
    out = []
    for row in rows:
        mine = lines[row.id]
        frozen = (row.snapshot or {}).get("vat") if row.status != "draft" else None
        taxed = (Decimal(frozen["vat"]), Decimal(frozen["gross"])) if frozen else service.vat_of(db, mine)
        status_word = service.effective_status(row, [commitments[l.id] for l in mine if l.id in commitments])
        out.append(
            PurchaseOrderOut(
                id=row.id, project_id=row.project_id, budget_id=row.budget_id, party_id=row.party_id,
                supplier_name=suppliers.get(row.party_id), number=row.number, revision=row.revision, status=status_word,
                order_date=row.order_date, delivery_note=row.delivery_note, payment_terms=row.payment_terms,
                notes_to_supplier=row.notes_to_supplier, cancel_reason=row.cancel_reason,
                intro_text=row.intro_text, closing_text=row.closing_text, issued_at=row.issued_at,
                cancelled_at=row.cancelled_at, total=service.total_of(mine), created_at=row.created_at,
                vat=taxed[0] if taxed else None, gross=taxed[1] if taxed else None,
                emails=emails.get(row.id, []), email_pending=any(e.status == "queued" for e in emails.get(row.id, [])),
                lines=[
                    PurchaseOrderLineOut(
                        id=l.id, position=l.position, description=l.description, quantity=l.quantity, unit=l.unit,
                        unit_price=l.unit_price, amount=l.amount, section_id=l.section_id,
                        section_name=sections.get(l.section_id), line_id=l.line_id,
                        line_description=budget_lines.get(l.line_id) if l.line_id else None,
                        tax_code_id=l.tax_code_id, tax_code=codes[l.tax_code_id].code if l.tax_code_id else None,
                        tax_rate=codes[l.tax_code_id].rate if l.tax_code_id else None,
                        commitment_id=commitments[l.id].id if l.id in commitments else None,
                    )
                    for l in mine
                ],
            )
        )
    return out


def _order(db: Session, membership: Membership, order_id: uuid.UUID) -> PurchaseOrder:
    row = service.get(db, membership, order_id)
    if row is None:
        base._not_found()
    return row


@router.get("/projects/{project_id}/purchase-orders", response_model=PurchaseOrderList)
def list_orders(project_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    if service.project_of(db, membership, project_id) is None:
        base._not_found()
    options = (
        scoped(db.query(TaxCode), membership).filter(TaxCode.is_active.is_(True)).order_by(TaxCode.code).all()
    )
    return PurchaseOrderList(
        orders=_out(db, service.for_project(db, membership, project_id)),
        tax_codes=[PurchaseOrderTaxCode(id=c.id, code=c.code, name=c.name, rate=c.rate) for c in options],
    )


@router.get("/projects/{project_id}/purchase-order-texts", response_model=TextOptions)
def order_texts(
    project_id: uuid.UUID, party_id: uuid.UUID, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The intro and closing texts an order to this supplier can take, in the
    language it would be printed in. Reads only."""
    project = service.project_of(db, membership, project_id)
    supplier = scoped(db.query(Party), membership).filter(Party.id == party_id).first()
    if project is None or supplier is None:
        base._not_found()
    _language, options = order_print.text_options(db, membership.company, supplier, project, membership.user)
    return TextOptions(options=options, variables=list(quote_service.variables_for("intro", order_print.DOC_TYPE)))


@router.get("/purchase-orders/{order_id}", response_model=PurchaseOrderOut)
def get_order(order_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    return _out(db, [_order(db, membership, order_id)])[0]


@router.post("/projects/{project_id}/purchase-orders", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    project_id: uuid.UUID, body: PurchaseOrderCreate, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    project = service.project_of(db, membership, project_id)
    if project is None:
        base._not_found()
    row = base._run(
        db,
        lambda: service.create(
            db, membership, project, budget_id=body.budget_id, party_id=body.party_id, order_date=body.order_date,
            delivery_note=body.delivery_note, payment_terms=body.payment_terms, notes_to_supplier=body.notes_to_supplier,
            lines=body.lines, actor=base._actor(request, membership),
            intro_text=body.intro_text, closing_text=body.closing_text,
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.put("/purchase-orders/{order_id}", response_model=PurchaseOrderOut)
def update_order(
    order_id: uuid.UUID, body: PurchaseOrderUpdate, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _order(db, membership, order_id)
    base._run(
        db,
        lambda: service.update(
            db, membership, row, party_id=body.party_id, order_date=body.order_date, delivery_note=body.delivery_note,
            payment_terms=body.payment_terms, notes_to_supplier=body.notes_to_supplier, lines=body.lines,
            actor=base._actor(request, membership),
            intro_text=body.intro_text, closing_text=body.closing_text,
        ),
    )
    db.refresh(row)
    return _out(db, [row])[0]


@router.post("/purchase-orders/{order_id}/issue", response_model=PurchaseOrderOut)
def issue_order(
    order_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)
):
    row = _order(db, membership, order_id)
    base._run(db, lambda: service.issue(db, membership, row, actor=base._actor(request, membership)))
    db.refresh(row)
    return _out(db, [row])[0]


@router.get("/purchase-orders/{order_id}/pdf", responses={200: {"content": {"application/pdf": {}}}})
def order_pdf(order_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """A draft as a watermarked preview; an issued or cancelled order as the
    PDF made at issue, byte for byte."""
    row = _order(db, membership, order_id)

    def make() -> bytes:
        if row.number is None:
            rendered, _ = order_print.render(db, row.company_id, order_print.print_data(db, row, draft=True))
            return pdf_from_rendered(rendered)
        if row.pdf_key is None:
            # Issued before orders had a PDF: made once, now, and kept.
            order_print.freeze(db, row)
        return order_print.stored(row)

    body = base._run(db, make)
    return base._pdf_response(body, f"{row.number or 'purchase-order-draft'}.pdf".replace("/", "-"))


@router.post("/purchase-orders/{order_id}/cancel", response_model=PurchaseOrderOut)
def cancel_order(
    order_id: uuid.UUID, body: PurchaseOrderCancel, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _order(db, membership, order_id)
    base._run(db, lambda: service.cancel(db, membership, row, reason=body.reason, actor=base._actor(request, membership)))
    db.refresh(row)
    return _out(db, [row])[0]


# ─── Sending to the supplier (DD5b) ──────────────────────────────────────────


def _with_pdf(db: Session, row: PurchaseOrder) -> None:
    """An order issued before orders had a PDF gets it now."""
    if not row.pdf_key:
        base._run(db, lambda: order_print.freeze(db, row))


@router.get("/purchase-orders/{order_id}/email-draft", response_model=EmailDraft)
def email_draft(order_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """The send window's starting point: the supplier's addresses, the
    company's wording filled in, the attachment. Sends nothing."""
    row = _order(db, membership, order_id)
    base._run(db, lambda: order_mail.require_sendable(row))
    _with_pdf(db, row)
    data = base._read(lambda: order_mail.compose(db, membership, row))
    return EmailDraft(
        **{**data, "suggestions": [EmailSuggestion(**s) for s in data["suggestions"]],
           "earlier": [EarlierSend(**e) for e in data["earlier"]]},
    )


@router.post("/purchase-orders/{order_id}/send-email", response_model=PurchaseOrderOut, status_code=status.HTTP_202_ACCEPTED)
def send_email(
    order_id: uuid.UUID, body: SendEmailRequest, request: Request, db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Queue the order's stored PDF for sending. Answers at once: the mail
    worker sends it, and the order's `emails` list says what happened."""
    from ..tasks.celery_app import send_task_safe
    from ..tasks.email_tasks import send_purchase_order_email

    row = _order(db, membership, order_id)
    base._run(db, lambda: order_mail.require_sendable(row))
    _with_pdf(db, row)
    job = base._run(
        db,
        lambda: order_mail.queue(
            db, membership, row, to=body.to, cc=body.cc, subject=body.subject, body=body.body,
            copy_to_me=body.copy_to_me, send_again=body.send_again, actor=base._actor(request, membership),
        ),
    )
    # After the commit: the worker must find the order as it was checked.
    send_task_safe(send_purchase_order_email, ", ".join(job["to"]), **job)
    db.refresh(row)
    detail = _out(db, [row])[0]
    detail.email_pending = True
    return detail
