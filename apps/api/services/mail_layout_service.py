"""Email layouts a company designs, and which mails use them (DD4).

An email layout is a `document_layouts` row with `kind = email` whose `rows`
are the stacked blocks (`billing/documents/mail`). "Use for" rows in
`document_layout_assignments` say which quote, invoice, credit note, payment
reminder, call sheet and crew mails are sent with it, per language or for any;
they are stored as `email_quote` and so on, so that they never mix with the
rows that choose a page for printing. A type without a row is sent as it always was: the written words and, where the
mail has one, the PDF.

Every query is company-scoped, every write audited in the caller's transaction.
"""

from __future__ import annotations

import logging
import re
import uuid
from typing import Any, Callable, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..billing.documents import mail as mail_engine
from ..billing.documents.letter.sample import sample_document
from ..billing.documents.quote import labels as quote_labels
from ..billing.documents.salutation import greeting
from ..core.i18n import tr, translate
from ..models.company import Company
from ..models.document import Document, DocumentVersion
from ..models.document_design import DocumentAsset, DocumentLayout, DocumentLayoutAssignment
from ..models.user import User
from . import audit, document_images
from . import document_design_service as design
from .letter_layout_service import ASSIGNMENT_FIELDS
from .permissions import scoped

log = logging.getLogger(__name__)

KIND = mail_engine.KIND
PREFIX = "email_"


def _stored_type(doc_type: str) -> str:
    return PREFIX + doc_type


def doc_type_of(assignment: DocumentLayoutAssignment) -> str:
    return assignment.doc_type[len(PREFIX):]


def layouts(db: Session, membership, *, include_archived: bool = False) -> list[DocumentLayout]:
    query = scoped(db.query(DocumentLayout), membership).filter(DocumentLayout.kind == KIND)
    if not include_archived:
        query = query.filter(DocumentLayout.is_active.is_(True))
    return query.order_by(DocumentLayout.is_active.desc(), DocumentLayout.name_key, DocumentLayout.id).all()


def layout(db: Session, membership, layout_id: uuid.UUID) -> Optional[DocumentLayout]:
    return (
        scoped(db.query(DocumentLayout), membership)
        .filter(DocumentLayout.id == layout_id, DocumentLayout.kind == KIND)
        .first()
    )


def assignments(db: Session, membership) -> list[DocumentLayoutAssignment]:
    return (
        scoped(db.query(DocumentLayoutAssignment), membership)
        .filter(
            DocumentLayoutAssignment.is_active.is_(True),
            DocumentLayoutAssignment.doc_type.in_([_stored_type(t) for t in mail_engine.DOC_TYPES]),
        )
        .order_by(DocumentLayoutAssignment.doc_type, DocumentLayoutAssignment.language.nulls_first())
        .all()
    )


def _audit(row: DocumentLayout) -> dict:
    snap = audit.snapshot(row, [f for f in design.LAYOUT_FIELDS if f != "block_count"])
    snap["block_count"] = len(row.rows or [])
    return snap


def _checked(db: Session, membership, blocks: list) -> dict:
    """The stored form of `blocks`, or the sentences that say what is wrong.
    Another company's picture is a 404."""
    content = mail_engine.content(blocks)
    problems = mail_engine.layout_problems(content)
    if problems:
        raise design.DesignError(" ".join(translate(problem) for problem in problems))
    _check_pictures(db, membership, content["blocks"])
    return content


def _check_pictures(db: Session, membership, blocks: list) -> None:
    ids = mail_engine.asset_ids(blocks)
    for row in design._own_assets(db, membership, ids).values():
        if not row.is_active:
            raise design.DesignError("A picture of this email layout was removed. Choose another one.")


def create(db: Session, membership, body: dict, *, actor) -> DocumentLayout:
    """A new layout: the given blocks, or the standard ones."""
    name = design._clean_name(body.get("name"), "layout")
    blocks = body.get("blocks")
    content = _checked(db, membership, blocks if blocks is not None else mail_engine.default_blocks())
    theme_id = design._theme_ref(db, membership, body.get("theme_id"))
    design._ensure_layout_name_free(db, membership.company_id, KIND, design.name_key(name), None)
    row = DocumentLayout(
        company_id=membership.company_id,
        name=name,
        name_key=design.name_key(name),
        kind=KIND,
        theme_id=theme_id,
        page={},
        rows=content["blocks"],
        schema_version=content["schema_version"],
        version=1,
    )
    db.add(row)
    db.flush()
    audit.record(db, actor, row, "design_layout.created", None, _audit(row), fields=design.LAYOUT_FIELDS)
    return row


