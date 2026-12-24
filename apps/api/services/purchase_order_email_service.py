"""Emailing an issued purchase order to its supplier (DD5b).

The same send window and the same rules as a quote's (`quote_email_service`):
one message with the order's **stored** PDF attached, the API checks
everything a person can fix and queues, the worker sends and records. The
limits and the address checks are that module's own, so the two cannot drift.

Only an issued order can be sent: a draft has no number, and a cancelled
order must not reach the supplier as if it stood.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..billing.documents.salutation import greeting
from ..models.activity import Notification, NotificationType
from ..models.audit import AuditEvent
from ..models.company import Company
from ..models.mail_log import MailLog
from ..models.party import Party
from ..models.project import Project
from ..models.purchase_order import PurchaseOrder, PurchaseOrderDispatch
from ..models.user import User
from . import audit, crew_link_service, purchase_order_print as order_print
from . import purchase_order_service as service
from . import quote_email_service as qe
from . import quote_service as qs

DOC_TYPE = order_print.DOC_TYPE
QUEUED = "purchase_order.email_queued"
EMAILED = "purchase_order.emailed"
FAILED = "purchase_order.email_failed"


def require_sendable(order: PurchaseOrder) -> None:
    if order.status == "draft":
        raise qs.QuoteConflict("This order is not issued yet. Issue it first, then send it.")
    if order.status != "issued":
        raise qs.QuoteConflict("This order is cancelled, so it cannot be sent.")


def language_of(db: Session, order: PurchaseOrder) -> str:
    """The language the order's PDF was printed in."""
    printed = (order.snapshot or {}).get("language")
    if printed:
        return printed
    return crew_link_service.language_for(
        db.get(Party, order.party_id), db.get(Company, order.company_id), db.get(Project, order.project_id)
    )


def _amounts(db: Session, order: PurchaseOrder) -> tuple[str, Optional[str], Optional[str]]:
    """`(net, vat, gross)` as issued; the last two None without tax codes."""
    lines = service.lines_of(db, [order.id])[order.id]
    frozen = (order.snapshot or {}).get("vat") or {}
    return format(service.total_of(lines), "f"), frozen.get("vat"), frozen.get("gross")


def values_for(db: Session, order: PurchaseOrder, user: Optional[User], company: Company, language: str) -> dict[str, str]:
    """What the words in braces of an order's email stand for."""
    project = db.get(Project, order.project_id)
    supplier = ((order.snapshot or {}).get("supplier") or {}).get("name") or db.get(Party, order.party_id).name
    net, vat, gross = _amounts(db, order)
    money = lambda value: qs.quote_labels.fmt_money(value, "EUR", language) if value is not None else ""  # noqa: E731
    sender = qe.sender_name(user) if user is not None else ""
    return {
        "salutation": greeting(None, language),
        "supplier_name": supplier,
        "project_name": project.name if project is not None else "",
        "contact_name": sender or company.display_name,
        "company_name": company.display_name,
        "number": order.number or "",
        "document_date": qs.quote_labels.fmt_date(order.order_date.isoformat(), language),
        "total_net": money(net),
        "total_vat": money(vat),
        "total_gross": money(gross),
        "sender_name": sender,
    }


def attachment_name(order: PurchaseOrder) -> str:
    return f"{order.number}.pdf"


def mail_rows(db: Session, order_ids: list[uuid.UUID]) -> list[MailLog]:
    if not order_ids:
        return []
    return (
        db.query(MailLog)
        .filter(MailLog.purchase_order_id.in_(order_ids), MailLog.kind == "document")
        .order_by(MailLog.created_at.desc())
        .all()
    )


def earlier_sends(db: Session, order: PurchaseOrder) -> list[PurchaseOrderDispatch]:
    return (
        db.query(PurchaseOrderDispatch)
        .filter(
            PurchaseOrderDispatch.purchase_order_id == order.id,
            PurchaseOrderDispatch.company_id == order.company_id,
        )
        .order_by(PurchaseOrderDispatch.at)
        .all()
    )


def _too_big(size: int) -> str:
    return (
        f"The PDF is {size / (1024 * 1024):.1f} MB. Many mail servers refuse more than 20 MB, so FilmBill sends "
        f"at most {qe.MAX_PDF_BYTES // (1024 * 1024)} MB. Download the PDF and send it another way."
    )


def compose(db: Session, membership, order: PurchaseOrder) -> dict:
    """What the send window shows. Reads; sends nothing. The order must have
    its stored PDF already (`purchase_order_print.freeze`)."""
    require_sendable(order)
    language = language_of(db, order)
    user = membership.user
    values = values_for(db, order, user, membership.company, language)
    subject, body = (
        qs.fill_text(
            qs.text_template(db, order.company_id, language, kind, DOC_TYPE), values, qs.variables_for(kind, DOC_TYPE)
        )
        for kind in ("email_subject", "email_body")
    )
    addresses = qe.customer_addresses(db, order)
    warnings: list[str] = []
    if not addresses:
        warnings.append("The supplier has no email address on file. Type one below, or add it on the contact.")
    if (order.pdf_bytes or 0) > qe.MAX_PDF_BYTES:
        warnings.append(_too_big(order.pdf_bytes))
    sent = earlier_sends(db, order)
    names = qs.user_names(db, [e.user_id for e in sent])
    return {
        "to": [addresses[0]["address"]] if addresses else [],
        "suggestions": addresses,
        "subject": subject,
        "body": body,
        "attachment_name": attachment_name(order),
        "attachment_bytes": order.pdf_bytes,
        "reply_to": user.email,
        "from_name": membership.company.display_name,
        "earlier": [
            {"at": e.at, "to": list((e.recipients or {}).get("to") or []), "user_name": names.get(e.user_id)}
            for e in sent
        ],
        "warnings": warnings,
    }


