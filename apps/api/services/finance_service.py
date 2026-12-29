"""The finance overview: what every category, item, person, customer and
project earns and costs (FIN1).

**Nothing here is a second calculation.** Revenue comes from the money the
invoices themselves carry: the net stored when an invoice was finalized, and
each line's net from `quote_service.compute`, the same engine call that priced
the page the customer got (finalized documents never change, so the answer is
what was printed). Cost comes from the cost entries of the budgets (the rows
`budget_tracking_service` reads). What this module adds is choosing which
documents and entries count, and adding up. CLAUDE.md rule 2 stays true: the
web page shows what this module returns and computes nothing.

**One list of facts, five ways to add it up.** Every counted amount becomes a
`Fact` (kind, amount, date, currency, and where it belongs: project, customer,
item, category, payee). A tab is one grouping of that list, so the tabs cannot
disagree with each other: the Categories total, the Items total and the
Projects total of revenue are the same number, and a test says so.

**What counts.**

* *Revenue:* an invoice whose derived status is *paid* (and which has at least
  one payment), on the date of its last payment, net of tax, less the
  finalized credit notes against it. Open, overdue, partly paid and cancelled
  invoices are not revenue yet.
* *Adjustments are not spread over lines.* A group or document discount, the
  production fee or a surcharge is its own row, "Adjustments and fees", so the
  item rows plus that row add up to the invoice's net to the cent. A part
  invoice (billing plan) bills a share of the service: every line, and the
  adjustments row, is scaled by that share.
* *Cost:* cost entries (actuals) that are not voided, by the date they were
  incurred. Commitments are not cost. A locked budget still takes costs, as it
  does on the budget page.
* *Partly paid:* an invoice that was paid in part is not revenue yet. It is
  flagged instead (how many, how much was received, how much is open), so
  nobody reads a missing invoice as a lost one (Mathias, 2026-12-16: a part
  invoice of a billing plan is fully paid once it is paid; a customer who pays
  less than the invoiced amount makes it *partly paid*).
* *Planned crew cost:* booked and scheduled crew days at the assignment's day
  rate, shown beside the cost entries and never added to them, so the crew
  cost of a running production can be read before the supplier invoices exist.
* *Quoted (only when asked for):* finalized, sent and accepted quotes that are
  not withdrawn or replaced, less what was already invoiced from them. It is a
  separate figure and never part of revenue, so nothing is counted twice.

**One currency at a time.** Amounts in different currencies are never added.

Who may read it is the router's business: everything for `reports.view`;
producers only the projects whose finances were shared with them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from ..core.money import quantize_amount
from ..models.catalog import Item, ItemCategory
from ..models.crew import OCCUPYING_STATUSES, CrewAssignment, CrewAssignmentDay
from ..models.document import Document, DocumentLine, DocumentPayment
from ..models.party import Party
from ..models.company import CompanyMembership, CompanyRole
from ..models.project import Budget, BudgetActual, BudgetLine, BudgetSection, Project, ProjectFinanceAccess
from ..models.user import User
from . import invoice_service as invoices
from . import item_names, quote_service as q
from .permissions import scoped

ZERO = Decimal("0")
TABS = ("categories", "items", "people", "customers", "projects")
REVENUE, QUOTED, COST, PLANNED = "revenue", "quoted", "cost", "planned"

#: Keys of the rows that stand for "nothing was chosen".
NO_CATEGORY = "none"
ADJUSTMENTS = "adjustments"
NOT_ON_A_LINE = "no-line"
NO_PAYEE = "none"
NO_PROJECT = "none"
NO_CUSTOMER = "none"

#: The most documents read in one request; more is said, not silently dropped.
MAX_DOCUMENTS = 1500


class FinanceError(ValueError):
    """A request a person can fix: the sentence says how."""


@dataclass
class Fact:
    kind: str
    amount: Decimal
    on: date
    currency: str
    project_id: Optional[uuid.UUID]
    customer_id: Optional[uuid.UUID]
    #: Item key: an item id, `free:<kind>` for a typed line, `adjustments`,
    #: or `no-line` for a cost entry that belongs to a section only.
    item_key: str
    category_id: Optional[uuid.UUID]
    payee_key: str
    #: What the row behind the number is, for the detail list.
    label: str
    source: str
    source_id: uuid.UUID
    number: Optional[str] = None
    #: What the detail list says in words (a section name, a customer).
    note: Optional[str] = None


@dataclass
class Row:
    key: str
    label: str
    parent_key: Optional[str] = None
    depth: int = 0
    revenue: Decimal = ZERO
    cost: Decimal = ZERO
    quoted: Decimal = ZERO
    planned: Decimal = ZERO
    days: int = 0
    #: A row that is not a real thing (no category, adjustments, ...).
    special: bool = False
    #: The row is a person or company that is not a contact (a typed payee).
    not_a_contact: bool = False

    @property
    def margin(self) -> Decimal:
        return self.revenue - self.cost


@dataclass
class Partial:
    """An invoice paid in part: counted nowhere as revenue, flagged instead."""

    currency: str
    project_id: Optional[uuid.UUID]
    received: Decimal
    open: Decimal


@dataclass
class Report:
    tab: str
    currency: str
    currencies: list[str]
    rows: list[Row]
    revenue: Decimal
    cost: Decimal
    quoted: Decimal
    planned: Decimal
    #: Invoices paid in part, in the chosen currency.
    partial: list[Partial] = field(default_factory=list)
    #: Only some projects are shown (a producer sees what was shared).
    limited: bool = False

    @property
    def facts_have_planned(self) -> bool:
        return any(f.kind == PLANNED for f in self.facts)
    #: Invoices or quotes that could not be read and were left out.
    unavailable: int = 0
    #: More documents matched than were read.
    truncated: bool = False
    facts: list[Fact] = field(default_factory=list)


# ─── Who sees which project ─────────────────────────────────────────────────


def shared_projects(db: Session, membership) -> set[uuid.UUID]:
    """The projects whose finances were shared with this person."""
    return {
        project_id
        for (project_id,) in scoped(db.query(ProjectFinanceAccess.project_id), membership).filter(
            ProjectFinanceAccess.user_id == membership.user.id
        )
    }


def producers(db: Session, membership) -> list[User]:
    """The company's current producers: who a project's finances can be shared
    with. "Current" is `CompanyMembership.is_active`, the one definition."""
    rows = scoped(db.query(CompanyMembership), membership).filter(CompanyMembership.role == CompanyRole.producer).all()
    users = []
    for row in rows:
        if not row.is_active():
            continue
        user = db.get(User, row.user_id)
        if user is not None:
            users.append(user)
    return sorted(users, key=lambda u: (u.name or u.email).lower())


def set_shared(db: Session, membership, project: Project, user_ids: list[uuid.UUID]) -> tuple[list[uuid.UUID], list[uuid.UUID]]:
    """Make the producers who may see `project`'s finances exactly `user_ids`.
    Returns (added, removed). Anybody who is not a current producer of this
    company is refused, not skipped: a silent skip would show a producer ticked
    who never got access."""
    allowed = {u.id for u in producers(db, membership)}
    wanted = set(user_ids)
    unknown = wanted - allowed
    if unknown:
        raise FinanceError("Only producers of your company can be given a project's finances. Remove the others and save again.")
    existing = {
        row.user_id: row
        for row in scoped(db.query(ProjectFinanceAccess), membership).filter(ProjectFinanceAccess.project_id == project.id)
    }
    added = sorted(wanted - set(existing))
    removed = sorted(set(existing) - wanted)
    for user_id in added:
        db.add(
            ProjectFinanceAccess(
                company_id=membership.company_id, project_id=project.id, user_id=user_id, granted_by=membership.user.id
            )
        )
    for user_id in removed:
        db.delete(existing[user_id])
    return added, removed


# ─── Which documents ────────────────────────────────────────────────────────


def _in_range(day: date, start: Optional[date], end: Optional[date]) -> bool:
    return (start is None or day >= start) and (end is None or day <= end)


@dataclass
class _Lookups:
    items: dict[uuid.UUID, Item]
    projects: dict[uuid.UUID, Project]
    parties: dict[uuid.UUID, Party]


def _lookups(db: Session, membership) -> _Lookups:
    return _Lookups(
        items={i.id: i for i in scoped(db.query(Item), membership)},
        projects={p.id: p for p in scoped(db.query(Project), membership)},
        parties={p.id: p for p in scoped(db.query(Party), membership)},
    )


def _line_facts(
    db: Session,
    doc: Document,
    *,
    kind: str,
    on: date,
    scale: Decimal,
    net: Decimal,
    lookups: _Lookups,
    tables,
    sign_source: str,
) -> Optional[list[Fact]]:
    """The facts of one document: one per line, plus the adjustments row.

    `net` is what the document contributes in total (its stored net, or the
    part of a quote not yet invoiced) and `scale` the share of the service it
    bills. Returns None when the document could not be read.
    """
    try:
        computed = q.compute(db, doc, tables=tables)
    except q.QuoteError:
        return None
    lines = {str(line.id): line for line in q.tree(db, doc).lines}
    facts: list[Fact] = []
    placed = ZERO
    for line_id, numbers in computed.line_numbers.items():
        line = lines.get(line_id)
        if line is None:
            continue
        amount = quantize_amount(Decimal(numbers["net"]) * scale)
        placed += amount
        item = lookups.items.get(line.item_id) if line.item_id else None
        facts.append(
            Fact(
                kind=kind, amount=amount, on=on, currency=doc.currency, project_id=doc.project_id,
                customer_id=doc.party_id,
                item_key=str(item.id) if item is not None else f"free:{line.kind}",
                category_id=item.category_id if item is not None else None,
                payee_key=NO_PAYEE, label=line.name, source=sign_source, source_id=doc.id, number=doc.number,
            )
        )
    rest = net - placed
    if rest != 0:
        facts.append(
            Fact(
                kind=kind, amount=rest, on=on, currency=doc.currency, project_id=doc.project_id,
                customer_id=doc.party_id, item_key=ADJUSTMENTS, category_id=None, payee_key=NO_PAYEE,
                label="Adjustments and fees", source=sign_source, source_id=doc.id, number=doc.number,
            )
        )
    return facts


def _net_and_scale(doc: Document) -> tuple[Decimal, Decimal]:
    """What a finalized document bills (net) and the share of the service that
    is. A plain document bills all of it."""
    totals = doc.totals or {}
    net = Decimal(totals.get("net") or "0")
    service = (totals.get("service_total") or {}).get("net")
    if service is None:
        return net, Decimal("1")
    service_net = Decimal(service)
    return net, (net / service_net if service_net != 0 else ZERO)


def revenue_facts(
    db: Session, membership, lookups: _Lookups, start: Optional[date], end: Optional[date], only_projects=None
):
    """Paid invoices (and the credit notes against them) in the period, and the
    invoices paid in part, which are flagged and not counted."""
    query = invoices.documents(db, membership, invoices.INVOICE).filter(Document.status != "draft")
    if only_projects is not None:
        query = query.filter(Document.project_id.in_(only_projects))
    candidates = query.all()
    amounts = invoices.amounts_for(db, candidates)
    paid_ids = [d.id for d in candidates if invoices.derived_status(d, amounts.get(d.id)) == "paid"]
    # An invoice that has received something but is not settled and not cancelled.
    partial_ids = [
        d.id
        for d in candidates
        if d.id not in paid_ids
        and amounts[d.id].paid > 0
        and amounts[d.id].open > 0
        and invoices.derived_status(d, amounts.get(d.id)) != "cancelled"
    ]
    last_payment: dict[uuid.UUID, date] = {}
    if paid_ids or partial_ids:
        for row in scoped(db.query(DocumentPayment), membership).filter(
            DocumentPayment.document_id.in_(paid_ids + partial_ids), DocumentPayment.voided_at.is_(None)
        ):
            if row.document_id not in last_payment or row.paid_on > last_payment[row.document_id]:
                last_payment[row.document_id] = row.paid_on
    partial = [
        Partial(d.currency, d.project_id, amounts[d.id].paid, amounts[d.id].open)
        for d in candidates
        if d.id in partial_ids and d.id in last_payment and _in_range(last_payment[d.id], start, end)
    ]
    counted = [
        d for d in candidates if d.id in paid_ids and d.id in last_payment and _in_range(last_payment[d.id], start, end)
    ]
    counted.sort(key=lambda d: last_payment[d.id])
    truncated = len(counted) > MAX_DOCUMENTS
    counted = counted[:MAX_DOCUMENTS]

    tables = q.tax_tables(db, membership.company_id)
    facts: list[Fact] = []
    unavailable = 0
    for invoice in counted:
        paid_on = last_payment[invoice.id]
        documents = [invoice, *invoices.credit_notes_of(db, invoice, finalized_only=True)]
        for doc in documents:
            net, scale = _net_and_scale(doc)
            made = _line_facts(
                db, doc, kind=REVENUE, on=paid_on, scale=scale, net=net, lookups=lookups, tables=tables,
                sign_source="invoice" if doc is invoice else "credit_note",
            )
            if made is None:
                unavailable += 1
                continue
            facts.extend(made)
    return facts, unavailable, truncated, partial


def quoted_facts(
    db: Session, membership, lookups: _Lookups, start: Optional[date], end: Optional[date], only_projects=None
):
    """What open quotes still offer: each quote's net less what was already
    invoiced from it, on the quote's date."""
    query = scoped(db.query(Document), membership).filter(
        Document.type == q.QUOTE, Document.is_active.is_(True),
        Document.status.in_(invoices.SOURCE_STATUSES),
        Document.withdrawn_at.is_(None), Document.superseded_at.is_(None),
    )
    if only_projects is not None:
        query = query.filter(Document.project_id.in_(only_projects))
    quotes = query.all()
    quotes = [d for d in quotes if _in_range(d.document_date or d.finalized_at.date(), start, end)]
    truncated = len(quotes) > MAX_DOCUMENTS
    quotes = quotes[:MAX_DOCUMENTS]
    tables = q.tax_tables(db, membership.company_id)
    facts: list[Fact] = []
    unavailable = 0
    for quote in quotes:
        quote_net = Decimal((quote.totals or {}).get("net") or "0")
        if quote_net <= 0:
            continue
        invoiced = ZERO
        for invoice in invoices.invoices_from(db, quote):
            if invoice.status == "draft":
                continue
            invoiced += Decimal((invoice.totals or {}).get("net") or "0")
            for note in invoices.credit_notes_of(db, invoice, finalized_only=True):
                invoiced += Decimal((note.totals or {}).get("net") or "0")
        remaining = max(quote_net - invoiced, ZERO)
        if remaining == 0:
            continue
        made = _line_facts(
            db, quote, kind=QUOTED, on=quote.document_date or quote.finalized_at.date(),
            scale=remaining / quote_net, net=remaining, lookups=lookups, tables=tables, sign_source="quote",
        )
        if made is None:
            unavailable += 1
            continue
        facts.extend(made)
    return facts, unavailable, truncated


