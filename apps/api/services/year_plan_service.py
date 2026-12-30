"""The company year plan (YP1): money in and money out, month by month, with a
running balance.

**Nothing automatic is stored.** The rows that fill themselves are read from
what exists when the page is opened, so a paid invoice or a new quote shows at
once. A person can overwrite any one month of any row (`YearPlanCell`); taking
the overwrite away brings the automatic figure back.

**Which figure is in which month.**

* Past months show what was really paid: payments received on invoices, and
  cost entries (on their paid date, else the day the cost arose).
* The current month shows that plus what is still expected in it. Anything
  overdue is expected now.
* Later months show what is expected: open invoices by due date; accepted
  quotes, billing plan parts and repeat invoices by the date they can be
  billed plus the payment days; what a project's budget still has to spend,
  spread over the project's months.
* Typed rows (rent, salaries …) stand in every month they are due, past ones
  too: there is no record of their payment to read instead.

**Net and gross.** Both are returned for every figure and the page only picks
one. Invoices, quotes and repeat invoices carry their own tax. A cost entry is
stored net, so project costs get tax only where the company typed a rate.

**One currency at a time**, as on the Finance page.
"""

from __future__ import annotations

import uuid
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from ..core.money import quantize_amount
from ..models.document import Document, DocumentPayment
from ..models.project import Budget, BudgetActual, Project
from ..models.recurring import RecurringInvoice
from ..models.year_plan import DIRECTIONS, FREQUENCIES, YearPlan, YearPlanCell, YearPlanEntry
from . import billing_plan_service as billing
from . import budget_tracking_service
from . import invoice_service as invoices
from . import quote_service as q
from .permissions import scoped

ZERO = Decimal("0")
HUNDRED = Decimal("100")

INVOICES, ACCEPTED, BILLING, SENT, PROJECTS = "invoices", "accepted_quotes", "billing", "sent_quotes", "project_costs"
ENTRY = "entry"

#: Days from billing to money, where a document states no term.
DEFAULT_PAYMENT_DAYS = 30
_PAYMENT_DAYS = {"net14": 14, "net30": 30}
#: Projects whose remaining budget is still going to be spent.
_RUNNING = ("planning", "active")
MIN_YEAR, MAX_YEAR = 2000, 2100


class YearPlanError(ValueError):
    """A request a person can fix: the sentence says how."""


@dataclass
class Item:
    """One thing behind an automatic figure."""

    label: str
    net: Decimal
    gross: Decimal


@dataclass
class Cell:
    month: int
    auto_net: Decimal = ZERO
    auto_gross: Decimal = ZERO
    #: The figure somebody typed over the automatic one, if any.
    typed_net: Optional[Decimal] = None
    typed_gross: Optional[Decimal] = None
    items: list[Item] = field(default_factory=list)

    @property
    def edited(self) -> bool:
        return self.typed_net is not None

    @property
    def net(self) -> Decimal:
        return self.auto_net if self.typed_net is None else self.typed_net

    @property
    def gross(self) -> Decimal:
        return self.auto_gross if self.typed_gross is None else self.typed_gross


@dataclass
class Row:
    key: str
    kind: str
    direction: str
    label: str = ""
    entry: Optional[YearPlanEntry] = None
    cells: list[Cell] = field(default_factory=lambda: [Cell(month) for month in range(1, 13)])

    def add(self, month: int, net: Decimal, gross: Decimal, label: str) -> None:
        cell = self.cells[month - 1]
        cell.auto_net += net
        cell.auto_gross += gross
        cell.items.append(Item(label, net, gross))


@dataclass
class Totals:
    """Twelve months, net and gross."""

    net: list[Decimal]
    gross: list[Decimal]


@dataclass
class Plan:
    year: int
    currency: str
    currencies: list[str]
    starting_balance: Decimal
    include_sent_quotes: bool
    project_tax_rate: Optional[Decimal]
    #: 1-12 in this year, 0 before the year starts, 13 after it ended.
    current_month: int
    rows: list[Row]
    total_in: Totals
    total_out: Totals
    result: Totals
    balance: Totals
    #: Offered and not yet accepted, expected in this year, whether counted or not.
    sent_net: Decimal
    sent_gross: Decimal
    entries: list[YearPlanEntry]


# ─── Dates ──────────────────────────────────────────────────────────────────


def add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _index(day: date) -> int:
    """Months since year 0, for comparing months."""
    return day.year * 12 + day.month - 1


