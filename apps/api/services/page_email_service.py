"""Emailing the pages made beside the documents (DD7): an order confirmation,
a delivery note, an equipment list and a plain letter.

The same send window and rules as a purchase order's: the API checks
everything a person can fix and queues, the worker sends and records. What
happened to each email is read from the audit log (queued, emailed, failed),
so no table of its own is needed and the history is never pruned.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..billing.documents.quote import labels as L
from ..billing.documents.salutation import greeting
from ..models.activity import Notification, NotificationType
from ..models.audit import AuditEvent
from ..models.delivery_note import DeliveryNote
from ..models.document import Document
from ..models.letter import Letter
from ..models.order_confirmation import OrderConfirmation
from ..models.party import Party
from ..models.project import Project
from ..models.vault import VaultFile, VaultFileVersion
from . import audit, delivery_note_service, letter_service, mail_attachments, order_confirmation_service
from . import quote_email_service as qe
from . import quote_service as qs

CONFIRMATION = "order_confirmation"
NOTE = "delivery_note"
LIST = "equipment_list"
LETTER = "letter"
#: V3: a stored document of the vault, sent as it is.
VAULT = "vault_file"

#: What the worker reads again before sending: a page deleted or cancelled meanwhile does not go out.
MODELS = {CONFIRMATION: OrderConfirmation, NOTE: DeliveryNote, LETTER: Letter, LIST: Project, VAULT: VaultFile}
ENTITY = {kind: model.__tablename__ for kind, model in MODELS.items()}
_WORDS = {CONFIRMATION: "order confirmation", NOTE: "delivery note", LIST: "equipment list", LETTER: "letter", VAULT: "document"}


@dataclass
class Page:
    kind: str
    #: What the audit rows hang on; the project for an equipment list.
    entity_id: uuid.UUID
    company_id: uuid.UUID
    party: Optional[Party]
    language: str
    number: str
    document_date: date
    file_name: str
    log_subject: str
    #: Where the sender's notification about a failure leads.
    link: str
    project_name: str = ""
    #: A letter's own subject.
    subject: str = ""
    amount: Optional[str] = None
    #: The stored file; None for an equipment list until it is made.
    pdf_key: Optional[str] = None
    pdf_sha256: Optional[str] = None
    pdf_bytes: int = 0
    pdf: Optional[bytes] = field(default=None, repr=False)
    #: What the attached file is; the pages made by FilmBill are all PDFs.
    mime: str = "application/pdf"


def _party(db: Session, company_id, party_id) -> Optional[Party]:
    if party_id is None:
        return None
    return db.query(Party).filter(Party.id == party_id, Party.company_id == company_id).first()


def _stored(row, kind: str) -> dict:
    return {"pdf_key": row.pdf_key, "pdf_sha256": row.pdf_sha256, "pdf_bytes": row.pdf_bytes}


def _cancelled(row, kind: str) -> None:
    if getattr(row, "status", "issued") == "cancelled":
        raise qs.QuoteConflict(f"This {_WORDS[kind]} is cancelled, so it cannot be sent.")


def of_confirmation(db: Session, row: OrderConfirmation) -> Page:
    _cancelled(row, CONFIRMATION)
    quote = db.get(Document, row.quote_id)
    project = db.get(Project, quote.project_id) if quote.project_id else None
    order_confirmation_service.stored(row)  # refuses a file that no longer matches
    return Page(
        kind=CONFIRMATION, entity_id=row.id, company_id=row.company_id, party=_party(db, row.company_id, quote.party_id),
        language=row.snapshot.get("language") or quote.language, number=row.number, document_date=row.document_date,
        file_name=f"{row.number}.pdf".replace("/", "-"), log_subject=f"Order confirmation {row.number}",
        link=f"/quotes/{quote.id}", project_name=project.name if project else "",
        amount=(row.snapshot.get("totals") or {}).get("gross"), **_stored(row, CONFIRMATION),
    )


def of_note(db: Session, row: DeliveryNote) -> Page:
    _cancelled(row, NOTE)
    project = db.get(Project, row.project_id)
    return Page(
        kind=NOTE, entity_id=row.id, company_id=row.company_id, party=_party(db, row.company_id, row.party_id),
        language=row.snapshot.get("language") or "de", number=row.number, document_date=row.document_date,
        file_name=f"{row.number}.pdf".replace("/", "-"), log_subject=f"Delivery note {row.number}",
        link=f"/projects/{project.id}?tab=gear", project_name=project.name, **_stored(row, NOTE),
    )


def of_letter(db: Session, row: Letter) -> Page:
    return Page(
        kind=LETTER, entity_id=row.id, company_id=row.company_id, party=_party(db, row.company_id, row.party_id),
        language=row.language, number="", document_date=row.document_date, file_name=letter_service.file_name(row),
        log_subject=f"Letter “{row.subject}”"[:200], link=f"/contacts/{row.party_id}?tab=letters", subject=row.subject,
        **_stored(row, LETTER),
    )


#: What a sent document says when no text of the company's exists for it (the vault has no text templates).
VAULT_WORDS = {
    "de": ("{file_name}", "{salutation}\n\nanbei senden wir Ihnen das Dokument „{file_name}“.\n\nFreundliche Grüße\n{sender_name}\n{company_name}"),
    "en": ("{file_name}", "{salutation}\n\nplease find the document “{file_name}” attached.\n\nKind regards\n{sender_name}\n{company_name}"),
}


def of_vault_file(db: Session, company, row: VaultFile, version: VaultFileVersion) -> Page:
    """A stored document as it is now: its current version, with the stored file's own hash."""
    party = _party(db, row.company_id, row.party_id)
    language = next(
        (v[:2].lower() for v in (party.language if party is not None else None, company.default_language) if v and v.lower().startswith(("de", "en"))),
        "en",
    )
    name = version.original_name or row.name
    return Page(
        kind=VAULT, entity_id=row.id, company_id=row.company_id, party=party, language=language, number="",
        document_date=datetime.now(timezone.utc).date(), file_name=name.replace("/", "-"),
        log_subject=f"Document “{row.name}”"[:200], link=f"/documents?folder={row.folder_id}&file={row.id}",
        pdf_key=version.s3_key, pdf_sha256=version.sha256, pdf_bytes=version.size_bytes, mime=version.content_type,
    )


