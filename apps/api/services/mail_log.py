"""The mail log: the one place a row about a mail is written (M1).

`record_mail` is called by

* the worker tasks (tasks/email_tasks.py) — `sent` with the server's reply
  line, or `failed` with the error, the attempt count from Celery; a retry
  updates the same row, found by `task_id`;
* the dispatcher (tasks/celery_app.py) — `queued` before a mail task is
  handed to the broker, and `failed` with "could not be queued: …" when the
  broker refuses it;
* the test-mail route — `sent`/`failed`, synchronously;
* the API at the moment it decides NOT to send — `not_sent` with the reason
  (no verified backup address, magic-code sign-in disabled, rate limit).

**Never raises.** A mail log that cannot be written must never be the reason
a login code is not sent, so every failure here is a logged warning. It opens
its own short-lived session for the same reason `load_mail_config` does: its
callers are worker processes, a daemon thread and request handlers alike, and
a row about a mail is not part of the caller's business transaction — a
`not_sent` row is written precisely when the caller does nothing else.

**Never stores a secret.** No body, no link, no credential is ever passed in.
The subject is redacted here (`redact_subject`), not by the callers, and a
`reset_code` row's recipient is masked here, so a caller cannot forget either.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

logger = logging.getLogger(__name__)

#: What a mail was. Extend here when a new kind of mail appears.
MAIL_KINDS = (
    "login_code",
    "reset_code",
    "backup_code",
    "two_factor",
    "invite",
    "security_notice",
    "test",
    #: Q3: a document (a quote's PDF) sent to a customer.
    "document",
    #: A released call sheet revision sent to one crew member.
    "call_sheet",
    #: N1: a notification (a mention in a note) sent as mail to a team member.
    "notification",
    #: A crew confirm link (or a reminder about one) sent to one crew member.
    "crew_link",
    "other",
)

#: queued → sent | failed, or not_sent when the system decided not to send.
MAIL_STATUSES = ("queued", "sent", "failed", "not_sent")

#: What replaces a code in a stored subject.
CODE_MASK = "••••••"

#: How many characters of a server reply or an error are kept.
DETAIL_LIMIT = 500

#: How long a row is kept (the `mail_log.prune` beat task).
RETENTION_DAYS = 90

#: The worker tasks and the kind of mail each sends. `send_magic_code_email`
#: is several kinds, decided by its `purpose` (see `kind_for_task`).
MAIL_TASK_KINDS = {
    "apps.api.tasks.email_tasks.send_magic_code_email": None,
    "apps.api.tasks.email_tasks.send_backup_email_code_email": "backup_code",
    "apps.api.tasks.email_tasks.send_security_notice_email": "security_notice",
    "apps.api.tasks.email_tasks.send_invite_email": "invite",
    "apps.api.tasks.email_tasks.send_document_email": "document",
    "apps.api.tasks.email_tasks.send_purchase_order_email": "document",
    "apps.api.tasks.email_tasks.send_page_email": "document",
    "apps.api.tasks.email_tasks.send_call_sheet_email": "call_sheet",
    "apps.api.tasks.email_tasks.send_notification_email": "notification",
    "apps.api.tasks.email_tasks.send_crew_link_email": "crew_link",
    "apps.api.tasks.email_tasks.send_call_sheet_update_email": "call_sheet",
}

#: Reasons written on `not_sent` rows. Admin-only text: these appear in the
#: admin's Recent mail list and nowhere else.
REASON_NO_BACKUP_ADDRESS = "no verified backup address for this account"
REASON_NO_ACCOUNT = "no account with this address"
REASON_MAGIC_CODE_DISABLED = (
    "magic-code sign-in is turned off on this instance (two-factor is required)"
)
REASON_RATE_LIMITED = "too many requests from this network address (rate limit)"

#: A standalone six-digit run — the shape of every code this instance mails.
#: Not one inside a document number like `RE-2026-000123`.
_SIX_DIGITS = re.compile(r"(?<![\w-])\d{6}(?![\w-])")


def kind_for_purpose(purpose: Optional[str]) -> str:
    """The log kind of a `send_magic_code_email` purpose."""
    if purpose in (None, "", "login"):
        return "login_code"
    if purpose == "password_reset":
        return "reset_code"
    if str(purpose).startswith("two_factor"):
        return "two_factor"
    return "other"


def kind_for_task(task_name: Optional[str], args=(), kwargs=None) -> Optional[str]:
    """The kind of mail a task sends, or None when the task sends no mail."""
    if task_name not in MAIL_TASK_KINDS:
        return None
    kind = MAIL_TASK_KINDS[task_name]
    if kind is not None:
        return kind
    kwargs = kwargs or {}
    purpose = kwargs.get("purpose", args[3] if len(args) > 3 else "login")
    return kind_for_purpose(purpose)


def redact_subject(subject: Optional[str], code: Optional[str] = None) -> Optional[str]:
    """The subject with the code — and any other six-digit run — masked.

    Both, because a subject that carries a code is built in several places,
    and the explicit code is the one thing known for certain; the pattern is
    the backstop for a subject someone writes later with the code in it and
    forgets to pass the code here.
    """
    if subject is None:
        return None
    out = subject
    if code:
        out = out.replace(str(code), CODE_MASK)
    out = _SIX_DIGITS.sub(CODE_MASK, out)
    return out[:500]


def mask_address(address: Optional[str]) -> Optional[str]:
    """`jane@example.org` → `j•••@e•••.org`.

    Used for `reset_code` rows, whose recipient is the account's backup
    address: the log says a reset code went to the backup address without
    saying what that address is.
    """
    if not address or "@" not in address:
        return address
    local, _, domain = address.partition("@")
    head, dot, tld = domain.rpartition(".")
    if not dot:
        head, tld = domain, ""
    masked_domain = (head[:1] + "•••") + (("." + tld) if tld else "")
    return f"{local[:1]}•••@{masked_domain}"


def clip(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    text = " ".join(str(text).split())
    return text[:DETAIL_LIMIT]


def transport_label(config) -> Optional[str]:
    """`smtp host:port security` or `ses region`. Never a credential.

    Takes a `MailConfig` (services/email_config.py).
    """
    if config is None:
        return None
    if config.provider == "ses":
        return f"ses {config.aws_region}"
    if config.provider == "smtp":
        return f"smtp {config.smtp_host or '(no host)'}:{config.smtp_port} {config.smtp_security}"
    return str(config.provider)


def _user_for_address(db, address: str):
    from sqlalchemy import func, or_

    from ..models.user import User

    addr = address.strip().lower()
    return (
        db.query(User.id, User.email)
        .filter(or_(func.lower(User.email) == addr, func.lower(User.backup_email) == addr))
        .order_by((func.lower(User.email) == addr).desc())
        .first()
    )


def record_mail(
    *,
    kind: str,
    status: str,
    to_address: Optional[str] = None,
    from_address: Optional[str] = None,
    subject: Optional[str] = None,
    code: Optional[str] = None,
    transport: Optional[str] = None,
    detail: Optional[str] = None,
    task_id: Optional[str] = None,
    attempts: Optional[int] = None,
    user_id: Optional[uuid.UUID] = None,
    company_id: Optional[uuid.UUID] = None,
    document_id: Optional[uuid.UUID] = None,
    purchase_order_id: Optional[uuid.UUID] = None,
) -> Optional[uuid.UUID]:
    """Write or update one row. Returns its id, or None if it could not.

    With a `task_id`, the row of that task is updated if it exists — that is
    how `queued` becomes `sent`, and how a retry keeps one row. Fields passed
    as None leave the stored value alone on an update.
    """
    if kind not in MAIL_KINDS:
        kind = "other"
    if status not in MAIL_STATUSES:
        raise ValueError(f"unknown mail status {status!r}")
    try:
        from ..database import SessionLocal
        from ..models.mail_log import MailLog

        db = SessionLocal()
        try:
            row = None
            if task_id:
                row = db.query(MailLog).filter(MailLog.task_id == str(task_id)).first()
            if row is None:
                row = MailLog(kind=kind, status=status, task_id=str(task_id) if task_id else None, attempts=0)
                db.add(row)

            login_email = None
            found = None
            if to_address:
                found = _user_for_address(db, to_address)
                if found is not None:
                    login_email = found[1]
                    if user_id is None and row.user_id is None:
                        user_id = found[0]

            # A reset code goes to the account's BACKUP address, and the log
            # must not say what that is (M1, §5): any reset_code recipient
            # that is not an account's login address is masked. Decided
            # after the lookup above, which needs the real address.
            shown_to = to_address
            if (
                kind == "reset_code"
                and to_address
                and (login_email or "").strip().lower() != to_address.strip().lower()
                and found is not None
            ):
                shown_to = mask_address(to_address)

            row.kind = kind
            row.status = status
            if shown_to is not None:
                row.to_address = shown_to[:320]
            if from_address is not None:
                row.from_address = from_address[:320]
            if subject is not None:
                row.subject = redact_subject(subject, code)
            if transport is not None:
                row.transport = transport[:300]
            if detail is not None:
                row.detail = clip(detail)
            if attempts is not None:
                row.attempts = attempts
            if user_id is not None:
                row.user_id = user_id
            if company_id is not None:
                row.company_id = company_id
            if document_id is not None:
                row.document_id = document_id
            if purchase_order_id is not None:
                row.purchase_order_id = purchase_order_id
            row.updated_at = datetime.now(timezone.utc)
            db.commit()
            return row.id
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception:
        logger.warning("Could not write the mail log (%s, %s)", kind, status, exc_info=True)
        return None


def prune_mail_log(db, now: Optional[datetime] = None) -> int:
    """Delete rows older than RETENTION_DAYS. Returns how many."""
    from ..models.mail_log import MailLog

    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    count = db.query(MailLog).filter(MailLog.created_at < cutoff).delete(synchronize_session=False)
    db.commit()
    return count
