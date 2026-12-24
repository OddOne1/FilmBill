"""Emailing a released call sheet revision (2026-12-10, review-and-send window).

The same window as a quote's (D268), a different mail: a call sheet goes to
**people on the crew**, so

* each address gets **its own message**: nobody sees who else received it
  (a crew list is personal data), and one wrong address spoils one mail, not
  all of them;
* the suggestions are the strip's booked crew with an email on file; nobody is
  preselected, because "everybody" is a decision, not a default [Guessing];
* what is attached is **revision n's stored PDF**, checked against the hash
  written at release, never a new render;
* **accepted is not delivered** (D246): the release log's "sent via email"
  entry is written when the mail server took the message, and the person who
  sent it is told when it never did.

The wording is built in (German or English by the sheet's language) and is not
yet editable under Document texts [Guessing].
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models.activity import Notification, NotificationType
from ..models.audit import AuditEvent
from ..models.call_sheet import CallSheet, CallSheetEvent, CallSheetRevision
from ..billing.documents.quote import labels as L
from . import audit, callsheet_service as cs, crew_link_service as links, quote_email_service as qe, quote_service as qs, s3_service

#: One message per address, so the limit is about the mail server's patience, not about privacy.
MAX_RECIPIENTS = 60
MAX_SUBJECT = qe.MAX_SUBJECT
MAX_BODY = qe.MAX_BODY
MAX_PDF_BYTES = qe.MAX_PDF_BYTES
DOUBLE_CLICK_SECONDS = 30

QUEUED = "call_sheet.email_queued"
FAILED = "call_sheet.email_failed"

_WORDS = {
    "de": {
        "subject": "Call Sheet {name}, Revision {n}",
        "body": (
            "Guten Tag,\n\nanbei das Call Sheet „{name}“ ({project}), Revision {n}, als PDF.\n\n"
            "{changes}Bitte kurz Bescheid geben, falls etwas nicht passt.\n\nFreundliche Grüße\n{sender}"
        ),
        "changes": "Das hat sich seit der letzten Revision geändert:\n{lines}\n\n",
    },
    "en": {
        "subject": "Call sheet {name}, revision {n}",
        "body": (
            "Hello,\n\nplease find the call sheet “{name}” ({project}), revision {n}, attached as a PDF.\n\n"
            "{changes}Please let us know if anything does not fit.\n\nKind regards\n{sender}"
        ),
        "changes": "What changed since the last revision:\n{lines}\n\n",
    },
}


def attachment_name(row: CallSheet, rev: CallSheetRevision) -> str:
    return f"{row.name} - revision {rev.number}.pdf".replace("/", "-")


def mail_facts(name: str, project_name: str, number: int, days: list, language: str) -> dict:
    """The summary box of a designed call sheet mail."""
    rows = []
    if project_name:
        rows.append((L.label("project", language), project_name))
    rows.append((L.label("mail_revision", language), str(number)))
    if days:
        first, last = L.fmt_date(days[0], language), L.fmt_date(days[-1], language)
        rows.append((L.label("date", language), first if first == last else f"{first} – {last}"))
    return {"title": L.label("mail_call_sheet", language, name=name), "rows": rows}


def facts_of(db: Session, row: CallSheet, rev: CallSheetRevision, language: str, *, link: Optional[str] = None) -> dict:
    """What the designed mail for this released revision needs; the days are the released ones."""
    project_name = _project_name(db, row)
    return {
        "summary": mail_facts(row.name, project_name, rev.number, (rev.snapshot or {}).get("days") or [], language),
        "link": link,
        "values": {"project_name": project_name},
    }


def mail_language(row: CallSheet) -> str:
    return "de" if cs.language_of(row.language) == "de" else "en"


def sample_mail(invented: dict, language: str, sender: str) -> dict:
    """An invented call sheet mail for the email designer."""
    words = _WORDS[language]
    name = "Drehtag 1" if language == "de" else "Shooting day 1"
    values = {"name": name, "n": 2, "project": invented["project"], "sender": sender, "changes": ""}
    return {
        "subject": words["subject"].format(**values),
        "message": words["body"].format(**values),
        "summary": mail_facts(name, invented["project"], 2, [str(invented["document_date"])[:10]], language),
        "link": links.address("example"),
        "values": {"project_name": invented["project"]},
    }


def suggestions(db: Session, row: CallSheet) -> list[dict]:
    """The strip's booked crew (and scheduled, when the sheet prints them) with an email on file."""
    ctx = cs._context(db, row)
    out: list[dict] = []
    seen: set[str] = set()
    for person in ctx.people:
        address = (person.email or "").strip()
        if not address or address.lower() in seen:
            continue
        seen.add(address.lower())
        out.append({"address": address, "label": person.name + (f" · {person.role_name}" if person.role_name else "")})
    return out


