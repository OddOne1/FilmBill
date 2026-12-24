"""The words around a crew confirm link: the email, and the message a producer copies (CL1).

* **One message per person**, to the addresses on their contact (the producer
  may add or remove addresses in the review window). Nobody sees who else was
  asked.
* **The link stays in the text.** A message without the address cannot be
  answered, so `queue` refuses one that lost it.
* **Accepted is not delivered** (D246): the "asked by email" entry is written
  when the mail server took the message (`record_sent`), not when it was queued.
* Wording is built in, German or English by the person's language, and is
  editable in the window [Guessing: not yet under Document texts]. German uses
  the formal Sie, the app's default.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..models.audit import AuditEvent
from ..models.crew import ASSIGNMENT_BOOKED, CrewAssignment
from ..models.crew_link import CrewLink
from ..models.party import Party, PartyContactPoint
from ..billing.documents.quote import labels as L
from ..billing.documents.salutation import greeting
from . import audit, crew_link_service as links

MAX_RECIPIENTS = 5
MAX_SUBJECT = 200
MAX_BODY = 5000
DOUBLE_CLICK_SECONDS = 30
QUEUED = "crew_link.email_queued"

#: The messages a producer sends: two ask for an answer (the link must stay in
#: the text), two tell the outcome.
KINDS = ("ask", "remind", "booked", "filled")
ASKING = ("ask", "remind")

_EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")

_WEEKDAYS = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "de": ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
}

_WORDS = {
    "en": {
        "ask_subject": "Are you free? {project}, {strip}",
        "remind_subject": "Reminder: are you free? {project}, {strip}",
        "ask_body": (
            "Hi {first},\n\ncan you work on {project} ({strip}){as_role}?\n\n{days}\n{place}"
            "Please answer here, it takes one tap:\n{link}\n\n"
            "Saying yes tells us you are available. It does not book you yet: we will let you know. "
            "If you are booked, we email you the call sheets for this job. You can stop that on the same page.\n\n"
            "Thank you\n{sender}"
        ),
        "remind_body": (
            "Hi {first},\n\na quick reminder: we still need your answer for {project} ({strip}){as_role}.\n\n{days}\n{place}"
            "Please answer here, it takes one tap:\n{link}\n\nThank you\n{sender}"
        ),
        "booked_subject": "You are booked: {project}, {strip}",
        "booked_body": (
            "Hi {first},\n\nyou are booked for {project} ({strip}){as_role}.\n\n{days}\n{place}"
            "Your booking is here:\n{link}\n\n{sheets}Thank you\n{sender}"
        ),
        "filled_subject": "Not this time: {project}, {strip}",
        "filled_body": (
            "Hi {first},\n\nthank you for your time. We will not need you for {project} ({strip}) this time.\n\n"
            "We hope to work with you another time.\n\nKind regards\n{sender}"
        ),
        "sheets": "We will email you the call sheets.\n\n",
        "as_role": " as {role}",
        "place": "Place: {place}\n\n",
        "copy": "Hi {first}, are you free for {project}, {strip}{as_role}? {dates}. Yes or no here: {link}",
    },
    "de": {
        "ask_subject": "Sind Sie frei? {project}, {strip}",
        "remind_subject": "Erinnerung: Sind Sie frei? {project}, {strip}",
        "ask_body": (
            "Hallo {first},\n\nkönnen Sie bei {project} ({strip}){as_role} dabei sein?\n\n{days}\n{place}"
            "Bitte antworten Sie hier, es dauert einen Klick:\n{link}\n\n"
            "Mit Ja sagen Sie uns, dass Sie Zeit haben. Damit sind Sie noch nicht gebucht: Wir melden uns bei Ihnen. "
            "Wenn Sie gebucht werden, schicken wir Ihnen die Call Sheets zu diesem Job per E-Mail. "
            "Das können Sie auf derselben Seite wieder abstellen.\n\n"
            "Danke\n{sender}"
        ),
        "remind_body": (
            "Hallo {first},\n\nkurze Erinnerung: Wir brauchen noch Ihre Antwort für {project} ({strip}){as_role}.\n\n{days}\n{place}"
            "Bitte antworten Sie hier, es dauert einen Klick:\n{link}\n\nDanke\n{sender}"
        ),
        "booked_subject": "Sie sind gebucht: {project}, {strip}",
        "booked_body": (
            "Hallo {first},\n\nSie sind für {project} ({strip}){as_role} gebucht.\n\n{days}\n{place}"
            "Ihre Buchung finden Sie hier:\n{link}\n\n{sheets}Danke\n{sender}"
        ),
        "filled_subject": "Diesmal nicht: {project}, {strip}",
        "filled_body": (
            "Hallo {first},\n\ndanke für Ihre Zeit. Für {project} ({strip}) brauchen wir Sie diesmal nicht.\n\n"
            "Wir hoffen, ein anderes Mal mit Ihnen zu arbeiten.\n\nFreundliche Grüße\n{sender}"
        ),
        "sheets": "Die Call Sheets schicken wir Ihnen per E-Mail.\n\n",
        "as_role": " als {role}",
        "place": "Ort: {place}\n\n",
        "copy": "Hallo {first}, sind Sie frei für {project}, {strip}{as_role}? {dates}. Ja oder nein hier: {link}",
    },
}


def _day_line(day: links.TermsDay, language: str) -> str:
    weekday = _WEEKDAYS[language][day.date.weekday()]
    text = f"{weekday} {day.date:%d.%m.%Y}" if language == "de" else f"{weekday} {day.date.day} {day.date:%b %Y}"
    if day.call_time and day.wrap_time:
        text += f"  {day.call_time:%H:%M}–{day.wrap_time:%H:%M}"
    elif day.call_time:
        text += f"  {day.call_time:%H:%M}"
    return text


def _short_dates(days: list[links.TermsDay], language: str) -> str:
    if not days:
        return ""
    first, last = days[0].date, days[-1].date
    if first == last:
        return _day_line(links.TermsDay(first, None, None, None, ""), language)
    if language == "de":
        return f"{first:%d.%m.}–{last:%d.%m.%Y}"
    return f"{first.day} {first:%b} – {last.day} {last:%b %Y}"


def _values(terms: links.Terms, url: str, sender: str, language: str) -> dict:
    words = _WORDS[language]
    first_place = terms.location
    return {
        "first": terms.person_name,
        "project": terms.project_name,
        "strip": terms.strip_name,
        "as_role": words["as_role"].format(role=terms.role_name) if terms.role_name else "",
        "days": "\n".join(_day_line(d, language) for d in terms.days) + "\n" if terms.days else "",
        "place": words["place"].format(place=first_place) if first_place else "",
        "link": url,
        "sender": sender,
        "dates": _short_dates(terms.days, language),
    }


def sender_name(user) -> str:
    return " ".join(p for p in (user.first_name, user.last_name) if p) or user.email


def mail_facts(terms: links.Terms, kind: str) -> dict:
    """The summary box of a designed crew mail: the job, and unless the person
    is not needed, when and where."""
    lang = terms.language
    rows = [(L.label("mail_job", lang), terms.strip_name)]
    if terms.role_name:
        rows.append((L.label("mail_role", lang), terms.role_name))
    if kind != "filled":
        if terms.days:
            rows.append((L.label("mail_dates", lang), _short_dates(terms.days, lang)))
        if terms.location:
            rows.append((L.label("mail_place", lang), terms.location))
    return {"title": terms.project_name, "rows": rows}


def mail_values(person: dict, project_name: str, language: str) -> dict:
    """The words a free text block of a designed crew mail may use in braces."""
    return {
        "salutation": greeting(person, language),
        "first_name": person.get("first_name") or "",
        "last_name": person.get("last_name") or "",
        "project_name": project_name,
    }


def person_of(party: Party) -> dict:
    return {
        "salutation": party.salutation, "title": party.title, "name": party.name,
        "first_name": party.first_name, "last_name": party.last_name,
    }


def sample_mail(invented: dict, language: str, sender: str) -> dict:
    """An invented "are you free?" mail for the email designer."""
    day = date.fromisoformat(str(invented["document_date"])[:10]) + timedelta(days=14)
    person = {"name": "Alex Muster", "first_name": "Alex", "last_name": "Muster"}
    place = "Studio 1, 1070 Wien"
    terms = links.Terms(
        project_name=invented["project"], strip_name="Wien" if language == "de" else "Vienna",
        role_name="Oberbeleuchtung" if language == "de" else "Gaffer",
        days=[links.TermsDay(day + timedelta(days=i), time(8), time(18), place, "shoot") for i in range(2)],
        location=place, company_name="", company_phone=None, contact_name=None,
        person_name=person["first_name"], language=language,
    )
    url = links.address("example")
    values = _values(terms, url, sender, language)
    return {
        "subject": _WORDS[language]["ask_subject"].format(**values),
        "message": _WORDS[language]["ask_body"].format(**values),
        "summary": mail_facts(terms, "ask"),
        "link": url,
        "values": mail_values(person, terms.project_name, language),
    }


def copy_message(terms: links.Terms, url: str) -> str:
    """The sentence a producer pastes into a messenger of their own."""
    values = _values(terms, url, "", terms.language)
    return _WORDS[terms.language]["copy"].format(**values)


def suggestions(db: Session, party: Party) -> list[dict]:
    """The person's email addresses, the primary one first."""
    rows = (
        db.query(PartyContactPoint)
        .filter(
            PartyContactPoint.company_id == party.company_id,
            PartyContactPoint.party_id == party.id,
            PartyContactPoint.kind == "email",
        )
        .order_by(PartyContactPoint.is_primary.desc(), PartyContactPoint.created_at)
        .all()
    )
    seen: set[str] = set()
    out = []
    for row in rows:
        address = row.value.strip()
        if address and address.lower() not in seen:
            seen.add(address.lower())
            out.append({"address": address, "label": row.label or party.name})
    return out


