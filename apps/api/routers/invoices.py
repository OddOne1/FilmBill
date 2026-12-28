"""Invoices and credit notes (I1).

The same document as a quote, so the same editing routes, served under
`/invoices/{id}` and `/credit-notes/{id}`; one builder writes both sets so
they cannot drift apart. What is only an invoice's: creating one from a quote
or from nothing, payments, starting a credit note, copying to a new draft.
What is only a credit note's: nothing — it is made from its invoice, and its
lines are edited like any other.

**Permissions.** `invoices.view` (owner, admin, accountant, producer) reads
the lists, the documents, previews, the draft PDF and the stored PDF.
`invoices.edit` (owner, admin, producer) creates and changes drafts, marks
sent, starts credit notes and copies. `payments.record` (owner, admin,
accountant, producer) records and voids payments. Finalizing also needs
`documents.finalize`. A missing permission is a 404 (rule 6), and so is a
document, quote, customer, project, line or payment of another company.

**No DELETE route.** A draft line is removed softly and audited; a finalized
document is never changed — its PDF route serves the bytes stored at
finalize, checked against their SHA-256 — and a payment is voided, not
deleted.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import Membership, require
from ..models.document import Document, DocumentVersion
from ..models.project import ProjectStop
from ..schemas.invoice import (
    InvoiceOvertimeSheet,
    BillingItemIn,
    BillingItemOut,
    BillingItemPatch,
    BillingPlanIn,
    BillingSplitIn,
    BillingSplitOut,
    BillingPlanOut,
    CreditNoteCreate,
    DocumentRef,
    InvoiceCreate,
    EInvoiceInfo,
    InvoiceDetail,
    InvoiceFinalizeCheck,
    InvoiceFinalizeRequest,
    InvoiceFromQuote,
    InvoiceList,
    InvoiceSummary,
    InvoiceUpdate,
    PaymentIn,
    PaymentOut,
    PaymentVoid,
)
from ..schemas.quote import (
    AdjustmentIn,
    GroupCreate,
    GroupRemove,
    GroupUpdate,
    LineCreate,
    LineUpdate,
    MoveRequest,
    NoteRequest,
    PickOption,
    PickOptions,
    PickRequest,
    PreviewResponse,
    TextOptions,
    EmailDraft,
    SendEmailRequest,
)
from ..services import audit, billing_plan_service as plans, einvoice_service, invoice_service as inv, quote_service as service
from ..services import overtime_pdf_service as overtime_pdf
from ..services.document_pdf import pdf_from_rendered
from ..services.pdf_service import PdfRenderError
from . import quotes as base

can_view = require("invoices.view")
can_edit = require("invoices.edit")
can_pay = require("payments.record")

#: What each document type's PDF file is called when it is a draft.
DRAFT_NAMES = {"invoice": "invoice-draft.pdf", "credit_note": "credit-note-draft.pdf"}


def _doc(db: Session, membership: Membership, doc_id: uuid.UUID, doc_type: str) -> Document:
    row = inv.get(db, membership, doc_id, doc_type)
    if row is None:
        base._not_found()
    return row


def _xml_response(xml: bytes, filename: str) -> Response:
    return Response(
        content=xml, media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


def _ref(db: Session, row: Document, figures=None) -> DocumentRef:
    return DocumentRef(
        id=row.id, type=row.type, number=row.number, version=row.version, status=row.status,
        display_status=inv.derived_status(row, figures) if row.type == inv.INVOICE else service.display_status(row),
        gross=(row.totals or {}).get("gross"), document_date=row.document_date,
    )


def _summaries(db: Session, pairs) -> list[InvoiceSummary]:
    rows = [row for row, _ in pairs]
    plain = {s.id: s for s in base._summaries(db, rows)}
    out = []
    for row, figures in pairs:
        summary = plain[row.id]
        data = summary.model_dump()
        data["display_status"] = inv.derived_status(row, figures)
        out.append(
            InvoiceSummary(
                **data, type=row.type, due_date=row.due_date,
                paid=format(figures.paid, "f") if figures else None,
                credited=format(figures.credited, "f") if figures else None,
                open=format(figures.open, "f") if figures and row.status != "draft" else None,
            )
        )
    return out


def _e_invoice(db: Session, doc: Document) -> Optional[EInvoiceInfo]:
    if doc.status == "draft":
        return None
    version = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).first()
    if version is None:
        return None
    return EInvoiceInfo(
        pdf_conformance=version.pdf_conformance, embedded=version.einvoice_xml_key is not None,
        xrechnung=version.xrechnung_key is not None, note=version.einvoice_note,
    )


def _detail(db: Session, membership: Membership, doc: Document) -> InvoiceDetail:
    quote_detail = base._detail(db, membership, doc)
    figures = inv.amounts_for(db, [doc]).get(doc.id)
    data = quote_detail.model_dump()
    data["display_status"] = inv.derived_status(doc, figures)
    data["budget_from_quote_reason"] = None
    data["linked_budget"] = None
    names = service.user_names(db, [p.created_by for p in inv.payments_of(db, doc)])
    source = db.get(Document, doc.source_document_id) if doc.source_document_id else None
    if source is not None and source.company_id != doc.company_id:
        source = None
    warnings = list(data.get("warnings") or [])
    if doc.type == inv.INVOICE and doc.status == "draft" and source is not None:
        for other in inv.invoices_from(db, source):
            if doc.billing_item_id is None and other.id != doc.id and other.status != "draft":
                warnings.append(f"Invoice {other.number} was already made from the same quote. Check that this is not billed twice.")
    data["warnings"] = list(dict.fromkeys(warnings))
    notes = inv.credit_notes_of(db, doc) if doc.type == inv.INVOICE else []
    item = plans.item_of(db, doc)
    return InvoiceDetail(
        **data,
        type=doc.type,
        due_date=doc.due_date,
        paid=format(figures.paid, "f") if figures else None,
        credited=format(figures.credited, "f") if figures else None,
        open=format(figures.open, "f") if figures and doc.status != "draft" else None,
        credit_reason=doc.credit_reason,
        service_date_assumed=bool(doc.service_date_assumed),
        source=_ref(db, source) if source is not None else None,
        payments=[
            PaymentOut(
                id=p.id, paid_on=p.paid_on, amount=format(p.amount, "f"), method=p.method, note=p.note,
                created_at=p.created_at, created_by_name=names.get(p.created_by), voided=p.voided_at is not None,
                void_reason=p.void_reason,
            )
            for p in inv.payments_of(db, doc)
        ],
        credit_notes=[_ref(db, n) for n in notes],
        credit_refusal=inv.credit_refusal(db, doc) if doc.type == inv.INVOICE else None,
        creditable=format(inv.creditable(db, doc), "f") if doc.type == inv.INVOICE and doc.status != "draft" else None,
        e_invoice=_e_invoice(db, doc),
        plan_quote=_ref(db, source) if item is not None and source is not None else None,
        plan_item_label=item.label if item is not None else None,
        plan_kind=item.kind if item is not None else None,
        **plans.lines_state(db, doc),
    )


def build(prefix: str, doc_type: str, tag: str) -> APIRouter:
    """The routes of one document type. `prefix` is `/invoices` or
    `/credit-notes`; every handler resolves its document with `doc_type`, so
    an invoice's id on the credit-note route is a 404, and the other way."""
    router = APIRouter(tags=[tag])
    item = prefix + "/{doc_id}"

    # ─── Lists ──────────────────────────────────────────────────────────────

    @router.get(prefix, response_model=InvoiceList, name=f"list_{doc_type}s")
    def list_documents(
        q: Optional[str] = Query(default=None, max_length=200),
        status_filter: Optional[str] = Query(default=None, alias="status", max_length=32),
        project_id: Optional[uuid.UUID] = None,
        party_id: Optional[uuid.UUID] = None,
        db: Session = Depends(get_db),
        membership: Membership = Depends(can_view),
    ):
        pairs = inv.search(
            db, membership, doc_type=doc_type, q_text=q, status=status_filter, project_id=project_id, party_id=party_id,
        )
        return InvoiceList(documents=_summaries(db, pairs))

    @router.get(item, response_model=InvoiceDetail, name=f"get_{doc_type}")
    def get_document(doc_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
        return _detail(db, membership, _doc(db, membership, doc_id, doc_type))

    @router.patch(item, response_model=InvoiceDetail, name=f"update_{doc_type}")
    def update_document(
        doc_id: uuid.UUID,
        body: InvoiceUpdate,
        request: Request,
        db: Session = Depends(get_db),
        membership: Membership = Depends(can_edit),
    ):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(
            db,
            lambda: inv.update_header(db, membership, doc, body.model_dump(exclude_unset=True), actor=base._actor(request, membership)),
        )
        return _detail(db, membership, doc)

    # ─── The editor: the quote's, on this document ──────────────────────────

    @router.post(item + "/lines", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name=f"add_line_{doc_type}")
    def add_line(doc_id: uuid.UUID, body: LineCreate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: service.add_line(db, membership, doc, body.model_dump(exclude_unset=True), actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    @router.patch(item + "/lines/{line_id}", response_model=InvoiceDetail, name=f"update_line_{doc_type}")
    def update_line(doc_id: uuid.UUID, line_id: uuid.UUID, body: LineUpdate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(
            db,
            lambda: service.update_line(
                db, membership, doc, service.line_of(db, doc, line_id), body.model_dump(exclude_unset=True), actor=base._actor(request, membership),
            ),
        )
        return _detail(db, membership, doc)

    @router.post(item + "/lines/{line_id}/remove", response_model=InvoiceDetail, name=f"remove_line_{doc_type}")
    def remove_line(doc_id: uuid.UUID, line_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: service.remove_line(db, doc, service.line_of(db, doc, line_id), actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    @router.get(item + "/pick-options", response_model=PickOptions, name=f"pick_options_{doc_type}")
    def pick_options(doc_id: uuid.UUID, q: Optional[str] = Query(default=None, max_length=200), db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        return PickOptions(options=[PickOption(**o) for o in service.pick_options(db, membership, doc, q)])

    @router.post(item + "/lines/pick", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name=f"add_picked_{doc_type}")
    def add_picked_lines(doc_id: uuid.UUID, body: PickRequest, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(
            db,
            lambda: service.add_picked(
                db, membership, doc, group_id=body.group_id, picks=[p.model_dump() for p in body.picks], days=body.days,
                actor=base._actor(request, membership),
            ),
        )
        return _detail(db, membership, doc)

    @router.post(item + "/groups", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name=f"add_group_{doc_type}")
    def add_group(doc_id: uuid.UUID, body: GroupCreate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: service.add_group(db, doc, body.model_dump(exclude_unset=True), actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    @router.post(item + "/groups/{group_id}/remove", response_model=InvoiceDetail, name=f"remove_group_{doc_type}")
    def remove_group(doc_id: uuid.UUID, group_id: uuid.UUID, body: GroupRemove, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: service.remove_group(db, doc, group_id, body.lines, actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    @router.patch(item + "/groups/{group_id}", response_model=InvoiceDetail, name=f"update_group_{doc_type}")
    def update_group(doc_id: uuid.UUID, group_id: uuid.UUID, body: GroupUpdate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: service.update_group(db, doc, group_id, body.model_dump(exclude_unset=True), actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    @router.post(item + "/move", response_model=InvoiceDetail, name=f"move_{doc_type}")
    def move(doc_id: uuid.UUID, body: MoveRequest, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(
            db,
            lambda: service.move(
                db, doc, kind=body.kind, item_id=body.id, to_group_id=body.group_id, index=body.index, actor=base._actor(request, membership),
            ),
        )
        return _detail(db, membership, doc)

    @router.post(item + "/adjustments", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name=f"add_adjustment_{doc_type}")
    def add_adjustment(doc_id: uuid.UUID, body: AdjustmentIn, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: service.add_adjustment(db, doc, body.model_dump(exclude_unset=True), actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    @router.patch(item + "/adjustments/{adjustment_id}", response_model=InvoiceDetail, name=f"update_adjustment_{doc_type}")
    def update_adjustment(doc_id: uuid.UUID, adjustment_id: uuid.UUID, body: AdjustmentIn, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(
            db,
            lambda: service.update_adjustment(
                db, doc, service.adjustment_of(db, doc, adjustment_id), body.model_dump(exclude_unset=True), actor=base._actor(request, membership),
            ),
        )
        return _detail(db, membership, doc)

    @router.post(item + "/adjustments/{adjustment_id}/remove", response_model=InvoiceDetail, name=f"remove_adjustment_{doc_type}")
    def remove_adjustment(doc_id: uuid.UUID, adjustment_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: service.remove_adjustment(db, doc, service.adjustment_of(db, doc, adjustment_id), actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    # ─── Preview, PDFs, finalize ────────────────────────────────────────────

    @router.get(item + "/text-options", response_model=TextOptions, name=f"text_options_{doc_type}")
    def text_options(doc_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
        """The texts this document's boxes can take, in its language."""
        doc = _doc(db, membership, doc_id, doc_type)
        return TextOptions(options=service.text_options(db, doc), variables=list(service.variables_for("intro", doc.type)))

    @router.get(item + "/preview", response_model=PreviewResponse, name=f"preview_{doc_type}")
    def preview(doc_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
        """The HTML the PDF is made from: a draft rendered now with its
        watermark, a finalized one from its stored snapshot."""
        doc = _doc(db, membership, doc_id, doc_type)
        if doc.status == "draft":
            rendered, computed = base._read(lambda: service.render_draft(db, doc))
            return PreviewResponse(html=rendered.html, warnings=list(rendered.warnings) + computed.problems)
        version = base._read(lambda: service.stored_version(db, doc))
        rendered = service.render_version(db, doc.company_id, version)
        return PreviewResponse(html=rendered.html, warnings=list(rendered.warnings))

    @router.get(item + "/draft.pdf", responses={200: {"content": {"application/pdf": {}}}}, name=f"draft_pdf_{doc_type}")
    def draft_pdf(doc_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
        doc = _doc(db, membership, doc_id, doc_type)
        if doc.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"This {service.noun(doc)} is finalized. Download its stored PDF instead.",
            )
        rendered, _ = base._read(lambda: service.render_draft(db, doc))
        try:
            pdf = pdf_from_rendered(rendered)
        except PdfRenderError:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=base.PDF_FAILED) from None
        return base._pdf_response(pdf, DRAFT_NAMES[doc_type])

    @router.get(item + "/finalize-check", response_model=InvoiceFinalizeCheck, name=f"finalize_check_{doc_type}")
    def finalize_check(doc_id: uuid.UUID, document_date: Optional[date] = None, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        return InvoiceFinalizeCheck(**base._read(lambda: inv.finalize_check(db, membership, doc, document_date)))

    @router.post(item + "/finalize", response_model=InvoiceDetail, name=f"finalize_{doc_type}")
    def finalize(doc_id: uuid.UUID, body: InvoiceFinalizeRequest, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        if not membership.can("documents.finalize"):
            base._not_found()
        doc = _doc(db, membership, doc_id, doc_type)
        done = base._run(
            db,
            lambda: inv.finalize(
                db, membership, doc, document_date=body.document_date, due_date=body.due_date,
                confirm_out_of_order=body.confirm_out_of_order, actor=base._actor(request, membership),
                confirm_service_date=body.confirm_service_date,
            ),
        )
        return _detail(db, membership, done)

    @router.get(item + "/pdf", responses={200: {"content": {"application/pdf": {}}}}, name=f"stored_pdf_{doc_type}")
    def stored_pdf(doc_id: uuid.UUID, request: Request, log_download: bool = True, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
        """The PDF stored at finalize, byte for byte. Each download is logged;
        the review window passes `log_download=false` to look without logging."""
        doc = _doc(db, membership, doc_id, doc_type)
        body, version = base._run(db, lambda: service.stored_pdf(db, doc, actor=base._actor(request, membership), log_download=log_download))
        return base._pdf_response(body, f"{version.number}.pdf")

    @router.get(item + "/e-invoice.xml", responses={200: {"content": {"application/xml": {}}}}, name=f"e_invoice_xml_{doc_type}")
    def e_invoice_xml(doc_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
        """The structured data inside the stored PDF (Factur-X / ZUGFeRD, EN 16931), as its own file."""
        doc = _doc(db, membership, doc_id, doc_type)
        body, version = base._run(db, lambda: einvoice_service.stored_xml(db, doc, einvoice_service.EMBEDDED))
        return _xml_response(body, f"{version.number}-factur-x.xml")

    @router.get(item + "/xrechnung.xml", responses={200: {"content": {"application/xml": {}}}}, name=f"xrechnung_xml_{doc_type}")
    def xrechnung_xml(doc_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
        """The XRechnung file made for a customer with a Leitweg-ID."""
        doc = _doc(db, membership, doc_id, doc_type)
        body, version = base._run(db, lambda: einvoice_service.stored_xml(db, doc, einvoice_service.XRECHNUNG_FILE))
        return _xml_response(body, f"{version.number}-xrechnung.xml")

    @router.post(item + "/mark-sent", response_model=InvoiceDetail, name=f"mark_sent_{doc_type}")
    def mark_sent(doc_id: uuid.UUID, body: NoteRequest, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: service.mark_sent(db, doc, body.note, actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    # ─── Email (I2): Q3's composer and worker, on this document ─────────────

    @router.get(item + "/email-draft", response_model=EmailDraft, name=f"email_draft_{doc_type}")
    def email_draft(doc_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """The composer's starting point. Sends nothing, writes nothing."""
        return base.email_draft_for(db, membership, _doc(db, membership, doc_id, doc_type))

    if doc_type == service.INVOICE:

        @router.get(item + "/overtime-sheets", response_model=list[InvoiceOvertimeSheet], name="invoice_overtime_sheets")
        def overtime_sheets(doc_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
            """The approved overtime sheets on this invoice, which can be attached when it is sent."""
            doc = _doc(db, membership, doc_id, doc_type)
            return [InvoiceOvertimeSheet(id=s.id, title=s.title) for s in overtime_pdf.sheets_on(db, doc)]

    @router.post(item + "/send-email", response_model=InvoiceDetail, status_code=status.HTTP_202_ACCEPTED, name=f"send_email_{doc_type}")
    def send_email(
        doc_id: uuid.UUID,
        body: SendEmailRequest,
        request: Request,
        db: Session = Depends(get_db),
        membership: Membership = Depends(can_edit),
    ):
        """Queue the stored PDF for sending. Answers at once: the mail worker
        sends it, and the document's `emails` list says what happened."""
        doc = _doc(db, membership, doc_id, doc_type)
        base.queue_email_for(db, membership, request, doc, body)
        detail = _detail(db, membership, doc)
        # The dispatcher writes the `queued` row a moment after this answer;
        # the page must already poll.
        detail.email_pending = True
        return detail

    @router.post(item + "/discard", response_model=InvoiceDetail, name=f"discard_{doc_type}")
    def discard_invoice(doc_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """Delete a draft invoice or credit note. It leaves every list and has
        no number to leave a gap; a plan invoice's milestone is free again.
        The audit log keeps what was deleted. A finalized one is a 409 unless
        the caller is an owner or admin and an invoice was never sent (D286);
        otherwise it is cancelled with a credit note. The answer is the
        document's own shape, one last time."""
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: plans.discard_draft(
            db, doc, actor=base._actor(request, membership), allow_finalized=membership.can("documents.delete_finalized"),
        ))
        db.refresh(doc)
        return _detail(db, membership, doc)

    if doc_type != inv.INVOICE:
        return router

    # ─── Only an invoice's ──────────────────────────────────────────────────

    @router.post(item + "/additions", response_model=InvoiceDetail, name="start_additions")
    def start_additions(doc_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """Open "Changes and additions" (Section B) on a draft final invoice of
        a billing plan. Idempotent. The lines go in with the ordinary line
        routes, into the group this answer names (`additions_group_id`)."""
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: plans.ensure_additions_group(db, doc, actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    @router.post(prefix, response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name="create_invoice")
    def create_invoice(body: InvoiceCreate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        party_row = service.party(db, membership, body.party_id)
        project_row = service.project(db, membership, body.project_id) if body.project_id else None
        if party_row is None or (body.project_id and project_row is None):
            base._not_found()
        doc = base._run(
            db,
            lambda: inv.create(
                db, membership, party_row=party_row, language=body.language, project_row=project_row, title=body.title,
                actor=base._actor(request, membership),
            ),
        )
        return _detail(db, membership, doc)

    @router.post("/quotes/{quote_id}/invoice", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name="create_invoice_from_quote")
    def create_invoice_from_quote(quote_id: uuid.UUID, body: InvoiceFromQuote, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """The quote's own permission is needed to read it: a person who may
        not see quotes cannot turn one into an invoice (404)."""
        if not membership.can("quotes.view"):
            base._not_found()
        quote_row = service.quote(db, membership, quote_id)
        if quote_row is None:
            base._not_found()
        doc = base._run(db, lambda: inv.create_from_quote(db, membership, quote_row, actor=base._actor(request, membership), language=body.language))
        return _detail(db, membership, doc)

    @router.post(item + "/copy", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name="copy_invoice")
    def copy_invoice(doc_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """A new draft with this invoice's lines — to re-issue it after a credit note."""
        doc = _doc(db, membership, doc_id, doc_type)
        copy = base._run(db, lambda: inv.copy_invoice(db, membership, doc, actor=base._actor(request, membership)))
        return _detail(db, membership, copy)

    @router.post(item + "/credit-note", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name="create_credit_note")
    def create_credit_note(doc_id: uuid.UUID, body: CreditNoteCreate, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """Start a credit note (Storno): a draft with every line negated.
        The answer is the CREDIT NOTE; its `source` is this invoice."""
        doc = _doc(db, membership, doc_id, doc_type)
        note = base._run(db, lambda: inv.create_credit_note(db, membership, doc, reason=body.reason, actor=base._actor(request, membership)))
        return _detail(db, membership, note)

    @router.post(item + "/payments", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name="record_payment")
    def record_payment(doc_id: uuid.UUID, body: PaymentIn, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_pay)):
        from decimal import Decimal

        doc = _doc(db, membership, doc_id, doc_type)
        base._run(
            db,
            lambda: inv.record_payment(
                db, doc, paid_on=body.paid_on, amount=Decimal(body.amount), method=body.method, note=body.note,
                actor=base._actor(request, membership), overpayment_reason=body.overpayment_reason,
            ),
        )
        return _detail(db, membership, doc)

    @router.post(item + "/payments/{payment_id}/void", response_model=InvoiceDetail, name="void_payment")
    def void_payment(doc_id: uuid.UUID, payment_id: uuid.UUID, body: PaymentVoid, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_pay)):
        doc = _doc(db, membership, doc_id, doc_type)
        base._run(db, lambda: inv.void_payment(db, doc, payment_id, body.reason, actor=base._actor(request, membership)))
        return _detail(db, membership, doc)

    # ─── The quote's billing plan (P3) ──────────────────────────────────────

    def plan_quote(db: Session, membership: Membership, quote_id: uuid.UUID) -> Document:
        """The quote's own permission is needed to read it (404 without it)."""
        if not membership.can("quotes.view"):
            base._not_found()
        row = service.quote(db, membership, quote_id)
        if row is None:
            base._not_found()
        return row

    @router.get("/quotes/{quote_id}/billing-plan", response_model=BillingPlanOut, name="get_billing_plan")
    def get_billing_plan(quote_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
        return _plan_out(db, membership, plan_quote(db, membership, quote_id))

    @router.put("/quotes/{quote_id}/billing-plan", response_model=BillingPlanOut, name="save_billing_plan")
    def save_billing_plan(quote_id: uuid.UUID, body: BillingPlanIn, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """Make the plan, or replace its list while no invoice exists for it."""
        row = plan_quote(db, membership, quote_id)
        base._run(db, lambda: plans.save_plan(db, membership, row, [i.model_dump() for i in body.items], actor=base._actor(request, membership)))
        return _plan_out(db, membership, row)

    @router.post("/quotes/{quote_id}/billing-plan/split-by-stop", response_model=BillingSplitOut, name="split_billing_plan_by_stop")
    def split_billing_plan_by_stop(quote_id: uuid.UUID, body: BillingSplitIn, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """Propose the rest of the plan split by stop, in proportion to the
        stops' own figures. Nothing is saved."""
        row = plan_quote(db, membership, quote_id)
        items = [i.model_dump() for i in body.items] or plans.default_items(row.language)
        return base._run(db, lambda: plans.split_by_stop(db, membership, row, items))

    @router.patch("/quotes/{quote_id}/billing-plan/items/{item_id}", response_model=BillingPlanOut, name="update_billing_item")
    def update_billing_item(quote_id: uuid.UUID, item_id: uuid.UUID, body: BillingItemPatch, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """Change a milestone that has no invoice yet."""
        row = plan_quote(db, membership, quote_id)
        base._run(db, lambda: plans.update_item(db, row, item_id, body.model_dump(exclude_unset=True), actor=base._actor(request, membership)))
        return _plan_out(db, membership, row)

    @router.post("/quotes/{quote_id}/billing-plan/remove", response_model=BillingPlanOut, name="remove_billing_plan")
    def remove_billing_plan(quote_id: uuid.UUID, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """Take the plan away while nothing is issued; its drafts are discarded."""
        row = plan_quote(db, membership, quote_id)
        base._run(db, lambda: plans.retire(db, row, actor=base._actor(request, membership)))
        return _plan_out(db, membership, row)

    @router.post("/quotes/{quote_id}/billing-plan/items/{item_id}/invoice", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED, name="create_plan_invoice")
    def create_plan_invoice(quote_id: uuid.UUID, item_id: uuid.UUID, body: InvoiceFromQuote, request: Request, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
        """The draft invoice of one milestone: the quote's lines, and a share
        or the balance on top."""
        row = plan_quote(db, membership, quote_id)
        doc = base._run(db, lambda: plans.create_invoice(db, membership, row, item_id, actor=base._actor(request, membership), language=body.language))
        return _detail(db, membership, doc)

    return router


def q_s(value) -> Optional[str]:
    return service._s(value)


def _plan_out(db: Session, membership: Membership, quote_row: Document) -> BillingPlanOut:
    plan = plans.plan_of(db, quote_row)
    refusal = plans.creation_refusal(db, quote_row)
    figures = (quote_row.totals or {})
    base_out = dict(refusal=refusal, service_net=figures.get("net"), service_gross=figures.get("gross"))
    suggestion = [BillingItemIn(**{**i, "percent": i["percent"]}) for i in plans.default_items(quote_row.language)]
    if plan is None:
        return BillingPlanOut(exists=False, suggestion=suggestion, **base_out)
    items = plans.items_of(db, plan)
    docs = plans.invoices_by_item(db, items)
    amounts = plans.forecast(db, quote_row, items, docs)
    stop_ids = {i.stop_id for i in items if i.stop_id}
    stop_names = {r.id: r.name for r in db.query(ProjectStop).filter(ProjectStop.id.in_(stop_ids))} if stop_ids else {}
    out = []
    for item in items:
        doc = docs.get(item.id)
        net, gross = amounts.get(item.id, (None, None))
        out.append(
            BillingItemOut(
                id=item.id, position=item.position, label=item.label, kind=item.kind,
                percent=plans.percent_text(item.percent), amount=q_s(item.amount), trigger=item.trigger, due_on=item.due_on,
                stop_id=item.stop_id, stop_name=stop_names.get(item.stop_id),
                invoice=_ref(db, doc) if doc is not None else None,
                blocked_reason=plans.blocked_reason(db, item, items, docs),
                net=net, gross=gross,
            )
        )
    return BillingPlanOut(
        exists=True, id=plan.id, items=out, replaceable=not docs, suggestion=suggestion, **base_out,
    )


invoices_router = build("/invoices", "invoice", "invoices")
credit_notes_router = build("/credit-notes", "credit_note", "credit-notes")