def cost_facts(
    db: Session, membership, lookups: _Lookups, start: Optional[date], end: Optional[date], only_projects=None
):
    query = (
        # Scoped on the entry alone: the budget, section and line it points at
        # are the same company's, and a scope filter on the outer-joined line
        # would drop every entry that has none.
        scoped(db.query(BudgetActual), membership)
        .join(Budget, Budget.id == BudgetActual.budget_id)
        .join(BudgetSection, BudgetSection.id == BudgetActual.section_id)
        .outerjoin(BudgetLine, BudgetLine.id == BudgetActual.line_id)
        .add_columns(Budget, BudgetSection, BudgetLine)
        .filter(BudgetActual.voided_at.is_(None), Budget.is_active.is_(True))
    )
    if only_projects is not None:
        query = query.filter(Budget.project_id.in_(only_projects))
    if start is not None:
        query = query.filter(BudgetActual.incurred_on >= start)
    if end is not None:
        query = query.filter(BudgetActual.incurred_on <= end)
    facts: list[Fact] = []
    for actual, budget, section, line in query.order_by(BudgetActual.incurred_on, BudgetActual.created_at):
        item = lookups.items.get(line.item_id) if line is not None and line.item_id else None
        if line is None:
            item_key = NOT_ON_A_LINE
        elif item is not None:
            item_key = str(item.id)
        else:
            item_key = f"free:{line.kind}"
        if actual.party_id is not None:
            payee_key = str(actual.party_id)
        elif actual.payee_text:
            payee_key = f"text:{actual.payee_text.strip()}"
        else:
            payee_key = NO_PAYEE
        project = lookups.projects.get(budget.project_id)
        facts.append(
            Fact(
                kind=COST, amount=Decimal(actual.amount), on=actual.incurred_on, currency=budget.currency,
                project_id=budget.project_id, customer_id=project.client_party_id if project else None,
                item_key=item_key, category_id=item.category_id if item is not None else None,
                payee_key=payee_key,
                label=actual.description or (line.description if line is not None else section.name),
                source="cost", source_id=actual.id, number=actual.reference, note=section.name,
            )
        )
    return facts