def queue(
    db: Session,
    membership,
    order: PurchaseOrder,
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
    """Check, audit, and return the worker's arguments. No commit, no send."""
    now = now or datetime.now(timezone.utc)
    locked = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.id == order.id)
        .with_for_update()
        .populate_existing()
        .one()
    )
    require_sendable(locked)

    to_list = qe.clean_addresses(to, what="To")
    cc_list = [a for a in qe.clean_addresses(cc, what="Cc") if a.lower() not in {t.lower() for t in to_list}]
    if not to_list:
        raise qs.QuoteError("This email has no recipient. Add at least one address to To.")
    if len(to_list) + len(cc_list) > qe.MAX_RECIPIENTS:
        raise qs.QuoteError(
            f"An order goes to at most {qe.MAX_RECIPIENTS} addresses in one email. Remove some, or send it twice."
        )
    language = language_of(db, locked)
    values = values_for(db, locked, membership.user, membership.company, language)
    names = qs.variables_for("email_body", DOC_TYPE)
    subject = qs.fill_text((subject or "").strip(), values, names)
    body = qs.fill_text((body or "").strip(), values, names)
    if not subject:
        raise qs.QuoteError("This email has no subject. Add a short subject line.")
    if "\r" in subject or "\n" in subject:
        raise qs.QuoteError("The subject must be one line. Remove the line break.")
    if len(subject) > qe.MAX_SUBJECT:
        raise qs.QuoteError(f"The subject is longer than {qe.MAX_SUBJECT} characters. Shorten it.")
    if not body:
        raise qs.QuoteError("This email has no text. Write a short message to go with the order.")
    if len(body) > qe.MAX_BODY:
        raise qs.QuoteError(f"The message is longer than {qe.MAX_BODY} characters. Shorten it.")
    if (locked.pdf_bytes or 0) > qe.MAX_PDF_BYTES:
        raise qs.QuoteError(_too_big(locked.pdf_bytes))

    sent = earlier_sends(db, locked)
    if sent and not send_again:
        last = sent[-1]
        where = ", ".join((last.recipients or {}).get("to") or []) or "the supplier"
        raise qs.QuoteConflict(
            f"This order was already emailed to {where} on {last.at.date().isoformat()}. "
            "Tick “Send again” to email it once more."
        )
    waiting = (
        db.query(MailLog.id)
        .filter(
            MailLog.purchase_order_id == locked.id,
            MailLog.status == "queued",
            MailLog.updated_at > now - timedelta(minutes=qe.STALE_QUEUE_MINUTES),
        )
        .first()
    )
    if waiting is not None:
        raise qs.QuoteConflict(
            "An email for this order is already waiting to go out. Give it a minute; if it stays waiting, "
            "ask your administrator whether the mail worker is running."
        )
    recent = (
        db.query(AuditEvent.id)
        .filter(
            AuditEvent.entity_type == "purchase_orders",
            AuditEvent.entity_id == locked.id,
            AuditEvent.action == QUEUED,
            AuditEvent.created_at > now - timedelta(seconds=qe.DOUBLE_CLICK_SECONDS),
        )
        .first()
    )
    if recent is not None:
        raise qs.QuoteConflict("This order was just queued for sending. Give it a minute before sending it again.")

    audit.record(
        db, actor, locked, QUEUED, None,
        {"to": to_list, "cc": cc_list, "copy_to_me": bool(copy_to_me), "revision": locked.revision, "sha256": locked.pdf_sha256},
    )
    return {
        "purchase_order_id": str(locked.id),
        "company_id": str(locked.company_id),
        "user_id": str(membership.user.id),
        "to": to_list,
        "cc": cc_list,
        "copy_to_me": bool(copy_to_me),
        "subject": subject,
        "body": body,
    }


def log_subject(order: PurchaseOrder) -> str:
    return f"Purchase order {order.number}"


def after_accepted(
    db: Session, *, order: PurchaseOrder, to: list[str], cc: list[str], copy_to_me: bool,
    user_id: Optional[uuid.UUID], layout: Optional[dict] = None,
) -> None:
    """The server took the message: the record of it, and the audit row. No commit."""
    db.add(
        PurchaseOrderDispatch(
            company_id=order.company_id, purchase_order_id=order.id, revision=order.revision,
            pdf_sha256=order.pdf_sha256, user_id=user_id,
            recipients={"to": to, "cc": cc, "copy_to_sender": bool(copy_to_me)},
        )
    )
    db.flush()
    audit.record(
        db, audit.Actor(user_id=user_id, company_id=order.company_id), order, EMAILED, None,
        {"to": to, "cc": cc, "sha256": order.pdf_sha256, **({"email_layout": layout} if layout else {})},
    )


def after_failed(db: Session, *, order: PurchaseOrder, to: list[str], user_id: Optional[uuid.UUID], error: str) -> None:
    """Every attempt failed: audit and tell the person who sent it. No commit."""
    audit.record(
        db, audit.Actor(user_id=user_id, company_id=order.company_id), order, FAILED, None,
        {"to": to, "error": error[:500]},
    )
    if user_id is None:
        return
    db.add(
        Notification(
            user_id=user_id,
            type=NotificationType.document,
            title=f"The email for purchase order {order.number} was not sent",
            body=(
                f"The mail server did not take the message to {', '.join(to)}: {error[:300]} "
                "Open the order to try again, or download the PDF and send it yourself."
            ),
            link=f"/projects/{order.project_id}/budgets/{order.budget_id}",
            read=False,
        )
    )
    db.flush()
