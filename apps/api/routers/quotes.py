"""Quotes (Q1): made from a budget, edited as a draft, numbered at finalize.

**Permissions.** `quotes.view` (owner, admin, accountant, producer — the
people who see a budget's prices) reads quotes, their preview, the draft PDF,
the stored PDF and the history. `quotes.edit` (owner, admin, producer)
creates and changes drafts, marks sent, accepts, declines, withdraws and
makes new versions; finalizing also needs `documents.finalize`. A missing
permission is a 404 (rule 6), and so is a quote, project, budget, contact,
line, group or adjustment of another company.

**No DELETE route.** A draft line is removed softly and audited; a quote is
withdrawn with a reason; a finalized version is never changed — its PDF route
serves the bytes stored at finalize, checked against their SHA-256.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..core.i18n import tr
from ..billing.documents.salutation import greeting
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..models.document import Document, DocumentText
from ..models.project import Budget, Project, ProjectStop
from ..schemas.quote import (
    AdjustmentIn,
    AdjustmentOut,
    BudgetOption,
    Confirm,
    DecisionRequest,
    DecisionResponse,
    DispatchOut,
    QuoteDeleted,
    DocumentTextIn,
    TextOptions,
    DocumentTextUpdate,
    DocumentTextCreate,
    DocumentTextList,
    DocumentTextOut,
    DocumentTextPreview,
    DocumentTextPreviewIn,
    EarlierSend,
    EmailDraft,
    EmailOut,
    EmailSuggestion,
    FinalizeCheck,
    FinalizeRequest,
    GroupCreate,
    GroupOut,
    GroupRemove,
    GroupUpdate,
    LineCreate,
    LineOut,
    LineUpdate,
    LinkedBudget,
    MoveRequest,
    NoteRequest,
    PickOption,
    PickOptions,
    PickRequest,
    PreviewResponse,
    QuoteCreate,
    QuoteDetail,
    QuoteInvoiceRef,
    QuoteList,
    QuoteOptions,
    QuoteSummary,
    QuoteUpdate,
    ReasonRequest,
    RecipientOut,
    RefreshCheck,
    SendEmailRequest,
    TaxCodeOption,
    TreeNode,
    VersionOut,
)
from ..models.document import TEXT_KINDS
from ..services import audit, invoice_service, quote_email_service as email_service, quote_service as service
from ..services.document_pdf import pdf_from_rendered
from ..services.pdf_service import PdfRenderError

router = APIRouter(tags=["quotes"])

can_view = require("quotes.view")
can_edit = require("quotes.edit")

PDF_FAILED = (
    "The PDF could not be made because the PDF service did not answer. "
    "Try again in a minute; if it keeps failing, tell your administrator."
)
PDF_CHANGED = (
    "The stored PDF of this quote no longer matches the file made at finalize. "
    "Do not send it; tell your administrator."
)
TEXT_TYPES = ("quote", "invoice", "credit_note", "purchase_order", "delivery_note", "equipment_list", "order_confirmation", "dunning_letter", "overtime_sheet", "letter")


def _not_found():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def _run(db: Session, call):
    """Run a write; map the service's refusals; commit only on success.

    A failure anywhere — a refusal, the PDF service, the store — rolls the
    whole transaction back, so a number taken at finalize is given back."""
    try:
        result = call()
    except service.QuoteConflict as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    except service.QuoteError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except PdfRenderError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=PDF_FAILED) from None
    except service.StoredPdfMismatch:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=PDF_CHANGED) from None
    except LookupError:
        db.rollback()
        _not_found()
    db.commit()
    return result


def _read(call):
    """A read that may still be refused (a draft that cannot be priced)."""
    try:
        return call()
    except service.QuoteConflict as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    except service.QuoteError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except LookupError:
        _not_found()


def _actor(request: Request, membership: Membership) -> audit.Actor:
    return audit.actor_from(request, membership=membership)


def _quote(db: Session, membership: Membership, quote_id: uuid.UUID) -> Document:
    row = service.quote(db, membership, quote_id)
    if row is None:
        _not_found()
    return row


# ─── Response shapes ────────────────────────────────────────────────────────


def _summaries(db: Session, rows: list[Document], *, price_drafts: bool = True) -> list[QuoteSummary]:
    """One summary per quote. A draft keeps no stored totals (they are the
    engine's until finalize), so the list prices each draft the way its own
    page does: otherwise a draft with lines shows "—" for Net and Gross."""
    tables = None
    project_ids = {r.project_id for r in rows if r.project_id}
    budget_ids = {r.source_budget_id for r in rows if r.source_budget_id}
    projects = {p.id: p.name for p in db.query(Project).filter(Project.id.in_(project_ids))} if project_ids else {}
    budgets = {b.id: b.name for b in db.query(Budget).filter(Budget.id.in_(budget_ids))} if budget_ids else {}
    stop_ids = {r.stop_id for r in rows if r.stop_id}
    stop_names = {s.id: s.name for s in db.query(ProjectStop).filter(ProjectStop.id.in_(stop_ids))} if stop_ids else {}
    out = []
    for row in rows:
        totals = row.totals or {}
        if price_drafts and row.status == "draft":
            tables = tables or service.tax_tables(db, row.company_id)
            try:
                totals = service.compute(db, row, tables=tables).totals or {}
            except service.QuoteError:
                totals = {}  # cannot be priced yet: the page says why, the list says nothing
        out.append(
            QuoteSummary(
                id=row.id,
                chain_id=row.chain_id,
                number=row.number,
                version=row.version,
                status=row.status,
                display_status=service.display_status(row),
                withdrawn=row.withdrawn_at is not None,
                customer_name=(row.recipient or {}).get("name"),
                project_id=row.project_id,
                project_name=projects.get(row.project_id),
                stop_id=row.stop_id,
                stop_name=stop_names.get(row.stop_id),
                budget_id=row.source_budget_id,
                budget_name=budgets.get(row.source_budget_id),
                net=totals.get("net"),
                gross=totals.get("gross"),
                currency=row.currency,
                document_date=row.document_date,
                valid_until=row.valid_until,
                created_at=row.created_at,
            )
        )
    return out


def _warnings(db: Session, membership: Membership, doc: Document, computed: Optional[service.Computed]) -> list[str]:
    """The tax engine's own warnings (an unverified VAT ID of a business
    abroad, a missing country), expiry, and the engine's calc warnings."""
    out = [text for _, text in service.tax_warnings(db, membership.company, doc)]
    if service.display_status(doc) == "expired":
        out.append("This quote's validity has passed. Accepting it is still possible; a new version sets a new date.")
    if computed is not None:
        out.extend(computed.warnings)
    return list(dict.fromkeys(out))