def update(db: Session, membership, row: DocumentLayout, changes: dict, *, actor) -> DocumentLayout:
    if not row.is_active:
        raise design.DesignError("This layout is archived. Restore it before changing it.")
    expected = changes.get("expected_version")
    if expected is not None and expected != row.version:
        raise design.DesignConflict(
            "This layout was saved by someone else while you were editing it. Reload it to see their changes, then make yours again."
        )
    before = _audit(row)
    if changes.get("name") is not None:
        name = design._clean_name(changes["name"], "layout")
        design._ensure_layout_name_free(db, row.company_id, KIND, design.name_key(name), row.id)
        row.name, row.name_key = name, design.name_key(name)
    if "theme_id" in changes:
        row.theme_id = design._theme_ref(db, membership, changes["theme_id"])
    if changes.get("blocks") is not None:
        row.rows = _checked(db, membership, changes["blocks"])["blocks"]
    row.version = (row.version or 1) + 1
    db.flush()
    audit.record(db, actor, row, "design_layout.updated", before, _audit(row), fields=design.LAYOUT_FIELDS)
    return row


def duplicate(db: Session, membership, row: DocumentLayout, name: Optional[str], *, actor) -> DocumentLayout:
    copy_name = design._copy_name(db, DocumentLayout, row.company_id, name, row.name, extra=(DocumentLayout.kind == KIND,))
    return create(db, membership, {"name": copy_name, "theme_id": row.theme_id, "blocks": row.rows}, actor=actor)


def _type_word(doc_type: str) -> str:
    words = {
        "quote": tr("quotes"), "invoice": tr("invoices"), "credit_note": tr("credit notes"),
        "reminder": tr("payment reminders"), "call_sheet": tr("call sheets"), "crew": tr("crew emails"),
        "purchase_order": tr("purchase orders"), "order_confirmation": tr("order confirmations"),
        "delivery_note": tr("delivery notes"), "equipment_list": tr("equipment lists"), "letter": tr("letters"),
    }
    return words.get(doc_type, doc_type)


def archive(db: Session, membership, row: DocumentLayout, *, actor) -> DocumentLayout:
    if not row.is_active:
        return row
    used = [a for a in assignments(db, membership) if a.layout_id == row.id]
    if used:
        raise design.DesignError(
            tr(
                "The layout “{name}” is used for {types}. Choose another layout or the standard one for them first.",
                name=row.name, types=", ".join(dict.fromkeys(_type_word(doc_type_of(a)) for a in used)),
            )
        )
    before = _audit(row)
    row.is_active = False
    db.flush()
    audit.record(db, actor, row, "design_layout.archived", before, _audit(row), fields=design.LAYOUT_FIELDS)
    return row


def restore(db: Session, membership, row: DocumentLayout, *, actor) -> DocumentLayout:
    if row.is_active:
        return row
    design._ensure_layout_name_free(db, row.company_id, KIND, row.name_key, row.id)
    before = _audit(row)
    row.is_active = True
    db.flush()
    audit.record(db, actor, row, "design_layout.restored", before, _audit(row), fields=design.LAYOUT_FIELDS)
    return row


# ─── which mails use which layout ───────────────────────────────────────────


def _current(db: Session, membership, doc_type: str, language: Optional[str]) -> Optional[DocumentLayoutAssignment]:
    return next(
        (a for a in assignments(db, membership) if a.doc_type == _stored_type(doc_type) and a.language == language), None
    )


def _retire(db: Session, row: DocumentLayoutAssignment, *, actor) -> None:
    before = audit.snapshot(row, ASSIGNMENT_FIELDS)
    row.is_active = False
    db.flush()
    audit.record(
        db, actor, row, "design_layout.unassigned", before, audit.snapshot(row, ASSIGNMENT_FIELDS),
        fields=ASSIGNMENT_FIELDS,
    )