def planned_facts(
    db: Session, membership, lookups: _Lookups, start: Optional[date], end: Optional[date], only_projects=None
):
    """Crew still to be paid, worked out in advance: every active day of a
    scheduled or booked assignment at the assignment's day rate. One fact per
    assignment, for the days that fall in the period. An assignment without a
    day rate has no planned cost (nothing is guessed)."""
    query = (
        scoped(db.query(CrewAssignment, CrewAssignmentDay.date), membership)
        .join(CrewAssignmentDay, CrewAssignmentDay.assignment_id == CrewAssignment.id)
        .filter(
            CrewAssignment.status.in_(OCCUPYING_STATUSES),
            CrewAssignment.day_rate.isnot(None),
            CrewAssignmentDay.is_active.is_(True),
        )
    )
    if only_projects is not None:
        query = query.filter(CrewAssignment.project_id.in_(only_projects))
    if start is not None:
        query = query.filter(CrewAssignmentDay.date >= start)
    if end is not None:
        query = query.filter(CrewAssignmentDay.date <= end)
    days: dict[uuid.UUID, list[date]] = {}
    rows: dict[uuid.UUID, CrewAssignment] = {}
    for assignment, day in query:
        rows[assignment.id] = assignment
        days.setdefault(assignment.id, []).append(day)
    currency = membership.company.default_currency
    facts: list[Fact] = []
    for assignment_id, assignment in rows.items():
        worked = sorted(set(days[assignment_id]))
        item = lookups.items.get(assignment.role_item_id) if assignment.role_item_id else None
        project = lookups.projects.get(assignment.project_id)
        party = lookups.parties.get(assignment.party_id)
        facts.append(
            Fact(
                kind=PLANNED, amount=quantize_amount(Decimal(assignment.day_rate) * len(worked)), on=worked[0],
                currency=currency, project_id=assignment.project_id,
                customer_id=project.client_party_id if project else None,
                item_key=str(item.id) if item is not None else "free:labor",
                category_id=item.category_id if item is not None else None,
                payee_key=str(assignment.party_id),
                label=f"{party.name if party else 'Removed contact'} · {len(worked)} × {Decimal(assignment.day_rate)}",
                source="planned", source_id=assignment.id, note=assignment.status,
            )
        )
    return facts