def _paid_after(day: date, choice: Optional[str]) -> date:
    """When money billed on `day` under a payment term is expected. Thirty
    days is taken as a month, so a monthly invoice lands once in every month
    instead of twice in some and never in others."""
    days = _PAYMENT_DAYS.get(choice or "", DEFAULT_PAYMENT_DAYS)
    return add_months(day, 1) if days == 30 else day + timedelta(days=days)


@dataclass
class _Clock:
    year: int
    today: date

    def month_of(self, expected: date) -> Optional[int]:
        """The month money still to come belongs to: the expected one, or this
        month when that day has passed. None when it falls in another year."""
        if _index(expected) < _index(self.today):
            expected = self.today
        return expected.month if expected.year == self.year else None


def _share(part: Decimal, net: Decimal, gross: Decimal) -> Decimal:
    """The net inside a gross amount that was paid or is open."""
    return quantize_amount(part * net / gross) if gross else part


def _taxed(net: Decimal, rate: Optional[Decimal]) -> Decimal:
    return quantize_amount(net * (HUNDRED + rate) / HUNDRED) if rate else net


def _stored(doc: Document) -> tuple[Decimal, Decimal]:
    totals = doc.totals or {}
    return Decimal(totals.get("net") or "0"), Decimal(totals.get("gross") or "0")


def _name(doc: Document) -> str:
    who = (doc.recipient or {}).get("name") or doc.title or ""
    return " · ".join(p for p in (doc.number, who) if p) or "—"


# ─── Money in ───────────────────────────────────────────────────────────────


def _invoice_row(db: Session, membership, currency: str, clock: _Clock) -> Row:
    row = Row(INVOICES, INVOICES, "in")
    documents = (
        invoices.documents(db, membership, invoices.INVOICE)
        .filter(Document.status != "draft", Document.currency == currency)
        .all()
    )
    by_id = {d.id: d for d in documents}
    amounts = invoices.amounts_for(db, documents)
    payments = (
        scoped(db.query(DocumentPayment), membership)
        .filter(
            DocumentPayment.voided_at.is_(None),
            DocumentPayment.paid_on >= date(clock.year, 1, 1),
            DocumentPayment.paid_on <= date(clock.year, 12, 31),
        )
        .order_by(DocumentPayment.paid_on, DocumentPayment.id)
    )
    for payment in payments:
        doc = by_id.get(payment.document_id)
        if doc is None:
            continue
        net, gross = _stored(doc)
        paid = Decimal(payment.amount)
        row.add(payment.paid_on.month, _share(paid, net, gross), paid, _name(doc))
    for doc in documents:
        owed = amounts[doc.id].open
        if owed <= 0 or invoices.derived_status(doc, amounts[doc.id], clock.today) == "cancelled":
            continue
        issued = doc.document_date or doc.finalized_at.date()
        month = clock.month_of(doc.due_date or _paid_after(issued, None))
        if month is None:
            continue
        net, gross = _stored(doc)
        row.add(month, _share(owed, net, gross), owed, _name(doc))
    return row


@dataclass
class _Offer:
    """A quote that is still going to be billed."""

    quote: Document
    #: (net, gross, expected on, label)
    parts: list[tuple[Decimal, Decimal, date, str]]
    planned: bool


def _service_day(quote: Document, projects: dict) -> date:
    project = projects.get(quote.project_id)
    return (
        quote.service_period_end
        or quote.service_period_start
        or (project.end_date if project else None)
        or (project.start_date if project else None)
        or quote.document_date
        or quote.finalized_at.date()
    )


def _rest_of(db: Session, quote: Document) -> tuple[Decimal, Decimal]:
    """A quote's net and gross, less what its finalized invoices already bill."""
    net, gross = _stored(quote)
    for invoice in invoices.invoices_from(db, quote):
        if invoice.status == "draft":
            continue
        for doc in (invoice, *invoices.credit_notes_of(db, invoice, finalized_only=True)):
            billed_net, billed_gross = _stored(doc)
            net -= billed_net
            gross -= billed_gross
    return net, gross