def of_equipment_list(
    db: Session, company, project: Project, user, scope, language: Optional[str], today: date
) -> Page:
    """Made from the gear as it is now; nothing is stored yet."""
    party = delivery_note_service.recipient_party(db, project, scope)
    language = language or delivery_note_service.language_for(company, project, party)
    pdf = delivery_note_service.equipment_list(db, company, project, user, scope, language, today)
    return Page(
        kind=LIST, entity_id=project.id, company_id=project.company_id, party=party, language=language, number="",
        document_date=today, file_name=f"equipment-{project.project_number}.pdf".replace("/", "-"),
        log_subject=f"Equipment list {project.project_number}", link=f"/projects/{project.id}?tab=gear",
        project_name=project.name, pdf_bytes=len(pdf), pdf=pdf,
    )


def values_for(db: Session, company, page: Page, user) -> dict[str, str]:
    """What the words in braces of the email stand for."""
    recipient = qs.resolve_recipient(db, company, page.party) if page.party is not None else {}
    person = recipient.get("person") or {}
    sender = qe.sender_name(user) if user is not None else ""
    values = {
        "salutation": greeting(person, page.language),
        "customer_name": recipient.get("name") or "",
        "first_name": person.get("first_name") or "",
        "last_name": person.get("last_name") or "",
        "customer_number": recipient.get("customer_no") or "",
        "contact_name": sender or company.display_name,
        "company_name": company.display_name,
        "sender_name": sender,
        "document_date": L.fmt_date(page.document_date.isoformat(), page.language),
    }
    if page.kind == LETTER:
        values["subject"] = page.subject
    elif page.kind == VAULT:
        values["file_name"] = page.file_name
    else:
        values["number"] = page.number
        values["project_name"] = page.project_name
    return values