# ─── Adding up ──────────────────────────────────────────────────────────────


def _add(row: Row, fact: Fact) -> None:
    if fact.kind == REVENUE:
        row.revenue += fact.amount
    elif fact.kind == COST:
        row.cost += fact.amount
    elif fact.kind == PLANNED:
        row.planned += fact.amount
    else:
        row.quoted += fact.amount


def category_order(db: Session, membership) -> list[tuple[ItemCategory, int]]:
    """Every category, a parent first and then all its children before the next
    parent, with its depth. Roots by position then name, children likewise."""
    rows = scoped(db.query(ItemCategory), membership).all()
    children: dict[Optional[uuid.UUID], list[ItemCategory]] = {}
    known = {r.id for r in rows}
    for row in rows:
        children.setdefault(row.parent_id if row.parent_id in known else None, []).append(row)
    for siblings in children.values():
        siblings.sort(key=lambda r: (r.position, r.name.lower(), str(r.id)))
    out: list[tuple[ItemCategory, int]] = []

    def walk(parent: Optional[uuid.UUID], depth: int) -> None:
        for row in children.get(parent, []):
            out.append((row, depth))
            walk(row.id, depth + 1)

    walk(None, 0)
    return out


def _category_rows(db: Session, membership, facts: list[Fact]) -> list[Row]:
    ordered = category_order(db, membership)
    rows: dict[str, Row] = {
        str(c.id): Row(key=str(c.id), label=c.name, parent_key=str(c.parent_id) if c.parent_id else None, depth=depth)
        for c, depth in ordered
    }
    # A parent that is missing (or itself missing from the list) is a root.
    for row in rows.values():
        if row.parent_key not in rows:
            row.parent_key = None
    none = Row(key=NO_CATEGORY, label="No category", special=True)
    adjustments = Row(key=ADJUSTMENTS, label="Adjustments and fees", special=True)
    own: dict[str, Row] = {key: Row(key=key, label=r.label) for key, r in rows.items()}
    for fact in facts:
        if fact.item_key == ADJUSTMENTS:
            _add(adjustments, fact)
        elif fact.category_id is not None and str(fact.category_id) in own:
            _add(own[str(fact.category_id)], fact)
        else:
            _add(none, fact)
    # A parent shows its own and all its descendants' money.
    for key in reversed(list(rows)):
        row = rows[key]
        row.revenue += own[key].revenue
        row.cost += own[key].cost
        row.quoted += own[key].quoted
        row.planned += own[key].planned
        if row.parent_key:
            parent = rows[row.parent_key]
            parent.revenue += row.revenue
            parent.cost += row.cost
            parent.quoted += row.quoted
            parent.planned += row.planned
    out = list(rows.values())
    for special in (none, adjustments):
        if special.revenue or special.cost or special.quoted or special.planned:
            out.append(special)
    return out


