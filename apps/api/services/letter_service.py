"""Plain letters (DD6e). No commit anywhere in this module."""

from __future__ import annotations

import hashlib
import uuid
from datetime import date
from typing import Optional

from sqlalchemy.orm import Session

from ..billing.documents.quote import labels as L
from ..billing.documents.salutation import greeting
from ..models.company import Company
from ..models.letter import Letter
from ..models.party import Party
from ..models.user import User
from . import audit
from . import delivery_note_service as delivery
from . import quote_service as qs
from . import s3_service
from .document_pdf import pdf_from_rendered

DOC_TYPE = "letter"
AUDITED = ("party_id", "subject", "document_date")
MADE = "letter.made"
DELETED = "letter.deleted"


def language_for(company: Company, party: Party, chosen: Optional[str] = None) -> str:
    for value in (chosen, party.language, company.default_language):
        if value and value.lower().startswith(("de", "en")):
            return value[:2].lower()
    return "en"


def _values(company: Company, recipient: dict, contact: str, language: str, document_date: date) -> dict[str, str]:
    person = recipient.get("person") or {}
    return {
        "salutation": greeting(person, language),
        "customer_name": recipient.get("name") or "",
        "first_name": person.get("first_name") or "",
        "last_name": person.get("last_name") or "",
        "customer_number": recipient.get("customer_no") or "",
        "contact_name": contact,
        "company_name": company.display_name,
        "document_date": L.fmt_date(document_date, language),
    }


def text_options(db: Session, company: Company, party: Party, user: Optional[User], language: str) -> list[dict]:
    recipient = qs.resolve_recipient(db, company, party)
    values = _values(company, recipient, delivery._user_name(user), language, date.today())
    values.pop("document_date")  # the date can still change; it is filled in when printed
    return qs.page_text_options(db, company.id, language, DOC_TYPE, values)


def page_data(
    db: Session, company: Company, party: Party, user: Optional[User], *, language: str, document_date: date,
    subject: str, body: str, closing: str, draft: bool,
) -> dict:
    if not subject.strip():
        raise qs.QuoteError("This letter has no subject. Type one.")
    if not body.strip():
        raise qs.QuoteError("This letter has no text. Write it first.")
    recipient = qs.resolve_recipient(db, company, party)
    contact = delivery._user_name(user)
    values = _values(company, recipient, contact, language, document_date)
    fill = lambda text: qs.fill_text(text, values, tuple(values))  # noqa: E731
    return {
        "schema": 1, "type": DOC_TYPE, "language": language, "currency": "EUR", "draft": draft, "number": None,
        "version": 1, "title": "", "subject": fill(subject.strip()), "document_date": document_date.isoformat(),
        "valid_until": None, "due_date": None, "service_period": [], "customer_no": recipient.get("customer_no"),
        "project": None, "reference": None, "contact": contact or None,
        "recipient": {"name": recipient.get("name"), "lines": recipient.get("lines") or []},
        "company": qs.company_block(db, company), "rows": [], "totals": {}, "legal_notes": [], "notes_text": None,
        "intro_text": fill(body), "closing_text": fill(closing) or None,
    }


def preview(db: Session, company: Company, party: Party, user: Optional[User], **fields) -> bytes:
    data = page_data(db, company, party, user, draft=True, **fields)
    rendered, _ = qs.render_with_snapshot(db, company.id, data)
    return pdf_from_rendered(rendered)


def make(db: Session, company: Company, party: Party, user: User, *, actor: audit.Actor, **fields) -> Letter:
    data = page_data(db, company, party, user, draft=False, **fields)
    rendered, layout_snapshot = qs.render_with_snapshot(db, company.id, data)
    pdf = pdf_from_rendered(rendered)
    digest = hashlib.sha256(pdf).hexdigest()
    letter_id = uuid.uuid4()
    key = f"documents/{company.id}/letters/{letter_id}/{digest[:16]}.pdf"
    s3_service.put_object(key, pdf, content_type="application/pdf")
    row = Letter(
        id=letter_id, company_id=company.id, party_id=party.id, subject=data["subject"][:255],
        language=data["language"], document_date=fields["document_date"], snapshot=data, pdf_key=key,
        pdf_sha256=digest, pdf_bytes=len(pdf), layout_snapshot=layout_snapshot, created_by=actor.user_id,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, MADE, None, audit.snapshot(row, AUDITED), fields=AUDITED)
    return row


def delete(db: Session, row: Letter, *, actor: audit.Actor) -> None:
    audit.record(db, actor, row, DELETED, audit.snapshot(row, AUDITED), None, fields=AUDITED)
    db.delete(row)
    db.flush()


def stored(row: Letter) -> bytes:
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=row.pdf_key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != row.pdf_sha256:
        raise qs.QuoteError("The stored PDF of this letter no longer matches the file made for it. Tell your administrator.")
    return body


def file_name(row: Letter) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in row.subject).strip("-")[:60]
    stem = "Letter" if row.language == "en" else "Brief"
    return f"{stem}-{row.document_date.isoformat()}-{safe or 'letter'}.pdf"
