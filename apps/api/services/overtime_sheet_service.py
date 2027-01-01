"""Overtime sheet (TT2, SCOPE D299): per-day overtime, calculated by the law of the company's country, approved, then charged.

**What is decided here, in one place:**

* The time tracker only records hours. A sheet is made on request (per
  project, or per stop) from every day whose hours exceed the project's base
  hours and that is not yet on a sheet (or on a TT1 quote).
* The rules come from `region_packs/overtime/<country>.yaml` by the company's
  country (`overtime_rules`). A company without a country, or with a country
  that has no file, gets a sentence and no sheet. The sheet keeps a copy of
  the rules and of the project's hours.
* Per line (person, day and surcharge): a day whose overtime crosses a step or
  the night window has one line per surcharge (`overtime_rules.overtime_portions`
  says how); price = overtime hours x the person's normal hourly price x
  (1 + surcharge). Days over the legal daily limit are flagged, never blocked.
* Statuses: `draft` (prices and lines editable, may be discarded) → `approved`
  (locked; may be reopened until it is on an invoice) → on an invoice.
* Only an approved sheet can be added to a **draft invoice** of the project,
  as one line per person and surcharge; on the final invoice of a billing
  plan the lines go under "Changes and additions".
* Money is `Decimal`, rounded only by `core.rounding`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..core.rounding import quantize_amount, quantize_qty
from ..models.catalog import RATE_BILL, Item
from ..models.document import Document
from ..models.overtime_sheet import OvertimeSheet, OvertimeSheetLine
from ..models.project import Project, ProjectStop
from ..models.time_entry import TimeEntry
from . import audit
from . import billing_plan_service as plans
from . import overtime_rules as rules_mod
from . import quote_service
from . import time_tracking_service as tt
from .budget_service import rate_for
from .permissions import scoped

SHEET_CREATED = "overtime_sheet.created"
SHEET_APPROVED = "overtime_sheet.approved"
SHEET_REOPENED = "overtime_sheet.reopened"
SHEET_DISCARDED = "overtime_sheet.discarded"
SHEET_INVOICED = "overtime_sheet.invoiced"
SHEET_EDITED = "overtime_sheet.line_edited"

SHEET_AUDITED = ("status", "title", "invoice_id", "stop_id")
LINE_AUDITED = ("hourly_rate", "included")

HUNDRED = Decimal(100)
ONE = Decimal(1)


class SheetError(ValueError):
    """A refusal a person can act on: 422."""


class SheetConflict(SheetError):
    """The request is fine but the sheet's state refuses it: 409."""


# ─── Rules ──────────────────────────────────────────────────────────────────


def rules_for(company) -> rules_mod.RuleSet:
    country = (company.address_country or "").strip().upper()
    if not country:
        raise SheetError(
            "Your company has no country yet, so the overtime law to apply is unknown. "
            "Set the country in the company settings, then create the sheet."
        )
    found = rules_mod.rules_for_country(country)
    if found is None:
        raise SheetError(
            f"There are no overtime rules for your company's country ({country}) yet. "
            "Overtime sheets exist for Austria and Germany; the rules are a file in the app and can be added."
        )
    return found


def _rules_of(sheet: OvertimeSheet) -> rules_mod.RuleSet:
    pack = (sheet.rules or {}).get("pack")
    found = next((r for r in rules_mod.all_rules() if r.pack == pack), None)
    if found is None:  # the file was removed since: keep what the sheet stored
        raise SheetError("The overtime rules this sheet was made with are no longer in the app. Ask your administrator.")
    return found


# ─── Charges ────────────────────────────────────────────────────────────────


@dataclass
class Charge:
    """What one person is charged at one surcharge: the future invoice line."""

    assignment_id: uuid.UUID
    person_name: str
    role_name: Optional[str]
    surcharge_percent: Decimal
    minutes: int
    unit_price: Decimal
    quantity: Decimal
    amount: Decimal
    days: list[tuple[date, int]]


def unit_price(rate: Decimal, surcharge_percent: Decimal) -> Decimal:
    return quantize_amount(Decimal(rate) * (ONE + Decimal(surcharge_percent) / HUNDRED))