#: The most parts drawn on one side of the money flow; the smallest of the
#: rest are added up into one "other" part.
FLOW_PARTS = 8


@dataclass
class FlowPart:
    #: revenue, cost, deduction, profit, loss or other.
    kind: str
    key: str
    label: str
    amount: Decimal


def money_flow(db: Session, membership, facts: list[Fact]) -> tuple[list[FlowPart], list[FlowPart], Decimal]:
    """Where the money came from and where it went, as two sides that add up
    to the same total: revenue by top-level category on the left; cost by the
    same categories, what was taken off (discounts, credits) and the profit on
    the right. A loss is what the left side lacks, so it stands there."""
    rows = [r for r in _category_rows(db, membership, facts) if r.parent_key is None]
    sources: list[FlowPart] = []
    uses: list[FlowPart] = []
    for row in rows:
        if row.revenue > 0:
            sources.append(FlowPart("revenue", row.key, row.label, row.revenue))
        elif row.revenue < 0:
            uses.append(FlowPart("deduction", row.key, row.label, -row.revenue))
        if row.cost > 0:
            uses.append(FlowPart("cost", row.key, row.label, row.cost))
        elif row.cost < 0:
            sources.append(FlowPart("revenue", row.key, row.label, -row.cost))
    sources = _largest(sources)
    uses = _largest(uses)
    margin = sum((r.revenue - r.cost for r in rows), ZERO)
    # Last on their side and never folded into "other": they are the answer.
    if margin > 0:
        uses.append(FlowPart("profit", "profit", "", margin))
    elif margin < 0:
        sources.append(FlowPart("loss", "loss", "", -margin))
    return sources, uses, sum((p.amount for p in sources), ZERO)