def _offers(db: Session, membership, currency: str, projects: dict, clock: _Clock) -> list[_Offer]:
    """Every live quote with something left to bill, with the day each part of
    it is expected to be paid."""
    quotes = (
        scoped(db.query(Document), membership)
        .filter(
            Document.type == q.QUOTE, Document.is_active.is_(True), Document.currency == currency,
            Document.status.in_(invoices.SOURCE_STATUSES),
            Document.withdrawn_at.is_(None), Document.superseded_at.is_(None),
        )
        .order_by(Document.created_at, Document.id)
        .all()
    )
    out: list[_Offer] = []
    for quote in quotes:
        term = quote.payment_terms_choice
        service = _paid_after(_service_day(quote, projects), term)
        plan = billing.plan_of(db, quote)
        parts: list[tuple[Decimal, Decimal, date, str]] = []
        if plan is None:
            net, gross = _rest_of(db, quote)
            if net > 0:
                parts.append((net, gross, service, _name(quote)))
            out.append(_Offer(quote, parts, planned=False))
            continue
        items = billing.items_of(db, plan)
        made = billing.invoices_by_item(db, items)
        figures = billing.forecast(db, quote, items, made)
        for item in items:
            doc = made.get(item.id)
            if (doc is not None and doc.status != "draft") or item.id not in figures:
                continue
            net, gross = (Decimal(value) for value in figures[item.id])
            if item.due_on is not None:
                expected = _paid_after(item.due_on, term)
            elif item.trigger == "on_acceptance":
                expected = _paid_after(quote.decided_on or clock.today, term)
            else:
                expected = service
            parts.append((net, gross, expected, f"{_name(quote)} · {item.label}"))
        started = any(d.status != "draft" for d in made.values())
        # A plan that has billed its first part is under way whatever the
        # quote's status says; one that has not is only as sure as the quote.
        out.append(_Offer(quote, parts, planned=started or quote.status == "accepted"))
    return out


def _recurring(db: Session, membership, currency: str, clock: _Clock, row: Row) -> None:
    last_day = date(clock.year, 12, 31)
    for repeat in scoped(db.query(RecurringInvoice), membership).filter(RecurringInvoice.is_active.is_(True)):
        source = scoped(db.query(Document), membership).filter(Document.id == repeat.source_document_id).first()
        if source is None or source.currency != currency:
            continue
        net, gross = _stored(source)
        if gross <= 0:
            continue
        label = _name(source)
        runs: list[date] = []
        # The draft the last run made is not an open invoice until somebody
        # finalizes it, and the next run has already moved past it.
        if repeat.last_document_id is not None and repeat.last_run_on is not None:
            draft = scoped(db.query(Document), membership).filter(
                Document.id == repeat.last_document_id, Document.status == "draft", Document.is_active.is_(True)
            ).first()
            if draft is not None:
                runs.append(repeat.last_run_on)
        step = 0
        while True:
            run = add_months(repeat.next_run, step * repeat.every_months)
            if run > last_day or (repeat.end_date is not None and run > repeat.end_date):
                break
            runs.append(run)
            step += 1
        for run in runs:
            month = clock.month_of(_paid_after(run, source.payment_terms_choice))
            if month is not None:
                row.add(month, net, gross, label)


def _income_rows(
    db: Session, membership, currency: str, projects: dict, clock: _Clock, include_sent: bool
) -> tuple[list[Row], Decimal, Decimal, set]:
    accepted, parts, sent = Row(ACCEPTED, ACCEPTED, "in"), Row(BILLING, BILLING, "in"), Row(SENT, SENT, "in")
    sent_net = sent_gross = ZERO
    selling: set = set()
    for offer in _offers(db, membership, currency, projects, clock):
        quote = offer.quote
        sure = offer.planned or quote.status == "accepted"
        if not sure:
            if quote.status != "sent" or (quote.valid_until is not None and quote.valid_until < clock.today):
                continue
        for net, gross, expected, label in offer.parts:
            month = clock.month_of(expected)
            if month is None:
                continue
            if not sure:
                sent_net += net
                sent_gross += gross
                if include_sent:
                    sent.add(month, net, gross, label)
            elif offer.planned:
                parts.add(month, net, gross, label)
            else:
                accepted.add(month, net, gross, label)
        if (sure or include_sent) and quote.project_id is not None:
            selling.add(quote.project_id)
    _recurring(db, membership, currency, clock, parts)
    rows = [_invoice_row(db, membership, currency, clock), accepted, parts]
    if include_sent:
        rows.append(sent)
    return rows, sent_net, sent_gross, selling


# ─── Money out ──────────────────────────────────────────────────────────────