def charges(lines: list[OvertimeSheetLine]) -> list[Charge]:
    """The invoice lines of a sheet; the sheet's total is their sum, by construction."""
    groups: dict[tuple[uuid.UUID, Decimal], list[OvertimeSheetLine]] = {}
    for line in sorted(lines, key=lambda l: (l.person_name.casefold(), l.work_date)):
        if not line.included or line.hourly_rate is None:
            continue
        groups.setdefault((line.assignment_id, Decimal(line.surcharge_percent)), []).append(line)
    out = []
    for (assignment_id, percent), rows in groups.items():
        minutes = sum(r.overtime_minutes for r in rows)
        price = unit_price(rows[0].hourly_rate, percent)
        qty = tt.hours(minutes)
        out.append(Charge(
            assignment_id=assignment_id, person_name=rows[0].person_name, role_name=rows[0].role_name,
            surcharge_percent=percent, minutes=minutes, unit_price=price, quantity=qty,
            amount=quantize_amount(qty * price), days=[(r.work_date, r.overtime_minutes) for r in rows],
        ))
    out.sort(key=lambda c: (c.person_name.casefold(), c.surcharge_percent))
    return out


def lines_of(db: Session, sheet: OvertimeSheet) -> list[OvertimeSheetLine]:
    return (
        db.query(OvertimeSheetLine)
        .filter(OvertimeSheetLine.company_id == sheet.company_id, OvertimeSheetLine.sheet_id == sheet.id)
        .order_by(
            OvertimeSheetLine.work_date, OvertimeSheetLine.person_name,
            OvertimeSheetLine.assignment_id, OvertimeSheetLine.surcharge_percent,
        )
        .all()
    )


def total(lines: list[OvertimeSheetLine]) -> Decimal:
    return sum((c.amount for c in charges(lines)), Decimal("0.00"))


def invoice_of(db: Session, sheet: OvertimeSheet) -> Optional[Document]:
    """The draft invoice the sheet's lines are on, while that invoice still exists and counts."""
    if sheet.invoice_id is None:
        return None
    doc = db.get(Document, sheet.invoice_id)
    return doc if doc is not None and doc.is_active else None


# ─── Opening ────────────────────────────────────────────────────────────────


@dataclass
class OpenDays:
    stop: Optional[ProjectStop]
    entries: list[tuple[tt.Person, TimeEntry, int]]


def open_days(db: Session, membership, project: Project) -> list[OpenDays]:
    """Days with overtime that is on no sheet and no TT1 quote, grouped per stop."""
    entries = (
        db.query(TimeEntry)
        .filter(TimeEntry.company_id == membership.company_id, TimeEntry.project_id == project.id)
        .order_by(TimeEntry.work_date)
        .all()
    )
    quotes = tt._quotes_of(db, entries)
    on_sheets = tt.sheets_of(db, entries)
    found = tt.people(db, membership, project, {e.assignment_id for e in entries})
    groups: dict[Optional[uuid.UUID], OpenDays] = {}
    for e in entries:
        minutes = tt.open_overtime(project, e, quotes.get(e.quote_id), e.id in on_sheets)
        if minutes <= 0:
            continue
        person = found[e.assignment_id]
        key = person.stop.id if person.stop else None
        groups.setdefault(key, OpenDays(stop=person.stop, entries=[])).entries.append((person, e, minutes))
    return sorted(groups.values(), key=lambda g: (g.stop is not None, g.stop.position if g.stop else 0, g.stop.name if g.stop else ""))


def base_rate(db: Session, project: Project, item: Optional[Item]) -> tuple[Optional[Decimal], Optional[str]]:
    """The normal hourly price of a role: its own hourly bill rate, else its day rate / base hours."""
    if item is None:
        return None, None
    hourly = rate_for(db, item, rate_type=RATE_BILL, period_unit="hour")
    if hourly:
        return quantize_amount(Decimal(hourly)), "hour"
    daily = rate_for(db, item, rate_type=RATE_BILL, period_unit="day")
    if daily and Decimal(project.base_hours) > 0:
        return quantize_amount(Decimal(daily) / Decimal(project.base_hours)), "day"
    return None, None


def sheets_for(db: Session, membership, project: Project) -> list[OvertimeSheet]:
    return (
        scoped(db.query(OvertimeSheet), membership)
        .filter(OvertimeSheet.project_id == project.id)
        .order_by(OvertimeSheet.created_at.desc())
        .all()
    )


def check_allowed(project: Project) -> None:
    if not project.time_tracking:
        raise SheetError("Time tracking is switched off for this project, so there is no overtime to calculate. Switch it on under Settings.")
    if project.overtime_all_in:
        raise SheetError("This project is all-in: overtime is not charged. Change the working hours under Settings if it should be.")


# ─── Writing ────────────────────────────────────────────────────────────────


def _snapshot(sheet: OvertimeSheet) -> dict:
    return audit.snapshot(sheet, SHEET_AUDITED)


