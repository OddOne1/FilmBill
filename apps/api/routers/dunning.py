"""Payment reminders (D276).

* `GET /dunning/overdue` and `GET/PUT /dunning/settings`: the late invoices
  with their reminder level, and the company's timing.
* `GET /invoices/{id}/reminder-draft?level=` and
  `POST /invoices/{id}/send-reminder`: the review-and-send window's two calls,
  the same shape as the invoice's own email routes.

**Permissions.** `invoices.view` reads the list and the settings;
`invoices.edit` sends a reminder; `company.settings.edit` changes the timing.
A missing permission is a 404, and so is another company's invoice (rule 6).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..models.document import Document
from ..schemas.dunning import (
    DunningSettingsIn,
    DunningSettingsOut,
    OverdueInvoice,
    OverdueList,
    ReminderLetterDraft,
    ReminderLetterPreview,
    ReminderQueued,
    ReminderSendRequest,
)
from ..schemas.quote import EarlierSend, EmailDraft, EmailSuggestion
from ..services import dunning_letter_service as letters, dunning_service as dunning, invoice_service as inv, mail_attachments
from . import quotes as base

router = APIRouter(tags=["invoices"])

_PDF = {200: {"content": {"application/pdf": {}}}}

can_view = require("invoices.view")
can_edit = require("invoices.edit")
can_settings = require("company.settings.edit")


def _settings_out(row) -> DunningSettingsOut:
    return DunningSettingsOut(
        level1_days=row.level1_days, level2_days=row.level2_days, level3_days=row.level3_days,
        interest_rate=format(row.interest_rate, "f") if row.interest_rate is not None else None,
    )


def _invoice(db: Session, membership: Membership, doc_id: uuid.UUID):
    row = inv.get(db, membership, doc_id, inv.INVOICE)
    if row is None:
        base._not_found()
    return row


@router.get("/dunning/settings", response_model=DunningSettingsOut)
def get_settings(db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    row = dunning.settings_for(db, membership.company.id)
    db.commit()
    return _settings_out(row)


@router.put("/dunning/settings", response_model=DunningSettingsOut)
def put_settings(
    body: DunningSettingsIn, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_settings)
):
    row = dunning.settings_for(db, membership.company.id)
    base._run(
        db,
        lambda: dunning.update_settings(
            db, row, level1_days=body.level1_days, level2_days=body.level2_days, level3_days=body.level3_days,
            interest_rate=body.interest_rate, actor=base._actor(request, membership),
        ),
    )
    db.refresh(row)
    return _settings_out(row)


@router.get("/dunning/overdue", response_model=OverdueList)
def list_overdue(db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    rows = dunning.overdue(db, membership)
    settings = dunning.settings_for(db, membership.company.id)
    db.commit()
    invoices = []
    for r in rows:
        doc = r["document"]
        summary = base._summaries(db, [doc])[0]
        invoices.append(
            OverdueInvoice(
                id=doc.id, number=doc.number, customer_name=summary.customer_name, project_name=summary.project_name,
                currency=doc.currency, gross=format(inv.gross_of(doc), "f"), open=format(r["open"], "f"),
                due_date=doc.due_date, days_overdue=r["days_overdue"], level=r["level"], last_sent_at=r["last_sent_at"],
                suggested_level=r["suggested_level"], interest=format(r["interest"], "f") if r["interest"] is not None else None,
                last_letter_id=r["last_letter_id"],
            )
        )
    return OverdueList(invoices=invoices, settings=_settings_out(settings))


@router.get("/invoices/{doc_id}/reminder-draft", response_model=EmailDraft)
def reminder_draft(
    doc_id: uuid.UUID,
    level: int = Query(ge=1, le=3),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The composer's starting point for a reminder. Sends nothing, writes nothing."""
    doc = _invoice(db, membership, doc_id)
    data = base._read(lambda: dunning.compose(db, membership, doc, level))
    return EmailDraft(
        **{**data, "suggestions": [EmailSuggestion(**s) for s in data["suggestions"]],
           "earlier": [EarlierSend(**e) for e in data["earlier"]]},
    )


@router.get("/invoices/{doc_id}/reminder-letter", response_model=ReminderLetterDraft)
def reminder_letter_draft(
    doc_id: uuid.UUID,
    level: int = Query(ge=1, le=3),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The payment date and texts a letter would start with. Writes nothing."""
    doc = _invoice(db, membership, doc_id)
    base._read(lambda: dunning.figures_for(db, membership, doc))
    return ReminderLetterDraft(pay_by=letters.default_pay_by(), texts=letters.text_options(db, doc, level))


@router.post("/invoices/{doc_id}/reminder-letter/preview", responses=_PDF)
def reminder_letter_preview(
    doc_id: uuid.UUID,
    body: ReminderLetterPreview,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """The letter as a PDF, to look at or to post. Stores and sends nothing."""
    doc = _invoice(db, membership, doc_id)
    pdf = base._run(
        db,
        lambda: letters.make_pdf(
            db, membership, doc, body.level, pay_by=body.pay_by,
            texts={"intro": body.intro_text, "closing": body.closing_text},
        ),
    )
    return base._pdf_response(pdf, letters.file_name(doc.language, doc.number))


@router.get("/dunning/notices/{notice_id}/letter", responses=_PDF)
def sent_letter(notice_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The letter that went with a sent reminder, byte for byte."""
    notice = letters.sent_letter(db, membership, notice_id)
    if notice is None:
        base._not_found()
    body = base._run(db, lambda: mail_attachments.fetch(notice.letter_key, notice.letter_sha256))
    doc = db.get(Document, notice.document_id)
    return base._pdf_response(body, letters.file_name(doc.language, doc.number))


@router.post("/invoices/{doc_id}/send-reminder", response_model=ReminderQueued, status_code=status.HTTP_202_ACCEPTED)
def send_reminder(
    doc_id: uuid.UUID,
    body: ReminderSendRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Queue the reminder. Answers at once: the mail worker sends it, and the
    invoice's Emails list and reminder level say what happened."""
    from ..tasks.celery_app import send_task_safe
    from ..tasks.email_tasks import send_document_email

    doc = _invoice(db, membership, doc_id)
    job = base._run(
        db,
        lambda: dunning.queue(
            db, membership, doc, body.level, to=body.to, cc=body.cc, subject=body.subject, body=body.body,
            copy_to_me=body.copy_to_me, send_again=body.send_again, actor=base._actor(request, membership),
            letter=body.letter.model_dump() if body.letter is not None else None,
        ),
    )
    send_task_safe(send_document_email, ", ".join(job["to"]), **job)
    return ReminderQueued()
