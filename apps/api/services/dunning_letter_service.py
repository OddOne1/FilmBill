"""The reminder letter (DD6c): a PDF that goes with a payment reminder.

It states the invoice, what has been settled, what is open and the day by which
it should be paid. It charges nothing (no fee, no interest) and takes no
number of its own: it is titled with the invoice's number. Nothing about the
invoice is worked out here that the invoice service does not already say.
The stored copy is made when the reminder is queued, and the notice written
after the mail server accepted the message points to it. No commit here.
"""

from __future__ import annotations

import copy
import hashlib
import uuid
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from ..billing.documents.quote import labels as quote_labels
from ..models.document import Document, DocumentVersion
from ..models.dunning import DunningNotice
from . import dunning_service as dunning
from . import invoice_service as inv
from . import quote_service as qs
from . import s3_service
from .document_pdf import pdf_from_rendered

DOC_TYPE = "dunning_letter"
PAY_WITHIN_DAYS = 7

#: The built-in opening of each level. A text saved under Document texts
#: replaces it for all three. [Guessing]: written by Claude, for Mathias to read.
INTRO: dict[tuple[str, int], str] = {
    ("de", 1): "{salutation},\n\nzur unten angeführten Rechnung konnten wir bisher keinen Zahlungseingang feststellen. "
    "Falls Sie bereits bezahlt haben, betrachten Sie dieses Schreiben bitte als gegenstandslos.",
    ("de", 2): "{salutation},\n\ntrotz unserer Erinnerung ist die unten angeführte Rechnung noch offen.",
    ("de", 3): "{salutation},\n\ndie unten angeführte Rechnung ist trotz mehrfacher Erinnerung weiterhin offen. "
    "Wir fordern Sie auf, den offenen Betrag fristgerecht zu überweisen. Danach behalten wir uns weitere Schritte vor.",
    ("en", 1): "{salutation},\n\nwe have not yet received payment of the invoice below. "
    "If you have already paid, please disregard this letter.",
    ("en", 2): "{salutation},\n\ndespite our reminder, the invoice below is still open.",
    ("en", 3): "{salutation},\n\nthe invoice below is still open after several reminders. "
    "Please transfer the open amount in time. After that we reserve the right to take further steps.",
}


def default_pay_by(today: Optional[date] = None) -> date:
    return (today or date.today()) + timedelta(days=PAY_WITHIN_DAYS)


def text_options(db: Session, doc: Document, level: int) -> list[dict]:
    """The letter's two texts, filled in; the built-in opening is the level's."""
    values = qs.text_values(db, doc)
    lang = quote_labels.language_of(doc.language)
    options = qs.page_text_options(db, doc.company_id, lang, DOC_TYPE, values)
    for option in options:
        if option["kind"] == "intro" and option["id"] is None:
            option["body"] = qs.fill_text(INTRO[(lang, level)], values, tuple(values))
    return options


def page_data(
    db: Session, membership, doc: Document, level: int, *, pay_by: date, texts: dict[str, Optional[str]],
    today: Optional[date] = None,
) -> dict:
    today = today or date.today()
    dunning._check_level(level)
    open_amount, _days, _interest, _rate = dunning.figures_for(db, membership, doc, today)  # refuses what is not late
    if pay_by < today:
        raise qs.QuoteError("Choose a payment date for the reminder letter that is today or later.")
    version = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).first()
    if version is None or not version.snapshot:
        raise qs.QuoteConflict("This invoice has no finalized version to remind about.")
    source = version.snapshot
    data = copy.deepcopy(source)
    lang = quote_labels.language_of(data.get("language"))
    gross = inv.gross_of(doc)
    data.update(
        type=DOC_TYPE, draft=False, version=1, document_date=today.isoformat(), valid_until=None, due_date=None,
        company=qs.company_block(db, membership.company), payment_qr=None, payment_terms=None, quote_ref=None,
        corrects=None, service_period=[], rows=[], legal_notes=[], notes_text=None, extra_text=None,
    )
    data["reminder"] = {
        "level": level, "invoice_date": source.get("document_date"),
        "due_date": doc.due_date.isoformat(), "gross": format(gross, "f"),
        "settled": format(gross - open_amount, "f"), "open": format(open_amount, "f"), "pay_by": pay_by.isoformat(),
    }
    intro = texts.get("intro")
    if intro is None:
        saved = qs.text_templates(db, doc.company_id, lang, "intro", DOC_TYPE)
        intro = saved[0].body if saved and saved[0].is_main else INTRO[(lang, level)]
    closing = texts.get("closing")
    if closing is None:
        closing = qs.text_template(db, doc.company_id, lang, "closing", DOC_TYPE)
    data["intro_text"], data["closing_text"] = intro or None, closing or None
    qs.fill_placeholders(data, qs.text_values(db, doc))
    return data


def make_pdf(db: Session, membership, doc: Document, level: int, *, pay_by: date, texts: dict[str, Optional[str]]) -> bytes:
    data = page_data(db, membership, doc, level, pay_by=pay_by, texts=texts)
    rendered, _ = qs.render_with_snapshot(db, membership.company.id, data)
    return pdf_from_rendered(rendered)


def file_name(language: str, number: str) -> str:
    stem = "Reminder" if quote_labels.language_of(language) == "en" else "Mahnschreiben"
    return f"{stem}-{number}.pdf".replace("/", "-")


def store_for_sending(
    db: Session, membership, doc: Document, level: int, *, pay_by: date, texts: dict[str, Optional[str]]
) -> dict[str, str]:
    """Print the letter and keep it; what the mail worker needs to attach it.
    A PDF service that does not answer stops the reminder before it is queued."""
    pdf = make_pdf(db, membership, doc, level, pay_by=pay_by, texts=texts)
    digest = hashlib.sha256(pdf).hexdigest()
    key = f"documents/{doc.company_id}/reminder-letters/{doc.id}/{digest[:16]}.pdf"
    s3_service.put_object(key, pdf, content_type="application/pdf")
    return {"key": key, "sha256": digest, "name": file_name(doc.language, doc.number), "pay_by": pay_by.isoformat()}


def fetch(key: str, sha256: str) -> bytes:
    """The stored letter, checked against the hash written when it was made."""
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != sha256:
        raise qs.QuoteError("The stored reminder letter no longer matches the file made for it. Tell your administrator.")
    return body


def sent_letter(db: Session, membership, notice_id: uuid.UUID) -> Optional[DunningNotice]:
    return (
        db.query(DunningNotice)
        .filter(
            DunningNotice.id == notice_id, DunningNotice.company_id == membership.company.id,
            DunningNotice.letter_key.isnot(None),
        )
        .first()
    )
