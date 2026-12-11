"""The dashboard's budget overview: how the money of a project, or of the whole
company, stands against its estimate (DASH4).

**Nothing is computed here that the budget's own cost view does not already
compute.** Every budget goes through `budget_tracking_service.tracking`, the
same call `GET /budgets/{id}/tracking` makes, so the dashboard and the budget
page cannot disagree by a cent (CLAUDE.md rule 2). What this module adds is
choosing the budgets and rolling them up, per currency: a euro budget and a
Swiss-franc budget are never added together.

**Which budgets.** One project: every active budget of that project, whatever
its status. The whole company: active, not closed budgets of projects that are
planning or active, at most 60 (the rest is said, not silently dropped).
Visible to people who may open budgets (`budgets.view`): they see cost rates
and margins on the sheet already, and this shows nothing more.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from ..billing.budget import tracking as tracking_math
from ..models.project import Budget, Project
from . import budget_service
from . import budget_tracking_service as tracking_service
from .permissions import scoped

MAX_BUDGETS = 60
_OPEN_PROJECT_STATUSES = ("planning", "active")


@dataclass
class Row:
    budget_id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    name: str
    currency: str
    closed: bool
    estimate_cost: Decimal
    actual: Decimal
    exposure: Decimal
    efc: Decimal
    variance: Decimal
    over_budget: bool
    actual_percent: Optional[Decimal]
    price: Optional[Decimal]
    forecast_margin: Optional[Decimal]
    forecast_margin_percent: Optional[Decimal]


@dataclass
class Total:
    currency: str
    budgets: int
    over_budget: int
    estimate_cost: Decimal
    actual: Decimal
    exposure: Decimal
    efc: Decimal
    variance: Decimal
    actual_percent: Optional[Decimal]
    price: Optional[Decimal]
    forecast_margin: Optional[Decimal]
    forecast_margin_percent: Optional[Decimal]


@dataclass
class Overview:
    totals: list[Total] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)
    #: More budgets matched than are shown.
    truncated: bool = False
    #: Budgets the calculation could not price (a tax code is missing, say);
    #: left out of the numbers and counted, never guessed.
    unavailable: int = 0


def overview(db: Session, membership, *, project_id: Optional[uuid.UUID] = None) -> Overview:
    query = (
        scoped(db.query(Budget, Project.name), membership)
        .join(Project, Project.id == Budget.project_id)
        .filter(Budget.is_active.is_(True))
    )
    if project_id is not None:
        query = query.filter(Budget.project_id == project_id)
    else:
        query = query.filter(Budget.closed_at.is_(None), Project.status.in_(_OPEN_PROJECT_STATUSES))
    matched = query.order_by(Project.name, Budget.is_primary.desc(), Budget.name).limit(MAX_BUDGETS + 1).all()

    result = Overview(truncated=len(matched) > MAX_BUDGETS)
    for budget, project_name in matched[:MAX_BUDGETS]:
        # The same two steps as the budget's own tracking endpoint.
        budget_service.sync_computed_globals(db, budget)
        db.commit()
        try:
            tracked = tracking_service.tracking(db, budget).budget
        except budget_service.BudgetError:
            result.unavailable += 1
            continue
        result.rows.append(
            Row(
                budget_id=budget.id,
                project_id=budget.project_id,
                project_name=project_name,
                name=budget.name,
                currency=budget.currency,
                closed=budget.closed_at is not None,
                estimate_cost=tracked.estimate_cost,
                actual=tracked.actual,
                exposure=tracked.exposure,
                efc=tracked.efc,
                variance=tracked.variance,
                over_budget=tracked.over_budget,
                actual_percent=tracking_math.percent_of(tracked.actual, tracked.estimate_cost),
                price=tracked.price,
                forecast_margin=tracked.forecast_margin,
                forecast_margin_percent=tracked.forecast_margin_percent,
            )
        )

    # Budgets over their estimate first, then the biggest overrun, so the
    # budgets that need a look are at the top of a short list.
    result.rows.sort(key=lambda r: (not r.over_budget, -r.variance, r.project_name, r.name))
    result.totals = _totals(result.rows)
    return result


def _totals(rows: list[Row]) -> list[Total]:
    by_currency: dict[str, list[Row]] = {}
    for row in rows:
        by_currency.setdefault(row.currency, []).append(row)
    totals = []
    for currency in sorted(by_currency):
        group = by_currency[currency]
        estimate = tracking_math.total_of([r.estimate_cost for r in group])
        actual = tracking_math.total_of([r.actual for r in group])
        priced = all(r.price is not None for r in group)
        price = tracking_math.total_of([r.price for r in group]) if priced else None
        efc = tracking_math.total_of([r.efc for r in group])
        margin = tracking_math.total_of([r.forecast_margin for r in group]) if priced and all(r.forecast_margin is not None for r in group) else None
        totals.append(
            Total(
                currency=currency,
                budgets=len(group),
                over_budget=sum(1 for r in group if r.over_budget),
                estimate_cost=estimate,
                actual=actual,
                exposure=tracking_math.total_of([r.exposure for r in group]),
                efc=efc,
                variance=tracking_math.total_of([r.variance for r in group]),
                actual_percent=tracking_math.percent_of(actual, estimate),
                price=price,
                forecast_margin=margin,
                forecast_margin_percent=tracking_math.percent_of(margin, price) if margin is not None else None,
            )
        )
    return totals