def _discard_state(db: Session, membership: Membership, doc: Document) -> dict:
    """What the delete button on the screen shows, from the same rule the route
    applies: a draft always; a document with a number only for an owner or
    admin, and the reason when it cannot be (shown beside the disabled button)."""
    if doc.status == "draft":
        return {"can_discard": True, "discard_finalized": False, "discard_refusal": None}
    if not membership.can("documents.delete_finalized") or doc.type == "credit_note":
        return {"can_discard": False, "discard_finalized": False, "discard_refusal": None}
    if doc.type == "quote" and doc.withdrawn_at is None:
        return {"can_discard": False, "discard_finalized": False, "discard_refusal": None}
    reason = service.finalized_refusal(db, doc)
    return {"can_discard": reason is None, "discard_finalized": True, "discard_refusal": reason}


def _detail(db: Session, membership: Membership, doc: Document) -> QuoteDetail:
    db.refresh(doc)
    summary = _summaries(db, [doc], price_drafts=False)[0]
    t = service.tree(db, doc)
    tables = service.tax_tables(db, doc.company_id)
    problems: list[str] = []
    computed = None
    try:
        computed = service.compute(db, doc, t=t, tables=tables)
        problems = list(computed.problems)
    except service.QuoteError as error:
        problems = [str(error)]
    lines_numbers = computed.line_numbers if computed else {}
    group_numbers = computed.group_numbers if computed else {}
    totals = doc.totals if doc.status != "draft" else (computed.totals if computed else None)
    if doc.status == "draft" and totals is not None:
        totals = dict(totals)
    chain = service.chain(db, doc)
    stored = service.versions(db, [d.id for d in chain])
    names = service.user_names(
        db, [d.finalized_by for d in chain] + [e.user_id for e in service.dispatches(db, [d.id for d in chain])]
    )
    source = db.get(Budget, doc.source_budget_id) if doc.source_budget_id else None
    mail = email_service.mail_rows(db, [d.id for d in chain])
    mail_names = service.user_names(db, [m.user_id for m in mail])
    versions_by_doc = {d.id: d.version for d in chain}
    if summary.net is None and totals:
        summary.net = totals.get("net")
        summary.gross = totals.get("gross")
    return QuoteDetail(
        **summary.model_dump(),
        language=doc.language,
        view_mode=doc.view_mode,
        head_style=doc.head_style,
        party_id=doc.party_id,
        recipient=RecipientOut(
            **{k: (doc.recipient or {}).get(k) for k in ("name", "vat_id", "business_status", "tax_country")},
            lines=(doc.recipient or {}).get("lines") or [],
            vat_verified=bool((doc.recipient or {}).get("vat_verified")),
        ),
        title=doc.title,
        service_period_start=doc.service_period_start,
        service_period_end=doc.service_period_end,
        payment_terms_choice=doc.payment_terms_choice,
        payment_terms_text=doc.payment_terms_text,
        payment_terms_printed=service.payment_terms_printed(doc.payment_terms_choice, doc.payment_terms_text, doc.language),
        intro_text=doc.intro_text,
        closing_text=doc.closing_text,
        notes_text=doc.notes_text,
        extra_text=doc.extra_text,
        reference=doc.reference,
        contact_user_id=doc.contact_user_id,
        contact_text=doc.contact_text,
        contact_name=service.contact_name(db, doc),
        tax_override_code=doc.tax_override_code,
        tax_override_reason=doc.tax_override_reason,
        withdrawn_reason=doc.withdrawn_reason,
        **_discard_state(db, membership, doc),
        decided_on=doc.decided_on,
        decision_note=doc.decision_note,
        finalized_at=doc.finalized_at,
        groups=[
            GroupOut(
                id=g.id,
                parent_id=g.parent_id,
                position=g.position,
                title=g.title,
                description=g.description,
                subtotal=(group_numbers.get(str(g.id)) or {}).get("subtotal") or "0.00",
                uniform_period=bool((group_numbers.get(str(g.id)) or {}).get("uniform_period")),
            )
            for g in t.groups
        ],
        lines=[
            LineOut(
                id=line.id,
                group_id=line.group_id,
                position=line.position,
                name=line.name,
                description=line.description,
                serial_text=line.serial_text,
                kind=line.kind,
                quantity=line.quantity,
                period_value=line.period_value,
                period_unit=line.period_unit,
                factor=line.factor,
                unit_price=line.unit_price,
                discount_mode=line.discount_mode,
                discount_value=line.discount_value,
                net=(lines_numbers.get(str(line.id)) or {}).get("net") or "0.00",
                tax_code=service.effective_code(doc, line),
                tax_rate=(
                    format(tables.rate(service.effective_code(doc, line)), "f")
                    if tables.rate(service.effective_code(doc, line)) is not None
                    else None
                ),
                tax_proposed_code=line.tax_proposed_code,
                tax_proposed_rule=line.tax_proposed_rule,
                tax_override_code=line.tax_override_code,
                tax_override_reason=line.tax_override_reason,
                from_budget=line.source_line_id is not None,
            )
            for line in t.lines
        ],
        adjustments=[
            AdjustmentOut(
                id=a.id,
                group_id=a.group_id,
                position=a.position,
                label=a.label,
                type=a.type,
                mode=a.mode,
                value=a.value,
                base=a.base,
                kinds=list(a.kinds or []),
            )
            for a in t.adjustments
        ],
        totals=totals,
        problems=problems if doc.status == "draft" else [],
        warnings=_warnings(db, membership, doc, computed) if doc.status == "draft" else [],
        tax_codes=[
            TaxCodeOption(code=c.code, name=c.name, rate=format(c.rate, "f"), category=c.category)
            for c in sorted(tables.codes.values(), key=lambda c: c.code)
            if c.is_active
        ],
        versions=[
            VersionOut(
                id=d.id,
                version=d.version,
                status=d.status,
                display_status=service.display_status(d),
                number=d.number,
                finalized_at=d.finalized_at,
                finalized_by_name=names.get(d.finalized_by),
                pdf_sha256=stored[d.id].pdf_sha256 if d.id in stored else None,
                pdf_bytes=stored[d.id].pdf_bytes if d.id in stored else None,
            )
            for d in chain
            if d.is_active
        ],
        dispatches=[
            DispatchOut(
                method=e.method, version=e.version, at=e.at, user_name=names.get(e.user_id), note=e.note,
                pdf_sha256=e.pdf_sha256,
                to=list((e.recipients or {}).get("to") or []), cc=list((e.recipients or {}).get("cc") or []),
            )
            for e in service.dispatches(db, [d.id for d in chain])
        ],
        budget_locked=(source.locked_at is not None) if source is not None else None,
        tree=[
            TreeNode(kind=node.kind, id=node.row.id, depth=node.depth, group_id=node.group_id)
            for node in service.walk(t)
        ],
        emails=[
            EmailOut(
                id=m.id, at=m.created_at, version=versions_by_doc.get(m.document_id, doc.version),
                status=m.status if m.status in ("queued", "sent", "failed") else "failed",
                to=m.to_address, user_name=mail_names.get(m.user_id), attempts=m.attempts,
                detail=m.detail if m.status == "failed" else None,
            )
            for m in mail
        ],
        email_pending=any(m.status == "queued" for m in mail),
        linked_budget=_linked(db, membership, doc),
        invoices=_invoices_of(db, doc),
        invoice_refusal=(
            (invoice_service.source_refusal(doc) if membership.can("invoices.edit") else tr("Creating invoices needs the invoice editing permission (owner, admin or producer)."))
            if doc.type == "quote"
            else None
        ),
        revise_refusal=service.revise_refusal(db, doc) if doc.type == "quote" else None,
        budget_from_quote_reason=(
            service.budget_from_quote_refusal(db, membership, doc)
            if doc.source_budget_id is None
            else None
        ),
    )


