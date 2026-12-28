"""Payment reminders (dunning), first slice (D276).

A reminder is the invoice's own email, sent again with different words and the
**stored invoice PDF attached**: no new document, no number, no fee. This
module decides *which* invoices are late and what to say; the sending itself
is `quote_email_service` and its worker, unchanged except that the worker, once
the mail server has accepted the message, calls `record_notice` here.

**The rules, all of them data or a company setting (rule 7).**
* An invoice is late when it is finalized, not credited in full, still has
  something open and its due date has passed (`invoice_service.derived_status`
  says `overdue`). Nothing here knows a country.
* Level 1, 2 and 3 become due `level1_days`, `level2_days`, `level3_days` days
  after the due date (company setting, default 7 / 21 / 35 — [Guessing]).
* Interest is only **named in the text** (from level 2 on, and only when the
  company set a yearly rate): simple interest on what is open for the days
  late, rounded by `core.money`. It is not charged on any document. The rate
  is typed by the company: the statutory rate moves with the central bank's
  base rate and differs for consumers, so the system never assumes one.
* The server works out every figure; the page shows them (rule 2).

**What a person can still decide:** any level, in any order (the suggestion is
only a suggestion), and sending the same level again takes the same
"Send again" tick as sending an invoice twice.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from ..billing.documents.quote import labels as quote_labels
from ..core.money import quantize_amount
from ..models.document import Document
from ..models.dunning import DunningNotice, DunningSettings
from . import audit, invoice_service as inv, quote_email_service as qe, quote_service as qs

LEVELS = (1, 2, 3)
ZERO = Decimal("0")
DEFAULTS = (7, 21, 35)

#: Subject and text per language and level. {…} is filled by `fill`.
#: [Guessing]: written by Claude for D276, to be read by Mathias.
WORDING: dict[tuple[str, int], tuple[str, str]] = {
    ("de", 1): (
        "Zahlungserinnerung: Rechnung {number}",
        "Sehr geehrte Damen und Herren,\n\n"
        "zu unserer Rechnung {number} vom {invoice_date} konnten wir bisher keinen Zahlungseingang feststellen. "
        "Offen sind {open}, fällig war die Zahlung am {due_date}.\n\n"
        "Falls Sie bereits bezahlt haben, betrachten Sie diese Nachricht bitte als gegenstandslos. "
        "Andernfalls bitten wir Sie, den Betrag in den nächsten Tagen zu überweisen. "
        "Die Rechnung finden Sie im Anhang.\n\n"
        "Freundliche Grüße\n{sender_name}\n{company_name}",
    ),
    ("de", 2): (
        "2. Zahlungserinnerung: Rechnung {number}",
        "Sehr geehrte Damen und Herren,\n\n"
        "trotz unserer Erinnerung ist die Rechnung {number} vom {invoice_date} noch offen: {open}, "
        "fällig seit {due_date} ({days} Tage).\n{interest_line}\n"
        "Wir bitten Sie, den Betrag innerhalb der nächsten 7 Tage zu überweisen. "
        "Die Rechnung finden Sie nochmals im Anhang.\n\n"
        "Freundliche Grüße\n{sender_name}\n{company_name}",
    ),
    ("de", 3): (
        "Letzte Mahnung: Rechnung {number}",
        "Sehr geehrte Damen und Herren,\n\n"
        "die Rechnung {number} vom {invoice_date} ist trotz mehrfacher Erinnerung weiterhin offen: {open}, "
        "fällig seit {due_date} ({days} Tage).\n{interest_line}\n"
        "Wir fordern Sie auf, den Betrag innerhalb von 7 Tagen zu überweisen. Danach behalten wir uns weitere Schritte vor. "
        "Die Rechnung finden Sie nochmals im Anhang.\n\n"
        "Freundliche Grüße\n{sender_name}\n{company_name}",
    ),
    ("en", 1): (
        "Payment reminder: invoice {number}",
        "Dear Sir or Madam,\n\n"
        "we have not yet received payment for our invoice {number} dated {invoice_date}. "
        "{open} is open; it was due on {due_date}.\n\n"
        "If you have already paid, please disregard this message. Otherwise, please transfer the amount in the next few days. "
        "The invoice is attached.\n\n"
        "Kind regards\n{sender_name}\n{company_name}",
    ),
    ("en", 2): (
        "Second reminder: invoice {number}",
        "Dear Sir or Madam,\n\n"
        "despite our reminder, invoice {number} dated {invoice_date} is still open: {open}, "
        "due since {due_date} ({days} days).\n{interest_line}\n"
        "Please transfer the amount within the next 7 days. The invoice is attached again.\n\n"
        "Kind regards\n{sender_name}\n{company_name}",
    ),
    ("en", 3): (
        "Final reminder: invoice {number}",
        "Dear Sir or Madam,\n\n"
        "invoice {number} dated {invoice_date} is still open after several reminders: {open}, "
        "due since {due_date} ({days} days).\n{interest_line}\n"
        "Please transfer the amount within 7 days. After that we reserve the right to take further steps. "
        "The invoice is attached again.\n\n"
        "Kind regards\n{sender_name}\n{company_name}",
    ),
}

INTEREST_LINE = {
    "de": "Verzugszinsen von {rate} % p. a. ergeben bis heute {interest}.\n",
    "en": "Interest at {rate} % per year amounts to {interest} to date.\n",
}


# ─── Settings ───────────────────────────────────────────────────────────────


def settings_for(db: Session, company_id: uuid.UUID) -> DunningSettings:
    """The company's timing; made with the defaults the first time it is read."""
    row = db.query(DunningSettings).filter(DunningSettings.company_id == company_id).first()
    if row is None:
        row = DunningSettings(company_id=company_id, level1_days=DEFAULTS[0], level2_days=DEFAULTS[1], level3_days=DEFAULTS[2])
        db.add(row)
        db.flush()
    return row