def _sent_events(db: Session, row: CallSheet, rev: CallSheetRevision) -> list[CallSheetEvent]:
    return [
        e
        for e in db.query(CallSheetEvent)
        .filter(CallSheetEvent.call_sheet_id == row.id, CallSheetEvent.revision_id == rev.id, CallSheetEvent.kind == "marked_sent")
        .order_by(CallSheetEvent.at)
        .all()
        if (e.payload or {}).get("via") == "email"
    ]


def compose(db: Session, membership, row: CallSheet, rev: CallSheetRevision) -> dict:
    """What the window shows: wording, the crew with an email, the attachment, what was sent before. Reads only."""
    cs._editable(row)
    user = membership.user
    language = mail_language(row)
    words = _WORDS[language]
    project_name = _project_name(db, row)
    lines = "\n".join(f"- {c}" for c in (rev.changes or []))
    values = {
        "name": row.name, "n": rev.number, "project": project_name, "sender": qe.sender_name(user),
        "changes": words["changes"].format(lines=lines) if lines else "",
    }
    crew = suggestions(db, row)
    warnings: list[str] = []
    if not crew:
        warnings.append("No booked crew on this strip has an email address on file. Type the addresses below, or add them on the contacts.")
    if rev.pdf_bytes > MAX_PDF_BYTES:
        warnings.append(qe._too_big(rev.pdf_bytes))
    earlier = _sent_events(db, row, rev)
    names = cs.user_names(db, [e.actor for e in earlier])
    return {
        "to": [],
        "suggestions": crew,
        "subject": words["subject"].format(**values),
        "body": words["body"].format(**values),
        "attachment_name": attachment_name(row, rev),
        "attachment_bytes": rev.pdf_bytes,
        "reply_to": user.email,
        "from_name": membership.company.display_name,
        "earlier": [
            {"at": e.at, "to": list((e.payload or {}).get("to") or []), "user_name": names.get(e.actor)} for e in earlier
        ],
        "warnings": warnings,
    }


def _project_name(db: Session, row: CallSheet) -> str:
    from ..models.project import Project

    project_row = db.query(Project).filter(Project.id == row.project_id, Project.company_id == row.company_id).first()
    return project_row.name if project_row is not None else ""


def _addresses(values: Optional[list[str]]) -> list[str]:
    try:
        return qe.clean_addresses(values, what="To")
    except qs.QuoteError as error:
        raise cs.CallSheetError(str(error)) from None