def create_sheet(db: Session, membership, project: Project, *, stop_id: Optional[uuid.UUID], actor: audit.Actor) -> OvertimeSheet:
    check_allowed(project)
    rules = rules_for(membership.company)
    groups = [g for g in open_days(db, membership, project) if (g.stop.id if g.stop else None) == stop_id]
    if not groups:
        raise SheetError("There are no days with overtime left for this part of the project. Reload the page; somebody may have made the sheet already.")
    group = groups[0]
    german = (project.language or membership.company.default_language) == "de"
    place = group.stop.name if group.stop else project.name
    sheet = OvertimeSheet(
        company_id=membership.company_id, project_id=project.id, stop_id=stop_id,
        title=(f"Überstunden – {place}" if german else f"Overtime – {place}")[:255], status="draft",
        rules=rules.as_dict(), base_minutes=tt.base_minutes(project), agreed_factor=project.overtime_factor,
        currency=membership.company.default_currency, created_by=actor.user_id,
    )
    db.add(sheet)
    db.flush()
    role_ids = {p.assignment.role_item_id for p, _, _ in group.entries if p.assignment.role_item_id}
    items = {i.id: i for i in db.query(Item).filter(Item.id.in_(role_ids)).all()} if role_ids else {}
    rates: dict[uuid.UUID, tuple[Optional[Decimal], Optional[str]]] = {}
    line_count = 0
    for person, entry, minutes in group.entries:
        if person.assignment.id not in rates:
            rates[person.assignment.id] = base_rate(db, project, items.get(person.assignment.role_item_id))
        kind, portions = rules_mod.overtime_portions(
            rules, entry.work_date, end=entry.end_time, worked_minutes=entry.worked_minutes,
            base_minutes=sheet.base_minutes, overtime_minutes=minutes, agreed_factor=Decimal(project.overtime_factor),
        )
        rate, source = rates[person.assignment.id]
        for percent, part in portions:
            db.add(OvertimeSheetLine(
                company_id=membership.company_id, sheet_id=sheet.id, time_entry_id=entry.id,
                assignment_id=person.assignment.id, work_date=entry.work_date, person_name=person.party.name or "",
                role_name=person.role_name, worked_minutes=entry.worked_minutes, overtime_minutes=part,
                day_kind=kind, surcharge_percent=percent.quantize(Decimal("0.01")), hourly_rate=rate, rate_source=source,
                included=True, over_limit=entry.worked_minutes > rules.max_daily_minutes,
            ))
            line_count += 1
    db.flush()
    audit.record(
        db, actor, sheet, SHEET_CREATED, None, _snapshot(sheet) | {"lines": line_count, "rules": rules.pack},
        reason="overtime sheet made from the time tracker", company_id=sheet.company_id,
    )
    return sheet


def _draft(sheet: OvertimeSheet) -> None:
    if sheet.status != "draft":
        raise SheetConflict("This sheet is approved and locked. Reopen it first if something must change.")


def set_rate(db: Session, sheet: OvertimeSheet, assignment_id: uuid.UUID, rate: Optional[Decimal], *, actor: audit.Actor) -> None:
    """The normal hourly price of one person on the whole sheet."""
    _draft(sheet)
    if rate is not None and rate < 0:
        raise SheetError("The hourly price cannot be negative. Type 0 or more.")
    rows = [l for l in lines_of(db, sheet) if l.assignment_id == assignment_id]
    if not rows:
        raise LookupError("line")
    new = quantize_amount(rate) if rate is not None else None
    for row in rows:
        before = audit.snapshot(row, LINE_AUDITED)
        row.hourly_rate = new
        row.rate_source = None
        db.flush()
        audit.record(db, actor, row, SHEET_EDITED, before, audit.snapshot(row, LINE_AUDITED), fields=LINE_AUDITED, company_id=row.company_id)


def set_included(db: Session, sheet: OvertimeSheet, line_id: uuid.UUID, included: bool, *, actor: audit.Actor) -> None:
    _draft(sheet)
    row = next((l for l in lines_of(db, sheet) if l.id == line_id), None)
    if row is None:
        raise LookupError("line")
    before = audit.snapshot(row, LINE_AUDITED)
    row.included = included
    db.flush()
    audit.record(db, actor, row, SHEET_EDITED, before, audit.snapshot(row, LINE_AUDITED), fields=LINE_AUDITED, company_id=row.company_id)


def approve(db: Session, sheet: OvertimeSheet, *, actor: audit.Actor) -> None:
    _draft(sheet)
    rows = lines_of(db, sheet)
    taken = [r for r in rows if r.included]
    if not taken:
        raise SheetError("Every day is left out of this sheet, so there is nothing to approve. Include a day, or discard the sheet.")
    missing = sorted({r.person_name for r in taken if r.hourly_rate is None})
    if missing:
        raise SheetError(f"The hourly price is missing for {', '.join(missing)}. Type it in before you approve the sheet.")
    before = _snapshot(sheet)
    sheet.status = "approved"
    sheet.approved_by, sheet.approved_at = actor.user_id, datetime.now(timezone.utc)
    db.flush()
    audit.record(db, actor, sheet, SHEET_APPROVED, before, _snapshot(sheet) | {"total": str(total(rows))}, company_id=sheet.company_id)


