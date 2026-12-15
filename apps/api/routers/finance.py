"""The finance overview (FIN1): what categories, items, people, customers and
projects earn and cost.

One permission, `reports.view`: owner, admin and accountant, and the tax
advisor only where the company switched on advisor reports. Pay per person is
in here, so producers and staff have no way in, and a missing permission is a
404 like everywhere. Read only; nothing here writes.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..core.money import quantize_amount
from ..database import get_db
from ..middleware.company import NOT_FOUND_DETAIL, Membership, require
from ..schemas.finance import (
    FinanceDetailResponse,
    FinanceDetailRow,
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


def _m(value: Decimal) -> Decimal:
    """Two decimals, always, so an empty total reads 0.00 like every other amount."""
    return quantize_amount(value)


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
    membership: Membership = Depends(require("reports.view")),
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
        rows=[
            FinanceRow(
                key=r.key, label=r.label, parent_key=r.parent_key, depth=r.depth, revenue=_m(r.revenue), cost=_m(r.cost),
                margin=_m(r.margin), margin_percent=_percent(r.margin, r.revenue),
                quoted=_m(r.quoted) if quotes else None, days=r.days if tab == "people" else None,
                special=r.special, not_a_contact=r.not_a_contact,
            )
            for r in report.rows
        ],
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
    membership: Membership = Depends(require("reports.view")),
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
