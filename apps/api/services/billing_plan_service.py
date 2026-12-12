"""Billing plans: advance, partial and final invoices from one quote (P3).

SCOPE §8.1. A finalized quote can be billed in several invoices:

    quote (the baseline, never changed)
      └─ plan: milestone 1 (advance 50 %) → milestone 2 (final: the balance)

* An **advance** or **partial** invoice prints every line of the quote at 100 %
  and bills a **share** of the service (`documents.billing_share`): that share
  of each tax category's net, taxed like any invoice (`billed_share`).
* The **final** invoice prints the whole service, then **deducts what the
  earlier invoices billed**, net and VAT per tax category (`balance_after`).
  Advance + final add up to the quote to the cent. UStG §11: the VAT of an
  advance invoice is deducted on the final invoice, never owed twice.
* The lines of such an invoice are the quote's and are fixed (`lines_editable`).
* **The chain.** An invoice can only be made when every earlier milestone has a
  finalized invoice. A credit note against an invoice of the plan is refused
  while a later invoice of the plan stands: cancel the later one first. A
  **draft** plan invoice can be discarded, which frees its milestone.

Everything here is data about the quote; the quote is never touched. All the
arithmetic is the calculation engine's (`billing/calc`).
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..billing.calc import CalcError, TaxRefTotal, VatResult, balance_after, billed_amount, billed_share
from ..core.i18n import localised
from ..core.rounding import divide, multiply, percent_of, quantize_amount, quantize_qty
from ..models.document import (
    BILLING_KINDS, BILLING_TRIGGERS, BillingPlan, BillingPlanItem, Document, DocumentGroup, DocumentLine,
)
from . import audit, invoice_service as inv, quote_service as q

MAX_ITEMS = 20
ZERO = Decimal("0")
HUNDRED = Decimal("100")

WORDS = {
    "de": {"advance": "Anzahlung", "partial": "Teilrechnung", "final": "Schlussrechnung"},
    "en": {"advance": "Advance payment", "partial": "Partial invoice", "final": "Final invoice"},
}


class PlanError(q.QuoteError):
    """A plan a person can fix: the message says what to change."""


# ─── Reading ────────────────────────────────────────────────────────────────


def plan_of(db: Session, quote_row: Document) -> Optional[BillingPlan]:
    return (
        db.query(BillingPlan)
        .filter(BillingPlan.company_id == quote_row.company_id, BillingPlan.quote_id == quote_row.id, BillingPlan.is_active.is_(True))
        .first()
    )


def items_of(db: Session, plan: BillingPlan) -> list[BillingPlanItem]:
    return (
        db.query(BillingPlanItem)
        .filter(BillingPlanItem.company_id == plan.company_id, BillingPlanItem.plan_id == plan.id)
        .order_by(BillingPlanItem.position)
        .all()
    )


def item_of(db: Session, doc: Document) -> Optional[BillingPlanItem]:
    if doc.billing_item_id is None:
        return None
    return db.query(BillingPlanItem).filter(
        BillingPlanItem.id == doc.billing_item_id, BillingPlanItem.company_id == doc.company_id
    ).first()


def invoice_of(db: Session, item: BillingPlanItem) -> Optional[Document]:
    """The active invoice made for this milestone, if any."""
    return (
        db.query(Document)
        .filter(
            Document.company_id == item.company_id, Document.billing_item_id == item.id,
            Document.type == inv.INVOICE, Document.is_active.is_(True),
        )
        .first()
    )


def invoices_by_item(db: Session, items: list[BillingPlanItem]) -> dict[uuid.UUID, Document]:
    if not items:
        return {}
    rows = (
        db.query(Document)
        .filter(
            Document.company_id == items[0].company_id, Document.billing_item_id.in_([i.id for i in items]),
            Document.type == inv.INVOICE, Document.is_active.is_(True),
        )
        .all()
    )
    return {row.billing_item_id: row for row in rows}


def default_items(language: str) -> list[dict]:
    """The usual 50 / 50 plan."""
    words = WORDS.get(language, WORDS["en"])
    return [
        {"label": f"{words['advance']} 50 %", "kind": "advance", "percent": "50", "trigger": "on_acceptance", "due_on": None},
        {"label": words["final"], "kind": "final", "percent": None, "trigger": "on_delivery", "due_on": None},
    ]


def _service_net(quote_row: Document) -> Optional[Decimal]:
    net = (quote_row.totals or {}).get("net")
    return Decimal(net) if net is not None else None


# ─── Writing the plan ───────────────────────────────────────────────────────


def _percent(value: Any, label: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise PlanError(f"The share of “{label}” is not a number. Type a percentage such as 30.") from None
    if number <= ZERO or number >= HUNDRED:
        raise PlanError(f"The share of “{label}” must be above 0 and below 100 percent. The final invoice takes what is left.")
    if number != quantize_qty(number):
        raise PlanError(f"The share of “{label}” has more than four decimals. Round it.")
    return number


def _amount(value: Any, label: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise PlanError(f"The amount of “{label}” is not a number. Type the net amount, for example 5000.") from None
    if not number.is_finite() or number <= ZERO:
        raise PlanError(f"The amount of “{label}” must be more than 0. The final invoice takes what is left.")
    if number != quantize_amount(number):
        raise PlanError(f"The amount of “{label}” has more than two decimals. Round it to cents.")
    return number


def check_items(items: list[dict], service_net: Optional[Decimal] = None) -> list[dict]:
    """Validate and normalise a plan: at least one invoice before the final one,
    the final one last and only once, and what the others bill (shares and fixed
    net amounts together) adding up to less than the whole service.

    `service_net` is the quote's net; without it, amounts cannot be compared
    to the service and only their own rules are checked."""
    if len(items) < 2:
        raise PlanError("A billing plan needs at least two invoices: one before the end, and the final one.")
    if len(items) > MAX_ITEMS:
        raise PlanError(f"A billing plan has at most {MAX_ITEMS} invoices. Combine some.")
    out: list[dict] = []
    total = ZERO
    amounts = ZERO
    for index, raw in enumerate(items):
        last = index == len(items) - 1
        kind = raw.get("kind")
        if kind not in BILLING_KINDS:
            raise PlanError("Each invoice of the plan is an advance, a partial or the final invoice.")
        if last != (kind == "final"):
            raise PlanError(
                "The last invoice of a plan is the final invoice, and only the last one is."
                if not last
                else "The last invoice of a plan must be the final invoice, which bills what is left."
            )
        label = (raw.get("label") or "").strip()
        if not label:
            raise PlanError(f"Invoice {index + 1} of the plan needs a name, for example “Anzahlung 50 %”.")
        if len(label) > 255:
            raise PlanError(f"The name of invoice {index + 1} is longer than 255 characters. Shorten it.")
        trigger = raw.get("trigger") or "manual"
        if trigger not in BILLING_TRIGGERS:
            raise PlanError(f"“{label}” has a due moment FilmBill does not know.")
        due_on = raw.get("due_on")
        if isinstance(due_on, str):
            due_on = date.fromisoformat(due_on)
        if trigger == "date" and due_on is None:
            raise PlanError(f"“{label}” is due on a date, but no date is set. Pick one.")
        percent = None
        amount = None
        has_percent = raw.get("percent") not in (None, "")
        has_amount = raw.get("amount") not in (None, "")
        if kind == "final":
            if has_percent or has_amount:
                raise PlanError("The final invoice has no share and no amount: it bills what is left.")
        elif has_percent and has_amount:
            raise PlanError(f"“{label}” has both a percentage and an amount. Use one of them.")
        elif has_amount:
            amount = _amount(raw.get("amount"), label)
            amounts += amount
        else:
            percent = _percent(raw.get("percent"), label)
            total += percent
        out.append({
            "label": label, "kind": kind, "percent": percent, "amount": amount, "trigger": trigger, "due_on": due_on,
            "stop_id": raw.get("stop_id"),
        })
    if total >= HUNDRED:
        raise PlanError(
            f"The invoices before the final one add up to {total.normalize():f} percent. They must add up to less than 100, "
            "so that the final invoice has something to bill."
        )
    if amounts > ZERO and service_net is not None:
        if service_net <= ZERO:
            raise PlanError("This quote has nothing to bill, so a fixed amount cannot be billed from it.")
        billed_net = amounts + service_net * total / HUNDRED
        if billed_net >= service_net:
            raise PlanError(
                f"The invoices before the final one bill {billed_net:,.2f} net, but the whole service is {service_net:,.2f} net. "
                "They must add up to less than the service, so that the final invoice has something to bill."
            )
    return out


@localised
def creation_refusal(db: Session, quote_row: Document) -> Optional[str]:
    refusal = inv.source_refusal(quote_row)
    if refusal:
        return refusal.replace("an invoice cannot", "a plan cannot")
    others = [d for d in inv.invoices_from(db, quote_row) if d.billing_item_id is None and d.status != "draft"]
    if others:
        return (
            f"Invoice {others[0].number} was already made from this quote without a plan. "
            "Billing it again in parts would bill it twice."
        )
    return None


def _sid(value) -> Optional[str]:
    return str(value) if value is not None else None


def _check_stops(db: Session, quote_row: Document, rows: list[dict]) -> None:
    """A milestone may name a stop: of this quote's project, and not retired."""
    from ..models.project import ProjectStop

    wanted = {r.get("stop_id") for r in rows if r.get("stop_id")}
    if not wanted:
        return
    if quote_row.project_id is None:
        raise PlanError("This quote is not part of a project, so its invoices cannot be listed under a stop.")
    found = {
        row.id: row
        for row in db.query(ProjectStop).filter(
            ProjectStop.id.in_(wanted),
            ProjectStop.company_id == quote_row.company_id,
            ProjectStop.project_id == quote_row.project_id,
        )
    }
    for stop_id in wanted:
        stop = found.get(stop_id)
        if stop is None:
            raise PlanError("One of the invoices names a stop that does not belong to this project. Choose one of its stops.")
        if not stop.is_active:
            raise PlanError(f"{stop.name} is retired. Restore it first, or choose another stop.")