def check_kind(db: Session, assignment: CrewAssignment, kind: str) -> None:
    """"You're booked" only for a booked person; "not this time" only for someone who is not booked
    and did not say no themselves."""
    if kind not in ("booked", "filled"):
        return
    name = db.get(Party, assignment.party_id).name
    if kind == "booked":
        if assignment.status != ASSIGNMENT_BOOKED:
            raise links.LinkError(f"{name} is not booked, so there is nothing to confirm. Book them first.")
        return
    if assignment.status == ASSIGNMENT_BOOKED:
        raise links.LinkError(f"{name} is booked. Change the booking first, then tell them.")
    latest = links.latest_answer(db, assignment)
    if latest is not None and latest.kind == "answered_no":
        raise links.LinkError(f"{name} said no, so there is nothing to tell them.")


def compose(
    db: Session, membership, assignment: CrewAssignment, link: CrewLink, token: str, *, kind: str = "ask"
) -> dict:
    """What the review window shows. Reads only."""
    check_kind(db, assignment, kind)
    terms = links.terms_for(db, assignment, creator=membership.user)
    party = db.get(Party, assignment.party_id)
    url = links.address(token)
    values = _values(terms, url, sender_name(membership.user), terms.language)
    words = _WORDS[terms.language]
    values["sheets"] = words["sheets"] if link.updates_on else ""
    prefix = kind if kind in KINDS else "ask"
    people = suggestions(db, party)
    warnings = []
    if not people:
        warnings.append(
            f"{party.name} has no email address on file. Type one below, add it on the contact, or copy the link and send it yourself."
        )
    if not terms.days and kind != "filled":
        warnings.append("This person has no days on the strip yet, so the message lists none. Add their days first.")
    return {
        "to": [p["address"] for p in people[:1]],
        "suggestions": people,
        "subject": words[f"{prefix}_subject"].format(**values),
        "body": words[f"{prefix}_body"].format(**values),
        "link": url,
        "language": terms.language,
        "warnings": warnings,
    }