def _spread(total: Decimal, months: list[date]) -> list[tuple[date, Decimal]]:
    """`total` in equal parts over `months`; the last takes the rounding."""
    each = quantize_amount(total / len(months))
    out = [(month, each) for month in months[:-1]]
    out.append((months[-1], total - each * (len(months) - 1)))
    return out


def _months_left(project: Project, today: date) -> list[date]:
    """The months a project's remaining costs fall in: from now (or its start,
    if later) to its end. A project that is over has them all now."""
    now = date(today.year, today.month, 1)
    start = max(now, date(project.start_date.year, project.start_date.month, 1))
    end = project.end_date or project.start_date
    end = max(start, date(end.year, end.month, 1))
    return [add_months(start, step) for step in range(_index(end) - _index(start) + 1)]


def _project_row(
    db: Session, membership, currency: str, projects: dict, clock: _Clock, selling: set, rate: Optional[Decimal]
) -> Row:
    row = Row(PROJECTS, PROJECTS, "out")
    paid_on = BudgetActual.paid_on
    actuals = (
        scoped(db.query(BudgetActual), membership)
        .join(Budget, Budget.id == BudgetActual.budget_id)
        .add_columns(Budget)
        .filter(BudgetActual.voided_at.is_(None), Budget.is_active.is_(True), Budget.currency == currency)
        .order_by(paid_on, BudgetActual.incurred_on, BudgetActual.id)
    )
    for actual, budget in actuals:
        day = actual.paid_on or actual.incurred_on
        if day.year != clock.year:
            continue
        net = Decimal(actual.amount)
        project = projects.get(budget.project_id)
        label = " · ".join(p for p in (project.name if project else None, actual.description or actual.reference) if p)
        row.add(day.month, net, _taxed(net, rate), label or "—")

    if clock.year < clock.today.year:
        return row
    budgets: dict[uuid.UUID, dict] = {}
    for budget in (
        scoped(db.query(Budget), membership)
        .filter(Budget.is_active.is_(True), Budget.currency == currency)
        .order_by(Budget.created_at, Budget.id)
    ):
        # The counted budget of each stop is the newest, as on the project page.
        budgets.setdefault(budget.project_id, {})[budget.stop_id] = budget
    for project_id, by_stop in budgets.items():
        project = projects.get(project_id)
        if project is None or project.status not in _RUNNING:
            continue
        # A cost without its income would only make the balance worse for work
        # nobody has bought yet.
        if project_id not in selling and not any(b.is_locked for b in by_stop.values()):
            continue
        left = ZERO
        for budget in by_stop.values():
            tracked = budget_tracking_service.tracking(db, budget).budget
            left += max(Decimal(tracked.efc) - Decimal(tracked.actual), ZERO)
        left = quantize_amount(left)
        if left <= 0:
            continue
        for month, net in _spread(left, _months_left(project, clock.today)):
            if month.year == clock.year:
                row.add(month.month, net, _taxed(net, rate), f"{project.name} · planned")
    return row


# ─── Typed rows ─────────────────────────────────────────────────────────────


def payments_in(entry: YearPlanEntry, year: int, month: int) -> int:
    """How many times a typed row is paid in one month."""
    at, first = year * 12 + month - 1, _index(entry.first_month)
    if at < first or (entry.last_month is not None and at > _index(entry.last_month)):
        return 0
    if entry.frequency == "once":
        return int(at == first)
    if entry.frequency == "quarterly":
        return int((at - first) % 3 == 0)
    if entry.frequency == "yearly":
        return int((at - first) % 12 == 0)
    if entry.frequency == "salary14":
        return 1 + (entry.extra_month_1 == month) + (entry.extra_month_2 == month)
    return 1


def _entry_row(entry: YearPlanEntry, year: int) -> Row:
    row = Row(f"{ENTRY}:{entry.id}", ENTRY, entry.direction, label=entry.label, entry=entry)
    for month in range(1, 13):
        times = payments_in(entry, year, month)
        if times:
            net = Decimal(entry.amount) * times
            row.add(month, net, _taxed(net, Decimal(entry.tax_rate)), entry.label)
    return row


# ─── The plan ───────────────────────────────────────────────────────────────


def _check_year(year: int) -> None:
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise YearPlanError(f"Choose a year between {MIN_YEAR} and {MAX_YEAR}.")


def settings_of(db: Session, membership, year: int, currency: str) -> Optional[YearPlan]:
    return scoped(db.query(YearPlan), membership).filter(YearPlan.year == year, YearPlan.currency == currency).first()


