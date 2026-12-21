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
from ..billing.calc.engine import percent_share
from ..core.rounding import quantize_amount
from ..schemas.project_stop import (
    FigureBilled,
    FigureBudget,
    FigureInvoices,
    FigureMargin,
    FigureQuotes,
    FigureSold,
    FigureStatus,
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


def _budget_figures(db: Session, budgets: list[Budget]):
    """`(FigureBudget, counted Budget row, tracked rollup)` or `(None, None, None)`."""
    budget = _counted_budget(budgets)
    if budget is None:
        return None, None, None
    calculated = budget_service.calculated(db, budget)
    tracked = budget_tracking_service.tracking(db, budget).budget
    totals = calculated["totals"]
    proposed = sum((e["price"] for e in calculated["extras"] if e["status"] == "proposed"), ZERO)
    accepted = sum((e["price"] for e in calculated["extras"] if e["status"] == "accepted"), ZERO)
    figure = FigureBudget(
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
    return figure, budget, tracked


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


#: Spent at this share of the cost estimate (or more) puts a stop on "watch".
WATCH_AT_PERCENT = Decimal("90")


def _sold_figures(
    docs: list[Document],
    quotes: FigureQuotes,
    budget: Optional[Budget],
    budget_figure: Optional[FigureBudget],
    *,
    see_budgets: bool,
) -> FigureSold:
    """What was promised ("verkauft"), net.

    Quotes first. A **locked** budget that no quote was made from counts at
    its locked price instead ("a budget can also be sold", Mathias,
    2026-12-18). A quote made from the budget, in whatever state short of
    withdrawn, means the quote is the sold figure and the budget is not
    counted as well, so nothing is counted twice. [Guessing] that "locked"
    is how a budget is marked agreed."""
    made_from = (
        {
            d.source_budget_id
            for d in docs
            if d.type == "quote" and d.source_budget_id is not None and d.withdrawn_at is None
        }
        if budget is not None
        else set()
    )
    from_budget = ZERO
    source = "quotes" if quotes.count else "none"
    if (
        not quotes.count
        and see_budgets
        and budget is not None
        and budget.is_locked
        and budget.id not in made_from
        and budget_figure is not None
        and budget_figure.baseline_net is not None
    ):
        from_budget = budget_figure.baseline_net
        source = "budget"
    # Extras are only known to a role that may open budgets. A stop with no
    # budget has none, which is a known zero, not an unknown.
    if not see_budgets:
        extras = None
    elif budget_figure is None:
        extras = ZERO
    else:
        extras = budget_figure.extras_accepted
    total = None
    if source != "none":
        total = quotes.quoted_net + from_budget + (extras if extras is not None else ZERO)
    return FigureSold(
        source=source,
        quoted_net=quotes.quoted_net,
        from_budget_net=from_budget,
        extras_agreed_net=extras,
        total_net=total,
    )


def _billed_figures(invoices: FigureInvoices, sold: Optional[FigureSold]) -> FigureBilled:
    billed = invoices.invoiced_net - invoices.credited_net
    to_bill = None
    above = False
    if sold is not None and sold.total_net is not None and sold.extras_agreed_net is not None:
        to_bill = max(sold.total_net - billed, ZERO)
        above = billed > sold.total_net
    return FigureBilled(
        invoiced_net=invoices.invoiced_net,
        credited_net=invoices.credited_net,
        billed_net=billed,
        paid=invoices.paid,
        open=invoices.open,
        overdue=invoices.overdue,
        to_bill_net=to_bill,
        billed_above_sold=above,
    )


def _margin_figures(
    sold: Optional[FigureSold], billed: Optional[FigureBilled], budget: Optional[FigureBudget]
) -> Optional[FigureMargin]:
    """Each margin only when everything it is built from is visible and
    exists: a margin built from some of its parts would be a wrong number."""
    if budget is None or budget.forecast_cost is None:
        return None
    forecast = forecast_pct = so_far = so_far_pct = None
    if sold is not None and sold.total_net is not None:
        forecast = quantize_amount(sold.total_net - budget.forecast_cost)
        forecast_pct = percent_share(forecast, sold.total_net)
    if billed is not None and budget.actual is not None:
        so_far = quantize_amount(billed.billed_net - budget.actual)
        so_far_pct = percent_share(so_far, billed.billed_net)
    if forecast is None and so_far is None:
        return None
    return FigureMargin(
        forecast_net=forecast, forecast_percent=forecast_pct, so_far_net=so_far, so_far_percent=so_far_pct
    )


def _status_figures(budget: Optional[FigureBudget]) -> FigureStatus:
    if budget is None or budget.estimate_cost is None or budget.forecast_cost is None:
        return FigureStatus(level="none")
    spent_pct = percent_share(budget.actual or ZERO, budget.estimate_cost)
    if budget.forecast_cost > budget.estimate_cost:
        return FigureStatus(
            level="over", over_by=quantize_amount(budget.forecast_cost - budget.estimate_cost), spent_percent=spent_pct
        )
    if spent_pct is not None and spent_pct >= WATCH_AT_PERCENT:
        return FigureStatus(level="watch", spent_percent=spent_pct)
    return FigureStatus(level="ok", spent_percent=spent_pct)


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


def _sum_sold(parts: list[Optional[FigureSold]]) -> Optional[FigureSold]:
    present = [p for p in parts if p is not None]
    if not present:
        return None
    counted = [p for p in present if p.total_net is not None]
    if not counted:
        return FigureSold(source="none", quoted_net=ZERO, from_budget_net=ZERO, extras_agreed_net=None, total_net=None)
    unknown_extras = any(p.extras_agreed_net is None for p in counted)
    return FigureSold(
        source="quotes" if any(p.source == "quotes" for p in counted) else "budget",
        quoted_net=sum((p.quoted_net for p in counted), ZERO),
        from_budget_net=sum((p.from_budget_net for p in counted), ZERO),
        extras_agreed_net=None if unknown_extras else sum((p.extras_agreed_net for p in counted), ZERO),
        total_net=sum((p.total_net for p in counted), ZERO),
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
        budget_figure, counted, _tracked = _budget_figures(db, mine_budgets) if see_budgets else (None, None, None)
        quotes = _quote_figures(mine_docs) if see_quotes else None
        invoices = _invoice_figures(db, mine_docs, today) if see_invoices else None
        sold = (
            _sold_figures(mine_docs, quotes, counted, budget_figure, see_budgets=see_budgets)
            if quotes is not None
            else None
        )
        billed = _billed_figures(invoices, sold) if invoices is not None else None
        return StopFigures(
            stop_id=stop_id,
            name=name,
            budget=budget_figure,
            quotes=quotes,
            invoices=invoices,
            sold=sold,
            billed=billed,
            margin=_margin_figures(sold, billed, budget_figure),
            status=_status_figures(budget_figure),
        )

    per_stop = [one(s.id, s.name) for s in stops]
    level = one(None, None)
    every = per_stop + [level]
    total_budget = _sum_budgets([f.budget for f in every])
    total_quotes = _sum_quotes([f.quotes for f in every])
    total_invoices = _sum_invoices([f.invoices for f in every])
    total_sold = _sum_sold([f.sold for f in every]) if see_quotes else None
    total_billed = _billed_figures(total_invoices, total_sold) if total_invoices is not None else None
    total = StopFigures(
        budget=total_budget,
        quotes=total_quotes,
        invoices=total_invoices,
        sold=total_sold,
        billed=total_billed,
        margin=_margin_figures(total_sold, total_billed, total_budget),
        status=_status_figures(total_budget),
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