def _wording(db: Session, company, page: Page, user) -> tuple[str, str]:
    values = values_for(db, company, page, user)
    if page.kind == VAULT:
        return tuple(qs.fill_text(text, values, qs.variables_for("email_body", VAULT)) for text in VAULT_WORDS[page.language])  # type: ignore[return-value]
    subject, body = (
        qs.fill_text(
            qs.text_template(db, company.id, page.language, kind, page.kind), values, qs.variables_for(kind, page.kind)
        )
        for kind in ("email_subject", "email_body")
    )
    return subject, body


# ─── What happened before ────────────────────────────────────────────────────


def _action(kind: str, what: str) -> str:
    return f"{kind}.{what}"


def _new(change) -> Any:
    return change[1] if isinstance(change, list) and len(change) == 2 else None


def history(db: Session, company_id, kind: str, entity_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict]]:
    """The emails of each page, newest first: when, to whom, and what became of it."""
    if not entity_ids:
        return {}
    events = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.company_id == company_id, AuditEvent.entity_type == ENTITY[kind],
            AuditEvent.entity_id.in_(entity_ids),
            AuditEvent.action.in_([_action(kind, w) for w in ("email_queued", "emailed", "email_failed")]),
        )
        .order_by(AuditEvent.created_at, AuditEvent.id)
        .all()
    )
    sends: dict[str, dict] = {}
    for event in events:
        changes = event.changes or {}
        send_id = _new(changes.get("send_id"))
        entry = sends.setdefault(
            send_id, {"id": uuid.UUID(send_id), "entity_id": event.entity_id, "status": "queued", "detail": None}
        )
        if event.action.endswith(".email_queued"):
            entry.update(at=event.created_at, user_id=event.user_id, to=list(_new(changes.get("to")) or []))
        elif event.action.endswith(".emailed"):
            entry.update(status="sent")
        else:
            entry.update(status="failed", detail=_new(changes.get("error")))
    names = qs.user_names(db, [s.get("user_id") for s in sends.values()])
    out: dict[uuid.UUID, list[dict]] = {}
    for send in sorted(sends.values(), key=lambda s: s["at"], reverse=True):
        out.setdefault(send["entity_id"], []).append({**send, "user_name": names.get(send.get("user_id"))})
    return out


def emails_out(sends: list[dict]) -> list[dict]:
    """The shape the Emails list on screen takes."""
    return [
        {
            "id": s["id"], "at": s["at"], "version": 1, "status": s["status"], "to": ", ".join(s["to"]),
            "user_name": s["user_name"], "detail": s["detail"],
        }
        for s in sends
    ]


def _sent_before(db: Session, page: Page) -> list[dict]:
    """Oldest first: the ones the server took."""
    sends = history(db, page.company_id, page.kind, [page.entity_id]).get(page.entity_id, [])
    return [s for s in reversed(sends) if s["status"] == "sent"]


#: A stored document may be mailed up to 18 MB, and above 15 MB the sender must say it is meant (D367, Mathias,
#: 2026-12-29: "limit to 20MB and ask over 15MB for approval", then "ok go to 18MB"). Everything else stays at `qe.MAX_PDF_BYTES`.
VAULT_ASK_BYTES = 15 * 1024 * 1024
VAULT_MAX_BYTES = 18 * 1024 * 1024


def limit_for(kind: str) -> int:
    return VAULT_MAX_BYTES if kind == VAULT else qe.MAX_PDF_BYTES


def needs_approval(page: "Page") -> bool:
    """A stored document between 15 and 18 MB: allowed, but only when the sender confirms."""
    return page.kind == VAULT and VAULT_ASK_BYTES < page.pdf_bytes <= VAULT_MAX_BYTES


