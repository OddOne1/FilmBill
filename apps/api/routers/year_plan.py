"""The company year plan (YP1).

One permission, `yearplan.manage` (owner, admin, accountant), to read and to
change: salaries and the bank balance are in here. Anybody else gets the usual
404. Every change writes an audit event."""

import uuid
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from ..core.money import quantize_amount
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..schemas import year_plan as schemas
from ..services import audit
from ..services import year_plan_service as service

router = APIRouter(tags=["year-plan"])

reader = require("yearplan.manage")

_SETTINGS = ["year", "currency", "starting_balance", "include_sent_quotes", "project_tax_rate"]
_ENTRY = [
    "direction", "label", "currency", "amount", "tax_rate", "frequency", "first_month", "last_month",
    "extra_month_1", "extra_month_2", "is_active",
]
_CELL = ["year", "currency", "row_key", "month", "net", "gross"]


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)


def _refused(db: Session, error: service.YearPlanError) -> HTTPException:
    db.rollback()
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error))


def _m(value: Decimal) -> Decimal:
    return quantize_amount(value)


def _totals(totals: service.Totals) -> schemas.YearPlanTotals:
    return schemas.YearPlanTotals(
        net=[_m(v) for v in totals.net], gross=[_m(v) for v in totals.gross],
        total_net=_m(sum(totals.net, Decimal("0"))), total_gross=_m(sum(totals.gross, Decimal("0"))),
    )


def _row(row: service.Row) -> schemas.YearPlanRow:
    return schemas.YearPlanRow(
        key=row.key, kind=row.kind, direction=row.direction, label=row.label,
        entry_id=row.entry.id if row.entry is not None else None,
        cells=[
            schemas.YearPlanCell(
                month=c.month, net=_m(c.net), gross=_m(c.gross), edited=c.edited,
                auto_net=_m(c.auto_net), auto_gross=_m(c.auto_gross),
                items=[schemas.YearPlanItem(label=i.label, net=_m(i.net), gross=_m(i.gross)) for i in c.items],
            )
            for c in row.cells
        ],
        total_net=_m(sum((c.net for c in row.cells), Decimal("0"))),
        total_gross=_m(sum((c.gross for c in row.cells), Decimal("0"))),
    )


def _entry(entry) -> schemas.YearPlanEntry:
    return schemas.YearPlanEntry(
        id=entry.id, direction=entry.direction, label=entry.label, currency=entry.currency, amount=_m(entry.amount),
        tax_rate=_m(entry.tax_rate), frequency=entry.frequency, first_month=entry.first_month,
        last_month=entry.last_month, extra_month_1=entry.extra_month_1, extra_month_2=entry.extra_month_2,
    )


@router.get("/year-plan", response_model=schemas.YearPlanResponse, operation_id="get_year_plan")
def get_year_plan(
    year: int = Query(),
    currency: Optional[str] = Query(default=None, min_length=3, max_length=3),
    db: Session = Depends(get_db),
    membership: Membership = Depends(reader),
):
    """Twelve months of money in and out with the balance, net and gross."""
    try:
        plan = service.build(db, membership, year=year, currency=currency)
    except service.YearPlanError as error:
        raise _refused(db, error) from None
    return schemas.YearPlanResponse(
        year=plan.year, currency=plan.currency, currencies=plan.currencies,
        starting_balance=_m(plan.starting_balance), include_sent_quotes=plan.include_sent_quotes,
        project_tax_rate=_m(plan.project_tax_rate) if plan.project_tax_rate is not None else None,
        current_month=plan.current_month, rows=[_row(r) for r in plan.rows],
        total_in=_totals(plan.total_in), total_out=_totals(plan.total_out), result=_totals(plan.result),
        balance=schemas.YearPlanBalance(
            net=[_m(v) for v in plan.balance.net], gross=[_m(v) for v in plan.balance.gross]
        ),
        sent_net=_m(plan.sent_net), sent_gross=_m(plan.sent_gross), entries=[_entry(e) for e in plan.entries],
    )


