"""Resetting a document series (D286): going live after a test period.

Deleting a finalized document (a withdrawn quote, a never-sent invoice) leaves
its number used, so the series now has a hole. This is the one place that
closes it: it releases the numbers whose every document is deleted, and moves
the counter back to just after the highest number still on a live document.

What it will never do is issue a number twice. A number that a live document
(or a credit note, or a sent invoice) carries is not released, and a counter
below one of those is refused with the number named. The same unique
constraint (`series_id, number`) still stands under all of it.

Only the quote and invoice series can be reset. A credit note is never
deleted, and the customer, project and call-sheet numbers are not documents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy.orm import Session

from ..models.document import Document
from ..models.number_series import RESET_YEARLY, NumberAllocation, NumberSeries
from . import number_series as engine

RESETTABLE = ("quote", "invoice")


class ResetRefused(Exception):
    """A readable reason, shown to the person."""


@dataclass
class ResetPlan:
    release: list[NumberAllocation] = field(default_factory=list)
    floor: int = 1
    next_value: int = 1
    next_number: str = ""
    kept: int = 0


def _live_numbers(db: Session, series: NumberSeries) -> set[str]:
    rows = (
        db.query(Document.number)
        .filter(Document.series_id == series.id, Document.is_active.is_(True), Document.number.isnot(None))
        .all()
    )
    return {number for (number,) in rows}


def _deleted_numbers(db: Session, series: NumberSeries) -> set[str]:
    rows = (
        db.query(Document.number)
        .filter(Document.series_id == series.id, Document.is_active.is_(False), Document.number.isnot(None))
        .all()
    )
    return {number for (number,) in rows}


def plan(db: Session, series: NumberSeries, *, company, next_value: Optional[int] = None) -> ResetPlan:
    """What a reset would do. Writes nothing; raises `ResetRefused`."""
    if series.document_type not in RESETTABLE:
        raise ResetRefused("Only the quote and invoice numbers can be reset.")
    live = _live_numbers(db, series)
    gone = _deleted_numbers(db, series) - live
    allocations = db.query(NumberAllocation).filter(NumberAllocation.series_id == series.id).all()
    release = [a for a in allocations if a.number in gone]
    keep = [a for a in allocations if a.number not in gone]

    period = series.current_period
    if series.reset == RESET_YEARLY and period is not None:
        in_period = [a.value for a in keep if a.period == period]
    else:
        in_period = [a.value for a in keep]
    floor = (max(in_period) if in_period else 0) + 1

    chosen = floor if next_value is None else next_value
    if chosen < floor:
        clash = next((a for a in keep if a.value == chosen and (series.reset != RESET_YEARLY or a.period == period)), None)
        named = f"{clash.number} is already used" if clash is not None else f"numbers up to {floor - 1} are already used"
        raise ResetRefused(
            f"The next number cannot be {chosen}: {named} by a document that is kept. "
            f"The lowest possible next number is {floor}."
        )

    # What the next number would spell, against the numbers that stay.
    probe = _Probe(series, chosen)
    preview = engine.plan_number(db, probe, engine.document_date_in_company_timezone(company))
    kept_numbers = {a.number for a in keep}
    if preview.number in kept_numbers:
        raise ResetRefused(
            f"The next number would be {preview.number}, which a document that is kept already has. "
            "Choose a higher starting number."
        )
    return ResetPlan(release=release, floor=floor, next_value=chosen, next_number=preview.number, kept=len(keep))


@dataclass
class _Probe:
    """The fields `plan_number` reads, with the proposed counter in them."""

    id: object
    pattern: str
    reset: str
    next_value: int
    current_period: Optional[str]
    padding: int

    def __init__(self, series: NumberSeries, next_value: int):
        self.id = series.id
        self.pattern = series.pattern
        self.reset = series.reset
        self.next_value = next_value
        self.current_period = series.current_period
        self.padding = series.padding


def apply(db: Session, series: NumberSeries, plan_: ResetPlan) -> None:
    """Release the numbers and move the counter. In the caller's transaction."""
    for allocation in plan_.release:
        db.delete(allocation)
    series.next_value = plan_.next_value
    db.flush()
