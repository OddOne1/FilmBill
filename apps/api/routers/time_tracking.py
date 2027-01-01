"""Time tracker (TT1) and the overtime sheet (TT2): what each crew member worked, per day, and the overtime that is calculated, approved, then charged.

**Who may do what.** Reading needs `projects.view` and `parties.view` (staff see
no crew names, D111, so they see no times either). Writing an entry needs
`projects.edit` and `parties.view`. Everything that touches overtime prices
(`/time/overtime`) also needs `quotes.view`; making, editing, approving and
discarding a sheet needs `quotes.edit`; adding an approved sheet to an invoice
also needs `invoices.edit`. A missing permission is a 404, like everywhere.

**No DELETE route.** `POST .../entries/{id}/remove` clears a day.

**Overtime is charged only from an approved sheet** (SCOPE D299), and only by
adding its lines to a *draft* invoice. The TT1 route that made a draft quote
(`/time/overtime/quote`) is gone.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..models.project import Project
from ..models.time_entry import TimeEntry
from ..models.document import Document
from ..models.overtime_sheet import OvertimeSheet
from ..models.project import ProjectStop
from ..schemas.time_tracking import (
    InvoiceTarget,
    OvertimeOpen,
    OvertimeOpenGroup,
    OvertimeRulesInfo,
    SheetCharge,
    SheetCreate,
    SheetDetail,
    SheetException,
    SheetInvoiced,
    SheetInvoiceRequest,
    SheetLineEdit,
    SheetLineResponse,
    SheetRate,
    SheetSummary,
    TimeDay,
    TimeDayRow,
    TimeEntryResponse,
    TimeEntryWrite,
    TimePerson,
    TimeSummary,
    TimeSummaryRow,
)
from ..services import quote_service
from ..services import overtime_pdf_service as overtime_pdf
from ..services.document_pdf import pdf_from_rendered
from ..services import audit, billing_plan_service as plans, overtime_rules, overtime_sheet_service as sheets, time_tracking_service as service
from ..services.permissions import scoped
from . import quotes as documents_base
from .projects import _project_or_404

router = APIRouter(tags=["projects"])

MAX_RANGE_DAYS = 400


def _not_found():
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def can_view(membership: Membership = Depends(require("projects.view"))) -> Membership:
    if not membership.can("parties.view"):
        _not_found()
    return membership


def can_change(membership: Membership = Depends(require("projects.edit"))) -> Membership:
    if not membership.can("parties.view"):
        _not_found()
    return membership


def can_see_overtime(membership: Membership = Depends(can_view)) -> Membership:
    if not membership.can("quotes.view"):
        _not_found()
    return membership


def can_sheet(membership: Membership = Depends(can_change)) -> Membership:
    """Make, edit, approve and discard an overtime sheet."""
    if not membership.can("quotes.edit") or not membership.can("quotes.view"):
        _not_found()
    return membership


def can_invoice_sheet(membership: Membership = Depends(can_sheet)) -> Membership:
    if not membership.can("invoices.edit"):
        _not_found()
    return membership


def _refuse(error: Exception):
    code = status.HTTP_409_CONFLICT if isinstance(error, service.TimeConflict) else status.HTTP_422_UNPROCESSABLE_ENTITY
    raise HTTPException(status_code=code, detail=str(error)) from None


def _person(p: service.Person) -> TimePerson:
    return TimePerson(
        assignment_id=p.assignment.id,
        party_id=p.party.id,
        name=p.party.name,
        role_name=p.role_name,
        strip_name=p.block.label,
        stop_id=p.stop.id if p.stop else None,
        stop_name=p.stop.name if p.stop else None,
    )


def _entry(project: Project, entry: TimeEntry, quote, sheet_id=None) -> TimeEntryResponse:
    return TimeEntryResponse(
        id=entry.id,
        assignment_id=entry.assignment_id,
        work_date=entry.work_date,
        start_time=entry.start_time,
        end_time=entry.end_time,
        break_minutes=entry.break_minutes,
        worked_minutes=entry.worked_minutes,
        overtime_minutes=service.overtime_minutes(project, entry.worked_minutes),
        open_overtime_minutes=service.open_overtime(project, entry, quote, sheet_id is not None),
        sheet_id=sheet_id,
        note=entry.note,
    )


def _entry_or_404(db: Session, membership: Membership, project: Project, entry_id: uuid.UUID) -> TimeEntry:
    row = (
        scoped(db.query(TimeEntry), membership)
        .filter(TimeEntry.id == entry_id, TimeEntry.project_id == project.id)
        .first()
    )
    if row is None:
        _not_found()
    return row


@router.get("/projects/{project_id}/time/day", response_model=TimeDay)
def read_day(
    project_id: uuid.UUID,
    day: date = Query(alias="date"),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    project = _project_or_404(db, membership, project_id)
    rows, quotes = service.day_rows(db, membership, project, day)
    return TimeDay(
        date=day,
        base_hours=project.base_hours,
        overtime_all_in=project.overtime_all_in,
        default_break_minutes=project.default_break_minutes,
        rows=[
            TimeDayRow(
                person=_person(r.person),
                planned_call=r.planned_call,
                planned_wrap=r.planned_wrap,
                entry=_entry(project, r.entry, quotes.get(r.entry.quote_id), r.sheet_id) if r.entry else None,
            )
            for r in rows
        ],
    )


@router.get("/projects/{project_id}/time/summary", response_model=TimeSummary)
def read_summary(
    project_id: uuid.UUID,
    date_from: Optional[date] = Query(default=None, alias="from"),
    date_to: Optional[date] = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_view),
):
    project = _project_or_404(db, membership, project_id)
    if date_from and date_to:
        if date_to < date_from:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The end of the range is before its start. Swap the two dates.",
            )
        if (date_to - date_from).days > MAX_RANGE_DAYS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"The range is longer than {MAX_RANGE_DAYS} days. Choose a shorter one.",
            )
    rows = service.summary(db, membership, project, date_from, date_to)
    return TimeSummary(
        base_hours=project.base_hours,
        overtime_all_in=project.overtime_all_in,
        rows=[
            TimeSummaryRow(
                person=_person(r.person), days=r.days, worked_minutes=r.worked,
                overtime_minutes=r.overtime, open_overtime_minutes=r.open_overtime,
            )
            for r in rows
        ],
    )


@router.put("/projects/{project_id}/time/entries", response_model=TimeEntryResponse)
def save_entry(
    project_id: uuid.UUID,
    body: TimeEntryWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    project = _project_or_404(db, membership, project_id)
    try:
        entry = service.save_entry(
            db, membership, project,
            assignment_id=body.assignment_id, work_date=body.work_date, start=body.start_time, end=body.end_time,
            break_minutes=body.break_minutes, note=body.note, actor=audit.actor_from(request, membership=membership),
        )
    except LookupError:
        db.rollback()
        _not_found()
    except service.TimeError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    db.refresh(entry)
    return _entry(project, entry, db.get(Document, entry.quote_id) if entry.quote_id else None, service.sheets_of(db, [entry]).get(entry.id))


@router.post("/projects/{project_id}/time/entries/{entry_id}/remove", status_code=status.HTTP_204_NO_CONTENT)
def remove_entry(
    project_id: uuid.UUID,
    entry_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_change),
):
    project = _project_or_404(db, membership, project_id)
    entry = _entry_or_404(db, membership, project, entry_id)
    try:
        service.remove_entry(db, entry, actor=audit.actor_from(request, membership=membership))
    except service.TimeError as error:
        db.rollback()
        _refuse(error)
    db.commit()


# ─── The overtime sheet (TT2) ───────────────────────────────────────────────


def _two_places(value: Optional[Decimal]) -> Optional[Decimal]:
    return None if value is None else value.quantize(Decimal("0.01"))


def _rules_info(rules) -> OvertimeRulesInfo:
    return OvertimeRulesInfo(
        pack=rules.pack, name=rules.name, confirmed=rules.confirmed,
        normal_daily_minutes=rules.normal_daily_minutes, max_daily_minutes=rules.max_daily_minutes,
        overtime_surcharge_percent=rules.overtime_surcharge_percent.quantize(Decimal("0.01")),
        rest_day_surcharge_percent=rules.rest_day_surcharge_percent.quantize(Decimal("0.01")), source=rules.source,
        overtime_first_minutes=rules.overtime_first_minutes,
        overtime_later_surcharge_percent=_two_places(rules.overtime_later_surcharge_percent),
        night_start=rules.night_start, night_end=rules.night_end,
        night_overtime_surcharge_percent=_two_places(rules.night_overtime_surcharge_percent),
        night_surcharge_percent=_two_places(rules.night_surcharge_percent),
        night_weekend_surcharge_percent=_two_places(rules.night_weekend_surcharge_percent),
        saturday_surcharge_percent=_two_places(rules.saturday_surcharge_percent),
        saturday_from=rules.saturday_from,
        saturday_after_minutes=rules.saturday_after_minutes,
        rest_day_rate_surcharge_percent=_two_places(rules.rest_day_rate_surcharge_percent),
    )


def _sheet_or_404(db: Session, membership: Membership, project: Project, overtime_sheet_id: uuid.UUID) -> OvertimeSheet:
    row = (
        scoped(db.query(OvertimeSheet), membership)
        .filter(OvertimeSheet.id == overtime_sheet_id, OvertimeSheet.project_id == project.id)
        .first()
    )
    if row is None:
        _not_found()
    return row


def _refuse_sheet(error: Exception):
    code = status.HTTP_409_CONFLICT if isinstance(error, (sheets.SheetConflict, service.TimeConflict, quote_service.QuoteConflict)) else status.HTTP_422_UNPROCESSABLE_ENTITY
    raise HTTPException(status_code=code, detail=str(error)) from None


def _summary(db: Session, sheet: OvertimeSheet, lines, stop_names: dict) -> dict:
    invoice = sheets.invoice_of(db, sheet)
    return dict(
        id=sheet.id, title=sheet.title, stop_id=sheet.stop_id, stop_name=stop_names.get(sheet.stop_id), status=sheet.status,
        line_count=len(lines), total=sheets.total(lines), currency=sheet.currency, approved_at=sheet.approved_at,
        invoice_id=invoice.id if invoice else None, invoice_title=(invoice.title or invoice.number) if invoice else None,
    )


def _stop_names(db: Session, membership: Membership, project: Project) -> dict:
    return {s.id: s.name for s in scoped(db.query(ProjectStop), membership).filter(ProjectStop.project_id == project.id).all()}


def _detail(db: Session, membership: Membership, project: Project, sheet: OvertimeSheet) -> SheetDetail:
    lines = sheets.lines_of(db, sheet)
    rules = sheets._rules_of(sheet)
    return SheetDetail(
        **_summary(db, sheet, lines, _stop_names(db, membership, project)),
        base_hours=Decimal(sheet.base_minutes) / 60, agreed_factor=sheet.agreed_factor, rules=_rules_info(rules),
        lines=[
            SheetLineResponse(
                id=l.id, assignment_id=l.assignment_id, work_date=l.work_date, person_name=l.person_name, role_name=l.role_name,
                worked_minutes=l.worked_minutes, overtime_minutes=l.overtime_minutes, kind=l.kind, day_kind=l.day_kind,
                exception=l.exception,
                surcharge_percent=l.surcharge_percent, hourly_rate=l.hourly_rate, rate_source=l.rate_source,
                unit_price=sheets.unit_price(l.hourly_rate, l.surcharge_percent, l.kind) if l.hourly_rate is not None else None,
                included=l.included, over_limit=l.over_limit,
            )
            for l in lines
        ],
        charges=[
            SheetCharge(
                assignment_id=c.assignment_id, person_name=c.person_name, role_name=c.role_name,
                surcharge_percent=c.surcharge_percent, kind=c.kind, minutes=c.minutes, quantity=c.quantity,
                unit_price=c.unit_price, amount=c.amount,
            )
            for c in sheets.charges(lines)
        ],
    )


@router.get("/projects/{project_id}/time/overtime", response_model=OvertimeOpen)
def read_overtime(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_see_overtime),
):
    """Days with overtime that are on no sheet yet, the sheets of the project and the rules that apply."""
    project = _project_or_404(db, membership, project_id)
    names = _stop_names(db, membership, project)
    blocked = None
    rules = None
    try:
        sheets.check_allowed(project)
        rules = sheets.rules_for(membership.company)
    except sheets.SheetError as error:
        blocked = str(error)
    groups = [] if blocked else [
        OvertimeOpenGroup(
            stop_id=g.stop.id if g.stop else None, stop_name=g.stop.name if g.stop else None,
            people=len({d.person.assignment.id for d in g.entries}), days=len(g.entries),
            minutes=sum(d.overtime for d in g.entries) if not project.overtime_all_in else 0,
            surcharge_days=sum(1 for d in g.entries if any(what != overtime_rules.OVERTIME for what, _, _ in d.portions)),
        )
        for g in sheets.open_days(db, membership, project, rules)
    ]
    return OvertimeOpen(
        blocked_reason=blocked, tracking=project.time_tracking, all_in=project.overtime_all_in,
        base_hours=project.base_hours, overtime_factor=project.overtime_factor,
        rules=_rules_info(rules) if rules else None, groups=groups,
        sheets=[SheetSummary(**_summary(db, s, sheets.lines_of(db, s), names)) for s in sheets.sheets_for(db, membership, project)],
    )


@router.post("/projects/{project_id}/time/overtime/sheets", response_model=SheetDetail, status_code=status.HTTP_201_CREATED)
def create_sheet(
    project_id: uuid.UUID,
    body: SheetCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_sheet),
):
    project = _project_or_404(db, membership, project_id)
    if body.stop_id is not None:
        stop = scoped(db.query(ProjectStop), membership).filter(ProjectStop.id == body.stop_id, ProjectStop.project_id == project.id).first()
        if stop is None:
            _not_found()
    try:
        sheet = sheets.create_sheet(db, membership, project, stop_id=body.stop_id, actor=audit.actor_from(request, membership=membership))
    except sheets.SheetError as error:
        db.rollback()
        _refuse_sheet(error)
    db.commit()
    return _detail(db, membership, project, sheet)


@router.get("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}", response_model=SheetDetail)
def read_sheet(
    project_id: uuid.UUID,
    overtime_sheet_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_see_overtime),
):
    project = _project_or_404(db, membership, project_id)
    return _detail(db, membership, project, _sheet_or_404(db, membership, project, overtime_sheet_id))


def _write(db, membership, project_id, overtime_sheet_id, request, action):
    """Run one change on a sheet: refusals are answered, the rest is committed."""
    project = _project_or_404(db, membership, project_id)
    sheet = _sheet_or_404(db, membership, project, overtime_sheet_id)
    try:
        action(sheet, audit.actor_from(request, membership=membership))
    except LookupError:
        db.rollback()
        _not_found()
    except (sheets.SheetError, service.TimeError) as error:
        db.rollback()
        _refuse_sheet(error)
    db.commit()
    db.refresh(sheet)
    return _detail(db, membership, project, sheet)


@router.get(
    "/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/pdf",
    responses={200: {"content": {"application/pdf": {}}}},
)
def sheet_pdf(
    project_id: uuid.UUID,
    overtime_sheet_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(can_see_overtime),
):
    """The approved sheet as a page, to hand to the customer."""
    project = _project_or_404(db, membership, project_id)
    sheet = _sheet_or_404(db, membership, project, overtime_sheet_id)
    try:
        data = overtime_pdf.page_data(db, membership.company, project, sheet, membership.user)
    except quote_service.QuoteConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    rendered, _ = quote_service.render_with_snapshot(db, membership.company.id, data)
    pdf = documents_base._run(db, lambda: pdf_from_rendered(rendered))
    return documents_base._pdf_response(pdf, overtime_pdf.file_name(data["language"], data["title"]))


@router.put("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/rate", response_model=SheetDetail)
def set_sheet_rate(
    project_id: uuid.UUID, overtime_sheet_id: uuid.UUID, body: SheetRate, request: Request,
    db: Session = Depends(get_db), membership: Membership = Depends(can_sheet),
):
    return _write(db, membership, project_id, overtime_sheet_id, request, lambda sheet, actor: sheets.set_rate(db, sheet, body.assignment_id, body.hourly_rate, actor=actor, per=body.per))


@router.put("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/exception", response_model=SheetDetail)
def set_sheet_exception(
    project_id: uuid.UUID, overtime_sheet_id: uuid.UUID, body: SheetException, request: Request,
    db: Session = Depends(get_db), membership: Membership = Depends(can_sheet),
):
    return _write(db, membership, project_id, overtime_sheet_id, request, lambda sheet, actor: sheets.set_exception(db, sheet, body.assignment_id, body.short_engagement, actor=actor))


@router.put("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/lines/{sheet_line_id}", response_model=SheetDetail)
def edit_sheet_line(
    project_id: uuid.UUID, overtime_sheet_id: uuid.UUID, sheet_line_id: uuid.UUID, body: SheetLineEdit, request: Request,
    db: Session = Depends(get_db), membership: Membership = Depends(can_sheet),
):
    return _write(db, membership, project_id, overtime_sheet_id, request, lambda sheet, actor: sheets.set_included(db, sheet, sheet_line_id, body.included, actor=actor))


@router.post("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/approve", response_model=SheetDetail)
def approve_sheet(
    project_id: uuid.UUID, overtime_sheet_id: uuid.UUID, request: Request,
    db: Session = Depends(get_db), membership: Membership = Depends(can_sheet),
):
    return _write(db, membership, project_id, overtime_sheet_id, request, lambda sheet, actor: sheets.approve(db, sheet, actor=actor))


@router.post("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/reopen", response_model=SheetDetail)
def reopen_sheet(
    project_id: uuid.UUID, overtime_sheet_id: uuid.UUID, request: Request,
    db: Session = Depends(get_db), membership: Membership = Depends(can_sheet),
):
    return _write(db, membership, project_id, overtime_sheet_id, request, lambda sheet, actor: sheets.reopen(db, sheet, actor=actor))


@router.post("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/discard", status_code=status.HTTP_204_NO_CONTENT)
def discard_sheet(
    project_id: uuid.UUID, overtime_sheet_id: uuid.UUID, request: Request,
    db: Session = Depends(get_db), membership: Membership = Depends(can_sheet),
):
    """Only a draft; its days are free again for the next sheet. (No DELETE verb, like the entries.)"""
    project = _project_or_404(db, membership, project_id)
    sheet = _sheet_or_404(db, membership, project, overtime_sheet_id)
    try:
        sheets.discard(db, sheet, actor=audit.actor_from(request, membership=membership))
    except sheets.SheetError as error:
        db.rollback()
        _refuse_sheet(error)
    db.commit()


@router.get("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/invoices", response_model=list[InvoiceTarget])
def invoice_targets(
    project_id: uuid.UUID, overtime_sheet_id: uuid.UUID,
    db: Session = Depends(get_db), membership: Membership = Depends(can_invoice_sheet),
):
    """Draft invoices of the project the approved sheet could be added to."""
    project = _project_or_404(db, membership, project_id)
    sheet = _sheet_or_404(db, membership, project, overtime_sheet_id)
    out = []
    for doc in sheets.invoice_targets(db, membership, sheet):
        item = plans.item_of(db, doc)
        out.append(InvoiceTarget(id=doc.id, title=doc.title or doc.number, stop_id=doc.stop_id, plan_final=bool(item and item.kind == "final")))
    return out


@router.post("/projects/{project_id}/time/overtime/sheets/{overtime_sheet_id}/invoice", response_model=SheetInvoiced)
def add_sheet_to_invoice(
    project_id: uuid.UUID, overtime_sheet_id: uuid.UUID, body: SheetInvoiceRequest, request: Request,
    db: Session = Depends(get_db), membership: Membership = Depends(can_invoice_sheet),
):
    """Add the approved sheet to a draft invoice: one line per person and surcharge."""
    project = _project_or_404(db, membership, project_id)
    sheet = _sheet_or_404(db, membership, project, overtime_sheet_id)
    invoice = scoped(db.query(Document), membership).filter(Document.id == body.invoice_id, Document.project_id == project.id).first()
    if invoice is None:
        _not_found()
    try:
        count = sheets.add_to_invoice(db, membership, sheet, invoice, actor=audit.actor_from(request, membership=membership))
    except (sheets.SheetError, quote_service.QuoteError) as error:
        db.rollback()
        _refuse_sheet(error)
    db.commit()
    db.refresh(sheet)
    return SheetInvoiced(invoice_id=invoice.id, lines=count, sheet=_detail(db, membership, project, sheet))