def save_plan(db: Session, membership, quote_row: Document, items: list[dict], *, actor: audit.Actor) -> BillingPlan:
    """Make the plan, or replace its list while no invoice exists for it."""
    quote_row = q._lock(db, quote_row)
    refusal = creation_refusal(db, quote_row)
    if refusal:
        raise q.QuoteConflict(refusal)
    clean = check_items(items, _service_net(quote_row))
    _check_stops(db, quote_row, clean)
    plan = plan_of(db, quote_row)
    before = None
    if plan is not None:
        existing = items_of(db, plan)
        if any(invoice_of(db, i) is not None for i in existing):
            raise q.QuoteConflict(
                "An invoice of this plan already exists, so the list cannot be replaced. "
                "Change the invoices that are not made yet one by one, or discard the draft first."
            )
        before = [
            {"label": i.label, "kind": i.kind, "percent": q._s(i.percent), "amount": q._s(i.amount), "stop_id": _sid(i.stop_id)}
            for i in existing
        ]
        for old in existing:
            db.delete(old)
        db.flush()
    else:
        plan = BillingPlan(company_id=quote_row.company_id, quote_id=quote_row.id, created_by=actor.user_id)
        db.add(plan)
        db.flush()
    for position, row in enumerate(clean, start=1):
        db.add(BillingPlanItem(company_id=quote_row.company_id, plan_id=plan.id, position=position, **row))
    db.flush()
    audit.record(
        db, actor, quote_row, "quote.billing_plan_saved", {"items": before},
        {"items": [
            {"label": r["label"], "kind": r["kind"], "percent": q._s(r["percent"]), "amount": q._s(r["amount"]), "stop_id": _sid(r["stop_id"])}
            for r in clean
        ]},
    )
    return plan


