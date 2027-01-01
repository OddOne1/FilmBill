"""The overtime sheet as a page (DD6d): the proof that goes with an invoice.

It prints an **approved** sheet: per person and surcharge the days with the
hours worked and the overtime, then the hours, price and amount exactly as
`overtime_sheet_service.charges` puts them on the invoice, so the two agree to
the cent. No number of its own; it names the invoice when there is one.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from ..models.company import Company
from ..models.document import Document
from ..models.overtime_sheet import OvertimeSheet
from ..models.party import Party
from ..models.project import Project, ProjectStop
from ..models.user import User
from . import delivery_note_service as delivery
from . import mail_attachments
from . import overtime_sheet_service as sheets
from . import quote_service as qs
from . import time_tracking_service as tt
from .document_pdf import pdf_from_rendered

DOC_TYPE = "overtime_sheet"


def _recipient_party(db: Session, project: Project, sheet: OvertimeSheet, invoice: Optional[Document]) -> Optional[Party]:
    """The invoice's customer once the sheet is on one, else the stop's or the project's."""
    party_id = project.client_party_id
    if sheet.stop_id is not None:
        stop = db.get(ProjectStop, sheet.stop_id)
        party_id = (stop.client_party_id if stop is not None else None) or party_id
    if invoice is not None:
        party_id = invoice.party_id or party_id
    if party_id is None:
        return None
    return db.query(Party).filter(Party.id == party_id, Party.company_id == project.company_id).first()


def _groups(db: Session, sheet: OvertimeSheet) -> tuple[list[dict], list[date], Decimal]:
    lines = sheets.lines_of(db, sheet)
    taken = [line for line in lines if line.included and line.hourly_rate is not None]
    out = []
    for charge in sheets.charges(lines):
        days = sorted(
            (
                l for l in taken
                if (l.assignment_id, l.kind, Decimal(l.surcharge_percent)) == (charge.assignment_id, charge.kind, charge.surcharge_percent)
            ),
            key=lambda l: l.work_date,
        )
        out.append(
            {
                "person": charge.person_name, "role": charge.role_name, "percent": f"{charge.surcharge_percent.normalize():f}",
                "kind": charge.kind, "hours": format(charge.quantity, "f"), "price": format(charge.unit_price, "f"),
                "amount": format(charge.amount, "f"),
                "days": [
                    {
                        "date": l.work_date.isoformat(), "kind": l.day_kind,
                        "worked": tt.say_hours(l.worked_minutes),
                        # The Sunday/holiday surcharge is on the day, not on a number of hours.
                        "overtime": "" if charge.kind == "day" else tt.say_hours(l.overtime_minutes),
                    }
                    for l in days
                ],
            }
        )
    return out, sorted(l.work_date for l in taken), sheets.total(lines)


def page_data(db: Session, company: Company, project: Project, sheet: OvertimeSheet, user: Optional[User]) -> dict:
    if sheet.status != "approved":
        raise qs.QuoteConflict("Only an approved overtime sheet can be printed. Approve the sheet first.")
    invoice = db.get(Document, sheet.invoice_id) if sheet.invoice_id else None
    party = _recipient_party(db, project, sheet, invoice)
    language = delivery.language_for(company, project, party)
    recipient = qs.resolve_recipient(db, company, party) if party is not None else {}
    groups, days, total = _groups(db, sheet)
    stop = db.get(ProjectStop, sheet.stop_id) if sheet.stop_id else None
    contact = delivery._user_name(user)
    data = {
        "schema": 1, "type": DOC_TYPE, "language": language, "currency": sheet.currency, "draft": False,
        "number": None, "version": 1, "title": stop.name if stop else project.name,
        "document_date": (sheet.approved_at.date() if sheet.approved_at else date.today()).isoformat(),
        "valid_until": None, "due_date": None,
        "service_period": [days[0].isoformat(), days[-1].isoformat()] if days else [],
        "customer_no": recipient.get("customer_no"), "project": project.name, "reference": None,
        "contact": contact or None,
        "recipient": {"name": recipient.get("name"), "lines": recipient.get("lines") or []},
        "company": qs.company_block(db, company), "rows": [], "totals": {}, "legal_notes": [], "notes_text": None,
        "invoice_ref": invoice.number if invoice is not None else None,
        "overtime": {"groups": groups, "total": format(total, "f")},
    }
    for kind in ("intro", "closing"):
        data[f"{kind}_text"] = qs.text_template(db, company.id, language, kind, DOC_TYPE) or None
    qs.fill_placeholders(data, delivery._values(db, company, project, recipient, contact, language))
    return data


def make_pdf(db: Session, company: Company, project: Project, sheet: OvertimeSheet, user: Optional[User]) -> bytes:
    data = page_data(db, company, project, sheet, user)
    rendered, _ = qs.render_with_snapshot(db, company.id, data)
    return pdf_from_rendered(rendered)


def file_name(language: str, title: str) -> str:
    stem = "Overtime-sheet" if language.startswith("en") else "Ueberstundennachweis"
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in title).strip("-")
    return f"{stem}-{safe or 'sheet'}.pdf"


def sheets_on(db: Session, invoice: Document) -> list[OvertimeSheet]:
    """The approved sheets whose lines are on this invoice."""
    return (
        db.query(OvertimeSheet)
        .filter(
            OvertimeSheet.company_id == invoice.company_id, OvertimeSheet.invoice_id == invoice.id,
            OvertimeSheet.status == "approved",
        )
        .order_by(OvertimeSheet.created_at, OvertimeSheet.id)
        .all()
    )


def store_for_sending(db: Session, company: Company, invoice: Document, sheet_ids: list, user: Optional[User]) -> list[dict]:
    """Print the chosen sheets of an invoice and keep them for the mail worker."""
    on_invoice = {sheet.id: sheet for sheet in sheets_on(db, invoice)}
    out = []
    for sheet_id in dict.fromkeys(sheet_ids):
        sheet = on_invoice.get(sheet_id)
        if sheet is None:
            raise qs.QuoteError("That overtime sheet is not on this invoice. Close the window and open it again.")
        project = db.get(Project, sheet.project_id)
        data = page_data(db, company, project, sheet, user)
        rendered, _ = qs.render_with_snapshot(db, company.id, data)
        name = file_name(data["language"], data["title"])
        if any(extra["name"] == name for extra in out):
            name = name.replace(".pdf", f"-{len(out) + 1}.pdf")
        out.append(mail_attachments.store(company.id, f"overtime-sheets/{sheet.id}", name, pdf_from_rendered(rendered)))
    return out