@router.put("/year-plan/settings", status_code=status.HTTP_204_NO_CONTENT, operation_id="set_year_plan_settings")
def set_settings(
    body: schemas.YearPlanSettingsWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(reader),
):
    """Starting balance and switches of one year."""
    old = service.settings_of(db, membership, body.year, body.currency.upper())
    before = audit.snapshot(old, _SETTINGS) if old is not None else None
    try:
        row = service.save_settings(
            db, membership, year=body.year, currency=body.currency, starting_balance=body.starting_balance,
            include_sent_quotes=body.include_sent_quotes, project_tax_rate=body.project_tax_rate,
        )
    except service.YearPlanError as error:
        raise _refused(db, error) from None
    audit.record(
        db, audit.actor_from(request, membership=membership), row, "year_plan.settings_changed",
        before, audit.snapshot(row, _SETTINGS), fields=_SETTINGS,
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/year-plan/entries", response_model=schemas.YearPlanEntry, status_code=status.HTTP_201_CREATED,
    operation_id="create_year_plan_entry",
)
def create_entry(
    body: schemas.YearPlanEntryData,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(reader),
):
    """A fixed cost or an income typed by hand."""
    try:
        values = service.entry_values(**body.model_dump())
    except service.YearPlanError as error:
        raise _refused(db, error) from None
    row = service.YearPlanEntry(company_id=membership.company_id, **values)
    db.add(row)
    db.flush()
    audit.record(
        db, audit.actor_from(request, membership=membership), row, "year_plan.entry_added",
        None, audit.snapshot(row, _ENTRY), fields=_ENTRY,
    )
    db.commit()
    return _entry(row)


@router.put("/year-plan/entries/{year_plan_entry_id}", response_model=schemas.YearPlanEntry, operation_id="update_year_plan_entry")
def update_entry(
    year_plan_entry_id: uuid.UUID,
    body: schemas.YearPlanEntryData,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(reader),
):
    """Replace a typed row. It changes every month the row stands in, also past
    ones; to raise a rent from March, end the old row and add a new one."""
    row = service.entry_of(db, membership, year_plan_entry_id)
    if row is None:
        raise _not_found()
    before = audit.snapshot(row, _ENTRY)
    try:
        values = service.entry_values(**body.model_dump())
    except service.YearPlanError as error:
        raise _refused(db, error) from None
    for name, value in values.items():
        setattr(row, name, value)
    db.flush()
    audit.record(
        db, audit.actor_from(request, membership=membership), row, "year_plan.entry_changed",
        before, audit.snapshot(row, _ENTRY), fields=_ENTRY,
    )
    db.commit()
    return _entry(row)


@router.delete("/year-plan/entries/{year_plan_entry_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="remove_year_plan_entry")
def remove_entry(
    year_plan_entry_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(reader),
):
    """Take a typed row out of every year. The record is kept."""
    row = service.entry_of(db, membership, year_plan_entry_id)
    if row is None:
        raise _not_found()
    before = audit.snapshot(row, _ENTRY)
    row.is_active = False
    db.flush()
    audit.record(
        db, audit.actor_from(request, membership=membership), row, "year_plan.entry_removed",
        before, audit.snapshot(row, _ENTRY), fields=_ENTRY,
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/year-plan/cells", status_code=status.HTTP_204_NO_CONTENT, operation_id="set_year_plan_cell")
def set_cell(
    body: schemas.YearPlanCellWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(reader),
):
    """Overwrite one month of one row, or with no amount bring the automatic
    figure back."""
    where = {"year": body.year, "currency": body.currency, "row_key": body.row_key, "month": body.month}
    old = service.cell_of(db, membership, **where)
    before = audit.snapshot(old, _CELL) if old is not None else None
    actor = audit.actor_from(request, membership=membership)
    if body.net is None:
        if old is not None:
            audit.record(db, actor, old, "year_plan.cell_cleared", before, None, fields=_CELL)
            db.delete(old)
            db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    try:
        row = service.set_cell(db, membership, **where, net=body.net, gross=body.gross)
    except service.YearPlanError as error:
        raise _refused(db, error) from None
    except LookupError:
        raise _not_found() from None
    audit.record(db, actor, row, "year_plan.cell_changed", before, audit.snapshot(row, _CELL), fields=_CELL)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