def update_settings(
    db: Session, row: DunningSettings, *, level1_days: int, level2_days: int, level3_days: int,
    interest_rate: Optional[Decimal], actor: audit.Actor,
) -> DunningSettings:
    if not (1 <= level1_days < level2_days < level3_days <= 365):
        raise qs.QuoteError(
            "The three reminder times must grow: reminder 1, then reminder 2, then reminder 3, "
            "each a number of days after the due date, up to 365."
        )
    if interest_rate is not None and not (ZERO <= interest_rate <= Decimal("100")):
        raise qs.QuoteError("The yearly interest must be between 0 and 100 percent. Leave it empty to not mention interest.")
    before = {
        "level1_days": row.level1_days, "level2_days": row.level2_days, "level3_days": row.level3_days,
        "interest_rate": str(row.interest_rate) if row.interest_rate is not None else None,
    }
    row.level1_days, row.level2_days, row.level3_days = level1_days, level2_days, level3_days
    row.interest_rate = interest_rate
    db.flush()
    after = {
        "level1_days": level1_days, "level2_days": level2_days, "level3_days": level3_days,
        "interest_rate": str(interest_rate) if interest_rate is not None else None,
    }
    audit.record(db, actor, row, "dunning.settings_changed", before, after)
    return row


# ─── What is late ───────────────────────────────────────────────────────────


def interest_for(open_amount: Decimal, rate: Optional[Decimal], days: int) -> Optional[Decimal]:
    """Simple interest on what is open, for the days late; None without a rate."""
    if rate is None or rate <= 0 or days <= 0 or open_amount <= 0:
        return None
    return quantize_amount(open_amount * rate / Decimal(100) * Decimal(days) / Decimal(365))


def level_due(settings: DunningSettings, days: int) -> Optional[int]:
    """The highest level whose time has come, or None when none has."""
    due = None
    for level, after in zip(LEVELS, (settings.level1_days, settings.level2_days, settings.level3_days)):
        if days >= after:
            due = level
    return due