def _too_big(size: int, kind: str = "") -> str:
    if kind == VAULT:
        return (
            f"The file is {size / (1024 * 1024):.1f} MB. FilmBill emails files of up to {VAULT_MAX_BYTES // (1024 * 1024)} MB. "
            "Send it another way, for example from your own file storage."
        )
    return (
        f"The PDF is {size / (1024 * 1024):.1f} MB. Many mail servers refuse more than 20 MB, so FilmBill sends "
        f"at most {qe.MAX_PDF_BYTES // (1024 * 1024)} MB. Download the PDF and send it another way."
    )


def _addresses(db: Session, page: Page) -> list[dict]:
    if page.party is None:
        return []
    return qe.customer_addresses(db, SimpleNamespace(party_id=page.party.id, company_id=page.company_id))


# ─── Compose and queue ───────────────────────────────────────────────────────


def compose(db: Session, membership, page: Page) -> dict:
    """What the send window shows. Reads; sends nothing."""
    company, user = membership.company, membership.user
    subject, body = _wording(db, company, page, user)
    addresses = _addresses(db, page)
    warnings: list[str] = []
    if page.party is None:
        warnings.append(
            "This document is not linked to a contact, so no address is filled in. Type one below."
            if page.kind == VAULT
            else "This project has no customer, so no address is filled in. Type one below."
        )
    elif not addresses:
        warnings.append("The contact has no email address on file. Type one below, or add it on the contact.")
    if page.pdf_bytes > limit_for(page.kind):
        warnings.append(_too_big(page.pdf_bytes, page.kind))
    return {
        "to": [addresses[0]["address"]] if addresses else [],
        "suggestions": addresses,
        "subject": subject,
        "body": body,
        "attachment_name": page.file_name,
        "attachment_bytes": page.pdf_bytes,
        "needs_approval": needs_approval(page),
        "reply_to": user.email,
        "from_name": company.display_name,
        "earlier": [{"at": s["at"], "to": s["to"], "user_name": s["user_name"]} for s in _sent_before(db, page)],
        "warnings": warnings,
    }


