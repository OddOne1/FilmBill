"""The project's gear on paper (DD6): the equipment list and the delivery note.

Both read the Gear tab: bookings that are `scheduled` or `booked` on a strip
that still exists, cancelled ones left out. The **equipment list** is made
when asked and kept nowhere. A **delivery note** takes the same list as its
starting point, lets the person change it, and is then numbered, printed and
stored; it never changes again. Quantities only: no price is read or printed.

No commit anywhere in this module.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from ..billing.documents import Rendered
from ..billing.documents.quote import labels as L
from ..billing.documents.salutation import greeting
from ..models.company import Company
from ..models.delivery_note import DN_DOCUMENT_TYPE, DeliveryNote
from ..models.device import Device
from ..models.gear import HOLDING_STATUSES, GearBooking, GearBookingDay
from ..models.party import Party
from ..models.project import Project, ProjectBlock, ProjectStop
from ..models.user import User
from . import audit, item_names
from . import number_series as numbering
from . import quote_service as qs
from . import s3_service
from .document_pdf import pdf_from_rendered

NOTE = "delivery_note"
LIST = "equipment_list"
AUDITED = ("status", "number", "party_id", "document_date", "cancel_reason")
ISSUED = "delivery_note.issued"
CANCELLED = "delivery_note.cancelled"


@dataclass(frozen=True)
class Scope:
    """Which part of the project: one strip, a date range, or (all None) all of it."""

    block: Optional[ProjectBlock] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None

    def period(self) -> Optional[tuple[date, date]]:
        if self.date_from and self.date_to:
            return self.date_from, self.date_to
        if self.block is not None:
            return self.block.start_date, self.block.end_date
        return None


@dataclass
class GearItem:
    name: str
    category: Optional[str]
    quantity: int
    dates: list[date]


def check_scope(date_from: Optional[date], date_to: Optional[date]) -> None:
    if (date_from is None) != (date_to is None):
        raise qs.QuoteError("A date range needs both days. Choose the first and the last day.")
    if date_from and date_to and date_from > date_to:
        raise qs.QuoteError("The date range ends before it starts. Swap the two dates.")


def gear_items(db: Session, project: Project, scope: Scope, language: str) -> list[GearItem]:
    """One entry per device, sorted by category and name. The quantity is the
    most the project holds on any one day: a camera booked on two strips on
    different days is one camera to pack."""
    query = (
        db.query(GearBookingDay.date, GearBooking.quantity, Device)
        .join(GearBooking, GearBooking.id == GearBookingDay.booking_id)
        .join(ProjectBlock, ProjectBlock.id == GearBooking.block_id)
        .join(Device, Device.id == GearBooking.device_id)
        .filter(
            GearBooking.company_id == project.company_id,
            GearBookingDay.company_id == project.company_id,
            GearBooking.project_id == project.id,
            GearBooking.status.in_(HOLDING_STATUSES),
            GearBookingDay.is_active.is_(True),
            ProjectBlock.is_active.is_(True),
        )
    )
    if scope.block is not None:
        query = query.filter(GearBooking.block_id == scope.block.id)
    if scope.date_from and scope.date_to:
        query = query.filter(GearBookingDay.date >= scope.date_from, GearBookingDay.date <= scope.date_to)
    per_day: dict[uuid.UUID, dict[date, int]] = {}
    devices: dict[uuid.UUID, Device] = {}
    for when, quantity, device in query.all():
        devices[device.id] = device
        days = per_day.setdefault(device.id, {})
        days[when] = days.get(when, 0) + quantity
    items = [
        GearItem(
            name=item_names.item_name(devices[key].item, language),
            category=devices[key].category,
            quantity=max(days.values()),
            dates=sorted(days),
        )
        for key, days in per_day.items()
    ]
    # Uncategorised gear goes last.
    return sorted(items, key=lambda i: (i.category is None, (i.category or "").casefold(), i.name.casefold()))


def dates_text(days: Iterable[date], language: str) -> str:
    """`09.03.2026 – 11.03.2026, 14.03.2026`: runs of days as ranges."""
    runs: list[list[date]] = []
    for day in sorted(days):
        if runs and day - runs[-1][1] == timedelta(days=1):
            runs[-1][1] = day
        else:
            runs.append([day, day])
    fmt = lambda d: L.fmt_date(d.isoformat(), language)  # noqa: E731
    return ", ".join(fmt(a) if a == b else f"{fmt(a)} – {fmt(b)}" for a, b in runs)


def recipient_party(db: Session, project: Project, scope: Scope) -> Optional[Party]:
    """The customer the gear goes to: the strip's stop's own, else the project's."""
    party_id = project.client_party_id
    if scope.block is not None and scope.block.stop_id is not None:
        stop = db.get(ProjectStop, scope.block.stop_id)
        party_id = (stop.client_party_id if stop is not None else None) or party_id
    if party_id is None:
        return None
    return db.query(Party).filter(Party.id == party_id, Party.company_id == project.company_id).first()