def update_item(db: Session, quote_row: Document, item_id: uuid.UUID, changes: dict, *, actor: audit.Actor) -> BillingPlanItem:
    """Change a milestone that has no invoice yet."""
    plan = plan_of(db, quote_row)
    if plan is None:
        raise q.QuoteNotFound("plan")
    items = items_of(db, plan)
    item = next((i for i in items if i.id == item_id), None)
    if item is None:
        raise q.QuoteNotFound("item")
    if invoice_of(db, item) is not None:
        raise q.QuoteConflict(f"“{item.label}” already has an invoice and can no longer be changed.")
    rows = [
        {
            "label": i.label, "kind": i.kind, "percent": i.percent, "amount": i.amount, "trigger": i.trigger,
            "due_on": i.due_on, "stop_id": i.stop_id,
        }
        for i in items
    ]
    index = items.index(item)
    for key in ("label", "percent", "amount", "trigger", "due_on", "stop_id"):
        if key in changes:
            if key in ("percent", "amount") and item.kind == "final":
                raise PlanError("The final invoice has no share and no amount: it bills what is left.")
            rows[index][key] = changes[key]
    # Typing one of share and amount replaces the other.
    if changes.get("percent") not in (None, "") and "amount" not in changes:
        rows[index]["amount"] = None
    if changes.get("amount") not in (None, "") and "percent" not in changes:
        rows[index]["percent"] = None
    clean = check_items(rows, _service_net(quote_row))
    _check_stops(db, quote_row, [clean[index]])
    before = {
        "label": item.label, "percent": q._s(item.percent), "amount": q._s(item.amount), "trigger": item.trigger,
        "due_on": item.due_on.isoformat() if item.due_on else None, "stop_id": _sid(item.stop_id),
    }
    row = clean[index]
    item.label, item.percent, item.amount, item.trigger, item.due_on, item.stop_id = (
        row["label"], row["percent"], row["amount"], row["trigger"], row["due_on"], row["stop_id"],
    )
    db.flush()
    audit.record(
        db, actor, quote_row, "quote.billing_plan_item_changed", before,
        {"label": item.label, "percent": q._s(item.percent), "amount": q._s(item.amount), "stop_id": _sid(item.stop_id)},
    )
    return item