def _invoices_of(db: Session, doc: Document) -> list[QuoteInvoiceRef]:
    if doc.type != "quote":
        return []
    rows = invoice_service.invoices_from(db, doc)
    figures = invoice_service.amounts_for(db, rows)
    return [
        QuoteInvoiceRef(
            id=r.id, number=r.number, status=r.status, display_status=invoice_service.derived_status(r, figures.get(r.id)),
            gross=(r.totals or {}).get("gross"), document_date=r.document_date,
        )
        for r in rows
    ]


def _linked(db: Session, membership: Membership, doc: Document) -> Optional[LinkedBudget]:
    info = service.linked_budget_info(db, doc)
    return LinkedBudget(**info) if info is not None else None


# ─── Lists and options ──────────────────────────────────────────────────────


@router.get("/quotes", response_model=QuoteList)
def list_quotes(
    q: Optional[str] = Query(default=None, max_length=200),
    status_filter: Optional[str] = Query(default=None, alias="status", max_length=32),
    project_id: Optional[uuid.UUID] = None,
    budget_id: Optional[uuid.UUID] = None,
    without_budget: bool = Query(default=False, description="Q2: only quotes made without a budget."),
    all_versions: bool = False,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    rows = service.search(
        db, membership, q=q, status=status_filter, project_id=project_id, budget_id=budget_id,
        without_budget=without_budget, latest_only=not all_versions,
    )
    return QuoteList(quotes=_summaries(db, rows))


def _default_language(db: Session, membership: Membership, party_id, project_row) -> str:
    """The language the New dialogs offer, by the same rule a new document uses."""
    recipient: dict = {}
    if party_id is not None:
        row = service.party(db, membership, party_id)
        if row is None:
            _not_found()
        recipient = service.resolve_recipient(db, membership.company, row)
    return service._language(None, recipient, membership.company, project_row)


@router.get("/projects/{project_id}/quote-options", response_model=QuoteOptions)
def quote_options(
    project_id: uuid.UUID,
    party_id: Optional[uuid.UUID] = None,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """What the Create quote dialog offers: the budgets a quote may be made
    from (the primary one and any locked one), and the defaults."""
    project_row = service.project(db, membership, project_id)
    if project_row is None:
        _not_found()
    budgets = (
        db.query(Budget)
        .filter(Budget.company_id == membership.company_id, Budget.project_id == project_row.id)
        .order_by(Budget.is_primary.desc(), Budget.created_at)
        .all()
    )
    default_party = None
    if project_row.client_party_id:
        party_row = service.party(db, membership, project_row.client_party_id)
        if party_row is not None and party_row.is_active and party_row.is_customer:
            default_party = party_row.id
    language = _default_language(db, membership, party_id or default_party, project_row)
    return QuoteOptions(
        budgets=[
            BudgetOption(
                id=b.id,
                name=b.name,
                is_primary=bool(b.is_primary),
                locked=b.locked_at is not None,
                extras_count=service.extras_count(db, b),
                net=format(service.budget_quote_net(db, b), "f"),
                currency=b.currency,
            )
            for b in budgets
            if service.offerable(b)
        ],
        default_party_id=default_party,
        default_language=language,
    )


@router.get("/quote-options", response_model=QuoteOptions)
def quote_options_without_project(
    party_id: Optional[uuid.UUID] = None,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Q2: the New quote dialog without a project: no budgets, the language."""
    return QuoteOptions(budgets=[], default_party_id=None, default_language=_default_language(db, membership, party_id, None))


# ─── Create and edit ────────────────────────────────────────────────────────


@router.post("/quotes", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED)
def create_quote(
    body: QuoteCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    budget_row = service.budget(db, membership, body.budget_id) if body.budget_id else None
    project_row = service.project(db, membership, body.project_id) if body.project_id else None
    party_row = service.party(db, membership, body.party_id)
    if party_row is None or (body.budget_id and budget_row is None) or (body.project_id and project_row is None):
        _not_found()
    doc = _run(
        db,
        lambda: service.create(
            db, membership, budget_row=budget_row, party_row=party_row, language=body.language,
            view_mode=body.view_mode, actor=_actor(request, membership), project_row=project_row, title=body.title,
            stop_id=body.stop_id,
        ),
    )
    return _detail(db, membership, doc)


@router.get("/quotes/{quote_id}", response_model=QuoteDetail)
def get_quote(quote_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    return _detail(db, membership, _quote(db, membership, quote_id))


@router.patch("/quotes/{quote_id}", response_model=QuoteDetail)
def update_quote(
    quote_id: uuid.UUID,
    body: QuoteUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.update_header(db, membership, doc, body.model_dump(exclude_unset=True), actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/lines", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED)
def add_line(
    quote_id: uuid.UUID,
    body: LineCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.add_line(db, membership, doc, body.model_dump(exclude_unset=True), actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.patch("/quotes/{quote_id}/lines/{line_id}", response_model=QuoteDetail)
def update_line(
    quote_id: uuid.UUID,
    line_id: uuid.UUID,
    body: LineUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(
        db,
        lambda: service.update_line(
            db, membership, doc, service.line_of(db, doc, line_id), body.model_dump(exclude_unset=True),
            actor=_actor(request, membership),
        ),
    )
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/lines/{line_id}/remove", response_model=QuoteDetail)
def remove_line(
    quote_id: uuid.UUID,
    line_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.remove_line(db, doc, service.line_of(db, doc, line_id), actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.get("/quotes/{quote_id}/pick-options", response_model=PickOptions)
def pick_options(
    quote_id: uuid.UUID,
    q: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Q2: what Add from catalog offers — catalog items (crew roles are the
    catalog's labor items) and locations — named in the quote's language."""
    doc = _quote(db, membership, quote_id)
    return PickOptions(options=[PickOption(**o) for o in service.pick_options(db, membership, doc, q)])


@router.post("/quotes/{quote_id}/lines/pick", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED)
def add_picked_lines(
    quote_id: uuid.UUID,
    body: PickRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Q2: copy each pick into a line at the end of the group, in order."""
    doc = _quote(db, membership, quote_id)
    _run(
        db,
        lambda: service.add_picked(
            db, membership, doc, group_id=body.group_id, picks=[p.model_dump() for p in body.picks], days=body.days,
            actor=_actor(request, membership),
        ),
    )
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/groups", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED)
def add_group(
    quote_id: uuid.UUID,
    body: GroupCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.add_group(db, doc, body.model_dump(exclude_unset=True), actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/groups/{group_id}/remove", response_model=QuoteDetail)
def remove_group(
    quote_id: uuid.UUID,
    group_id: uuid.UUID,
    body: GroupRemove,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Q2: soft, audited. A group with lines needs `lines`: `with_lines` or
    `keep_lines` (its lines move up one level, in their order)."""
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.remove_group(db, doc, group_id, body.lines, actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/move", response_model=QuoteDetail)
def move(
    quote_id: uuid.UUID,
    body: MoveRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Q2: move one line or group; the answer is the whole new order."""
    doc = _quote(db, membership, quote_id)
    _run(
        db,
        lambda: service.move(
            db, doc, kind=body.kind, item_id=body.id, to_group_id=body.group_id, index=body.index,
            actor=_actor(request, membership),
        ),
    )
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/create-budget", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED)
def create_budget_from_quote(
    quote_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Q2 Part 5: a one-way copy of this quote's price side into a new
    budget in its project. Needs `budgets.edit` too (404 without)."""
    if not membership.can("budgets.edit"):
        _not_found()
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.create_budget_from_quote(db, membership, doc, actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.patch("/quotes/{quote_id}/groups/{group_id}", response_model=QuoteDetail)
def update_group(
    quote_id: uuid.UUID,
    group_id: uuid.UUID,
    body: GroupUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.update_group(db, doc, group_id, body.model_dump(exclude_unset=True), actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/adjustments", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED)
def add_adjustment(
    quote_id: uuid.UUID,
    body: AdjustmentIn,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.add_adjustment(db, doc, body.model_dump(exclude_unset=True), actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.patch("/quotes/{quote_id}/adjustments/{adjustment_id}", response_model=QuoteDetail)
def update_adjustment(
    quote_id: uuid.UUID,
    adjustment_id: uuid.UUID,
    body: AdjustmentIn,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(
        db,
        lambda: service.update_adjustment(
            db, doc, service.adjustment_of(db, doc, adjustment_id), body.model_dump(exclude_unset=True),
            actor=_actor(request, membership),
        ),
    )
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/adjustments/{adjustment_id}/remove", response_model=QuoteDetail)
def remove_adjustment(
    quote_id: uuid.UUID,
    adjustment_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(
        db,
        lambda: service.remove_adjustment(db, doc, service.adjustment_of(db, doc, adjustment_id), actor=_actor(request, membership)),
    )
    return _detail(db, membership, doc)


@router.get("/quotes/{quote_id}/refresh-check", response_model=RefreshCheck)
def refresh_check(quote_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    doc = _quote(db, membership, quote_id)
    return RefreshCheck(**_read(lambda: service.refresh_check(db, membership, doc)))


@router.post("/quotes/{quote_id}/refresh", response_model=QuoteDetail)
def refresh_from_budget(
    quote_id: uuid.UUID,
    body: Confirm,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    if not body.confirm:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Refreshing replaces every line with the budget's. Confirm to go ahead.",
        )
    _run(db, lambda: service.refresh_from_budget(db, membership, doc, actor=_actor(request, membership)))
    return _detail(db, membership, doc)


# ─── Preview and PDFs ───────────────────────────────────────────────────────


@router.get("/quotes/{quote_id}/text-options", response_model=TextOptions)
def text_options(quote_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The texts this quote's boxes can take, in its language."""
    doc = _quote(db, membership, quote_id)
    return TextOptions(options=service.text_options(db, doc), variables=list(service.variables_for("intro", doc.type)))


@router.get("/quotes/{quote_id}/preview", response_model=PreviewResponse)
def preview(quote_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The HTML the PDF is made from. A draft is rendered now, with its
    watermark; a finalized version is rendered from its stored snapshot —
    its download is still the stored file, never this."""
    doc = _quote(db, membership, quote_id)
    if doc.status == "draft":
        rendered, computed = _read(lambda: service.render_draft(db, doc))
        return PreviewResponse(html=rendered.html, warnings=list(rendered.warnings) + computed.problems)
    version = _read(lambda: service.stored_version(db, doc))
    rendered = service.render_version(db, doc.company_id, version)
    return PreviewResponse(html=rendered.html, warnings=list(rendered.warnings))


def _pdf_response(pdf: bytes, filename: str) -> Response:
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.get("/quotes/{quote_id}/draft.pdf", responses={200: {"content": {"application/pdf": {}}}})
def draft_pdf(quote_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_view)):
    """The draft as a PDF: watermarked, no number, no dispatch entry."""
    doc = _quote(db, membership, quote_id)
    if doc.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This quote is finalized. Download its stored PDF instead.",
        )
    rendered, _ = _read(lambda: service.render_draft(db, doc))
    try:
        pdf = pdf_from_rendered(rendered)
    except PdfRenderError:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=PDF_FAILED) from None
    return _pdf_response(pdf, "quote-draft.pdf")


@router.get("/quotes/{quote_id}/finalize-check", response_model=FinalizeCheck)
def finalize_check(
    quote_id: uuid.UUID,
    document_date: Optional[date] = None,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    return FinalizeCheck(**_read(lambda: service.finalize_check(db, membership, doc, document_date)))


@router.post("/quotes/{quote_id}/finalize", response_model=QuoteDetail)
def finalize(
    quote_id: uuid.UUID,
    body: FinalizeRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    if not membership.can("documents.finalize"):
        _not_found()
    doc = _quote(db, membership, quote_id)
    done = _run(
        db,
        lambda: service.finalize(
            db, membership, doc, document_date=body.document_date, valid_until=body.valid_until,
            confirm_out_of_order=body.confirm_out_of_order, actor=_actor(request, membership),
        ),
    )
    return _detail(db, membership, done)


@router.get("/quotes/{quote_id}/pdf", responses={200: {"content": {"application/pdf": {}}}})
def stored_pdf(
    quote_id: uuid.UUID,
    request: Request,
    log_download: bool = True,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    """The PDF stored at finalize, byte for byte. Each download is logged;
    the review window passes `log_download=false` to look without logging."""
    doc = _quote(db, membership, quote_id)
    body, version = _run(db, lambda: service.stored_pdf(db, doc, actor=_actor(request, membership), log_download=log_download))
    suffix = f"-v{version.version}" if version.version > 1 else ""
    return _pdf_response(body, f"{version.number}{suffix}.pdf")


# ─── After sending ──────────────────────────────────────────────────────────


@router.post("/quotes/{quote_id}/mark-sent", response_model=QuoteDetail)
def mark_sent(
    quote_id: uuid.UUID,
    body: NoteRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.mark_sent(db, doc, body.note, actor=_actor(request, membership)))
    return _detail(db, membership, doc)


# ─── Email (Q3) ─────────────────────────────────────────────────────────────


def email_draft_for(db: Session, membership: Membership, doc: Document) -> EmailDraft:
    """The composer's starting point for a quote, invoice or credit note
    (I2 serves the last two from its own routes): recipients on file, the
    company's wording filled in, the attachment. Sends nothing, writes nothing."""
    data = _read(lambda: email_service.compose(db, membership, doc))
    return EmailDraft(
        **{**data, "suggestions": [EmailSuggestion(**s) for s in data["suggestions"]],
           "earlier": [EarlierSend(**e) for e in data["earlier"]]},
    )


def queue_email_for(
    db: Session, membership: Membership, request: Request, doc: Document, body: SendEmailRequest
) -> None:
    """Check, audit, commit, THEN hand the worker the job — for any of the
    three document types. The caller builds the answer."""
    from ..tasks.celery_app import send_task_safe
    from ..tasks.email_tasks import send_document_email
    from ..services import overtime_pdf_service

    extras = []
    if body.overtime_sheet_ids:
        if doc.type != service.INVOICE:
            raise HTTPException(status_code=422, detail="Overtime sheets can only be sent with an invoice.")
        extras = _run(
            db,
            lambda: overtime_pdf_service.store_for_sending(
                db, membership.company, doc, body.overtime_sheet_ids, membership.user
            ),
        )

    job = _run(
        db,
        lambda: email_service.queue(
            db, membership, doc, to=body.to, cc=body.cc, subject=body.subject, body=body.body,
            copy_to_me=body.copy_to_me, send_again=body.send_again, actor=_actor(request, membership),
        ),
    )
    # After the commit: the worker must find the document in the state it was
    # checked in. The dispatcher writes the `queued` mail-log row.
    send_task_safe(send_document_email, ", ".join(job["to"]), **job, **({"extras": extras} if extras else {}))
    db.refresh(doc)


@router.get("/quotes/{quote_id}/email-draft", response_model=EmailDraft)
def email_draft(quote_id: uuid.UUID, db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """The composer's starting point: recipients on file, the company's
    wording filled in, the attachment. Sends nothing, writes nothing."""
    return email_draft_for(db, membership, _quote(db, membership, quote_id))


@router.post("/quotes/{quote_id}/send-email", response_model=QuoteDetail, status_code=status.HTTP_202_ACCEPTED)
def send_email(
    quote_id: uuid.UUID,
    body: SendEmailRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Queue the quote's PDF for sending. Answers at once: the mail worker
    sends it, and the quote's `emails` list says what happened."""
    doc = _quote(db, membership, quote_id)
    queue_email_for(db, membership, request, doc, body)
    detail = _detail(db, membership, doc)
    # The `queued` row is written by the dispatcher a moment after this
    # answer; the page must already poll.
    detail.email_pending = True
    return detail


def _decide(db, membership, request, quote_id, body: DecisionRequest, accepted: bool) -> DecisionResponse:
    doc = _quote(db, membership, quote_id)
    outcome = _run(
        db,
        lambda: service.decide(
            db, membership, doc, accepted=accepted, decided_on=body.decided_on, note=body.note,
            lock_budget=body.lock_budget, actor=_actor(request, membership),
        ),
    )
    return DecisionResponse(quote=_detail(db, membership, doc), **outcome)


@router.post("/quotes/{quote_id}/accept", response_model=DecisionResponse)
def accept(
    quote_id: uuid.UUID,
    body: DecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    return _decide(db, membership, request, quote_id, body, True)


@router.post("/quotes/{quote_id}/decline", response_model=DecisionResponse)
def decline(
    quote_id: uuid.UUID,
    body: DecisionRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    if body.lock_budget:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A declined quote does not lock its budget. Leave Lock budget off.",
        )
    return _decide(db, membership, request, quote_id, body, False)


@router.post("/quotes/{quote_id}/withdraw", response_model=QuoteDetail)
def withdraw(
    quote_id: uuid.UUID,
    body: ReasonRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    _run(db, lambda: service.withdraw(db, doc, body.reason, actor=_actor(request, membership)))
    return _detail(db, membership, doc)


@router.post("/quotes/{quote_id}/discard", response_model=QuoteDeleted)
def discard(
    quote_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Delete a draft quote. A draft has no number, so nothing is left a gap;
    the audit log keeps what was deleted. A finalized quote is a 409: it is
    withdrawn instead (`/withdraw`); an owner or admin can then delete the
    withdrawn quote (D286). Deleting a draft revision of a finalized
    quote brings that quote back as the current version."""
    doc = _quote(db, membership, quote_id)
    gone = QuoteDeleted(id=doc.id, project_id=doc.project_id)
    _run(db, lambda: service.discard_draft(
        db, doc, actor=_actor(request, membership), allow_finalized=membership.can("documents.delete_finalized"),
    ))
    return gone


@router.post("/quotes/{quote_id}/new-version", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED)
def new_version(
    quote_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    doc = _quote(db, membership, quote_id)
    copy = _run(db, lambda: service.new_version(db, membership, doc, actor=_actor(request, membership)))
    return _detail(db, membership, copy)


@router.post("/quotes/{quote_id}/revise", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED)
def revise_quote(
    quote_id: uuid.UUID,
    body: ReasonRequest,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """A draft revision of a finalized quote under the same number (D266)."""
    doc = _quote(db, membership, quote_id)
    copy = _run(db, lambda: service.revise(db, membership, doc, body.reason, actor=_actor(request, membership)))
    return _detail(db, membership, copy)


# ─── The company's intro and closing texts ──────────────────────────────────


def _text_rows(db: Session, membership: Membership, document_type: str, language: str, kind: str) -> list[DocumentText]:
    return service.text_templates(db, membership.company_id, language, kind, document_type)


def _main_row(db: Session, membership: Membership, document_type: str, language: str, kind: str) -> Optional[DocumentText]:
    rows = _text_rows(db, membership, document_type, language, kind)
    return rows[0] if rows and rows[0].is_main else None


def _text_out(row: Optional[DocumentText], document_type: str, language: str, kind: str, *, is_main: bool) -> DocumentTextOut:
    return DocumentTextOut(
        document_type=document_type, language=language, kind=kind,
        body=row.body if row is not None else service.built_in_text(language, kind, document_type),
        is_default=row is None, id=row.id if row is not None else None,
        name=row.name if row is not None else None, is_main=is_main,
        variables=list(service.variables_for(kind, document_type)),
    )


def _check_text_key(document_type: str, language: str, kind: str) -> None:
    if document_type not in TEXT_TYPES or language not in ("de", "en") or kind not in service.text_kinds(document_type):
        _not_found()


@router.get("/company/document-texts", response_model=DocumentTextList)
def document_texts(db: Session = Depends(get_db), membership: Membership = Depends(can_edit)):
    """For every box: the main text first (the built-in one while the company
    has not made one its own), then its other templates."""
    texts = []
    for document_type in TEXT_TYPES:
        for language in ("de", "en"):
            for kind in service.text_kinds(document_type):
                rows = _text_rows(db, membership, document_type, language, kind)
                if not (rows and rows[0].is_main):
                    texts.append(_text_out(None, document_type, language, kind, is_main=True))
                texts.extend(_text_out(row, document_type, language, kind, is_main=row.is_main) for row in rows)
    return DocumentTextList(texts=texts, variables=list(service.TEXT_VARIABLES))


def _audit_text(db: Session, membership: Membership, request: Request, action: str, row_id, before, after) -> None:
    audit.record(
        db, _actor(request, membership), None, action, before, after,
        entity_type="document_texts", entity_id=row_id, company_id=membership.company_id,
    )


def _text_values(row: DocumentText) -> dict:
    return {"name": row.name, "body": row.body, "is_main": row.is_main}


def _free_name(rows: list[DocumentText], wanted: str) -> str:
    taken = {row.name for row in rows}
    name, n = wanted, 2
    while name in taken:
        name, n = f"{wanted} {n}", n + 1
    return name


@router.put("/company/document-texts/{document_type}/{language}/{kind}", response_model=DocumentTextOut)
def set_document_text(
    document_type: str,
    language: str,
    kind: str,
    body: DocumentTextIn,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Set the main text of a box. An empty body goes back to the built-in
    text. Only new drafts use it; a document already made keeps its own."""
    _check_text_key(document_type, language, kind)
    row = _main_row(db, membership, document_type, language, kind)
    text = body.body.strip()
    before = {"body": row.body} if row is not None else None
    row_id = row.id if row is not None else None
    if not text:
        if row is not None:
            db.delete(row)
            row = None
    elif row is None:
        row = DocumentText(
            company_id=membership.company_id, document_type=document_type, language=language, kind=kind, body=text,
            name=_free_name(_text_rows(db, membership, document_type, language, kind), "Standard"), is_main=True,
        )
        db.add(row)
    else:
        row.body = text
    db.flush()
    _audit_text(db, membership, request, "document_text.updated", row.id if row is not None else row_id, before, {"body": text or None})
    db.commit()
    return _text_out(row, document_type, language, kind, is_main=True)


def _check_name_free(db: Session, membership: Membership, row_id, document_type: str, language: str, kind: str, name: str) -> None:
    if any(t.name == name and t.id != row_id for t in _text_rows(db, membership, document_type, language, kind)):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            tr("Your company already has a text called “{name}” for this box. Choose another name.", name=name),
        )


def _own_text(db: Session, membership: Membership, text_id: uuid.UUID) -> DocumentText:
    row = (
        db.query(DocumentText)
        .filter(DocumentText.company_id == membership.company_id, DocumentText.id == text_id)
        .first()
    )
    if row is None:
        _not_found()
    return row


@router.post("/company/document-texts", response_model=DocumentTextOut, status_code=status.HTTP_201_CREATED)
def add_document_text(
    body: DocumentTextCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """One more template for a box. It becomes the main one only when told."""
    _check_text_key(body.document_type, body.language, body.kind)
    name, text = body.name.strip(), body.body.strip()
    if not name or not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, tr("Your text needs a name and some words. Fill in both."))
    _check_name_free(db, membership, None, body.document_type, body.language, body.kind, name)
    row = DocumentText(
        company_id=membership.company_id, document_type=body.document_type, language=body.language,
        kind=body.kind, name=name, body=text, is_main=False,
    )
    db.add(row)
    db.flush()
    _audit_text(db, membership, request, "document_text.created", row.id, None, _text_values(row))
    db.commit()
    return _text_out(row, body.document_type, body.language, body.kind, is_main=False)


@router.patch("/company/document-texts/{text_id}", response_model=DocumentTextOut)
def change_document_text(
    text_id: uuid.UUID,
    body: DocumentTextUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    row = _own_text(db, membership, text_id)
    before = _text_values(row)
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, tr("Your text needs a name and some words. Fill in both."))
        _check_name_free(db, membership, row.id, row.document_type, row.language, row.kind, name)
        row.name = name
    if body.body is not None:
        if not body.body.strip():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, tr("Your text needs a name and some words. Fill in both."))
        row.body = body.body.strip()
    if body.is_main and not row.is_main:
        previous = _main_row(db, membership, row.document_type, row.language, row.kind)
        if previous is not None:
            previous.is_main = False
            db.flush()
        row.is_main = True
    db.flush()
    _audit_text(db, membership, request, "document_text.updated", row.id, before, _text_values(row))
    db.commit()
    return _text_out(row, row.document_type, row.language, row.kind, is_main=row.is_main)


@router.delete("/company/document-texts/{text_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_document_text(
    text_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_edit),
):
    """Removing the main text puts the built-in one back in its place.
    Documents keep the words they were given."""
    row = _own_text(db, membership, text_id)
    before = _text_values(row)
    row_id = row.id
    db.delete(row)
    db.flush()
    _audit_text(db, membership, request, "document_text.removed", row_id, before, None)
    db.commit()


@router.post("/company/document-texts/preview", response_model=DocumentTextPreview)
def preview_document_text(body: DocumentTextPreviewIn, membership: Membership = Depends(can_edit)):
    """The template filled with sample values, as the settings screen shows it."""
    last_name = "Muster" if body.language == "de" else "Example"
    sample = {
        "salutation": greeting({"salutation": "ms", "last_name": last_name}, body.language),
        "first_name": "Anna",
        "last_name": last_name,
        "customer_number": "K-1001",
        "document_date": service.quote_labels.fmt_date(date.today(), body.language),
        "reference": "PO-4711",
        "service_period": service.quote_labels.fmt_date(date.today(), body.language),
        "total_net": service.quote_labels.fmt_money("1000.00", "EUR", body.language),
        "total_vat": service.quote_labels.fmt_money("200.00", "EUR", body.language),
        "total_gross": service.quote_labels.fmt_money("1200.00", "EUR", body.language),
        "customer_name": "Muster GmbH" if body.language == "de" else "Example Ltd",
        "project_name": "Sommerkampagne" if body.language == "de" else "Summer campaign",
        "valid_until": service.quote_labels.fmt_date(date.today(), body.language),
        "contact_name": " ".join(p for p in (membership.user.first_name, membership.user.last_name) if p)
        or membership.user.email,
        "number": {"invoice": "AR-2026-014", "credit_note": "KR-2026-003"}.get(body.document_type, "AN-2026-014"),
        "due_date": service.quote_labels.fmt_date(date.today() + timedelta(days=14), body.language),
        "payment_request": service.quote_labels.label(
            "payment_due", body.language,
            date=service.quote_labels.fmt_date(date.today() + timedelta(days=14), body.language), number="AR-2026-014",
        ),
        "sender_name": " ".join(p for p in (membership.user.first_name, membership.user.last_name) if p)
        or membership.user.email,
        "company_name": membership.company.display_name,
    }
    return DocumentTextPreview(
        text=service.fill_text(body.body, sample, service.variables_for(body.kind, body.document_type))
    )