def clean_addresses(raw: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        for part in re.split(r"[,;\s]+", item or ""):
            part = part.strip()
            if not part:
                continue
            if not _EMAIL.match(part):
                raise links.LinkError(f"“{part}” is not an email address. Fix it or remove it from To.")
            if part.lower() not in seen:
                seen.add(part.lower())
                out.append(part)
    return out


def queue(
    db: Session,
    membership,
    assignment: CrewAssignment,
    link: CrewLink,
    token: str,
    *,
    to: list[str],
    subject: str,
    body: str,
    kind: str,
    actor: audit.Actor,
    now: Optional[datetime] = None,
) -> list[dict]:
    """Check, audit, and return one job per address. No commit, no send: the
    caller commits and THEN hands the jobs to the worker."""
    now = now or datetime.now(timezone.utc)
    check_kind(db, assignment, kind)
    to_list = clean_addresses(to)
    if not to_list:
        raise links.LinkError("This email has no recipient. Add at least one address to To.")
    if len(to_list) > MAX_RECIPIENTS:
        raise links.LinkError(f"A confirm link goes to at most {MAX_RECIPIENTS} addresses of one person. Remove some.")
    subject = (subject or "").strip()
    body = (body or "").strip()
    if not subject:
        raise links.LinkError("This email has no subject. Add a short subject line.")
    if "\r" in subject or "\n" in subject:
        raise links.LinkError("The subject must be one line. Remove the line break.")
    if len(subject) > MAX_SUBJECT:
        raise links.LinkError(f"The subject is longer than {MAX_SUBJECT} characters. Shorten it.")
    if not body:
        raise links.LinkError("This email has no text. Write a short message.")
    if len(body) > MAX_BODY:
        raise links.LinkError(f"The message is longer than {MAX_BODY} characters. Shorten it.")
    if kind in ASKING and links.address(token) not in body:
        raise links.LinkError("The message has lost the link, so the person could not answer. Put the link back into the text.")
    recent = (
        db.query(AuditEvent.id)
        .filter(
            AuditEvent.entity_type == "crew_links",
            AuditEvent.entity_id == link.id,
            AuditEvent.action == QUEUED,
            AuditEvent.created_at > now - timedelta(seconds=DOUBLE_CLICK_SECONDS),
        )
        .first()
    )
    if recent is not None:
        raise links.LinkError("This person was just asked. Give it a minute before sending again.")
    audit.record(db, actor, link, QUEUED, None, {"kind": kind, "to": to_list}, entity_type="crew_links")
    base = {
        "link_id": str(link.id),
        "company_id": str(link.company_id),
        "user_id": str(membership.user.id),
        "subject": subject,
        "body": body,
        "kind": kind,
    }
    return [{**base, "to": address} for address in to_list]


def after_accepted(db: Session, *, link: CrewLink, assignment: CrewAssignment, to: str, user_id, kind: str) -> None:
    """The server took the message: the link's history gets its line. No commit."""
    terms = links.terms_for(db, assignment)
    recorded = {"remind": "reminded", "booked": "told_booked", "filled": "told_filled"}.get(kind, "sent_email")
    links.record_event(
        db, link, recorded, actor=user_id, terms_hash=terms.hash,
        payload={"to": to},
    )


def after_failed(db: Session, *, link: CrewLink, assignment: CrewAssignment, to: str, user_id, error: str) -> None:
    """Every attempt failed: audit, and tell the person who sent it. No commit."""
    from ..models.activity import Notification, NotificationType

    audit.record(
        db, audit.Actor(user_id=user_id, company_id=link.company_id), link, "crew_link.email_failed", None,
        {"to": to, "error": error[:500]}, entity_type="crew_links",
    )
    if user_id is None:
        return
    party = db.get(Party, assignment.party_id)
    db.add(
        Notification(
            user_id=user_id, type=NotificationType.crew,
            title=f"The email to {party.name} was not sent",
            body=(
                f"The mail server did not take the message for {to}: {error[:300]} "
                "Open the crew list to try again, or copy the link and send it yourself."
            ),
            link=f"/projects/{assignment.project_id}", read=False,
        )
    )
    db.flush()