def retire(db: Session, quote_row: Document, *, actor: audit.Actor) -> None:
    """Take the plan away, while nothing is issued. Drafts are discarded with it."""
    quote_row = q._lock(db, quote_row)
    plan = plan_of(db, quote_row)
    if plan is None:
        raise q.QuoteNotFound("plan")
    items = items_of(db, plan)
    issued = [d for d in (invoice_of(db, i) for i in items) if d is not None and d.status != "draft"]
    if issued:
        raise q.QuoteConflict(
            f"Invoice {issued[0].number} of this plan is already issued, so the plan cannot be removed. "
            "Cancel the issued invoices with credit notes first."
        )
    for item in items:
        draft = invoice_of(db, item)
        if draft is not None:
            draft.is_active = False
            audit.record(db, actor, draft, q.act(draft, "discarded"), None, {"reason": "billing plan removed"})
    plan.is_active = False
    db.flush()
    audit.record(db, actor, quote_row, "quote.billing_plan_removed", None, None)


# ─── Making an invoice for a milestone ──────────────────────────────────────


@localised
def blocked_reason(db: Session, item: BillingPlanItem, items: list[BillingPlanItem], docs: dict) -> Optional[str]:
    """Why no invoice can be made for this milestone now, or `None`."""
    existing = docs.get(item.id)
    if existing is not None:
        return f"Already made: {existing.number or 'a draft'}."
    for earlier in items:
        if earlier.position >= item.position:
            break
        done = docs.get(earlier.id)
        if done is None:
            return f"Make “{earlier.label}” first."
        if done.status == "draft":
            return f"Finalize “{earlier.label}” first. Its figures are what this invoice builds on."
    return None


def create_invoice(db: Session, membership, quote_row: Document, item_id: uuid.UUID, *, actor: audit.Actor, language: Optional[str] = None) -> Document:
    quote_row = q._lock(db, quote_row)
    plan = plan_of(db, quote_row)
    if plan is None:
        raise q.QuoteNotFound("plan")
    items = items_of(db, plan)
    item = next((i for i in items if i.id == item_id), None)
    if item is None:
        raise q.QuoteNotFound("item")
    refusal = inv.source_refusal(quote_row)
    if refusal:
        raise q.QuoteConflict(refusal)
    reason = blocked_reason(db, item, items, invoices_by_item(db, items))
    if reason:
        raise q.QuoteConflict(reason)
    doc = inv.create_from_quote(db, membership, quote_row, actor=actor, language=language, billing_item=item)
    if item.stop_id is not None and doc.stop_id != item.stop_id:
        # The milestone names its stop: the invoice is listed there, not where the quote is.
        doc.stop_id = item.stop_id
        db.flush()
    return doc


def discard_draft(db: Session, doc: Document, *, actor: audit.Actor, allow_finalized: bool = False) -> None:
    """A draft invoice or credit note, deleted. A draft of a plan frees its
    milestone again. A finalized one only for an owner or admin, and only when
    it was never sent (`quote_service.finalized_refusal`)."""
    q.discard_draft(db, doc, actor=actor, allow_finalized=allow_finalized)


def percent_text(value: Any) -> Optional[str]:
    """`50.0000` → `50`, `12.5000` → `12.5`: how a share is written on screen."""
    if value is None:
        return None
    text = format(Decimal(value).normalize(), "f")
    return text


def baseline_doc(db: Session, quote_row: Document, items: list[BillingPlanItem], docs: dict) -> Document:
    """The document the lines of the plan's invoices come from: the quote, until
    the first invoice of the plan is finalized — from then on that invoice's
    lines (SCOPE §8.1: the fixed block can change on the first invoice while it
    is a draft, and finalizing it locks the baseline)."""
    first = docs.get(items[0].id) if items else None
    if first is not None and first.status != "draft":
        return first
    return quote_row


def baseline_totals(db: Session, quote_row: Document, items: list[BillingPlanItem], docs: dict) -> Optional[dict]:
    """The service totals the invoices of the plan are worked out from: the
    quote's, or those of the first invoice when it changed the fixed block —
    also while that invoice is still a draft, so the plan screen is not stale."""
    first = docs.get(items[0].id) if items else None
    if first is None:
        return quote_row.totals
    if first.status != "draft":
        return (first.totals or {}).get("service_total") or first.totals
    try:
        return (q.compute(db, first).totals or {}).get("service_total") or quote_row.totals
    except q.QuoteError:
        return quote_row.totals