def _largest(parts: list[FlowPart]) -> list[FlowPart]:
    parts = sorted(parts, key=lambda p: (-p.amount, p.label.lower(), p.key))
    if len(parts) <= FLOW_PARTS:
        return parts
    rest = parts[FLOW_PARTS - 1:]
    other = FlowPart("other", "other", "", sum((p.amount for p in rest), ZERO))
    return parts[: FLOW_PARTS - 1] + [other]


def _item_label(db_items: dict[uuid.UUID, Item], key: str) -> tuple[str, bool]:
    if key == ADJUSTMENTS:
        return "Adjustments and fees", True
    if key == NOT_ON_A_LINE:
        return "Cost not on a budget line", True
    if key.startswith("free:"):
        return f"Typed lines · {key[5:].replace('_', ' ')}", True
    return item_names.item_name(db_items[uuid.UUID(key)]), False


def _grouped(facts: list[Fact], key_of, label_of, *, special=lambda key: False) -> list[Row]:
    rows: dict[str, Row] = {}
    for fact in facts:
        key = key_of(fact)
        if key not in rows:
            label, is_special = label_of(key)
            rows[key] = Row(key=key, label=label, special=is_special or special(key))
        _add(rows[key], fact)
    return list(rows.values())


def _crew_days(db: Session, membership, start: Optional[date], end: Optional[date]) -> dict[str, int]:
    """Booked days per person, by day, in the period."""
    query = (
        scoped(db.query(CrewAssignment.party_id, CrewAssignmentDay.date), membership)
        .join(CrewAssignmentDay, CrewAssignmentDay.assignment_id == CrewAssignment.id)
        .filter(CrewAssignment.status == "booked", CrewAssignmentDay.is_active.is_(True))
    )
    if start is not None:
        query = query.filter(CrewAssignmentDay.date >= start)
    if end is not None:
        query = query.filter(CrewAssignmentDay.date <= end)
    seen: set[tuple[uuid.UUID, date]] = set()
    counts: dict[str, int] = {}
    for party_id, day in query:
        if (party_id, day) in seen:
            continue
        seen.add((party_id, day))
        counts[str(party_id)] = counts.get(str(party_id), 0) + 1
    return counts