def notices_of(db: Session, doc_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[DunningNotice]]:
    out: dict[uuid.UUID, list[DunningNotice]] = {d: [] for d in doc_ids}
    if not doc_ids:
        return out
    for row in db.query(DunningNotice).filter(DunningNotice.document_id.in_(doc_ids)).order_by(DunningNotice.sent_at):
        out[row.document_id].append(row)
    return out


def overdue(db: Session, membership, today: Optional[date] = None) -> list[dict]:
    """Every late invoice of the company, the longest overdue first."""
    today = today or date.today()
    settings = settings_for(db, membership.company.id)
    rows = (
        inv.documents(db, membership, inv.INVOICE)
        .filter(Document.status != "draft", Document.due_date.isnot(None), Document.due_date < today)
        .all()
    )
    figures = inv.amounts_for(db, rows)
    late = [(d, figures[d.id]) for d in rows if inv.derived_status(d, figures.get(d.id), today) == "overdue"]
    notices = notices_of(db, [d.id for d, _ in late])
    out = []
    for doc, amounts in late:
        days = (today - doc.due_date).days
        sent = notices[doc.id]
        last = sent[-1] if sent else None
        due = level_due(settings, days)
        suggested = due if due is not None and (last is None or due > last.level) else None
        out.append(
            {
                "document": doc, "open": amounts.open, "days_overdue": days,
                "level": last.level if last else 0, "last_sent_at": last.sent_at if last else None,
                "suggested_level": suggested,
                "last_letter_id": last.id if last is not None and last.letter_key else None,
                "interest": interest_for(amounts.open, settings.interest_rate, days),
            }
        )
    out.sort(key=lambda r: -r["days_overdue"])
    return out


def figures_for(db: Session, membership, doc: Document, today: Optional[date] = None) -> tuple[Decimal, int, Optional[Decimal], Optional[Decimal]]:
    """(open, days overdue, interest, rate) for one invoice; refuses one that is not late."""
    today = today or date.today()
    if doc.type != inv.INVOICE or doc.status == "draft":
        raise qs.QuoteError("A reminder is for a finalized invoice. This document is not one.")
    amounts = inv.amounts_for(db, [doc])[doc.id]
    if inv.derived_status(doc, amounts, today) != "overdue":
        raise qs.QuoteError(
            "This invoice is not overdue: it is paid, credited in full or not due yet. Reminders are for late invoices only."
        )
    settings = settings_for(db, doc.company_id)
    days = (today - doc.due_date).days
    return amounts.open, days, interest_for(amounts.open, settings.interest_rate, days), settings.interest_rate


# ─── The composer and the send ──────────────────────────────────────────────


def _check_level(level: int) -> int:
    if level not in LEVELS:
        raise qs.QuoteError("The reminder level must be 1, 2 or 3.")
    return level


def wording(db: Session, membership, doc: Document, level: int, today: Optional[date] = None) -> tuple[str, str]:
    open_amount, days, interest, rate = figures_for(db, membership, doc, today)
    lang = doc.language if doc.language in ("de", "en") else "en"
    values = qe.email_values(db, doc, membership.user, membership.company)
    interest_line = ""
    if level >= 2 and interest is not None and rate is not None:
        interest_line = INTEREST_LINE[lang].format(
            rate=quote_labels.fmt_number(rate, lang),
            interest=quote_labels.fmt_money(interest, doc.currency, doc.language),
        )
    subject_t, body_t = WORDING[(lang, level)]
    filler = {
        "number": doc.number or "",
        "invoice_date": quote_labels.fmt_date(doc.document_date, doc.language),
        "due_date": quote_labels.fmt_date(doc.due_date, doc.language),
        "open": quote_labels.fmt_money(open_amount, doc.currency, doc.language),
        "days": str(days),
        "interest_line": interest_line,
        "sender_name": values["sender_name"],
        "company_name": values["company_name"],
    }
    body = body_t.format(**filler)
    while "\n\n\n" in body:
        body = body.replace("\n\n\n", "\n\n")
    return subject_t.format(**filler), body