def forecast(db: Session, quote_row: Document, items: list[BillingPlanItem], docs: dict) -> dict[uuid.UUID, tuple[str, str]]:
    """Net and gross every milestone bills or would bill, for the plan screen.

    An invoice that exists answers with its own stored totals; one that does
    not is worked out by the engine from the quote's stored totals, the same
    functions the invoice itself will use. Nothing here is stored."""
    out: dict[uuid.UUID, tuple[str, str]] = {}
    service = baseline_totals(db, quote_row, items, docs)
    rows = (service or {}).get("vat") or []
    if not rows:
        return out
    rates = {r["code"]: Decimal(r["rate"]) for r in rows if r.get("rate") is not None}
    whole = VatResult(
        by_tax_ref=tuple(
            TaxRefTotal(tax_ref=r["code"], net=Decimal(r["net"]), rate=rates.get(r["code"]), vat=Decimal(r["vat"]), gross=Decimal(r["gross"]))
            for r in rows
        ),
        net=Decimal(service["net"]), vat=Decimal(service["vat_total"]), gross=Decimal(service["gross"]),
    )
    previous: list[dict] = []
    for item in items:
        doc = docs.get(item.id)
        if doc is not None and doc.status == "draft":
            # A draft's own figures, with whatever was added or changed on it.
            try:
                drafted = q.compute(db, doc).totals or {}
            except q.QuoteError:
                drafted = {}
            if drafted.get("gross") is not None:
                out[item.id] = (drafted["net"], drafted["gross"])
                previous.append(_rows(drafted))
                continue
        elif doc is not None and doc.totals:
            out[item.id] = (doc.totals["net"], doc.totals["gross"])
            previous.append(_rows(doc.totals))
            continue
        try:
            if item.kind == "final":
                result = balance_after(whole, previous)
            elif item.amount is not None:
                result = billed_amount(whole, Decimal(item.amount), rates)
            else:
                result = billed_share(whole, Decimal(item.percent), rates)
        except CalcError:
            continue
        out[item.id] = (q._s(result.net), q._s(result.gross))
        previous.append({r.tax_ref: (r.net, r.vat) for r in result.by_tax_ref})
    return out


def later_invoice_standing(db: Session, invoice: Document) -> Optional[Document]:
    """The next invoice of the plan that still stands after this one — a draft,
    or a finalized one that is not credited in full. While one does, this
    invoice cannot be credited: its figures are what the later one deducts
    (SCOPE §8.1, the chain lock)."""
    item = item_of(db, invoice)
    if item is None:
        return None
    plan = db.get(BillingPlan, item.plan_id)
    for later in items_of(db, plan):
        if later.position <= item.position:
            continue
        doc = invoice_of(db, later)
        if doc is None:
            continue
        if doc.status == "draft" or inv.creditable(db, doc) > 0:
            return doc
    return None


# ─── What an invoice of a plan bills ────────────────────────────────────────


def _rows(totals: Optional[dict]) -> dict[str, tuple[Decimal, Decimal]]:
    out: dict[str, tuple[Decimal, Decimal]] = {}
    for row in (totals or {}).get("vat") or []:
        net, vat = out.get(row["code"], (ZERO, ZERO))
        out[row["code"]] = (net + Decimal(row["net"]), vat + Decimal(row["vat"]))
    return out


def deductions(db: Session, doc: Document, item: BillingPlanItem) -> list[dict]:
    """The earlier finalized invoices of the plan, each less its credit notes:
    what a final invoice deducts. Cancelled invoices come out as zero."""
    plan = db.get(BillingPlan, item.plan_id)
    out = []
    for earlier in items_of(db, plan):
        if earlier.position >= item.position:
            break
        done = invoice_of(db, earlier)
        if done is None or done.status == "draft" or done.totals is None:
            continue
        rows = _rows(done.totals)
        for note in inv.credit_notes_of(db, done, finalized_only=True):
            for code, (net, vat) in _rows(note.totals).items():
                old = rows.get(code, (ZERO, ZERO))
                rows[code] = (old[0] + net, old[1] + vat)
        out.append({"number": done.number, "date": done.document_date, "label": earlier.label, "rows": rows})
    return out


def _rate_rows(result: VatResult, rates: dict[str, Decimal]) -> VatResult:
    """Give a row only an earlier invoice had the rate it was taxed at."""
    rows = tuple(
        TaxRefTotal(tax_ref=r.tax_ref, net=r.net, rate=r.rate if r.rate is not None else rates.get(r.tax_ref), vat=r.vat, gross=r.gross)
        for r in result.by_tax_ref
    )
    return VatResult(by_tax_ref=rows, net=result.net, vat=result.vat, gross=result.gross)