def reopen(db: Session, sheet: OvertimeSheet, *, actor: audit.Actor) -> None:
    if sheet.status != "approved":
        raise SheetConflict("This sheet is not approved, so there is nothing to reopen.")
    if invoice_of(db, sheet) is not None:
        raise SheetConflict(
            "This sheet is already on a draft invoice. Take its lines off that invoice (or discard the invoice) before you reopen the sheet."
        )
    before = _snapshot(sheet)
    sheet.status, sheet.approved_by, sheet.approved_at = "draft", None, None
    sheet.invoice_id = sheet.invoiced_at = None
    db.flush()
    audit.record(db, actor, sheet, SHEET_REOPENED, before, _snapshot(sheet), company_id=sheet.company_id)


def discard(db: Session, sheet: OvertimeSheet, *, actor: audit.Actor) -> None:
    """Only a draft: its days are free again for the next sheet."""
    _draft(sheet)
    before = _snapshot(sheet)
    for row in lines_of(db, sheet):
        db.delete(row)
    db.flush()
    audit.record(db, actor, sheet, SHEET_DISCARDED, before, None, company_id=sheet.company_id)
    db.delete(sheet)
    db.flush()


# ─── To an invoice ──────────────────────────────────────────────────────────


def invoice_targets(db: Session, membership, sheet: OvertimeSheet) -> list[Document]:
    """Draft invoices of the project in the sheet's currency; those listed under the sheet's stop first."""
    rows = (
        scoped(db.query(Document), membership)
        .filter(
            Document.type == quote_service.INVOICE, Document.project_id == sheet.project_id, Document.status == "draft",
            Document.is_active.is_(True), Document.currency == sheet.currency,
        )
        .order_by(Document.created_at.desc())
        .all()
    )
    allowed = []
    for doc in rows:
        item = plans.item_of(db, doc)
        if item is not None and item.kind != "final":
            continue  # an advance or partial invoice bills a share of the baseline
        allowed.append(doc)
    allowed.sort(key=lambda d: (d.stop_id != sheet.stop_id,))
    return allowed


def add_to_invoice(db: Session, membership, sheet: OvertimeSheet, invoice: Document, *, actor: audit.Actor) -> int:
    if sheet.status != "approved":
        raise SheetConflict("Only an approved sheet can be added to an invoice. Approve the sheet first.")
    if invoice_of(db, sheet) is not None:
        raise SheetConflict("This sheet is already on a draft invoice. Open that invoice to see its lines.")
    if invoice not in invoice_targets(db, membership, sheet):
        raise SheetError(
            "That invoice cannot take the overtime. It must be a draft invoice of this project in "
            f"{sheet.currency}, and not an advance or partial invoice of a billing plan."
        )
    rows = lines_of(db, sheet)
    due = charges(rows)
    german = invoice.language == "de"
    group_id = None
    item = plans.item_of(db, invoice)
    if item is not None and item.kind == "final":
        group_id = plans.ensure_additions_group(db, invoice, actor=actor).id
    for c in due:
        percent = f"{c.surcharge_percent.normalize():f}"
        detail = ", ".join(f"{d.strftime('%d.%m.') if german else d.strftime('%d %b')} {tt.say_hours(m)}" for d, m in c.days)
        if german:
            name, description = f"Überstunden {c.person_name}", (f"{c.role_name}: " if c.role_name else "") + f"{detail}; Zuschlag {percent} %"
        else:
            name, description = f"Overtime {c.person_name}", (f"{c.role_name}: " if c.role_name else "") + f"{detail}; surcharge {percent} %"
        quote_service.add_line(
            db, membership, invoice,
            {
                "name": name, "description": description, "kind": "labor", "quantity": c.quantity,
                "period_value": ONE, "period_unit": "hour", "unit_price": c.unit_price, "group_id": group_id,
            },
            actor=actor,
        )
    before = _snapshot(sheet)
    sheet.invoice_id, sheet.invoiced_at = invoice.id, datetime.now(timezone.utc)
    db.flush()
    audit.record(
        db, actor, sheet, SHEET_INVOICED, before, _snapshot(sheet) | {"total": str(total(rows)), "lines": len(due)},
        reason="approved overtime sheet added to a draft invoice", company_id=sheet.company_id,
    )
    return len(due)