def sample_wording(document: dict, lang: str, sender_name: str, company_name: str) -> tuple[str, str]:
    """The first reminder's words over an invented invoice, for the email designer."""
    currency = document.get("currency") or "EUR"
    subject_t, body_t = WORDING[(lang if lang in ("de", "en") else "en", 1)]
    filler = {
        "number": document.get("number") or "",
        "invoice_date": quote_labels.fmt_date(document.get("document_date"), lang),
        "due_date": quote_labels.fmt_date(document.get("due_date"), lang),
        "open": quote_labels.fmt_money((document.get("totals") or {}).get("gross") or "0", currency, lang),
        "days": str(DEFAULTS[0]),
        "interest_line": "",
        "sender_name": sender_name,
        "company_name": company_name,
    }
    return subject_t.format(**filler), body_t.format(**filler)


def compose(db: Session, membership, doc: Document, level: int, today: Optional[date] = None) -> dict:
    """The composer's starting point for a reminder: the invoice's recipients and
    attachment, the reminder's own words."""
    _check_level(level)
    subject, text = wording(db, membership, doc, level, today)  # refuses what is not late, first
    data = qe.compose(db, membership, doc)
    data["subject"], data["body"] = subject, text
    data["earlier"] = [
        {"at": n.sent_at, "to": list((n.recipients or {}).get("to") or []), "user_name": None}
        for n in notices_of(db, [doc.id])[doc.id]
        if n.level == level
    ]
    return data


def queue(
    db: Session, membership, doc: Document, level: int, *, to, cc, subject, body, copy_to_me, send_again, actor,
    letter: Optional[dict] = None, today: Optional[date] = None,
) -> dict:
    """Check and audit, return the worker's arguments (with `reminder`). No commit."""
    _check_level(level)
    open_amount, days, interest, rate = figures_for(db, membership, doc, today)
    same = [n for n in notices_of(db, [doc.id])[doc.id] if n.level == level]
    if same and not send_again:
        raise qs.QuoteConflict(
            f"Reminder {level} for this invoice was already sent on {same[-1].sent_at.date().isoformat()}. "
            "Tick “Send again” to send it once more."
        )
    job = qe.queue(
        db, membership, doc, to=to, cc=cc, subject=subject, body=body, copy_to_me=copy_to_me,
        send_again=True, actor=actor,
    )
    audit.record(db, actor, doc, "invoice.reminder_queued", None, {"level": level, "days_overdue": days})
    job["reminder"] = {
        "level": level, "open": format(open_amount, "f"), "days": days,
        "interest": format(interest, "f") if interest is not None and level >= 2 else None,
        "rate": format(rate, "f") if rate is not None and interest is not None and level >= 2 else None,
    }
    if letter is not None:
        from . import dunning_letter_service as letters  # it reads this module

        job["reminder"]["letter"] = letters.store_for_sending(
            db, membership, doc, level, pay_by=letter["pay_by"],
            texts={"intro": letter.get("intro_text"), "closing": letter.get("closing_text")},
        )
    return job


def record_notice(db: Session, *, doc: Document, reminder: dict, to: list[str], cc: list[str], user_id: Optional[uuid.UUID]) -> None:
    """The mail server took the reminder: write the notice. No commit."""
    letter = reminder.get("letter") or {}
    db.add(
        DunningNotice(
            company_id=doc.company_id, document_id=doc.id, level=int(reminder["level"]), user_id=user_id,
            recipients={"to": to, "cc": cc}, open_amount=Decimal(reminder["open"]), days_overdue=int(reminder["days"]),
            interest_amount=Decimal(reminder["interest"]) if reminder.get("interest") else None,
            interest_rate=Decimal(reminder["rate"]) if reminder.get("rate") else None,
            pay_by=date.fromisoformat(letter["pay_by"]) if letter else None,
            letter_key=letter.get("key"), letter_sha256=letter.get("sha256"),
        )
    )
    db.flush()
    audit.record(
        db, audit.Actor(user_id=user_id, company_id=doc.company_id), doc, "invoice.reminder_sent", None,
        {"level": int(reminder["level"]), "to": to, "days_overdue": int(reminder["days"])},
    )