def use(db: Session, membership, row: DocumentLayout, doc_type: str, language: Optional[str], *, actor) -> None:
    """Send this type's mails (in this language, or any) with `row` from now on."""
    if not row.is_active:
        raise design.DesignError("This layout is archived. Restore it before using it.")
    _checked(db, membership, row.rows)
    current = _current(db, membership, doc_type, language)
    if current is not None and current.layout_id == row.id:
        return
    if current is not None:
        _retire(db, current, actor=actor)
    new = DocumentLayoutAssignment(
        company_id=membership.company_id, doc_type=_stored_type(doc_type), language=language, layout_id=row.id
    )
    db.add(new)
    try:
        db.flush()
    except IntegrityError:
        raise design.DesignConflict(
            "Someone else chose a layout for this document type at the same moment. Reload and look again."
        ) from None
    audit.record(
        db, actor, new, "design_layout.assigned", None, audit.snapshot(new, ASSIGNMENT_FIELDS), fields=ASSIGNMENT_FIELDS
    )


def use_standard(db: Session, membership, doc_type: str, language: Optional[str], *, actor) -> None:
    """Back to the plain mail for this type and language."""
    current = _current(db, membership, doc_type, language)
    if current is not None:
        _retire(db, current, actor=actor)


# ─── rendering ──────────────────────────────────────────────────────────────


def _pictures(db: Session, company_id, blocks: list) -> dict[str, mail_engine.Picture]:
    """The company's logo and the pictures these blocks name."""
    out: dict[str, mail_engine.Picture] = {}
    logo = design._branding_logo_bytes(db, company_id)
    if logo is not None:
        out["logo"] = mail_engine.Picture(logo[0], logo[1], "Logo")
    ids = mail_engine.asset_ids(blocks)
    if not ids:
        return out
    rows = (
        db.query(DocumentAsset)
        .filter(
            DocumentAsset.company_id == company_id,
            DocumentAsset.is_active.is_(True),
            DocumentAsset.id.in_([uuid.UUID(i) for i in ids]),
        )
        .all()
    )
    for row in rows:
        data = design._read(row.s3_key)
        if data:
            out[str(row.id)] = mail_engine.Picture(data, row.content_type, row.alt_text or "")
    return out


def _theme(db: Session, company_id, theme_id, doc_type: str) -> dict:
    # A reminder looks like the invoice it is about, a crew mail like a call sheet.
    favourite = {"reminder": "invoice", "crew": "call_sheet"}.get(doc_type, doc_type)
    row = design.active_theme(db, company_id, theme_id) or design.theme_row_for(db, company_id, favourite)
    return design.theme_content(row)


def chosen(db: Session, company_id, doc_type: str, language: Optional[str]) -> Optional[DocumentLayout]:
    """The layout the company chose for this mail: its language first, then
    any language; None for the plain mail."""
    row = design.assigned_layout_row(db, company_id, _stored_type(doc_type), language)
    return row if row is not None and row.is_active and row.kind == KIND else None


def render_for(
    db: Session, doc: Document, version: DocumentVersion, *, sender: Optional[User], subject: str, message: str,
    reminder: Optional[dict] = None,
) -> Optional[tuple[mail_engine.RenderedMail, DocumentLayout]]:
    """The designed mail for a finalized document, or None when the company
    uses no email layout for it. Amounts and dates are the stored ones; for a
    payment reminder the amount is what the reminder itself says is open."""
    from . import quote_email_service as qe
    from .quote_service import company_block

    doc_type = "reminder" if reminder else doc.type
    usable = _usable(db, doc.company_id, doc_type, doc.language)
    if usable is None:
        return None
    row, content = usable
    company = db.get(Company, doc.company_id)
    printed: dict[str, Any] = version.snapshot or {}
    data = {
        "language": doc.language,
        "doc_type": doc_type,
        "subject": subject,
        "message": message,
        "number": doc.number,
        "date": printed.get("document_date"),
        "valid_until": printed.get("valid_until"),
        "due_date": printed.get("due_date"),
        "amount": reminder["open"] if reminder else (printed.get("totals") or {}).get("gross"),
        "currency": printed.get("currency"),
        "company": company_block(db, company),
        "sender_name": qe.sender_name(sender) if sender is not None else "",
        "values": qe.email_values(db, doc, sender, company),
    }
    rendered = mail_engine.render_mail(
        content, data, _theme(db, doc.company_id, row.theme_id, doc_type), _pictures(db, doc.company_id, content["blocks"])
    )
    return rendered, row