def language_for(company: Company, project: Project, party: Optional[Party]) -> str:
    """The project's main language, else the contact's, else the company's."""
    for value in (project.language, party.language if party is not None else None, company.default_language):
        if value and value.lower().startswith(("de", "en")):
            return value[:2].lower()
    return "en"


def _user_name(user: Optional[User]) -> str:
    return " ".join(x for x in (getattr(user, "first_name", None), getattr(user, "last_name", None)) if x)


def _values(db: Session, company: Company, project: Project, recipient: Optional[dict], contact: str, language: str) -> dict[str, str]:
    """What is known before the page is numbered."""
    recipient = recipient or {}
    person = recipient.get("person") or {}
    return {
        "salutation": greeting(person, language),
        "customer_name": recipient.get("name") or "",
        "first_name": person.get("first_name") or "",
        "last_name": person.get("last_name") or "",
        "customer_number": recipient.get("customer_no") or "",
        "project_name": project.name,
        "contact_name": contact or company.display_name,
        "company_name": company.display_name,
    }


def text_options(
    db: Session, company: Company, project: Project, party: Optional[Party], user: User, language: str, doc_type: str = NOTE
) -> list[dict]:
    """The texts each box of this page can take, filled in."""
    recipient = qs.resolve_recipient(db, company, party) if party is not None else None
    values = _values(db, company, project, recipient, _user_name(user), language)
    out = []
    for kind in ("intro", "closing"):
        rows = qs.text_templates(db, company.id, language, kind, doc_type)
        entries = [(r.id, r.name, r.body, r.is_main) for r in rows]
        if not (rows and rows[0].is_main):
            entries.insert(0, (None, None, qs.built_in_text(language, kind, doc_type), True))
        out.extend(
            {"kind": kind, "id": id_, "name": name, "body": qs.fill_text(body, values, tuple(values)), "is_main": main}
            for id_, name, body, main in entries
        )
    return out


def _data(
    db: Session,
    company: Company,
    project: Project,
    party: Optional[Party],
    user: Optional[User],
    *,
    doc_type: str,
    language: str,
    document_date: date,
    period: Optional[tuple[date, date]],
    rows: list[dict],
    texts: dict[str, Optional[str]],
    number: Optional[str],
    draft: bool,
) -> dict:
    recipient = qs.resolve_recipient(db, company, party) if party is not None else {}
    contact = _user_name(user)
    data = {
        "schema": 1,
        "type": doc_type,
        "language": language,
        "currency": "EUR",
        "draft": draft,
        "number": number,
        "version": 1,
        "title": project.name,
        "document_date": document_date.isoformat(),
        "valid_until": None,
        "due_date": None,
        "service_period": [d.isoformat() for d in period] if period else [],
        "customer_no": recipient.get("customer_no"),
        "project": project.name,
        "reference": None,
        "contact": contact or None,
        "recipient": {"name": recipient.get("name"), "lines": recipient.get("lines") or []},
        "company": qs.company_block(db, company),
        "rows": rows,
        "totals": {},
        "legal_notes": [],
        "notes_text": None,
    }
    for kind in ("intro", "closing"):
        text = texts.get(kind)
        if text is None:
            text = qs.text_template(db, company.id, language, kind, doc_type)
        data[f"{kind}_text"] = text or None
    qs.fill_placeholders(data, _values(db, company, project, recipient, contact, language))
    return data


def _rows(entries: list[tuple[Optional[str], str, Decimal, Optional[str], Optional[str]]], language: str) -> list[dict]:
    """`(category, name, quantity, unit, note)` → page rows, a heading per category.
    Lines without one come last under "Other", so they do not read as part of the group above."""
    out: list[dict] = []
    current: Optional[str] = None
    grouped = any(entry[0] for entry in entries)
    for category, name, quantity, unit, note in sorted(entries, key=lambda entry: entry[0] is None):
        if grouped:
            category = category or L.label("other_gear", language)
        if category and category != current:
            out.append({"type": "group", "depth": 0, "title": category})
        current = category
        out.append(
            {
                "type": "line", "depth": 1 if category else 0, "name": name, "description": note,
                "quantity": _number(quantity), "order_unit": unit,
            }
        )
    return out


def _number(value: Decimal) -> str:
    """A quantity as typed: no trailing zeros."""
    out = format(value, "f")
    return out.rstrip("0").rstrip(".") if "." in out else out


def render(db: Session, company_id, data: dict) -> tuple[Rendered, Optional[dict]]:
    return qs.render_with_snapshot(db, company_id, data)


