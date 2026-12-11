"""Figures per stop and for the whole project (multi-stop slice 3).

Mathias, 2026-12-10: "track every metric per stop and per project" so a
customer can be reported to. This module only *gathers*: the budget's
numbers are the budget service's and the tracking module's (the one
calculation engine, rule 2), the invoice's open amount is
`invoice_service.amounts_for`, and a finalized document's net is the total
stored at finalize. What is added here is the sum of figures that already
exist, across the documents of one stop and across the stops.

A figure that does not exist (a stop with no budget) is None, and the screen
says "no budget"; it is never 0 (design section 7).

Which budget counts: the stop's newest active budget. A stop may keep
alternatives; `budget_count` tells the screen to say that the newest is the
one counted.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

ZERO = Decimal("0")
from ..models.document import Document
from ..models.project import Budget, Project, ProjectStop
from ..schemas.project_stop import (
    FigureBudget,
    FigureInvoices,
    FigureQuotes,
    ProjectFigures,
    StopFigures,
)
from . import budget_service, budget_tracking_service, invoice_service
from .permissions import scoped

#: Quote statuses that count as quoted: a draft is not yet a promise, a
#: declined or withdrawn one is not one any more, a superseded one has been
#: replaced by its later revision.
_QUOTED = ("finalized", "sent", "accepted")


def _net(doc: Document) -> Decimal:
    return Decimal((doc.totals or {}).get("net") or "0")


def _counted_budget(budgets: list[Budget]) -> Optional[Budget]:
    if not budgets:
        return None
    return sorted(budgets, key=lambda b: b.created_at)[-1]


def _budget_figures(db: Session, budgets: list[Budget]) -> Optional[FigureBudget]:
    budget = _counted_budget(budgets)
    if budget is None:
        return None
    calculated = budget_service.calculated(db, budget)
    tracked = budget_tracking_service.tracking(db, budget).budget
    totals = calculated["totals"]
    proposed = sum((e["price"] for e in calculated["extras"] if e["status"] == "proposed"), ZERO)
    accepted = sum((e["price"] for e in calculated["extras"] if e["status"] == "accepted"), ZERO)
    return FigureBudget(
        budget_id=budget.id,
        budget_name=budget.name,
        budget_count=len(budgets),
        baseline_net=totals["baseline"]["net"],
        net_with_extras=totals["with_extras"]["net"],
        estimate_cost=tracked.estimate_cost,
        extras_proposed=proposed,
        extras_accepted=accepted,
        committed_open=tracked.committed_open,
        actual=tracked.actual,
        remaining=tracked.remaining,
        forecast_cost=tracked.efc,
        forecast_margin=tracked.forecast_margin,
    )


def _quote_figures(docs: list[Document]) -> FigureQuotes:
    live = [
        d for d in docs
        if d.type == "quote" and d.status in _QUOTED and d.withdrawn_at is None and d.superseded_at is None
    ]
    return FigureQuotes(
        count=len(live),
        quoted_net=sum((_net(d) for d in live), ZERO),
        accepted_net=sum((_net(d) for d in live if d.status == "accepted"), ZERO),
    )


def _invoice_figures(db: Session, docs: list[Document], today: date) -> FigureInvoices:
    invoices = [d for d in docs if d.type == "invoice" and d.status != "draft"]
    credit_notes = [d for d in docs if d.type == "credit_note" and d.status != "draft"]
    amounts = invoice_service.amounts_for(db, invoices)
    paid = ZERO
    open_ = ZERO
    overdue = ZERO
    for inv in invoices:
        row = amounts[inv.id]
        paid += row.paid
        remaining = max(row.open, ZERO)
        open_ += remaining
        if remaining > 0 and inv.due_date is not None and inv.due_date < today:
            overdue += remaining
    return FigureInvoices(
        count=len(invoices),
        invoiced_net=sum((_net(d) for d in invoices), ZERO),
        # Credit notes are stored negative; the figure is their size.
        credited_net=sum((-_net(d) for d in credit_notes), ZERO),
        invoiced_gross=sum((invoice_service.gross_of(d) for d in invoices), ZERO),
        paid=paid,
        open=open_,
        overdue=overdue,
    )


def _sum_budgets(parts: list[Optional[FigureBudget]]) -> Optional[FigureBudget]:
    present = [p for p in parts if p is not None]
    if not present:
        return None

    def total(name: str) -> Decimal:
        return sum((getattr(p, name) or ZERO for p in present), ZERO)

    return FigureBudget(
        budget_count=sum(p.budget_count for p in present),
        baseline_net=total("baseline_net"),
        net_with_extras=total("net_with_extras"),
        estimate_cost=total("estimate_cost"),
        extras_proposed=total("extras_proposed"),
        extras_accepted=total("extras_accepted"),
        committed_open=total("committed_open"),
        actual=total("actual"),
        remaining=total("remaining"),
        forecast_cost=total("forecast_cost"),
        forecast_margin=total("forecast_margin"),
    )


def _sum_quotes(parts: list[Optional[FigureQuotes]]) -> Optional[FigureQuotes]:
    present = [p for p in parts if p is not None]
    if not present:
        return None
    return FigureQuotes(
        count=sum(p.count for p in present),
        quoted_net=sum((p.quoted_net for p in present), ZERO),
        accepted_net=sum((p.accepted_net for p in present), ZERO),
    )


def _sum_invoices(parts: list[Optional[FigureInvoices]]) -> Optional[FigureInvoices]:
    present = [p for p in parts if p is not None]
    if not present:
        return None
    return FigureInvoices(
        count=sum(p.count for p in present),
        invoiced_net=sum((p.invoiced_net for p in present), ZERO),
        credited_net=sum((p.credited_net for p in present), ZERO),
        invoiced_gross=sum((p.invoiced_gross for p in present), ZERO),
        paid=sum((p.paid for p in present), ZERO),
        open=sum((p.open for p in present), ZERO),
        overdue=sum((p.overdue for p in present), ZERO),
    )


def project_figures(db: Session, membership, project: Project, *, today: Optional[date] = None) -> ProjectFigures:
    """The figures of every stop (active or retired), of the project level and
    of everything together. A part the caller may not see is None."""
    today = today or date.today()
    see_budgets = membership.can("budgets.view")
    see_quotes = membership.can("quotes.view")
    see_invoices = membership.can("invoices.view")

    stops = (
        scoped(db.query(ProjectStop), membership)
        .filter(ProjectStop.project_id == project.id)
        .order_by(ProjectStop.position, ProjectStop.created_at)
        .all()
    )
    budgets = (
        scoped(db.query(Budget), membership).filter(Budget.project_id == project.id, Budget.is_active.is_(True)).all()
        if see_budgets
        else []
    )
    docs = (
        scoped(db.query(Document), membership)
        .filter(Document.project_id == project.id, Document.is_active.is_(True))
        .all()
        if (see_quotes or see_invoices)
        else []
    )

    def one(stop_id: Optional[uuid.UUID], name: Optional[str]) -> StopFigures:
        mine_budgets = [b for b in budgets if b.stop_id == stop_id]
        mine_docs = [d for d in docs if d.stop_id == stop_id]
        return StopFigures(
            stop_id=stop_id,
            name=name,
            budget=_budget_figures(db, mine_budgets) if see_budgets else None,
            quotes=_quote_figures(mine_docs) if see_quotes else None,
            invoices=_invoice_figures(db, mine_docs, today) if see_invoices else None,
        )

    per_stop = [one(s.id, s.name) for s in stops]
    level = one(None, None)
    every = per_stop + [level]
    total = StopFigures(
        budget=_sum_budgets([f.budget for f in every]),
        quotes=_sum_quotes([f.quotes for f in every]),
        invoices=_sum_invoices([f.invoices for f in every]),
    )
    overall = level.quotes.quoted_net if level.quotes is not None else None
    stops_quoted = _sum_quotes([f.quotes for f in per_stop])
    stops_net = stops_quoted.quoted_net if stops_quoted is not None else None
    return ProjectFigures(
        currency=_currency(db, project, budgets, docs),
        stops=per_stop,
        project_level=level,
        total=total,
        overall_quoted_net=overall,
        stops_quoted_net=stops_net,
        difference_net=(overall - stops_net) if overall is not None and stops_net is not None else None,
    )


def _currency(db: Session, project: Project, budgets: list[Budget], docs: list[Document]) -> str:
    for source in (docs, budgets):
        for row in source:
            if row.currency:
                return row.currency
    return "EUR"
