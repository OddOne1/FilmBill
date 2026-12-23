"""Emailing a finalized quote, invoice or credit note (Q3, prompt 54; I2).

The document leaves the app as **one message** with its **stored PDF** attached.
One service for the three types: the wording, the audit actions and the
messages are named for the document's type (`qs.noun`, `qs.act`), nothing else
differs.

Two halves, in two processes:

* the API (`compose`, `queue`) checks everything a person can fix, writes the
  `<type>.email_queued` audit row in the request's transaction and hands the
  worker a plain dict of what to send;
* the worker (`tasks/email_tasks.send_document_email`) fetches the stored PDF,
  checks its SHA-256, sends, writes the mail log, and calls `after_accepted`
  or `after_failed` here.

**Accepted is not delivered.** `emailed` means the mail server took the
message. Nothing in this module claims more.

**The stored bytes, never a render.** `fetch_pdf` reads what finalize wrote
and compares it with `document_versions.pdf_sha256`; a mismatch is refused,
not sent (the same rule as the download).
"""

from __future__ import annotations

import hashlib
import html
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models.activity import Notification, NotificationType
from ..models.audit import AuditEvent
from ..models.document import Document, DocumentDispatch, DocumentVersion
from ..models.mail_log import MailLog
from ..models.party import Party, PartyContactPoint
from ..models.user import User
from . import audit, s3_service
from . import quote_service as qs

#: Many mail servers refuse a message over 20–25 MB, and base64 makes an
#: attachment a third bigger. 15 MB of PDF is the most that is sent.
MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_RECIPIENTS = 10
MAX_SUBJECT = 300
MAX_BODY = 10_000
#: Two clicks inside this window are one send.
DOUBLE_CLICK_SECONDS = 30
#: A `queued` row older than this no longer blocks another send: the worker
#: is probably not running, and the person is told so rather than locked out.
STALE_QUEUE_MINUTES = 10

#: Deliberately simple: one `@`, no spaces, a dot in the domain. The mail
#: server is the judge of the rest; this refuses what can never be an address
#: and anything that could break a header.
_ADDRESS = re.compile(r"^[^\s@,;<>()\[\]\\\"]+@[^\s@,;<>()\[\]\\\".]+(\.[^\s@,;<>()\[\]\\\".]+)+$")


#: Where a document's own screen is, for the notification's link.
LINKS = {qs.QUOTE: "/quotes", qs.INVOICE: "/invoices", qs.CREDIT_NOTE: "/credit-notes"}


class StoredPdfMismatch(RuntimeError):
    """The stored bytes no longer match the hash written at finalize."""


# ─── Addresses ──────────────────────────────────────────────────────────────


