"""The finance overview (FIN1): what categories, items, people, customers and
projects earn and cost.

Two doors. `reports.view` (owner, admin, accountant, and the tax advisor only
where the company switched on advisor reports) sees every project. `finance.view`
(adds producers) sees only the projects whose finances were shared with that
producer, one project and one producer at a time (`/projects/{id}/finance-access`,
which only `reports.view` may read or change, so a producer cannot grant
themselves anything). Pay per person is in here, so staff have no way in, and a
missing permission is a 404 like everywhere. The report is read only.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from ..core.money import quantize_amount
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, current_membership, require
from ..models.project import Project
from ..services import audit
from ..services.permissions import scoped
from ..schemas.finance import (
    FinanceAccessResponse,
    FinanceAccessWrite,
    FinancePartial,
    FinanceProducer,
    FinanceDetailResponse,
    FinanceDetailRow,
    FinanceFlow,
    FinanceFlowPart,
    FinanceResponse,
    FinanceRow,
    FinanceTab,
)
from ..services import finance_service as service

router = APIRouter(tags=["finance"])


def _percent(margin: Decimal, revenue: Decimal) -> Optional[Decimal]:
    if revenue == 0:
        return None
    return (margin * 100 / revenue).quantize(Decimal("0.1"))


def finance_reader(membership: Membership = Depends(current_membership)) -> Membership:
    """Whoever may open the page at all: every project (`reports.view`) or the
    shared ones (`finance.view`). Anybody else gets the usual 404."""
    if not (membership.can("reports.view") or membership.can("finance.view")):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    return membership


def _m(value: Decimal) -> Decimal:
    """Two decimals, always, so an empty total reads 0.00 like every other amount."""
    return quantize_amount(value)


def _flow(db: Session, membership: Membership, facts) -> Optional[FinanceFlow]:
    sources, uses, total = service.money_flow(db, membership, facts)
    if total <= 0:
        return None

    def part(p) -> FinanceFlowPart:
        return FinanceFlowPart(
            kind=p.kind, key=p.key, label=p.label, amount=_m(p.amount),
            share=(p.amount * 100 / total).quantize(Decimal("0.01")),
        )

    return FinanceFlow(total=_m(total), sources=[part(p) for p in sources], uses=[part(p) for p in uses])


def _report(db, membership, *, tab, start, end, currency, project_id, quotes):
    try:
        return service.build(
            db, membership, tab=tab, start=start, end=end, currency=currency, project_id=project_id,
            include_quotes=quotes,
        )
    except service.FinanceError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    except LookupError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL) from None


@router.get("/finance", response_model=FinanceResponse, operation_id="get_finance")
def get_finance(
    tab: FinanceTab = Query(default="categories"),
    start: Optional[date] = Query(default=None, alias="from"),
    end: Optional[date] = Query(default=None, alias="to"),
    currency: Optional[str] = Query(default=None, min_length=3, max_length=3),
    project_id: Optional[uuid.UUID] = Query(default=None),
    quotes: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(finance_reader),
):
    """Revenue (paid invoices), cost (cost entries) and margin per row of one
    tab, for a period and one currency. Quotes only when `quotes=true`, and then
    in a column of their own."""
    report = _report(db, membership, tab=tab, start=start, end=end, currency=currency, project_id=project_id, quotes=quotes)
    margin = report.revenue - report.cost
    return FinanceResponse(
        tab=report.tab, currency=report.currency, currencies=report.currencies, include_quotes=quotes,
        revenue=_m(report.revenue), cost=_m(report.cost), margin=_m(margin),
        margin_percent=_percent(margin, report.revenue),
        quoted=_m(report.quoted) if quotes else None,
        planned=_m(report.planned) if report.facts_have_planned else None,
        partly_paid=(
            FinancePartial(
                count=len(report.partial),
                received=_m(sum((p.received for p in report.partial), Decimal("0"))),
                open=_m(sum((p.open for p in report.partial), Decimal("0"))),
            )
            if report.partial
            else None
        ),
        limited=report.limited,
        rows=[
            FinanceRow(
                key=r.key, label=r.label, parent_key=r.parent_key, depth=r.depth, revenue=_m(r.revenue), cost=_m(r.cost),
                margin=_m(r.margin), margin_percent=_percent(r.margin, r.revenue),
                quoted=_m(r.quoted) if quotes else None,
                planned=_m(r.planned) if report.facts_have_planned else None, days=r.days if tab == "people" else None,
                special=r.special, not_a_contact=r.not_a_contact,
            )
            for r in report.rows
        ],
        flow=_flow(db, membership, report.facts),
        unavailable=report.unavailable, truncated=report.truncated,
    )


@router.get("/finance/detail", response_model=FinanceDetailResponse, operation_id="get_finance_detail")
def get_finance_detail(
    key: str = Query(min_length=1, max_length=200),
    tab: FinanceTab = Query(default="categories"),
    start: Optional[date] = Query(default=None, alias="from"),
    end: Optional[date] = Query(default=None, alias="to"),
    currency: Optional[str] = Query(default=None, min_length=3, max_length=3),
    project_id: Optional[uuid.UUID] = Query(default=None),
    quotes: bool = Query(default=False),
    db: Session = Depends(get_db),
    membership: Membership = Depends(finance_reader),
):
    """The invoices, credit notes, quotes and cost entries behind one row."""
    report = _report(db, membership, tab=tab, start=start, end=end, currency=currency, project_id=project_id, quotes=quotes)
    row = next((r for r in report.rows if r.key == key), None)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    facts = service.matching(report.facts, tab, key, report.rows)
    return FinanceDetailResponse(
        tab=tab, key=key, label=row.label, currency=report.currency,
        rows=[
            FinanceDetailRow(
                kind=f.kind, amount=f.amount, on=f.on, label=f.label, source=f.source, source_id=f.source_id,
                number=f.number, note=f.note, project_id=f.project_id,
            )
            for f in sorted(facts, key=lambda f: (f.on, f.label), reverse=True)
        ],
    )


def _project_or_404(db: Session, membership: Membership, project_id: uuid.UUID) -> Project:
    row = scoped(db.query(Project), membership).filter(Project.id == project_id).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    return row


def _access(db: Session, membership: Membership, project: Project) -> FinanceAccessResponse:
    shared = {
        user_id
        for (user_id,) in db.query(service.ProjectFinanceAccess.user_id).filter(
            service.ProjectFinanceAccess.company_id == membership.company_id,
            service.ProjectFinanceAccess.project_id == project.id,
        )
    }
    return FinanceAccessResponse(
        producers=[
            FinanceProducer(user_id=u.id, name=u.name or u.email, email=u.email, shared=u.id in shared)
            for u in service.producers(db, membership)
        ]
    )


@router.get("/projects/{project_id}/finance-access", response_model=FinanceAccessResponse, operation_id="get_finance_access")
def get_finance_access(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("reports.view")),
):
    """Which of the company's producers may see this project's finances."""
    return _access(db, membership, _project_or_404(db, membership, project_id))


@router.put("/projects/{project_id}/finance-access", response_model=FinanceAccessResponse, operation_id="set_finance_access")
def set_finance_access(
    project_id: uuid.UUID,
    body: FinanceAccessWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("reports.view")),
):
    """Share this project's finances with exactly these producers. Audited."""
    project = _project_or_404(db, membership, project_id)
    try:
        added, removed = service.set_shared(db, membership, project, body.user_ids)
    except service.FinanceError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None
    if added or removed:
        audit.record(
            db,
            audit.actor_from(request, membership=membership),
            project,
            "project.finance_access_changed",
            {"producers": [str(u) for u in removed]},
            {"producers": [str(u) for u in added]},
            fields=["producers"],
        )
    db.commit()
    return _access(db, membership, project)