def billed(db: Session, doc: Document, vat: VatResult, rates: dict[str, Decimal]) -> tuple[Optional[VatResult], Optional[dict]]:
    """What `doc` bills, from the service's own VAT result, and the block the
    PDF prints beside it. `(None, None)` for a document that is not part of a
    plan. Called by `quote_service.compute`.

    * advance / partial invoice: its share of the service;
    * final invoice: the service less the earlier invoices;
    * credit note of an invoice of a plan: the **exact mirror** of that
      invoice, whatever kind it was — so a credit note always cancels what was
      billed, to the cent, even for a final invoice that bills a balance."""
    if doc.type == q.CREDIT_NOTE:
        source = db.get(Document, doc.source_document_id) if doc.source_document_id else None
        if source is None or source.company_id != doc.company_id or source.billing_item_id is None or not source.totals:
            return None, None
        rows = _rows(source.totals)
        mirrored = VatResult(
            by_tax_ref=tuple(
                TaxRefTotal(tax_ref=code, net=-net, rate=rates.get(code), vat=-v, gross=-(net + v)) for code, (net, v) in sorted(rows.items())
            ),
            net=-sum((n for n, _ in rows.values()), ZERO),
            vat=-sum((v for _, v in rows.values()), ZERO),
            gross=-sum((n + v for n, v in rows.values()), ZERO),
        )
        return mirrored, {"kind": "credit", "share": None, "label": source.number}
    item = item_of(db, doc)
    if item is None:
        return None, None
    info: dict[str, Any] = {"kind": item.kind, "label": item.label}
    plan = db.get(BillingPlan, item.plan_id)
    info["position"] = item.position
    info["count"] = len(items_of(db, plan))
    if item.kind != "final" and item.amount is not None:
        info["amount"] = q._s(Decimal(item.amount))
        try:
            return _rate_rows(billed_amount(vat, Decimal(item.amount), rates), rates), info
        except CalcError:
            raise q.QuoteError(
                f"“{item.label}” bills {Decimal(item.amount):,.2f} net, which is not less than the service of this invoice "
                f"({Decimal(vat.net):,.2f} net). Lower the amount of the plan, or keep the lines as they are."
            ) from None
    if item.kind != "final":
        share = Decimal(doc.billing_share if doc.billing_share is not None else item.percent)
        info["share"] = percent_text(share)
        try:
            return _rate_rows(billed_share(vat, share, rates), rates), info
        except CalcError as error:
            raise q.QuoteError(str(error)) from None
    previous = deductions(db, doc, item)
    info["deductions"] = [
        {
            "number": d["number"],
            "date": d["date"].isoformat() if d["date"] else None,
            "label": d["label"],
            "gross": q._s(sum((n + v for n, v in d["rows"].values()), ZERO)),
            "rows": [
                {"code": code, "rate": q._s(rates.get(code)), "net": q._s(n), "vat": q._s(v), "gross": q._s(n + v)}
                for code, (n, v) in sorted(d["rows"].items())
            ],
        }
        for d in previous
    ]
    return _rate_rows(balance_after(vat, [d["rows"] for d in previous]), rates), info


# ─── What can still be edited on an invoice of a plan (SCOPE §8.1) ──────────

ADDITIONS_TITLE = {"de": "Änderungen und Ergänzungen", "en": "Changes and additions"}


@localised
def lines_refusal(db: Session, doc: Document, *, group_id: Optional[uuid.UUID] = None) -> Optional[str]:
    """Why the lines of this invoice of a plan cannot be changed, or `None`.

    * The **first** invoice, while it is a draft: everything (Section A, the
      fixed block). Finalizing it locks the baseline for the later invoices.
    * The **final** invoice, while it is a draft: only Section B, "Changes and
      additions" — the lines inside the group that holds them.
    * Any other invoice of a plan: nothing; its lines are the baseline's."""
    item = item_of(db, doc)
    if item is None:
        return None
    if item.position == 1 and item.kind != "final":
        return None
    if item.kind == "final":
        if group_id is not None:
            group = db.query(DocumentGroup).filter(
                DocumentGroup.id == group_id, DocumentGroup.document_id == doc.id, DocumentGroup.is_active.is_(True)
            ).first()
            if group is not None and group.is_addition:
                return None
        return (
            f"This {q.noun(doc)} is the final invoice of a billing plan. Its lines come from the first invoice and cannot be changed; "
            "anything extra goes under “Changes and additions”."
        )
    return (
        f"This {q.noun(doc)} belongs to a billing plan, so its lines come from the first invoice and cannot be changed here. "
        "To bill something extra, add it to the final invoice or make a separate invoice."
    )