def build(
    db: Session,
    membership,
    *,
    tab: str,
    start: Optional[date] = None,
    end: Optional[date] = None,
    currency: Optional[str] = None,
    project_id: Optional[uuid.UUID] = None,
    include_quotes: bool = False,
) -> Report:
    if tab not in TABS:
        raise FinanceError("Choose one of the finance tabs: categories, items, people, customers or projects.")
    if start is not None and end is not None and start > end:
        raise FinanceError("The period ends before it starts. Check the two dates.")
    lookups = _lookups(db, membership)
    # Everybody with `reports.view` sees every project; anybody else who got
    # this far (a producer) sees the projects whose finances were shared.
    limited = not membership.can("reports.view")
    only: Optional[set[uuid.UUID]] = None
    if limited:
        only = shared_projects(db, membership)
        lookups.projects = {pid: p for pid, p in lookups.projects.items() if pid in only}
    if project_id is not None and project_id not in lookups.projects:
        raise LookupError("project")

    facts, unavailable, truncated, partial = revenue_facts(db, membership, lookups, start, end, only)
    if include_quotes:
        more, more_unavailable, more_truncated = quoted_facts(db, membership, lookups, start, end, only)
        facts += more
        unavailable += more_unavailable
        truncated = truncated or more_truncated
    facts += cost_facts(db, membership, lookups, start, end, only)
    facts += planned_facts(db, membership, lookups, start, end, only)
    if project_id is not None:
        facts = [f for f in facts if f.project_id == project_id]
        partial = [p for p in partial if p.project_id == project_id]

    currencies = sorted({f.currency for f in facts} | {p.currency for p in partial})
    chosen = currency or (membership.company.default_currency if membership.company.default_currency in currencies else None)
    chosen = chosen or (currencies[0] if currencies else membership.company.default_currency)
    facts = [f for f in facts if f.currency == chosen]
    partial = [p for p in partial if p.currency == chosen]

    rows = _rows_for(db, membership, lookups, tab, facts, start, end)
    return Report(
        tab=tab, currency=chosen, currencies=currencies or [chosen], rows=rows,
        revenue=sum((f.amount for f in facts if f.kind == REVENUE), ZERO),
        cost=sum((f.amount for f in facts if f.kind == COST), ZERO),
        quoted=sum((f.amount for f in facts if f.kind == QUOTED), ZERO),
        planned=sum((f.amount for f in facts if f.kind == PLANNED), ZERO),
        partial=partial, limited=limited,
        unavailable=unavailable, truncated=truncated, facts=facts,
    )