def equipment_list(db: Session, company: Company, project: Project, user: User, scope: Scope, language: Optional[str], today: date) -> bytes:
    """The list as a PDF, made now and stored nowhere."""
    party = recipient_party(db, project, scope)
    language = language or language_for(company, project, party)
    items = gear_items(db, project, scope, language)
    if not items:
        raise qs.QuoteError("This project has no gear booked for that choice. Book gear on the Gear tab, or choose other days.")
    unit = L.label("unit_pieces", language)
    days = [d for item in items for d in item.dates]
    data = _data(
        db, company, project, party, user, doc_type=LIST, language=language, document_date=today,
        period=scope.period() or (min(days), max(days)),
        rows=_rows([(i.category, i.name, Decimal(i.quantity), unit, dates_text(i.dates, language)) for i in items], language),
        texts={}, number=None, draft=False,
    )
    rendered, _ = render(db, company.id, data)
    return pdf_from_rendered(rendered)


@dataclass
class NoteLine:
    name: str
    quantity: Decimal
    unit: Optional[str] = None
    note: Optional[str] = None
    category: Optional[str] = None


def note_data(
    db: Session, company: Company, project: Project, party: Party, user: User, *, scope: Scope, language: Optional[str],
    document_date: date, lines: list[NoteLine], texts: dict[str, Optional[str]], number: Optional[str] = None,
) -> dict:
    if not lines:
        raise qs.QuoteError("This delivery note has no lines. Add at least one line, then make it.")
    language = language or language_for(company, project, party)
    # Lines of one category stand together, in the order the first of them was given.
    order: dict[Optional[str], int] = {}
    for line in lines:
        order.setdefault(line.category or None, len(order))
    grouped = sorted(lines, key=lambda line: order[line.category or None])
    return _data(
        db, company, project, party, user, doc_type=NOTE, language=language, document_date=document_date,
        period=scope.period(),
        rows=_rows([(l.category or None, l.name, l.quantity, l.unit or None, l.note or None) for l in grouped], language),
        texts=texts, number=number, draft=number is None,
    )


def preview(db: Session, company_id, data: dict) -> bytes:
    rendered, _ = render(db, company_id, data)
    return pdf_from_rendered(rendered)


def issue(db: Session, company: Company, project: Project, party: Party, user: User, *, actor: audit.Actor, **page) -> DeliveryNote:
    """Number it, print it, store it. One transaction, no commit: a PDF service
    that does not answer rolls the number back with everything else."""
    note_id = uuid.uuid4()
    plan = numbering.allocate_number(
        db, company_id=company.id, document_type=DN_DOCUMENT_TYPE, document_date=page["document_date"],
        entity_type="delivery_notes", entity_id=note_id, actor=actor,
    )
    data = note_data(db, company, project, party, user, number=plan.number, **page)
    rendered, layout_snapshot = render(db, company.id, data)
    pdf = pdf_from_rendered(rendered)
    digest = hashlib.sha256(pdf).hexdigest()
    key = f"documents/{company.id}/delivery-notes/{note_id}/{digest[:16]}.pdf"
    s3_service.put_object(key, pdf, content_type="application/pdf")
    row = DeliveryNote(
        id=note_id, company_id=company.id, project_id=project.id, party_id=party.id, number=plan.number,
        status="issued", document_date=page["document_date"], snapshot=data, pdf_key=key, pdf_sha256=digest,
        pdf_bytes=len(pdf), layout_snapshot=layout_snapshot, issued_by=actor.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, ISSUED, None, audit.snapshot(row, AUDITED), fields=AUDITED)
    return row


def cancel(db: Session, row: DeliveryNote, *, reason: str, actor: audit.Actor) -> DeliveryNote:
    reason = (reason or "").strip()
    if not reason:
        raise qs.QuoteError("Say why this delivery note is cancelled. Type a short reason.")
    locked = db.query(DeliveryNote).filter(DeliveryNote.id == row.id).with_for_update().one()
    if locked.status == "cancelled":
        raise qs.QuoteConflict(f"Delivery note {locked.number} is already cancelled.")
    before = audit.snapshot(locked, AUDITED)
    locked.status = "cancelled"
    locked.cancelled_at = datetime.now(timezone.utc)
    locked.cancel_reason = reason[:500]
    db.flush()
    audit.record(db, actor, locked, CANCELLED, before, audit.snapshot(locked, AUDITED), reason=reason, fields=AUDITED)
    return locked


def stored(row: DeliveryNote) -> bytes:
    """The bytes made at issue, checked against their hash."""
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=row.pdf_key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != row.pdf_sha256:
        raise qs.QuoteError("The stored PDF of this delivery note no longer matches the file made when it was issued. Tell your administrator.")
    return body