def additions_group(db: Session, doc: Document) -> Optional[DocumentGroup]:
    return (
        db.query(DocumentGroup)
        .filter(DocumentGroup.document_id == doc.id, DocumentGroup.is_addition.is_(True), DocumentGroup.is_active.is_(True))
        .first()
    )


def ensure_additions_group(db: Session, doc: Document, *, actor: audit.Actor) -> DocumentGroup:
    """The "Changes and additions" group of a draft final invoice, made on
    first use. Only the final invoice has one: the earlier invoices bill a part
    of the baseline, and an addition on one of them would be billed in parts."""
    doc = q._lock(db, doc)
    q.editable(doc)
    item = item_of(db, doc)
    if doc.type != inv.INVOICE or item is None or item.kind != "final":
        raise q.QuoteConflict(
            "Changes and additions go on the final invoice of a billing plan. "
            "An advance or partial invoice bills a share of the quote as it is."
        )
    group = additions_group(db, doc)
    if group is not None:
        return group
    group = DocumentGroup(
        company_id=doc.company_id, document_id=doc.id, title=ADDITIONS_TITLE.get(doc.language, ADDITIONS_TITLE["en"]),
        position=q.end_position(db, doc, None), is_addition=True,
    )
    db.add(group)
    db.flush()
    audit.record(db, actor, doc, q.act(doc, "additions_started"), None, {"group": group.title})
    return group


def prune_empty_additions(db: Session, doc: Document) -> None:
    """An addition group nobody put anything into is not printed."""
    group = additions_group(db, doc)
    if group is None:
        return
    held = (
        db.query(DocumentLine)
        .filter(DocumentLine.document_id == doc.id, DocumentLine.group_id == group.id, DocumentLine.is_active.is_(True))
        .count()
    )
    if held == 0:
        group.is_active = False
        db.flush()


def lines_state(db: Session, doc: Document) -> dict:
    """What the invoice page needs to know about editing lines (plan invoices)."""
    item = item_of(db, doc)
    if item is None or doc.type != inv.INVOICE:
        return {}
    plan = db.get(BillingPlan, item.plan_id)
    items = items_of(db, plan)
    quote_row = db.get(Document, plan.quote_id)
    editable_draft = doc.status == "draft" and doc.is_active
    first = item.position == 1 and item.kind != "final"
    out: dict[str, Any] = {
        "plan_position": item.position,
        "plan_count": len(items),
        "lines_locked_reason": None if editable_draft and first else lines_refusal(db, doc),
        "additions_open": bool(editable_draft and item.kind == "final"),
    }
    group = additions_group(db, doc)
    out["additions_group_id"] = group.id if group is not None else None
    if first and quote_row is not None:
        quote_net = (quote_row.totals or {}).get("net")
        quote_gross = (quote_row.totals or {}).get("gross")
        service = None
        if doc.status == "draft":
            try:
                service = (q.compute(db, doc).totals or {}).get("service_total")
            except q.QuoteError:
                service = None
        else:
            service = (doc.totals or {}).get("service_total")
        now = (service or {}).get("net")
        now_gross = (service or {}).get("gross")
        out["plan_baseline_changed"] = bool(
            now is not None and now_gross is not None and quote_net is not None and quote_gross is not None
            and (Decimal(now) != Decimal(quote_net) or Decimal(now_gross) != Decimal(quote_gross))
        )
        out["plan_quote_net"] = quote_net
    return out


# ─── Splitting the rest by stop ─────────────────────────────────────────────


def _basis_by_stop(db: Session, quote_row: Document, stops: list) -> tuple[dict, list[str]]:
    """What each stop's share of the rest is proportional to.

    The group of this quote that is named like the stop, if there is one
    (Mathias builds an overall quote with one group per stop); otherwise the
    stop's own finalized quotes. A stop with neither has no basis and is left
    out. Returns `{stop_id: (net, source, source_name)}` and notes."""
    notes: list[str] = []
    computed = q.compute(db, quote_row)
    t = q.tree(db, quote_row)
    top = {}
    for group in t.groups_by_parent.get(None, []):
        top.setdefault(group.title.strip().casefold(), group)
    found: dict = {}
    for stop in stops:
        group = top.get(stop.name.strip().casefold())
        if group is not None:
            net = Decimal((computed.group_numbers.get(str(group.id)) or {}).get("subtotal") or "0")
            if net > ZERO:
                found[stop.id] = (net, "group", group.title)
                continue
        quotes = (
            db.query(Document)
            .filter(
                Document.company_id == quote_row.company_id, Document.project_id == quote_row.project_id,
                Document.stop_id == stop.id, Document.type == q.QUOTE, Document.is_active.is_(True),
                Document.status == "finalized", Document.withdrawn_at.is_(None), Document.superseded_at.is_(None),
                Document.id != quote_row.id,
            )
            .all()
        )
        net = ZERO
        counted = 0
        for other in quotes:
            if other.currency != quote_row.currency:
                notes.append(f"{stop.name}: quote {other.number} is in {other.currency}, not {quote_row.currency}, so it is not counted.")
                continue
            value = (other.totals or {}).get("net")
            if value is not None and Decimal(value) > ZERO:
                net += Decimal(value)
                counted += 1
        if counted:
            found[stop.id] = (net, "quotes", str(counted))
    return found, notes