def _rows_for(db, membership, lookups: _Lookups, tab: str, facts: list[Fact], start, end) -> list[Row]:
    if tab == "categories":
        return _category_rows(db, membership, facts)
    if tab == "items":
        rows = _grouped(facts, lambda f: f.item_key, lambda key: _item_label(lookups.items, key))
        return sorted(rows, key=lambda r: (r.special, r.label.lower()))
    if tab == "people":
        paid = [f for f in facts if f.kind in (COST, PLANNED)]

        def person(key: str) -> tuple[str, bool]:
            if key == NO_PAYEE:
                return "No payee", True
            if key.startswith("text:"):
                return key[5:], False
            party = lookups.parties.get(uuid.UUID(key))
            return (party.name if party is not None else "Removed contact"), False

        rows = _grouped(paid, lambda f: f.payee_key, person)
        for row in rows:
            row.not_a_contact = row.key.startswith("text:")
        days = _crew_days(db, membership, start, end)
        have = {r.key for r in rows}
        for key, count in days.items():
            if key in have:
                continue
            label, _ = person(key)
            rows.append(Row(key=key, label=label))
        for row in rows:
            row.days = days.get(row.key, 0)
        return sorted(rows, key=lambda r: (r.special, r.label.lower()))
    if tab == "customers":
        def customer(key: str) -> tuple[str, bool]:
            if key == NO_CUSTOMER:
                return "No customer", True
            party = lookups.parties.get(uuid.UUID(key))
            return (party.name if party is not None else "Removed contact"), False

        rows = _grouped(facts, lambda f: str(f.customer_id) if f.customer_id else NO_CUSTOMER, customer)
        return sorted(rows, key=lambda r: (r.special, r.label.lower()))

    def project(key: str) -> tuple[str, bool]:
        if key == NO_PROJECT:
            return "No project", True
        found = lookups.projects.get(uuid.UUID(key))
        return (found.name if found is not None else "Removed project"), False

    rows = _grouped(facts, lambda f: str(f.project_id) if f.project_id else NO_PROJECT, project)
    return sorted(rows, key=lambda r: (r.special, r.label.lower()))


def matching(facts: list[Fact], tab: str, key: str, rows: list[Row]) -> list[Fact]:
    """The facts behind one row of a tab: what the detail list shows."""
    if tab == "categories":
        if key == ADJUSTMENTS:
            return [f for f in facts if f.item_key == ADJUSTMENTS]
        if key == NO_CATEGORY:
            known = {r.key for r in rows}
            return [f for f in facts if f.item_key != ADJUSTMENTS and (f.category_id is None or str(f.category_id) not in known)]
        below = {key}
        grew = True
        while grew:
            grew = False
            for r in rows:
                if r.parent_key in below and r.key not in below:
                    below.add(r.key)
                    grew = True
        return [f for f in facts if f.item_key != ADJUSTMENTS and f.category_id is not None and str(f.category_id) in below]
    if tab == "items":
        return [f for f in facts if f.item_key == key]
    if tab == "people":
        return [f for f in facts if f.kind in (COST, PLANNED) and f.payee_key == key]
    if tab == "customers":
        return [f for f in facts if (str(f.customer_id) if f.customer_id else NO_CUSTOMER) == key]
    return [f for f in facts if (str(f.project_id) if f.project_id else NO_PROJECT) == key]