def clean_addresses(values: Optional[list[str]], *, what: str) -> list[str]:
    """Trimmed, validated, de-duplicated (case-insensitively, first spelling kept)."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in values or []:
        address = (raw or "").strip()
        if not address:
            continue
        if "\r" in address or "\n" in address or not _ADDRESS.match(address) or len(address) > 254:
            raise qs.QuoteError(f"“{address[:80]}” is not an email address. Check the {what} field.")
        if address.lower() not in seen:
            seen.add(address.lower())
            out.append(address)
    return out


def customer_addresses(db: Session, doc: Document) -> list[dict]:
    """Every email address on file for the customer, the customer's own first.

    A person or department with none borrows its parents' (the party tree is
    three deep, D54). The first entry is what the composer preselects."""
    out: list[dict] = []
    seen: set[str] = set()
    party = db.get(Party, doc.party_id)
    for _ in range(4):
        if party is None or party.company_id != doc.company_id:
            break
        points = (
            db.query(PartyContactPoint)
            .filter(PartyContactPoint.party_id == party.id, PartyContactPoint.kind == "email")
            .order_by(PartyContactPoint.is_primary.desc(), PartyContactPoint.purpose, PartyContactPoint.created_at)
            .all()
        )
        for point in points:
            if point.value.lower() in seen:
                continue
            seen.add(point.value.lower())
            label = f"{party.name}" + (f" · {point.label}" if point.label else "")
            out.append({"address": point.value, "label": label})
        party = db.get(Party, party.parent_id) if party.parent_id else None
    return out


# ─── Wording ────────────────────────────────────────────────────────────────


def sender_name(user: User) -> str:
    return " ".join(p for p in (user.first_name, user.last_name) if p) or user.email


def email_values(db: Session, doc: Document, user: Optional[User], company) -> dict[str, str]:
    values = qs.text_values(db, doc)
    # A finalized document's amounts and dates are the ones it was printed with.
    version = qs.versions(db, [doc.id]).get(doc.id)
    printed = version.snapshot if version is not None else qs.print_data(db, doc, draft=True)
    values.update(qs.print_values(printed))
    values["number"] = doc.number or ""
    values["sender_name"] = sender_name(user) if user is not None else ""
    values["company_name"] = company.display_name
    if doc.type == qs.INVOICE:
        # The same sentence the PDF carries: with the due date when there is
        # one, without it when the payment terms left it blank.
        key = "payment_due" if doc.due_date else "payment_ref_only"
        values["payment_request"] = qs.quote_labels.label(
            key, doc.language, date=qs.quote_labels.fmt_date(doc.due_date, doc.language), number=doc.number or ""
        )
    return values


def filled(db: Session, doc: Document, user: User, company, kind: str) -> str:
    template = qs.text_template(db, doc.company_id, doc.language, kind, doc.type)
    return qs.fill_text(template, email_values(db, doc, user, company), qs.variables_for(kind, doc.type))


def html_from_text(text: str) -> str:
    """The same words as HTML: escaped, blank line = new paragraph, line
    break = `<br>`. No images, no links added, no tracking."""
    paragraphs = [p for p in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()) if p.strip()]
    body = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs)
    return (
        '<html><body style="font-family: Arial, sans-serif; line-height: 1.5; color: #222; font-size: 14px;">'
        f"{body}</body></html>"
    )


def attachment_name(doc: Document) -> str:
    suffix = f"-v{doc.version}" if doc.version > 1 and doc.type == qs.QUOTE else ""
    return f"{doc.number}{suffix}.pdf"


# ─── What was sent before ───────────────────────────────────────────────────


def earlier_sends(db: Session, doc: Document) -> list[DocumentDispatch]:
    """`emailed` dispatches of THIS version, oldest first."""
    return (
        db.query(DocumentDispatch)
        .filter(DocumentDispatch.document_id == doc.id, DocumentDispatch.method == "emailed")
        .order_by(DocumentDispatch.at)
        .all()
    )


def mail_rows(db: Session, doc_ids: list[uuid.UUID]) -> list[MailLog]:
    if not doc_ids:
        return []
    return (
        db.query(MailLog)
        .filter(MailLog.document_id.in_(doc_ids), MailLog.kind == "document")
        .order_by(MailLog.created_at.desc())
        .all()
    )


def _in_flight(db: Session, doc: Document, now: datetime) -> Optional[MailLog]:
    return (
        db.query(MailLog)
        .filter(
            MailLog.document_id == doc.id,
            MailLog.kind == "document",
            MailLog.status == "queued",
            MailLog.updated_at > now - timedelta(minutes=STALE_QUEUE_MINUTES),
        )
        .first()
    )


# ─── The composer ───────────────────────────────────────────────────────────


def compose(db: Session, membership, doc: Document) -> dict:
    """What the composer shows: filled-in wording, addresses on file, the
    attachment, and what was sent before. Reads; sends nothing."""
    qs._open(doc, "emailed")
    version = qs.stored_version(db, doc)
    addresses = customer_addresses(db, doc)
    warnings: list[str] = []
    if not addresses:
        warnings.append("The customer has no email address on file. Type one below, or add it on the customer.")
    if version.pdf_bytes > MAX_PDF_BYTES:
        warnings.append(_too_big(version.pdf_bytes))
    sent = earlier_sends(db, doc)
    names = qs.user_names(db, [e.user_id for e in sent])
    user = membership.user
    return {
        "to": [addresses[0]["address"]] if addresses else [],
        "suggestions": addresses,
        "subject": filled(db, doc, user, membership.company, "email_subject"),
        "body": filled(db, doc, user, membership.company, "email_body"),
        "attachment_name": attachment_name(doc),
        "attachment_bytes": version.pdf_bytes,
        "reply_to": user.email,
        "from_name": membership.company.display_name,
        "earlier": [
            {
                "at": e.at,
                "to": list((e.recipients or {}).get("to") or []),
                "user_name": names.get(e.user_id),
            }
            for e in sent
        ],
        "warnings": warnings,
    }


def _too_big(size: int) -> str:
    return (
        f"The PDF is {size / (1024 * 1024):.1f} MB. Many mail servers refuse more than 20 MB, so FilmBill sends "
        f"at most {MAX_PDF_BYTES // (1024 * 1024)} MB. Download the PDF, send it another way, then use Mark as sent."
    )


# ─── Queueing (the API half) ────────────────────────────────────────────────


def queue(
    db: Session,
    membership,
    doc: Document,
    *,
    to: list[str],
    cc: list[str],
    subject: str,
    body: str,
    copy_to_me: bool,
    send_again: bool,
    actor: audit.Actor,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Check, audit, and return the worker's arguments. No commit, no send.

    The caller commits and THEN hands the dict to the task: a worker that
    runs before the commit would not find the audit row's quote in the state
    it was checked in."""
    now = now or datetime.now(timezone.utc)
    locked = qs._lock(db, doc)
    qs._open(locked, "emailed")
    version = qs.stored_version(db, locked)

    to_list = clean_addresses(to, what="To")
    cc_list = [a for a in clean_addresses(cc, what="Cc") if a.lower() not in {t.lower() for t in to_list}]
    if not to_list:
        raise qs.QuoteError("This email has no recipient. Add at least one address to To.")
    if len(to_list) + len(cc_list) > MAX_RECIPIENTS:
        raise qs.QuoteError(
            f"A {qs.noun(locked)} goes to at most {MAX_RECIPIENTS} addresses in one email. Remove some, or send it twice."
        )
    # A placeholder typed into the send window is filled like one in a saved text.
    values = email_values(db, locked, membership.user, membership.company)
    names = qs.variables_for("email_body", locked.type)
    subject = qs.fill_text((subject or "").strip(), values, names)
    body = qs.fill_text((body or "").strip(), values, names)
    if not subject:
        raise qs.QuoteError("This email has no subject. Add a short subject line.")
    if "\r" in subject or "\n" in subject:
        raise qs.QuoteError("The subject must be one line. Remove the line break.")
    if len(subject) > MAX_SUBJECT:
        raise qs.QuoteError(f"The subject is longer than {MAX_SUBJECT} characters. Shorten it.")
    if not body:
        raise qs.QuoteError(f"This email has no text. Write a short message to go with the {qs.noun(locked)}.")
    if len(body) > MAX_BODY:
        raise qs.QuoteError(f"The message is longer than {MAX_BODY} characters. Shorten it.")
    if version.pdf_bytes > MAX_PDF_BYTES:
        raise qs.QuoteError(_too_big(version.pdf_bytes))

    sent = earlier_sends(db, locked)
    if sent and not send_again:
        last = sent[-1]
        where = ", ".join((last.recipients or {}).get("to") or []) or "the customer"
        raise qs.QuoteConflict(
            f"This {qs.noun(locked)} was already emailed to {where} on {last.at.date().isoformat()}. "
            "Tick “Send again” to email it once more."
        )
    if _in_flight(db, locked, now) is not None:
        raise qs.QuoteConflict(
            f"An email for this {qs.noun(locked)} is already waiting to go out. Give it a minute; if it stays waiting, "
            "ask your administrator whether the mail worker is running."
        )
    recent = (
        db.query(AuditEvent.id)
        .filter(
            AuditEvent.entity_type == "documents",
            AuditEvent.entity_id == locked.id,
            AuditEvent.action == qs.act(locked, "email_queued"),
            AuditEvent.created_at > now - timedelta(seconds=DOUBLE_CLICK_SECONDS),
        )
        .first()
    )
    if recent is not None:
        raise qs.QuoteConflict(
            f"This {qs.noun(locked)} was just queued for sending. Give it a minute before sending it again."
        )

    audit.record(
        db, actor, locked, qs.act(locked, "email_queued"), None,
        {"to": to_list, "cc": cc_list, "copy_to_me": bool(copy_to_me), "version": locked.version, "sha256": version.pdf_sha256},
    )
    return {
        "document_id": str(locked.id),
        "company_id": str(locked.company_id),
        "user_id": str(membership.user.id),
        "to": to_list,
        "cc": cc_list,
        "copy_to_me": bool(copy_to_me),
        "subject": subject,
        "body": body,
    }


