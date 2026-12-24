"""Approved call sheet revisions, and the automatic mails that follow (CL1, slice 4).

The rules, in the order a producer meets them:

* **Approval belongs to one released revision**, never to the live draft: what
  goes out is that revision's stored PDF, hash-checked. A revision that was
  released but not approved is never mailed by itself and never shown on a crew
  page. The revision rows are not touched (they are append-only); approval is a
  row of its own (`call_sheet_approvals`).
* **Who gets it by itself:** people who are booked on the sheet's strip, are
  printed on the sheet, hold a live link with *updates on* (a yes by link switches
  them on, and they are mailed only once a producer has booked them; for someone
  booked by phone a producer switches them on), and have an
  email address. Everyone else is *listed* in the approval window with the reason,
  never dropped silently.
* **Grace period.** `now` waits ten minutes before anything is queued, and a
  Stop inside it undoes the approval. `at` waits for a chosen time. `none` only
  approves: nothing is mailed, the page opens to the crew who said yes at once.
  After the mails are queued there is no stop (an email cannot be recalled).
* **Once.** A person is mailed a revision once: `UNIQUE (revision_id, link_id)`
  in `call_sheet_deliveries`. A second approval, a retry, a beat run on top of
  the delayed task, all find the row and skip it.
* **Late booking.** Someone who is booked (or has updates switched on) after a
  revision went out gets the latest published revision of each sheet that has them on it,
  once, right then.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..models.activity import Notification, NotificationType
from ..models.call_sheet import CallSheet, CallSheetRevision
from ..models.call_sheet_approval import CallSheetApproval, CallSheetDelivery
from ..models.company import Company
from ..models.crew import ASSIGNMENT_BOOKED, CrewAssignment
from ..models.crew_link import CrewLink
from ..models.party import Party
from ..models.project import Project
from . import audit, callsheet_service as cs, crew_link_email_service as link_mail, crew_link_service as links
from . import quote_email_service as qe

#: How long an approval waits before it mails ("Stop" works inside it) [Guessing, Q3].
GRACE = timedelta(minutes=10)
MAX_SUBJECT = qe.MAX_SUBJECT
MAX_BODY = qe.MAX_BODY

PENDING, LIVE, STOPPED = "pending", "live", "stopped"

_WORDS = {
    "en": {
        "subject": "Call sheet {name}, revision {n}",
        "body": (
            "Hi {first},\n\nthe call sheet “{name}” ({project}), revision {n}, is ready. It is attached as a PDF.\n\n"
            "{changes}Please let us know if anything does not fit.\n\nKind regards\n{sender}"
        ),
        "changes": "What changed since the last revision:\n{lines}\n\n",
        "footer": (
            "Your booking and this call sheet: {url}\n"
            "Press “Got it” there once you have read it. To stop emails about this job, use "
            "“Stop emails about this job” on the same page."
        ),
    },
    "de": {
        "subject": "Call Sheet {name}, Revision {n}",
        "body": (
            "Hallo {first},\n\ndas Call Sheet „{name}“ ({project}), Revision {n}, ist fertig. Es hängt als PDF an.\n\n"
            "{changes}Bitte melden Sie sich, falls etwas nicht passt.\n\nFreundliche Grüße\n{sender}"
        ),
        "changes": "Das hat sich seit der letzten Revision geändert:\n{lines}\n\n",
        "footer": (
            "Ihre Buchung und dieses Call Sheet: {url}\n"
            "Bitte bestätigen Sie dort mit „Verstanden“, dass Sie es gelesen haben. Um die E-Mails zu diesem Job "
            "abzubestellen, nutzen Sie „E-Mails zu diesem Job abbestellen“ auf derselben Seite."
        ),
    },
}


# ─── State ──────────────────────────────────────────────────────────────────


def state_of(approval: CallSheetApproval) -> str:
    if approval.stopped_at is not None:
        return STOPPED
    return LIVE if approval.queued_at is not None else PENDING


def live_approval(db: Session, rev: CallSheetRevision) -> Optional[CallSheetApproval]:
    """The approval of this revision that was not stopped, if any."""
    return (
        db.query(CallSheetApproval)
        .filter(
            CallSheetApproval.company_id == rev.company_id,
            CallSheetApproval.revision_id == rev.id,
            CallSheetApproval.stopped_at.is_(None),
        )
        .first()
    )


def approvals_by_revision(db: Session, row: CallSheet) -> dict[uuid.UUID, CallSheetApproval]:
    """Every revision of the sheet that has a not-stopped approval, newest approval winning."""
    out: dict[uuid.UUID, CallSheetApproval] = {}
    for approval in (
        db.query(CallSheetApproval)
        .filter(CallSheetApproval.company_id == row.company_id, CallSheetApproval.call_sheet_id == row.id, CallSheetApproval.stopped_at.is_(None))
        .order_by(CallSheetApproval.approved_at)
        .all()
    ):
        out[approval.revision_id] = approval
    return out


def published(db: Session, row: CallSheet) -> Optional[tuple[CallSheetRevision, CallSheetApproval]]:
    """The latest revision whose approval has taken effect: what a crew page may show."""
    rows = (
        db.query(CallSheetRevision, CallSheetApproval)
        .join(CallSheetApproval, CallSheetApproval.revision_id == CallSheetRevision.id)
        .filter(
            CallSheetRevision.company_id == row.company_id,
            CallSheetRevision.call_sheet_id == row.id,
            CallSheetApproval.stopped_at.is_(None),
            CallSheetApproval.queued_at.isnot(None),
        )
        .order_by(CallSheetRevision.number.desc())
        .first()
    )
    return (rows[0], rows[1]) if rows else None


# ─── Who gets it ────────────────────────────────────────────────────────────


@dataclass
class Recipients:
    #: People who will be mailed: dicts of assignment, link, name, role, address.
    to: list[dict] = field(default_factory=list)
    #: On the sheet and wanting updates, but with no email address on the contact.
    no_email: list[dict] = field(default_factory=list)
    #: On the sheet, booked, but not getting automatic mail, with the reason.
    no_updates: list[dict] = field(default_factory=list)


def recipients(db: Session, row: CallSheet, *, now: Optional[datetime] = None) -> Recipients:
    """Everyone printed on the sheet, sorted into: mailed, no address, no updates."""
    now = now or datetime.now(timezone.utc)
    ctx = cs._context(db, row)
    on_sheet = {p.party_id: p for p in ctx.people if p.status == ASSIGNMENT_BOOKED}
    out = Recipients()
    if not on_sheet:
        return out
    assignments = (
        db.query(CrewAssignment)
        .filter(
            CrewAssignment.company_id == row.company_id,
            CrewAssignment.project_id == row.project_id,
            CrewAssignment.block_id == row.block_id,
            CrewAssignment.status == ASSIGNMENT_BOOKED,
            CrewAssignment.party_id.in_(list(on_sheet)),
        )
        .all()
    )
    live = {
        l.assignment_id: l
        for l in db.query(CrewLink).filter(
            CrewLink.company_id == row.company_id,
            CrewLink.assignment_id.in_([a.id for a in assignments] or [uuid.uuid4()]),
            CrewLink.revoked_at.is_(None),
        )
    }
    parties = {p.id: p for p in db.query(Party).filter(Party.company_id == row.company_id, Party.id.in_(list(on_sheet)))}
    for assignment in sorted(assignments, key=lambda a: on_sheet[a.party_id].name.casefold()):
        person = on_sheet[assignment.party_id]
        entry = {
            "assignment_id": assignment.id, "party_id": assignment.party_id, "name": person.name,
            "role_name": person.role_name, "address": None, "link_id": None, "reason": None,
        }
        link = live.get(assignment.id)
        if link is None:
            entry["reason"] = "no_link"
            out.no_updates.append(entry)
        elif not link.updates_on:
            entry["link_id"] = link.id
            entry["reason"] = "updates_off"
            out.no_updates.append(entry)
        elif now > link.expires_at:
            entry["link_id"] = link.id
            entry["reason"] = "expired"
            out.no_updates.append(entry)
        else:
            entry["link_id"] = link.id
            addresses = link_mail.suggestions(db, parties[assignment.party_id])
            if addresses:
                entry["address"] = addresses[0]["address"]
                out.to.append(entry)
            else:
                out.no_email.append(entry)
    return out


# ─── The window ─────────────────────────────────────────────────────────────


def compose(db: Session, membership, row: CallSheet, rev: CallSheetRevision) -> dict:
    """What the approval window shows. Reads only."""
    cs._editable(row)
    language = "de" if cs.language_of(row.language) == "de" else "en"
    words = _WORDS[language]
    lines = "\n".join(f"- {c}" for c in (rev.changes or []))
    project = db.get(Project, row.project_id)
    values = {
        "name": row.name, "n": rev.number, "project": project.name if project else "", "first": "{first}",
        "sender": qe.sender_name(membership.user),
        "changes": words["changes"].format(lines=lines) if lines else "",
    }
    who = recipients(db, row)
    existing = live_approval(db, rev)
    return {
        "recipients": who,
        "subject": words["subject"].format(**values),
        "body": words["body"].format(**values),
        "language": language,
        "grace_minutes": int(GRACE.total_seconds() // 60),
        "changes": list(rev.changes or []),
        "existing": existing,
        "attachment_name": f"{row.name} - revision {rev.number}.pdf".replace("/", "-"),
        "attachment_bytes": rev.pdf_bytes,
    }


# ─── Approving and stopping ─────────────────────────────────────────────────


def _validate_text(subject: str, body: str) -> tuple[str, str]:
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
    return subject, body


def approve(
    db: Session,
    membership,
    row: CallSheet,
    rev: CallSheetRevision,
    *,
    mode: str,
    send_at: Optional[datetime],
    subject: str,
    body: str,
    actor: audit.Actor,
    now: Optional[datetime] = None,
) -> CallSheetApproval:
    """Approve one released revision. No commit; the caller commits, then schedules the run."""
    now = now or datetime.now(timezone.utc)
    cs._editable(row)
    if mode not in ("now", "at", "none"):
        raise cs.CallSheetError("Choose how this revision goes out: now, at a time, or approve only.")
    if db.query(CallSheet).filter(CallSheet.id == row.id, CallSheet.company_id == row.company_id).with_for_update().first() is None:
        raise LookupError("sheet")
    if live_approval(db, rev) is not None:
        raise cs.CallSheetConflict(f"Revision {rev.number} is already approved.")
    newer = published(db, row)
    if newer is not None and newer[0].number > rev.number:
        raise cs.CallSheetConflict(
            f"Revision {newer[0].number} is already approved and went out, so revision {rev.number} cannot be approved any more."
        )
    due = None
    if mode == "now":
        due = now + GRACE
    elif mode == "at":
        if send_at is None:
            raise cs.CallSheetError("Choose the date and time to send it at.")
        if send_at.tzinfo is None:
            raise cs.CallSheetError("The send time must include its time zone. Pick it again.")
        if send_at <= now + timedelta(minutes=1):
            raise cs.CallSheetError("The send time must be in the future. Pick a later time, or choose Send now.")
        due = send_at
    if mode == "none":
        subject, body = (subject or "").strip(), (body or "").strip()
    else:
        subject, body = _validate_text(subject, body)
    approval = CallSheetApproval(
        company_id=row.company_id, call_sheet_id=row.id, revision_id=rev.id, approved_by=actor.user_id,
        approved_at=now, send_mode=mode, due_at=due, subject=subject, body=body,
        queued_at=now if mode == "none" else None,
    )
    db.add(approval)
    db.flush()
    cs._event(
        db, row, "approved", actor, revision_id=rev.id,
        payload={"number": rev.number, "mode": mode, "due_at": due.isoformat() if due else None, "approval_id": str(approval.id)},
    )
    audit.record(
        db, actor, row, "call_sheet.approved", None,
        {"revision": rev.number, "mode": mode, "due_at": due.isoformat() if due else None, "sha256": rev.pdf_sha256},
    )
    return approval


def stop(
    db: Session, row: CallSheet, rev: CallSheetRevision, *, actor: audit.Actor, now: Optional[datetime] = None
) -> CallSheetApproval:
    """Take the approval back while nothing has gone out. No commit."""
    now = now or datetime.now(timezone.utc)
    locked = (
        db.query(CallSheetApproval)
        .filter(
            CallSheetApproval.company_id == row.company_id,
            CallSheetApproval.revision_id == rev.id,
            CallSheetApproval.stopped_at.is_(None),
        )
        .with_for_update()
        .first()
    )
    if locked is None:
        raise cs.CallSheetConflict(f"Revision {rev.number} is not approved, so there is nothing to stop.")
    if locked.queued_at is not None:
        raise cs.CallSheetConflict(
            f"Revision {rev.number} has already gone out, so it cannot be stopped. "
            "Release a corrected revision and approve that."
        )
    locked.stopped_at = now
    locked.stopped_by = actor.user_id
    db.flush()
    cs._event(db, row, "approval_stopped", actor, revision_id=rev.id, payload={"number": rev.number, "approval_id": str(locked.id)})
    audit.record(db, actor, row, "call_sheet.approval_stopped", None, {"revision": rev.number})
    return locked


# ─── Running an approval (the worker) ───────────────────────────────────────


def _delivery(db: Session, approval: CallSheetApproval, rev: CallSheetRevision, entry: dict) -> Optional[CallSheetDelivery]:
    """A queued delivery for this person and revision, or None when they were mailed already."""
    exists = (
        db.query(CallSheetDelivery.id)
        .filter(CallSheetDelivery.revision_id == rev.id, CallSheetDelivery.link_id == entry["link_id"])
        .first()
    )
    if exists is not None:
        return None
    row = CallSheetDelivery(
        company_id=approval.company_id, approval_id=approval.id, revision_id=rev.id, link_id=entry["link_id"],
        address=entry["address"], state="queued",
    )
    db.add(row)
    db.flush()
    return row


def run(db: Session, approval_id: uuid.UUID, *, now: Optional[datetime] = None) -> list[tuple[uuid.UUID, str]]:
    """Take an approval that is due into effect and return the deliveries to mail. Commits.

    Safe to call any number of times, from the delayed task and from the beat
    net: the row is locked, a stopped or taken-effect approval returns nothing,
    and a person who already has a delivery is skipped."""
    now = now or datetime.now(timezone.utc)
    approval = (
        db.query(CallSheetApproval).filter(CallSheetApproval.id == approval_id).with_for_update().first()
    )
    if approval is None or approval.stopped_at is not None or approval.queued_at is not None:
        db.rollback()
        return []
    if approval.due_at is not None and approval.due_at > now:
        db.rollback()
        return []
    row = db.get(CallSheet, approval.call_sheet_id)
    rev = db.get(CallSheetRevision, approval.revision_id)
    approval.queued_at = now
    ids: list[tuple[uuid.UUID, str]] = []
    if approval.send_mode != "none" and row is not None and rev is not None:
        for entry in recipients(db, row, now=now).to:
            delivery = _delivery(db, approval, rev, entry)
            if delivery is not None:
                ids.append((delivery.id, delivery.address))
        audit.record(
            db, audit.Actor(user_id=approval.approved_by, company_id=approval.company_id), row, "call_sheet.approval_sent", None,
            {"revision": rev.number, "queued": len(ids)},
        )
    db.commit()
    return ids


def due_approvals(db: Session, *, now: Optional[datetime] = None) -> list[uuid.UUID]:
    """Approvals whose time has come and that nothing has run yet (the beat net)."""
    now = now or datetime.now(timezone.utc)
    return [
        r.id
        for r in db.query(CallSheetApproval.id)
        .filter(
            CallSheetApproval.queued_at.is_(None),
            CallSheetApproval.stopped_at.is_(None),
            CallSheetApproval.due_at.isnot(None),
            CallSheetApproval.due_at <= now,
        )
        .all()
    ]


def catch_up_booked(db: Session, assignment_rows: list[CrewAssignment]) -> list[tuple[uuid.UUID, str]]:
    """A producer has just booked these people: `catch_up` for those who hold a
    link with updates on. No commit."""
    ids: list[tuple[uuid.UUID, str]] = []
    for assignment in assignment_rows:
        link = links.live_link(db, assignment)
        if link is not None:
            ids.extend(catch_up(db, link))
    return ids


def catch_up(db: Session, link: CrewLink, *, now: Optional[datetime] = None) -> list[tuple[uuid.UUID, str]]:
    """A person has just been booked, or switched updates on: queue the latest published revision
    of each sheet of their strip that has them on it, unless they were mailed it. No commit."""
    now = now or datetime.now(timezone.utc)
    if not link.updates_on or link.revoked_at is not None or now > link.expires_at:
        return []
    assignment = db.get(CrewAssignment, link.assignment_id)
    if assignment is None or assignment.status != ASSIGNMENT_BOOKED:
        return []
    party = db.get(Party, assignment.party_id)
    addresses = link_mail.suggestions(db, party)
    if not addresses:
        return []
    ids: list[tuple[uuid.UUID, str]] = []
    sheets = (
        db.query(CallSheet)
        .filter(
            CallSheet.company_id == link.company_id, CallSheet.project_id == assignment.project_id,
            CallSheet.block_id == assignment.block_id, CallSheet.is_active.is_(True),
        )
        .all()
    )
    for sheet_row in sheets:
        found = published(db, sheet_row)
        if found is None:
            continue
        rev, approval = found
        if approval.send_mode == "none":
            continue  # approved only: the producer sends it himself
        who = recipients(db, sheet_row, now=now)
        mine = next((e for e in who.to if e["link_id"] == link.id), None)
        if mine is None:
            continue
        delivery = _delivery(db, approval, rev, mine)
        if delivery is not None:
            ids.append((delivery.id, delivery.address))
    return ids


# ─── One person's mail ──────────────────────────────────────────────────────


@dataclass
class Message:
    to: str
    subject: str
    body: str
    attachment_name: str
    row: CallSheet
    rev: CallSheetRevision
    approval: CallSheetApproval
    delivery: CallSheetDelivery
    #: The person's own page, and who they are, for a designed mail.
    link: str = ""
    person: Optional[Party] = None


def message_for(db: Session, delivery: CallSheetDelivery) -> Optional[Message]:
    """The mail for one delivery: the approval's wording with the person's own name and link. None when the
    approval was stopped or the link replaced in the meantime (nothing is sent then)."""
    approval = db.get(CallSheetApproval, delivery.approval_id)
    rev = db.get(CallSheetRevision, delivery.revision_id)
    link = db.get(CrewLink, delivery.link_id)
    if approval is None or rev is None or link is None or approval.stopped_at is not None or link.revoked_at is not None:
        return None
    row = db.get(CallSheet, rev.call_sheet_id)
    token = links.token_of(link)
    assignment = db.get(CrewAssignment, link.assignment_id)
    if row is None or token is None or assignment is None:
        return None
    party = db.get(Party, assignment.party_id)
    # The footer is in the language of the wording above it (the sheet's), so one mail is never half and half.
    language = "de" if cs.language_of(row.language) == "de" else "en"
    footer = _WORDS[language]["footer"].format(url=links.address(token))
    body = approval.body.replace("{first}", party.first_name or party.name).rstrip() + "\n\n" + footer
    return Message(
        to=delivery.address, subject=approval.subject, body=body,
        attachment_name=f"{row.name} - revision {rev.number}.pdf".replace("/", "-"),
        row=row, rev=rev, approval=approval, delivery=delivery,
        link=links.address(token), person=party,
    )


def after_accepted(db: Session, delivery: CallSheetDelivery, message: Message) -> None:
    """The server took the message. No commit."""
    delivery.state = "sent"
    delivery.error = None
    actor = audit.Actor(user_id=message.approval.approved_by, company_id=message.row.company_id)
    cs._event(
        db, message.row, "marked_sent", actor, revision_id=message.rev.id,
        payload={
            "via": "email", "recipients": delivery.address, "to": [delivery.address], "number": message.rev.number,
            "automatic": True, "approval_id": str(message.approval.id),
        },
    )
    audit.record(
        db, actor, message.row, "call_sheet.emailed", None,
        {"revision": message.rev.number, "to": [delivery.address], "sha256": message.rev.pdf_sha256, "automatic": True},
    )


def after_failed(db: Session, delivery: CallSheetDelivery, message: Optional[Message], error: str) -> None:
    """Every attempt failed: the delivery says so and the approver is told. No commit."""
    delivery.state = "failed"
    delivery.error = error[:500]
    approval = message.approval if message else db.get(CallSheetApproval, delivery.approval_id)
    row = message.row if message else db.get(CallSheet, approval.call_sheet_id)
    rev = message.rev if message else db.get(CallSheetRevision, delivery.revision_id)
    audit.record(
        db, audit.Actor(user_id=approval.approved_by, company_id=row.company_id), row, "call_sheet.email_failed", None,
        {"revision": rev.number, "to": [delivery.address], "error": error[:500], "automatic": True},
    )
    if approval.approved_by is None:
        return
    db.add(
        Notification(
            user_id=approval.approved_by,
            type=NotificationType.crew,
            title=f"The call sheet email to {delivery.address} was not sent",
            body=(
                f"The mail server did not take revision {rev.number} of “{row.name}” for {delivery.address}: {error[:300]} "
                "Open the call sheet to send it by hand, or copy the person's link from the crew tab."
            ),
            link=f"/projects/{row.project_id}/call-sheets/{row.id}",
            read=False,
        )
    )
    db.flush()


# ─── The crew page ──────────────────────────────────────────────────────────


@dataclass
class SheetOnPage:
    sheet_id: uuid.UUID
    name: str
    revision: int
    released_at: datetime
    approved_at: datetime
    acknowledged: bool


def _on_sheet(assignment: CrewAssignment, sheet_row: CallSheet, day_dates: set[str]) -> bool:
    return assignment.status == ASSIGNMENT_BOOKED and bool(day_dates & set(sheet_row.days or []))


def _assignment_dates(db: Session, assignment: CrewAssignment) -> set[str]:
    from ..models.crew import CrewAssignmentDay

    return {
        d.date.isoformat()
        for d in db.query(CrewAssignmentDay).filter(
            CrewAssignmentDay.company_id == assignment.company_id,
            CrewAssignmentDay.assignment_id == assignment.id,
            CrewAssignmentDay.is_active.is_(True),
        )
    }


def acknowledged_pairs(db: Session, link: CrewLink) -> set[tuple[str, int]]:
    """`(sheet id, revision)` the person pressed "Got it" for."""
    out: set[tuple[str, int]] = set()
    for event in links.events(db, link):
        if event.kind == "acknowledged":
            payload = event.payload or {}
            if payload.get("call_sheet_id") is not None and payload.get("revision") is not None:
                out.add((str(payload["call_sheet_id"]), int(payload["revision"])))
    return out


def sheets_on_page(db: Session, link: CrewLink, assignment: CrewAssignment) -> list[SheetOnPage]:
    """The latest APPROVED (taken into effect) revision of each sheet that has this person on it.
    A released revision nobody approved is never in this list. Reads only."""
    if assignment.status != ASSIGNMENT_BOOKED:
        return []
    dates = _assignment_dates(db, assignment)
    seen = acknowledged_pairs(db, link)
    out: list[SheetOnPage] = []
    for sheet_row in (
        db.query(CallSheet)
        .filter(
            CallSheet.company_id == link.company_id, CallSheet.project_id == assignment.project_id,
            CallSheet.block_id == assignment.block_id, CallSheet.is_active.is_(True),
        )
        .order_by(CallSheet.created_at)
        .all()
    ):
        if not _on_sheet(assignment, sheet_row, dates):
            continue
        found = published(db, sheet_row)
        if found is None:
            continue
        rev, approval = found
        out.append(
            SheetOnPage(
                sheet_id=sheet_row.id, name=sheet_row.name, revision=rev.number, released_at=rev.released_at,
                approved_at=approval.approved_at, acknowledged=(str(sheet_row.id), rev.number) in seen,
            )
        )
    return out


def sheet_pdf(db: Session, link: CrewLink, assignment: CrewAssignment, sheet_id: uuid.UUID, number: int) -> tuple[bytes, str]:
    """The PDF behind the link: only the latest approved revision of a sheet that has this person on it,
    only once they said yes. Raises `LookupError` for anything else (a 404, the same as a wrong address)."""
    shown = next((s for s in sheets_on_page(db, link, assignment) if s.sheet_id == sheet_id and s.revision == number), None)
    if shown is None:
        raise LookupError("sheet")
    row = db.get(CallSheet, sheet_id)
    rev = cs.revision(db, row, number)
    if rev is None:
        raise LookupError("revision")
    return link_pdf_bytes(rev), f"{row.name} - revision {rev.number}.pdf".replace("/", "-")


def link_pdf_bytes(rev: CallSheetRevision) -> bytes:
    from . import callsheet_email_service as ce

    return ce.fetch_pdf(rev)


def acknowledge(db: Session, link: CrewLink, assignment: CrewAssignment, sheet_id: uuid.UUID, number: int) -> None:
    """"Got it" for the latest approved revision. Once per revision; no commit."""
    shown = next((s for s in sheets_on_page(db, link, assignment) if s.sheet_id == sheet_id and s.revision == number), None)
    if shown is None:
        raise links.Unavailable("This call sheet revision is no longer the current one. Reload the page to see the latest.")
    if shown.acknowledged:
        return
    links.record_event(db, link, "acknowledged", payload={"call_sheet_id": str(sheet_id), "revision": number})


# ─── The producer's chips ───────────────────────────────────────────────────


def decorate_chips(db: Session, company_id: uuid.UUID, project_id: uuid.UUID, chips: list[dict]) -> list[dict]:
    """Add to each person's chip: the latest approved call sheet revision with them on it, and
    whether they pressed "Got it" for it. A handful of queries for the whole project. Reads only."""
    from ..models.crew import CrewAssignmentDay
    from ..models.crew_link import CrewLinkEvent

    sheets = (
        db.query(CallSheet)
        .filter(CallSheet.company_id == company_id, CallSheet.project_id == project_id, CallSheet.is_active.is_(True))
        .all()
    )
    latest: dict[uuid.UUID, int] = {}
    for sheet_row in sheets:
        found = published(db, sheet_row)
        if found is not None:
            latest[sheet_row.id] = found[0].number
    if not latest:
        return chips
    ids = [c["assignment_id"] for c in chips if c["status"] == ASSIGNMENT_BOOKED]
    assignments = {a.id: a for a in db.query(CrewAssignment).filter(CrewAssignment.company_id == company_id, CrewAssignment.id.in_(ids or [uuid.uuid4()]))}
    dates: dict[uuid.UUID, set[str]] = {}
    for day in db.query(CrewAssignmentDay).filter(
        CrewAssignmentDay.company_id == company_id, CrewAssignmentDay.assignment_id.in_(ids or [uuid.uuid4()]),
        CrewAssignmentDay.is_active.is_(True),
    ):
        dates.setdefault(day.assignment_id, set()).add(day.date.isoformat())
    link_ids = {
        l.assignment_id: l.id
        for l in db.query(CrewLink).filter(CrewLink.company_id == company_id, CrewLink.assignment_id.in_(ids or [uuid.uuid4()]), CrewLink.revoked_at.is_(None))
    }
    seen: dict[uuid.UUID, set[tuple[str, int]]] = {}
    if link_ids:
        for event in db.query(CrewLinkEvent).filter(
            CrewLinkEvent.company_id == company_id, CrewLinkEvent.link_id.in_(list(link_ids.values())), CrewLinkEvent.kind == "acknowledged"
        ):
            payload = event.payload or {}
            if payload.get("call_sheet_id") is not None and payload.get("revision") is not None:
                seen.setdefault(event.link_id, set()).add((str(payload["call_sheet_id"]), int(payload["revision"])))
    for chip in chips:
        assignment = assignments.get(chip["assignment_id"])
        if assignment is None:
            continue
        mine = [
            (sheet_row, latest[sheet_row.id])
            for sheet_row in sheets
            if sheet_row.id in latest and sheet_row.block_id == assignment.block_id
            and _on_sheet(assignment, sheet_row, dates.get(assignment.id, set()))
        ]
        if not mine:
            continue
        chip["call_sheet_revision"] = max(n for _, n in mine)
        got = seen.get(link_ids.get(assignment.id), set())
        chip["call_sheet_acknowledged"] = all((str(s.id), n) in got for s, n in mine)
    return chips