def split_by_stop(db: Session, membership, quote_row: Document, items: list[dict]) -> dict:
    """Replace the final invoice of a plan by one invoice per stop, in
    proportion to the stops' own figures. Nothing is saved: the person sees
    the proposal, can change it, and saves the plan as usual.

    What is left after the earlier invoices (`items` without its final one) is
    shared out; the last stop's invoice is the final one and bills whatever
    rounding left, so the invoices add up to the quote to the cent."""
    from ..models.project import ProjectStop

    if quote_row.project_id is None:
        raise PlanError("This quote is not part of a project, so it has no stops to split by.")
    service_net = _service_net(quote_row)
    if service_net is None or service_net <= ZERO:
        raise PlanError("This quote has nothing to bill, so there is nothing to split.")
    stops = (
        db.query(ProjectStop)
        .filter(
            ProjectStop.company_id == quote_row.company_id, ProjectStop.project_id == quote_row.project_id,
            ProjectStop.is_active.is_(True),
        )
        .order_by(ProjectStop.position, ProjectStop.id)
        .all()
    )
    if len(stops) < 2:
        raise PlanError("This project has fewer than two stops, so there is nothing to split by.")
    basis, notes = _basis_by_stop(db, quote_row, stops)
    usable = [stop for stop in stops if stop.id in basis]
    for stop in stops:
        if stop.id not in basis:
            notes.append(
                f"{stop.name} is left out: this quote has no group named “{stop.name}” and the stop has no quote of its own. "
                "Name a group like the stop, or make a quote in it."
            )
    if len(usable) < 2:
        raise PlanError(
            "Fewer than two stops have a group in this quote named like the stop, or a quote of their own, so the rest cannot be split. "
            "Name the groups of this quote like the stops, or make a quote in each stop."
        )

    earlier = [dict(i) for i in items if i.get("kind") != "final"]
    words = WORDS.get(quote_row.language, WORDS["en"])
    percents = sum((Decimal(str(i["percent"])) for i in earlier if i.get("percent") not in (None, "")), ZERO)
    amounts = sum((Decimal(str(i["amount"])) for i in earlier if i.get("amount") not in (None, "")), ZERO)
    by_amount = amounts > ZERO
    if by_amount:
        rest = service_net - amounts - percent_of(service_net, percents)
    else:
        rest = HUNDRED - percents
    if rest <= ZERO:
        raise PlanError("The invoices before the final one already bill the whole service, so nothing is left to split. Lower them first.")

    total_basis = sum((basis[stop.id][0] for stop in usable), ZERO)
    rows: list[dict] = []
    shares: list[dict] = []
    for index, stop in enumerate(usable):
        net, source, source_name = basis[stop.id]
        share = divide(net, total_basis)
        last = index == len(usable) - 1
        row = {
            "label": f"{words['final' if last else 'partial']} – {stop.name}",
            "kind": "final" if last else "partial", "percent": None, "amount": None,
            "trigger": "manual", "due_on": None, "stop_id": stop.id,
        }
        if not last:
            if by_amount:
                row["amount"] = format(quantize_amount(multiply(rest, share)), "f")
            else:
                row["percent"] = format(quantize_qty(multiply(rest, share)), "f")
            if Decimal(row["amount"] or row["percent"]) <= ZERO:
                raise PlanError(f"The share of {stop.name} is too small to bill. Leave it out of the split, or change the groups.")
        rows.append(row)
        shares.append({
            "stop_id": stop.id, "stop_name": stop.name, "source": source, "source_name": source_name,
            "net": format(net, "f"), "share_percent": format(quantize_qty(multiply(share, HUNDRED)), "f"),
        })
    proposal = check_items(earlier + rows, service_net)
    _check_stops(db, quote_row, proposal)
    out = [
        {**r, "percent": format(r["percent"], "f") if r["percent"] is not None else None,
         "amount": format(r["amount"], "f") if r["amount"] is not None else None,
         "stop_id": r["stop_id"]}
        for r in proposal
    ]
    return {"items": out, "shares": shares, "notes": notes}