# ─── The worker half ────────────────────────────────────────────────────────


def fetch_pdf(version: DocumentVersion) -> bytes:
    """The bytes stored at finalize, checked against their hash."""
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=version.pdf_key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != version.pdf_sha256:
        raise StoredPdfMismatch(version.pdf_key)
    return body


def log_subject(doc: Document) -> str:
    """What the instance-level mail log says the mail was: the number, never
    the wording a person typed (D-row: a company's text is not the instance
    administrator's business)."""
    return f"{qs.noun(doc).capitalize()} {doc.number}" + (
        f" version {doc.version}" if doc.version > 1 and doc.type == qs.QUOTE else ""
    )


def after_accepted(
    db: Session,
    *,
    doc: Document,
    version: DocumentVersion,
    to: list[str],
    cc: list[str],
    copy_to_me: bool,
    user_id: Optional[uuid.UUID],
    reply: Optional[str],
    layout: Optional[dict] = None,
) -> None:
    """The server took the message: dispatch row, status, audit. No commit."""
    db.add(
        DocumentDispatch(
            company_id=doc.company_id, document_id=doc.id, version=doc.version, method="emailed",
            pdf_sha256=version.pdf_sha256, user_id=user_id,
            recipients={"to": to, "cc": cc, "copy_to_sender": bool(copy_to_me)},
        )
    )
    before = doc.status
    if doc.status == "finalized":
        doc.status = "sent"
    doc.sent_at = doc.sent_at or datetime.now(timezone.utc)
    db.flush()
    audit.record(
        db, audit.Actor(user_id=user_id, company_id=doc.company_id), doc, qs.act(doc, "emailed"),
        {"status": before},
        {
            "status": doc.status, "to": to, "cc": cc, "sha256": version.pdf_sha256,
            # Which email layout the message was sent with; None for the plain one.
            **({"email_layout": layout} if layout else {}),
        },
    )


def after_failed(
    db: Session,
    *,
    doc: Document,
    to: list[str],
    user_id: Optional[uuid.UUID],
    error: str,
) -> None:
    """Every attempt failed: audit and tell the person who sent it. No commit.

    No dispatch row — nothing was sent — and the quote's status stays."""
    audit.record(
        db, audit.Actor(user_id=user_id, company_id=doc.company_id), doc, qs.act(doc, "email_failed"), None,
        {"to": to, "error": error[:500]},
    )
    if user_id is None:
        return
    label = f"{doc.number}" + (f" version {doc.version}" if doc.version > 1 and doc.type == qs.QUOTE else "")
    db.add(
        Notification(
            user_id=user_id,
            type=NotificationType.document,
            title=f"The email for {qs.noun(doc)} {label} was not sent",
            body=(
                f"The mail server did not take the message to {', '.join(to)}: {error[:300]} "
                f"Open the {qs.noun(doc)} to try again, or download the PDF and send it yourself."
            ),
            link=f"{LINKS.get(doc.type, '/quotes')}/{doc.id}",
            read=False,
        )
    )
    db.flush()