def queue(
    db: Session, membership, page: Page, *, to: list[str], cc: list[str], subject: str, body: str, copy_to_me: bool,
    send_again: bool, actor: audit.Actor, now: Optional[datetime] = None, confirm_large: bool = False,
) -> dict[str, Any]:
    """Check, audit, and return the worker's arguments. No commit, no send."""
    now = now or datetime.now(timezone.utc)
    company, user = membership.company, membership.user
    model = MODELS[page.kind]
    # Held until commit, so two presses cannot both pass the checks below.
    db.query(model.id).filter(model.id == page.entity_id).with_for_update().one()

    to_list = qe.clean_addresses(to, what="To")
    cc_list = [a for a in qe.clean_addresses(cc, what="Cc") if a.lower() not in {t.lower() for t in to_list}]
    if not to_list:
        raise qs.QuoteError("This email has no recipient. Add at least one address to To.")
    if len(to_list) + len(cc_list) > qe.MAX_RECIPIENTS:
        raise qs.QuoteError(f"An email goes to at most {qe.MAX_RECIPIENTS} addresses. Remove some, or send it twice.")
    values = values_for(db, company, page, user)
    names = qs.variables_for("email_body", page.kind)
    subject = qs.fill_text((subject or "").strip(), values, names)
    body = qs.fill_text((body or "").strip(), values, names)
    if not subject:
        raise qs.QuoteError("This email has no subject. Add a short subject line.")
    if "\r" in subject or "\n" in subject:
        raise qs.QuoteError("The subject must be one line. Remove the line break.")
    if len(subject) > qe.MAX_SUBJECT:
        raise qs.QuoteError(f"The subject is longer than {qe.MAX_SUBJECT} characters. Shorten it.")
    if not body:
        raise qs.QuoteError(
            "This email has no text. Write a short message to go with the file."
            if page.kind == VAULT
            else "This email has no text. Write a short message to go with the PDF."
        )
    if len(body) > qe.MAX_BODY:
        raise qs.QuoteError(f"The message is longer than {qe.MAX_BODY} characters. Shorten it.")
    if page.pdf_bytes > limit_for(page.kind):
        raise qs.QuoteError(_too_big(page.pdf_bytes, page.kind))
    if needs_approval(page) and not confirm_large:
        raise qs.QuoteConflict(
            f"This file is {page.pdf_bytes / (1024 * 1024):.1f} MB, which is large for an email and may be refused by the "
            "recipient's mail server. Tick “I want to send this large file” to send it anyway."
        )

    before = history(db, page.company_id, page.kind, [page.entity_id]).get(page.entity_id, [])
    sent = [s for s in before if s["status"] == "sent"]
    if sent and not send_again:
        where = ", ".join(sent[0]["to"]) or "the contact"
        raise qs.QuoteConflict(
            f"This {_WORDS[page.kind]} was already emailed to {where} on {sent[0]['at'].date().isoformat()}. "
            "Tick “Send again” to email it once more."
        )
    for send in before:
        if send["status"] == "queued" and send["at"] > now - timedelta(minutes=qe.STALE_QUEUE_MINUTES):
            raise qs.QuoteConflict(
                f"An email for this {_WORDS[page.kind]} is already waiting to go out. Give it a minute; if it stays "
                "waiting, ask your administrator whether the mail worker is running."
            )

    if page.pdf is not None:
        stored = mail_attachments.store(page.company_id, "equipment-lists", page.file_name, page.pdf)
    else:
        stored = {"key": page.pdf_key, "sha256": page.pdf_sha256, "name": page.file_name, "mime": page.mime}
    send_id = str(uuid.uuid4())
    audit.record(
        db, actor, None, _action(page.kind, "email_queued"), None,
        {"send_id": send_id, "to": to_list, "cc": cc_list, "copy_to_me": bool(copy_to_me), "sha256": stored["sha256"]},
        entity_type=ENTITY[page.kind], entity_id=page.entity_id, company_id=page.company_id,
    )
    return {
        "kind": page.kind,
        "entity_id": str(page.entity_id),
        "company_id": str(page.company_id),
        "user_id": str(user.id),
        "send_id": send_id,
        "to": to_list,
        "cc": cc_list,
        "copy_to_me": bool(copy_to_me),
        "subject": subject,
        "body": body,
        "attachment": stored,
        "facts": {
            "language": page.language, "number": page.number, "date": page.document_date.isoformat(),
            "amount": page.amount, "values": values, "log_subject": page.log_subject, "link": page.link,
        },
    }


# ─── What the worker records ─────────────────────────────────────────────────


def after_accepted(
    db: Session, *, kind: str, entity_id: uuid.UUID, company_id: uuid.UUID, user_id: Optional[uuid.UUID],
    send_id: str, to: list[str], cc: list[str], layout: Optional[dict] = None,
) -> None:
    audit.record(
        db, audit.Actor(user_id=user_id, company_id=company_id), None, _action(kind, "emailed"), None,
        {"send_id": send_id, "to": to, "cc": cc, **({"email_layout": layout} if layout else {})},
        entity_type=ENTITY[kind], entity_id=entity_id, company_id=company_id,
    )


def after_failed(
    db: Session, *, kind: str, entity_id: uuid.UUID, company_id: uuid.UUID, user_id: Optional[uuid.UUID],
    send_id: str, to: list[str], error: str, subject: str, link: str,
) -> None:
    """Every attempt failed: record it and tell the person who sent it. No commit."""
    audit.record(
        db, audit.Actor(user_id=user_id, company_id=company_id), None, _action(kind, "email_failed"), None,
        {"send_id": send_id, "to": to, "error": error[:500]},
        entity_type=ENTITY[kind], entity_id=entity_id, company_id=company_id,
    )
    if user_id is None:
        return
    db.add(
        Notification(
            user_id=user_id,
            type=NotificationType.document,
            title=f"The email “{subject}” was not sent"[:200],
            body=(
                f"The mail server did not take the message to {', '.join(to)}: {error[:300]} "
                "Open it to try again, or download the PDF and send it yourself."
            ),
            link=link,
            read=False,
        )
    )
    db.flush()