def render_for_order(
    db: Session, company_id, *, language: str, number: str, date: str, amount: str, net_only: bool,
    sender: Optional[User], subject: str, message: str, values: dict[str, str],
) -> Optional[tuple[mail_engine.RenderedMail, DocumentLayout]]:
    """The designed mail for a purchase order, or None for the plain one."""
    from . import quote_email_service as qe
    from .quote_service import company_block

    usable = _usable(db, company_id, "purchase_order", language)
    if usable is None:
        return None
    row, content = usable
    company = db.get(Company, company_id)
    data = {
        "language": language, "doc_type": "purchase_order", "subject": subject, "message": message,
        "number": number, "date": date, "amount": amount, "net_only": net_only, "currency": "EUR",
        "company": company_block(db, company),
        "sender_name": qe.sender_name(sender) if sender is not None else "",
        "values": values,
    }
    rendered = mail_engine.render_mail(
        content, data, _theme(db, company_id, row.theme_id, "purchase_order"),
        _pictures(db, company_id, content["blocks"]),
    )
    return rendered, row


def render_for_page(
    db: Session, company_id, doc_type: str, *, language: str, number: str, date: str, amount: Optional[str],
    sender: Optional[User], subject: str, message: str, values: dict[str, str],
) -> Optional[tuple[mail_engine.RenderedMail, DocumentLayout]]:
    """The designed mail for an order confirmation, delivery note, equipment
    list or letter (DD7), with its layout; None for the plain one."""
    from . import quote_email_service as qe
    from .quote_service import company_block

    try:
        usable = _usable(db, company_id, doc_type, language)
        if usable is None:
            return None
        row, content = usable
        company = db.get(Company, company_id)
        data = {
            "language": language, "doc_type": doc_type, "subject": subject, "message": message,
            "number": number or None, "date": date, "amount": amount, "currency": "EUR",
            "company": company_block(db, company),
            "sender_name": qe.sender_name(sender) if sender is not None else "",
            "values": values,
        }
        rendered = mail_engine.render_mail(
            content, data, _theme(db, company_id, row.theme_id, doc_type), _pictures(db, company_id, content["blocks"])
        )
        return rendered, row
    except Exception:
        db.rollback()
        log.warning("The email layout could not be rendered; sending the plain mail", exc_info=True)
        return None


def _usable(db: Session, company_id, doc_type: str, language: Optional[str]) -> Optional[tuple[DocumentLayout, dict]]:
    """The chosen layout and its blocks, or None for the plain mail."""
    row = chosen(db, company_id, doc_type, language)
    if row is None:
        return None
    content = mail_engine.content([{"id": b.get("id"), "type": b.get("type"), "settings": b.get("settings")} for b in row.rows])
    if mail_engine.layout_problems(content):
        log.warning("Email layout %s is not usable any more; the plain mail is sent", row.id)
        return None
    return row, content


def dressed(
    db: Session, company_id, doc_type: str, language: str, *, sender: Optional[User], subject: str, message: str,
    facts: Callable[[], dict],
) -> Optional[mail_engine.RenderedMail]:
    """The designed mail for a call sheet or crew mail, or None for the plain
    one. `facts` gives `summary`, `link` and `values`, and is only asked when a
    layout is chosen. It never raises: a mail that cannot be designed still goes
    out as written."""
    from . import quote_email_service as qe
    from .quote_service import company_block

    try:
        usable = _usable(db, company_id, doc_type, language)
        if usable is None:
            return None
        row, content = usable
        company = db.get(Company, company_id)
        data = {
            "language": language, "doc_type": doc_type, "subject": subject, "message": message,
            "company": company_block(db, company),
            "sender_name": qe.sender_name(sender) if sender is not None else "",
            **facts(),
        }
        data["values"] = {"company_name": company.display_name, "sender_name": data["sender_name"], **data.get("values", {})}
        return mail_engine.render_mail(
            content, data, _theme(db, company_id, row.theme_id, doc_type), _pictures(db, company_id, content["blocks"])
        )
    except Exception:
        db.rollback()
        log.warning("The email layout could not be rendered; sending the plain mail", exc_info=True)
        return None