def entries_of(db: Session, membership, currency: str) -> list[YearPlanEntry]:
    return (
        scoped(db.query(YearPlanEntry), membership)
        .filter(YearPlanEntry.is_active.is_(True), YearPlanEntry.currency == currency)
        .order_by(YearPlanEntry.created_at, YearPlanEntry.id)
        .all()
    )


def currencies(db: Session, membership, company_currency: str) -> list[str]:
    found = {company_currency}
    for model in (Document, Budget, YearPlanEntry):
        found.update(c for (c,) in scoped(db.query(model.currency), membership).distinct() if c)
    return sorted(found)


def _sum(rows: list[Row]) -> Totals:
    return Totals(
        net=[sum((r.cells[i].net for r in rows), ZERO) for i in range(12)],
        gross=[sum((r.cells[i].gross for r in rows), ZERO) for i in range(12)],
    )


def _running(start: Decimal, months: list[Decimal]) -> list[Decimal]:
    out, balance = [], start
    for value in months:
        balance += value
        out.append(balance)
    return out


def build(db: Session, membership, *, year: int, currency: Optional[str] = None, today: Optional[date] = None) -> Plan:
    _check_year(year)
    today = today or date.today()
    currency = (currency or membership.company.default_currency).upper()
    clock = _Clock(year, today)
    settings = settings_of(db, membership, year, currency)
    include_sent = bool(settings and settings.include_sent_quotes)
    rate = Decimal(settings.project_tax_rate) if settings and settings.project_tax_rate is not None else None
    starting = Decimal(settings.starting_balance) if settings else ZERO
    projects = {p.id: p for p in scoped(db.query(Project), membership)}

    income, sent_net, sent_gross, selling = _income_rows(db, membership, currency, projects, clock, include_sent)
    selling.update(
        project_id
        for (project_id,) in scoped(db.query(Document.project_id), membership).filter(
            Document.type == invoices.INVOICE, Document.status != "draft", Document.is_active.is_(True),
            Document.project_id.is_not(None),
        )
    )
    entries = entries_of(db, membership, currency)
    typed = [_entry_row(entry, year) for entry in entries]
    rows = [
        *income,
        *[r for r in typed if r.direction == "in"],
        *[r for r in typed if r.direction == "out"],
        _project_row(db, membership, currency, projects, clock, selling, rate),
    ]
    # A typed row that has nothing in this year (ended, or not started) is not
    # part of it; it stays in `entries`.
    rows = [r for r in rows if r.kind != ENTRY or any(c.items for c in r.cells)]

    by_key = {r.key: r for r in rows}
    for cell in scoped(db.query(YearPlanCell), membership).filter(
        YearPlanCell.year == year, YearPlanCell.currency == currency
    ):
        row = by_key.get(cell.row_key)
        if row is not None:
            row.cells[cell.month - 1].typed_net = Decimal(cell.net)
            row.cells[cell.month - 1].typed_gross = Decimal(cell.gross)

    total_in = _sum([r for r in rows if r.direction == "in"])
    total_out = _sum([r for r in rows if r.direction == "out"])
    result = Totals(
        net=[a - b for a, b in zip(total_in.net, total_out.net)],
        gross=[a - b for a, b in zip(total_in.gross, total_out.gross)],
    )
    balance = Totals(net=_running(starting, result.net), gross=_running(starting, result.gross))
    current = today.month if today.year == year else (0 if today.year < year else 13)
    return Plan(
        year=year, currency=currency,
        currencies=currencies(db, membership, membership.company.default_currency),
        starting_balance=starting, include_sent_quotes=include_sent, project_tax_rate=rate, current_month=current,
        rows=rows, total_in=total_in, total_out=total_out, result=result, balance=balance,
        sent_net=sent_net, sent_gross=sent_gross, entries=entries,
    )


# ─── Writing ────────────────────────────────────────────────────────────────


def save_settings(db: Session, membership, *, year: int, currency: str, starting_balance: Decimal,
                  include_sent_quotes: bool, project_tax_rate: Optional[Decimal]) -> YearPlan:
    """The year's settings, exactly as given. No commit."""
    _check_year(year)
    currency = currency.upper()
    row = settings_of(db, membership, year, currency)
    if row is None:
        row = YearPlan(company_id=membership.company_id, year=year, currency=currency)
        db.add(row)
    row.starting_balance = quantize_amount(starting_balance)
    row.include_sent_quotes = include_sent_quotes
    row.project_tax_rate = _rate(project_tax_rate) if project_tax_rate is not None else None
    db.flush()
    return row