def queue(
    db: Session,
    membership,
    row: CallSheet,
    rev: CallSheetRevision,
    *,
    to: list[str],
    subject: str,
    body: str,
    copy_to_me: bool,
    send_again: bool,
    actor: audit.Actor,
    now: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    """Check, audit, and return one job per address. No commit, no send: the
    caller commits and THEN hands the jobs to the worker."""
    now = now or datetime.now(timezone.utc)
    cs._editable(row)
    to_list = _addresses(to)
    if not to_list:
        raise cs.CallSheetError("This email has no recipient. Add at least one address to To.")
    if len(to_list) > MAX_RECIPIENTS:
        raise cs.CallSheetError(f"A call sheet goes to at most {MAX_RECIPIENTS} addresses in one go. Remove some, or send it twice.")
    subject = (subject or "").strip()
    body = (body or "").strip()
    if not subject:
        raise cs.CallSheetError("This email has no subject. Add a short subject line.")
    if "\r" in subject or "\n" in subject:
        raise cs.CallSheetError("The subject must be one line. Remove the line break.")
    if len(subject) > MAX_SUBJECT:
        raise cs.CallSheetError(f"The subject is longer than {MAX_SUBJECT} characters. Shorten it.")
    if not body:
        raise cs.CallSheetError("This email has no text. Write a short message to go with the call sheet.")
    if len(body) > MAX_BODY:
        raise cs.CallSheetError(f"The message is longer than {MAX_BODY} characters. Shorten it.")
    if rev.pdf_bytes > MAX_PDF_BYTES:
        raise cs.CallSheetError(qe._too_big(rev.pdf_bytes))

    already = {a.lower() for e in _sent_events(db, row, rev) for a in (e.payload or {}).get("to") or []}
    repeated = [a for a in to_list if a.lower() in already]
    if repeated and not send_again:
        raise cs.CallSheetConflict(
            f"Revision {rev.number} was already emailed to {', '.join(repeated)}. Tick “Send again” to email it to them once more."
        )
    recent = (
        db.query(AuditEvent.id)
        .filter(
            AuditEvent.entity_type == "call_sheets",
            AuditEvent.entity_id == row.id,
            AuditEvent.action == QUEUED,
            AuditEvent.created_at > now - timedelta(seconds=DOUBLE_CLICK_SECONDS),
        )
        .first()
    )
    if recent is not None:
        raise cs.CallSheetConflict("This call sheet was just queued for sending. Give it a minute before sending it again.")

    audit.record(
        db, actor, row, QUEUED, None,
        {"revision": rev.number, "to": to_list, "copy_to_me": bool(copy_to_me), "sha256": rev.pdf_sha256},
    )
    base = {
        "call_sheet_id": str(row.id), "revision_number": rev.number, "company_id": str(row.company_id),
        "user_id": str(membership.user.id), "subject": subject, "body": body,
    }
    jobs = [{**base, "to": address, "is_copy": False} for address in to_list]
    if copy_to_me:
        jobs.append({**base, "to": membership.user.email, "is_copy": True})
    return jobs


def fetch_pdf(rev: CallSheetRevision) -> bytes:
    """The bytes stored at release, checked against their hash."""
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=rev.pdf_key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != rev.pdf_sha256:
        raise qe.StoredPdfMismatch(rev.pdf_key)
    return body


def log_subject(row: CallSheet, rev: CallSheetRevision) -> str:
    """What the instance-level mail log says the mail was: never the wording a person typed."""
    return f"Call sheet revision {rev.number}"


def after_accepted(db: Session, *, row: CallSheet, rev: CallSheetRevision, to: str, user_id) -> None:
    """The server took the message: the release log gets its "sent via email" line. No commit."""
    actor = audit.Actor(user_id=user_id, company_id=row.company_id)
    cs._event(
        db, row, "marked_sent", actor, revision_id=rev.id,
        payload={"via": "email", "recipients": to, "to": [to], "number": rev.number, "automatic": True},
    )
    audit.record(db, actor, row, "call_sheet.emailed", None, {"revision": rev.number, "to": [to], "sha256": rev.pdf_sha256})


def after_failed(db: Session, *, row: CallSheet, rev: CallSheetRevision, to: str, user_id, error: str, project_id) -> None:
    """Every attempt failed: audit, and tell the person who sent it. No commit."""
    audit.record(
        db, audit.Actor(user_id=user_id, company_id=row.company_id), row, FAILED, None,
        {"revision": rev.number, "to": [to], "error": error[:500]},
    )
    if user_id is None:
        return
    db.add(
        Notification(
            user_id=user_id,
            type=NotificationType.document,
            title=f"The call sheet email to {to} was not sent",
            body=(
                f"The mail server did not take revision {rev.number} of “{row.name}” for {to}: {error[:300]} "
                "Open the call sheet to try again, or download the PDF and send it yourself."
            ),
            link=f"/projects/{project_id}/call-sheets/{row.id}",
            read=False,
        )
    )
    db.flush()