def _preview_event(db: Session, membership, company: Company, doc_type: str, language: str, content: dict, theme_id):
    """The preview of a call sheet or crew mail, over invented facts. A word in
    braces that such a mail cannot fill is reported: it would be sent as typed."""
    from . import callsheet_email_service as sheets, crew_link_email_service as crews, quote_email_service as qe
    from .quote_service import company_block

    sender = qe.sender_name(membership.user)
    invented = sample_document("quote", language, company_block(db, company))
    example = (crews if doc_type == "crew" else sheets).sample_mail(invented, language, sender)
    values = {"company_name": company.display_name, "sender_name": sender, **example["values"]}
    subject = example["subject"]
    data = {
        "language": language, "doc_type": doc_type, "company": invented["company"], "sender_name": sender,
        **example, "values": values,
    }
    rendered = mail_engine.render_mail(
        content, data, _theme(db, company.id, theme_id, doc_type), _pictures(db, company.id, content["blocks"]),
        inline_data=True,
    )
    words = " ".join(
        b["settings"].get(f"text_{language}") or "" for b in content["blocks"] if b.get("type") == "text"
    )
    for word in dict.fromkeys(re.findall(r"\{([a-z_]+)\}", words)):
        if word not in values:
            rendered.warnings.append(
                tr("A free text block uses {word}, which this kind of email cannot fill in.", word="{" + word + "}")
            )
    return subject, rendered


def preview(db: Session, membership, body: dict) -> tuple[str, mail_engine.RenderedMail]:
    """`(subject, mail)`: an unsaved layout over an invented document, with the
    company's own details, logo, theme and email text. Raises LookupError (404) for another
    company's theme or picture; an unfinished block is reported, not refused."""
    from . import dunning_service as dunning, quote_email_service as qe
    from .quote_service import TEXT_VARIABLES, company_block, fill_text, print_values, text_template

    company = db.query(Company).filter(Company.id == membership.company_id).one()
    doc_type = body.get("doc_type") or "quote"
    language = body.get("language") or "de"
    blocks = body.get("blocks")
    content = mail_engine.content(blocks if blocks is not None else mail_engine.default_blocks())
    _check_pictures(db, membership, content["blocks"])
    theme_id = design._theme_ref(db, membership, body.get("theme_id"))
    if doc_type in ("call_sheet", "crew"):
        return _preview_event(db, membership, company, doc_type, language, content, theme_id)
    document_type = "invoice" if doc_type == "reminder" else doc_type
    document = sample_document(document_type, language, company_block(db, company))
    sender = qe.sender_name(membership.user)
    values = {
        **print_values(document),
        "salutation": greeting(None, language),
        "first_name": "",
        "last_name": "",
        "customer_number": document["customer_no"],
        "customer_name": document["recipient"]["name"],
        "supplier_name": document["recipient"]["name"],
        "project_name": document["project"],
        "valid_until": quote_labels.fmt_date(document.get("valid_until"), language),
        "company_name": company.display_name,
        "sender_name": sender,
        "subject": document.get("subject") or "",
        "contact_name": sender,
        "document_date": quote_labels.fmt_date(document.get("document_date"), language),
        "payment_request": quote_labels.label(
            "payment_due", language,
            date=quote_labels.fmt_date(document.get("due_date"), language), number=document["number"],
        ),
    }
    if doc_type == "reminder":
        subject, message = dunning.sample_wording(document, language, sender, company.display_name)
    else:
        subject, message = (
            fill_text(text_template(db, company.id, language, kind, doc_type), values, tuple(values) or TEXT_VARIABLES)
            for kind in ("email_subject", "email_body")
        )
    data = {
        "language": language,
        "doc_type": doc_type,
        "subject": subject,
        "message": message,
        "number": document["number"],
        "date": document["document_date"],
        "valid_until": document.get("valid_until"),
        "due_date": document.get("due_date"),
        "amount": (document.get("totals") or {}).get("gross"),
        "currency": document.get("currency"),
        "company": document["company"],
        "sender_name": sender,
        "values": values,
    }
    return subject, mail_engine.render_mail(
        content, data, _theme(db, company.id, theme_id, doc_type), _pictures(db, company.id, content["blocks"]),
        inline_data=True,
    )