def _rate(value: Decimal) -> Decimal:
    if not ZERO <= value <= HUNDRED:
        raise YearPlanError("The tax rate must be between 0 and 100 percent.")
    return quantize_amount(value)


def entry_values(*, direction: str, label: str, currency: str, amount: Decimal, tax_rate: Decimal, frequency: str,
                 first_month: date, last_month: Optional[date], extra_month_1: Optional[int],
                 extra_month_2: Optional[int]) -> dict:
    """A typed row's fields, checked."""
    label = label.strip()
    if direction not in DIRECTIONS or frequency not in FREQUENCIES:
        raise YearPlanError("Choose how often this row is paid.")
    if not label:
        raise YearPlanError("This row needs a name, like Studio rent.")
    amount = quantize_amount(amount)
    if amount <= 0:
        raise YearPlanError("The amount must be more than zero.")
    first = date(first_month.year, first_month.month, 1)
    last = date(last_month.year, last_month.month, 1) if last_month and frequency != "once" else None
    if last is not None and last < first:
        raise YearPlanError("The last month is before the first one. Change one of the two.")
    _check_year(first.year)
    extras = (extra_month_1, extra_month_2) if frequency == "salary14" else (None, None)
    if frequency == "salary14" and not all(m is not None and 1 <= m <= 12 for m in extras):
        raise YearPlanError("Choose the two months of the extra salaries.")
    return {
        "direction": direction, "label": label[:200], "currency": currency.upper(), "amount": amount,
        "tax_rate": _rate(tax_rate), "frequency": frequency, "first_month": first, "last_month": last,
        "extra_month_1": extras[0], "extra_month_2": extras[1],
    }


def entry_of(db: Session, membership, entry_id: uuid.UUID) -> Optional[YearPlanEntry]:
    return (
        scoped(db.query(YearPlanEntry), membership)
        .filter(YearPlanEntry.id == entry_id, YearPlanEntry.is_active.is_(True))
        .first()
    )


def _entry_id_of(row_key: str) -> Optional[uuid.UUID]:
    try:
        return uuid.UUID(row_key.split(":", 1)[1])
    except (IndexError, ValueError):
        return None


def cell_of(db: Session, membership, *, year: int, currency: str, row_key: str, month: int) -> Optional[YearPlanCell]:
    return (
        scoped(db.query(YearPlanCell), membership)
        .filter(
            YearPlanCell.year == year, YearPlanCell.currency == currency.upper(), YearPlanCell.row_key == row_key,
            YearPlanCell.month == month,
        )
        .first()
    )


def set_cell(db: Session, membership, *, year: int, currency: str, row_key: str, month: int, net: Decimal,
             gross: Optional[Decimal]) -> YearPlanCell:
    """Overwrite one month of one row. No commit.

    Without a gross amount, the tax of the automatic figure is kept in
    proportion; a typed row uses its own rate, project costs the year's."""
    _check_year(year)
    currency = currency.upper()
    if row_key.startswith(f"{ENTRY}:"):
        entry_id = _entry_id_of(row_key)
        entry = entry_of(db, membership, entry_id) if entry_id else None
        if entry is None or entry.currency != currency:
            raise LookupError("entry")
        rate = Decimal(entry.tax_rate)
    elif row_key in (INVOICES, ACCEPTED, BILLING, SENT, PROJECTS):
        entry, rate = None, None
    else:
        raise LookupError("row")
    net = quantize_amount(net)
    if gross is None:
        if entry is None:
            plan = build(db, membership, year=year, currency=currency)
            found = next((r for r in plan.rows if r.key == row_key), None)
            auto = found.cells[month - 1] if found else None
            if row_key == PROJECTS:
                gross = _taxed(net, plan.project_tax_rate)
            elif auto is not None and auto.auto_net:
                gross = quantize_amount(net * auto.auto_gross / auto.auto_net)
            else:
                gross = net
        else:
            gross = _taxed(net, rate)
    row = cell_of(db, membership, year=year, currency=currency, row_key=row_key, month=month)
    if row is None:
        row = YearPlanCell(
            company_id=membership.company_id, year=year, currency=currency, row_key=row_key, month=month
        )
        db.add(row)
    row.net, row.gross = net, quantize_amount(gross)
    db.flush()
    return row
