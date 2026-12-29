"""
Celery tasks for sending emails asynchronously.

Queues:
- email_high: Magic codes, invites (immediate)
- email_low: everything else that is mail (can be slightly delayed)

P0a has only the two high-priority account emails. Document dispatch
(SCOPE §5.3) adds to email_low from P2 on.
"""
from datetime import datetime
from pathlib import Path
from typing import Optional
from celery import shared_task
from jinja2 import Environment, FileSystemLoader

# Setup Jinja2 template environment
TEMPLATE_DIR = Path(__file__).parent.parent / "templates"
jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    autoescape=True,
)


def render_template(template_name: str, **context) -> str:
    """Render an email template with context."""
    context.setdefault("year", datetime.now().year)
    if "logo_url" not in context:
        # The site's custom logo, resolved once here so every template gets
        # it for free via base.html's header instead of each task passing it
        # through. None when no logo is configured -- base.html then keeps
        # the plain "FilmBill" wordmark. Imported inline, same as
        # _send_email below, to avoid circular imports.
        from ..services.email_service import email_logo_url
        context["logo_url"] = email_logo_url()
    if "colours" not in context:
        from ..services.email_service import email_colours
        context["colours"] = email_colours()
    template = jinja_env.get_template(template_name)
    return template.render(**context)


def _send_email(to_email: str, subject: str, html_body: str, text_body: Optional[str] = None):
    """Send email using the email service.

    Returns a `Delivery` (services/email_service.py): truthy when the server
    accepted the message, and carrying the transport, the server's reply line
    or its error for the mail log (M1). Tests that replace this function
    with one returning a plain bool still work — `_send_logged` reads the
    extra fields with getattr.

    Constructs a fresh EmailService per send rather than using the module
    singleton: mail settings are now admin-editable at runtime, and a
    long-lived worker holding config resolved at import time would keep
    using stale credentials until the next deploy. The extra cost is one
    small indexed read against a single-row table, against an SMTP/SES
    round trip.
    """
    # Import here to avoid circular imports
    from ..services.email_service import EmailService
    return EmailService().deliver(to_email, subject, html_body, text_body)


# ============================================================================
# THE MAIL LOG (M1)
# ============================================================================


class MailSendFailed(Exception):
    """The server did not accept the message; carries what it said."""

    def __init__(self, error: str, delivery=None):
        super().__init__(error)
        self.delivery = delivery


def _attempt(task) -> int:
    return int(getattr(task.request, "retries", 0) or 0) + 1


def _is_final_attempt(task) -> bool:
    """True when this failure will not be retried.

    Called directly (a test, or `.run()`), Celery's retry() re-raises at
    once, so that failure is final too.
    """
    request = task.request
    if getattr(request, "called_directly", True):
        return True
    max_retries = task.max_retries
    return max_retries is not None and int(request.retries or 0) >= max_retries


def _send_logged(task, kind, to_email, subject, html_body, text_body, code=None):
    """Send one mail and log `sent`; raise MailSendFailed when it was not.

    The failure is logged by `_log_failure` in the task's own except block,
    so an error raised BEFORE the send (a template that does not render) is
    logged by the same code as a refusal from the server.
    """
    delivery = _send_email(to_email, subject, html_body, text_body)
    if not delivery:
        raise MailSendFailed(
            getattr(delivery, "error", None) or "The mail server did not accept the message.",
            delivery,
        )
    from ..services.mail_log import record_mail

    record_mail(
        kind=kind,
        status="sent",
        to_address=to_email,
        from_address=getattr(delivery, "from_address", None),
        subject=subject,
        code=code,
        transport=getattr(delivery, "transport", None),
        detail=getattr(delivery, "reply", None) or "accepted by the mail server",
        task_id=getattr(task.request, "id", None),
        attempts=_attempt(task),
    )
    return delivery


def _log_failure(task, kind, to_email, exc, subject=None, code=None):
    """`failed` on the last attempt, otherwise still `queued` with the error.

    One row per task either way: the row is found by the task id, which a
    Celery retry keeps.
    """
    from ..services.mail_log import record_mail

    delivery = getattr(exc, "delivery", None)
    attempts = _attempt(task)
    error = str(exc) or type(exc).__name__
    final = _is_final_attempt(task)
    record_mail(
        kind=kind,
        status="failed" if final else "queued",
        to_address=to_email,
        from_address=getattr(delivery, "from_address", None),
        subject=subject,
        code=code,
        transport=getattr(delivery, "transport", None),
        detail=error if final else f"attempt {attempts} failed, trying again: {error}",
        task_id=getattr(task.request, "id", None),
        attempts=attempts,
    )


# ============================================================================
# HIGH PRIORITY EMAILS (email_high queue)
# ============================================================================

#: Every code mail's wording, in one place, per purpose.
#:
#: The bug this exists to prevent: the `two_factor` branch gave itself its own
#: plain-text body but rendered `magic_code.html`, the LOGIN template. So the
#: HTML said "use this code to sign in to FreeFrame" while the text part of the
#: same message said "two-factor verification code … if you did not try to sign
#: in, someone has your password". Which one the reader saw depended on their
#: mail client. Worse, both were wrong for the case Mathias actually hit —
#: switching two-factor ON from Settings, already signed in, told to sign in.
#:
#: So heading, lead and warning are defined ONCE per purpose and used to build
#: both parts. Modelled on SECURITY_NOTICE_BODIES below, including its rule
#: about unknown keys: an unrecognised purpose falls back to neutral wording
#: and still sends. A code the user is waiting for must never be lost to a
#: KeyError over its label.
#:
#: `subject_includes_code` is per purpose on purpose. A code in the subject is
#: convenient on a phone and is also readable on a lock screen and indexed by
#: every mail server that logs subjects. Enrolment does not need it — the user
#: is sitting in front of Settings with the app open — so that one omits it.
#: The two sign-in subjects are left as they were; changing those is a
#: separate decision.
MAIL_CODE_COPY = {
    "login": {
        "subject": "Your FilmBill login code",
        "subject_includes_code": True,
        "heading": "Your login code",
        # No terminal punctuation: `magic_code.html` renders this followed by a
        # colon and the text body follows it with a full stop. The sentence
        # itself is the shared part, which is what the tests compare.
        "lead": "Use this code to sign in to FilmBill",
        "warning": "If you didn't request this code, you can safely ignore this email.",
    },
    "two_factor_challenge": {
        "subject": "Your FilmBill verification code",
        "subject_includes_code": True,
        "heading": "Your verification code",
        "lead": "Enter this code to finish signing in to FilmBill",
        "warning": (
            "If you did not try to sign in, someone has your password — "
            "change it and tell your admin."
        ),
    },
    #: FreeFrame §191 called this purpose "two_factor". Kept as an alias rather than
    #: dropped, because a Celery message queued moments before this deploy
    #: still carries the old string, and an unrecognised purpose would give
    #: that reader the neutral wording instead of the challenge warning.
    "two_factor": {
        "subject": "Your FilmBill verification code",
        "subject_includes_code": True,
        "heading": "Your verification code",
        "lead": "Enter this code to finish signing in to FilmBill",
        "warning": (
            "If you did not try to sign in, someone has your password — "
            "change it and tell your admin."
        ),
    },
    #: confirming a CHANGE to two-factor settings: turning it off,
    #: regenerating backup codes, or replacing the method. Its own purpose for
    #: the same reason enrolment needed one — nobody is signing in, so the
    #: challenge copy's "Enter this code to finish signing in" is wrong, and
    #: its warning names the wrong danger.
    "two_factor_reauth": {
        "subject": "Confirm a change to your FilmBill security settings",
        #: No code in the subject, matching two_factor_setup: this user is
        #: sitting in Settings with the app open, so the convenience buys
        #: nothing and the code would be readable on a lock screen.
        "subject_includes_code": False,
        "heading": "Confirm a change to your security settings",
        "lead": (
            "Enter this code in FilmBill to confirm a change to your "
            "two-factor settings"
        ),
        #: The enrolment warning's sibling, and true for the same reason:
        #: reaching this point requires an active session, so an unexpected
        #: copy means somebody is already signed in as this person.
        "warning": (
            "If you did not just ask to change your two-factor settings, "
            "someone is signed in as you — change your password and tell "
            "your admin."
        ),
    },
    "two_factor_setup": {
        "subject": "Confirm two-factor authentication on FilmBill",
        "subject_includes_code": False,
        "heading": "Confirm two-factor by email",
        #: "This code cannot be used to sign in" is the load-bearing sentence.
        #: Somebody who receives this unexpectedly needs to know immediately
        #: that reading it grants nothing — the opposite of what the login
        #: template told them.
        "lead": (
            "Enter this code in Settings → Profile to turn on two-factor "
            "authentication. This code cannot be used to sign in"
        ),
        #: The inverse of the challenge warning, and the reason the two cannot
        #: share copy: for enrolment nobody tried to sign in, so "someone has
        #: your password" is simply false. The real danger is that someone is
        #: ALREADY signed in.
        "warning": (
            "If you did not just turn on two-factor, someone is signed in as "
            "you — change your password and tell your admin."
        ),
    },
}

#: What an unrecognised purpose gets. Deliberately says nothing about signing
#: in either way: if the caller could not name the situation, this mail should
#: not guess at one.
NEUTRAL_CODE_COPY = {
    "subject": "Your FilmBill verification code",
    "subject_includes_code": False,
    "heading": "Your verification code",
    "lead": "Enter this code in FilmBill to continue",
    "warning": "If you did not request this code, you can ignore this email.",
}


def code_mail_copy(purpose: str) -> dict:
    """The wording for one code mail. Never raises; see MAIL_CODE_COPY."""
    return MAIL_CODE_COPY.get(purpose, NEUTRAL_CODE_COPY)


def _code_text_body(copy: dict, code: str, expiry_minutes: int) -> str:
    """The plain-text alternative, built from the SAME strings as the HTML.

    This function is the fix. Both parts of a multipart message now derive
    from one `copy` dict, so a change to the wording changes both or neither —
    there is no longer a way to edit one and leave the other saying the
    opposite.
    """
    # "Code: 525169" on its own rather than appended to the lead with a colon.
    # Two of the three leads end in a full sentence of their own ("This code
    # cannot be used to sign in"), and gluing the digits onto that with a colon
    # read as nonsense.
    return (
        f"{copy['heading']}. {copy['lead']}. Code: {code}. "
        f"This code expires in {expiry_minutes} minutes. "
        f"{copy['warning']}"
    )


@shared_task(bind=True, queue="email_high", max_retries=3, default_retry_delay=30)
def send_magic_code_email(self, to_email: str, code: str, expiry_minutes: int = 10, purpose: str = "login", contact_url: Optional[str] = None):
    """Send magic code email - high priority, immediate delivery."""
    from ..services.mail_log import kind_for_purpose

    kind = kind_for_purpose(purpose)
    subject = None
    try:
        if purpose == "password_reset":
            subject = f"Password reset code: {code}"
            html_body = render_template(
                "email/password_reset_code.html",
                subject=subject,
                code=code,
                expiry_minutes=expiry_minutes,
                contact_url=contact_url or "",
            )
            text_body = f"Someone requested a password reset on your FilmBill account. Your code is: {code}. If this was not you, contact your admin. This code expires in {expiry_minutes} minutes."
        else:
            copy = code_mail_copy(purpose)
            subject = (
                f"{copy['subject']}: {code}"
                if copy["subject_includes_code"]
                else copy["subject"]
            )
            # `login` keeps rendering magic_code.html, unchanged, because it is
            # the highest-volume mail this app sends and FreeFrame §203 is not the place
            # to restyle it. Its wording lives in MAIL_CODE_COPY all the same,
            # so the text body below is built from the same strings the
            # template shows — and a test compares the two, which is what
            # stops the template and the dict drifting apart the way the HTML
            # and text used to.
            template = (
                "email/magic_code.html"
                if purpose == "login"
                else "email/verification_code.html"
            )
            html_body = render_template(
                template,
                subject=subject,
                code=code,
                expiry_minutes=expiry_minutes,
                heading=copy["heading"],
                lead=copy["lead"],
                warning=copy["warning"],
            )
            text_body = _code_text_body(copy, code, expiry_minutes)
        _send_logged(self, kind, to_email, subject, html_body, text_body, code=code)
        return {"status": "sent", "to": to_email}
    except Exception as exc:
        _log_failure(self, kind, to_email, exc, subject=subject, code=code)
        self.retry(exc=exc)


#: what each security notice actually says, keyed by the action.
#:
#: A dict here rather than the sentence being passed in by the caller: these
#: are user-facing copy, and copy that travels through a Celery argument ends
#: up written slightly differently at each of the four call sites. The caller
#: names the ACTION; this file owns the wording.
#:
#: An unknown key falls back to a deliberately vague sentence rather than
#: raising — a notice that arrives saying less is far better than a security
#: notice that does not arrive because someone added a fifth action and
#: forgot this dict.
SECURITY_NOTICE_BODIES = {
    "password_changed": (
        "The password on this account was changed. Every other signed-in "
        "device was signed out."
    ),
    "backup_email_verified": (
        "A password-reset address was confirmed for this account. Password "
        "reset codes will be sent there from now on, and nowhere else."
    ),
    "two_factor_disabled": (
        "Two-factor authentication was turned off on this account. Signing in "
        "now needs only the password."
    ),
    "backup_codes_regenerated": (
        "A new set of two-factor backup codes was generated for this account. "
        "The previous set stopped working."
    ),
}


@shared_task(bind=True, queue="email_high", max_retries=3, default_retry_delay=30)
def send_backup_email_code_email(
    self,
    to_email: str,
    code: str,
    expiry_minutes: int,
    account_email: str,
    org_name: str = "FilmBill",
):
    """Confirm a candidate password-reset address.

    Its own task and its own template rather than a fifth `purpose` on
    send_magic_code_email, because it is the one code in this system that is
    not a credential: it grants no session, satisfies no second factor, and
    proves only that somebody can read this mailbox. The email says so —
    "nothing has changed yet" — which is the honest thing to tell someone
    who may be receiving it unexpectedly, and is the opposite of what the
    reset and login templates say.

    `account_email` is named in the body on purpose: this is sent to an
    address that may have no other relationship to FilmBill, and a bare
    "here is your code" would be indistinguishable from phishing.
    """
    subject = None
    try:
        subject = f"Confirm this address for {org_name} password resets: {code}"
        html_body = render_template(
            "email/backup_email_code.html",
            subject=subject,
            code=code,
            expiry_minutes=expiry_minutes,
            account_email=account_email,
            org_name=org_name,
        )
        text_body = (
            f"Someone added this address as the password-reset address for the "
            f"{org_name} account {account_email}. Your confirmation code is: {code}. "
            f"It expires in {expiry_minutes} minutes. Nothing has changed yet — "
            f"if you were not expecting this, ignore this email."
        )
        _send_logged(self, "backup_code", to_email, subject, html_body, text_body, code=code)
        return {"status": "sent", "to": to_email}
    except Exception as exc:
        _log_failure(self, "backup_code", to_email, exc, subject=subject, code=code)
        self.retry(exc=exc)


@shared_task(bind=True, queue="email_high", max_retries=3, default_retry_delay=30)
def send_security_notice_email(
    self,
    to_email: str,
    action: str,
    subject: str,
    account_email: str,
    contact_url: Optional[str] = None,
    org_name: str = "FilmBill",
):
    """Tell one address that something security-relevant changed.

    Called once per recipient rather than taking a list, so one undeliverable
    address cannot suppress the notice to the other — which is the entire
    reason both are written to. Celery retries per task, and a retry storm
    against a dead backup address must not also re-send to the good one.
    """
    try:
        html_body = render_template(
            "email/security_notice.html",
            subject=subject,
            body_text=SECURITY_NOTICE_BODIES.get(
                action, "A security setting on this account was changed."
            ),
            account_email=account_email,
            contact_url=contact_url or "",
            org_name=org_name,
        )
        text_body = (
            f"{subject}. This is a security notice for the {org_name} account "
            f"{account_email}. "
            + SECURITY_NOTICE_BODIES.get(
                action, "A security setting on this account was changed."
            )
            + " If this was not you, contact your administrator right away."
        )
        _send_logged(self, "security_notice", to_email, subject, html_body, text_body)
        return {"status": "sent", "to": to_email, "action": action}
    except Exception as exc:
        _log_failure(self, "security_notice", to_email, exc, subject=subject)
        self.retry(exc=exc)


@shared_task(bind=True, queue="email_high", max_retries=3, default_retry_delay=60)
def send_invite_email(
    self,
    to_email: str,
    inviter_name: str,
    org_name: str,
    invite_link: str,
    expiry_days: int = 7,
):
    """Send an invite email - high priority."""
    subject = None
    try:
        # "…join Acme on FilmBill", but just "…join FilmBill" when the
        # instance has not been renamed. Otherwise a default install mails
        # "join FilmBill on FilmBill".
        product = "FilmBill"
        where = product if org_name.strip() == product else f"{org_name} on {product}"
        subject = f"You've been invited to join {where}"
        html_body = render_template(
            "email/invite.html",
            subject=subject,
            inviter_name=inviter_name,
            org_name=org_name,
            invite_link=invite_link,
            expiry_days=expiry_days,
        )
        text_body = f"{inviter_name} has invited you to join {where}. Accept here: {invite_link}"

        # The link is never logged: only the subject, which carries none.
        _send_logged(self, "invite", to_email, subject, html_body, text_body)
        return {"status": "sent", "to": to_email}
    except Exception as exc:
        _log_failure(self, "invite", to_email, exc, subject=subject)
        self.retry(exc=exc)


@shared_task(bind=True, queue="email_low", max_retries=3, default_retry_delay=60)
def send_notification_email(
    self,
    to_email: str,
    *,
    subject: str,
    heading: str,
    text: str,
    link: str,
    button: str,
    quote: Optional[str] = None,
    language: str = "en",
):
    """Mail one team member what their in-app notification says (N1).

    The text is already written in the recipient's language by the caller, so
    the worker needs no access to the notes, and a note a person may no longer
    read is never re-read here. `quote` is the note's text, passed only when
    the note is not management-only (mail leaves the app's access control).
    """
    try:
        html_body = render_template(
            "email/notification.html", subject=subject, heading=heading, text=text, link=link, button=button, quote=quote,
            language=language,
        )
        text_body = f"{text}\n\n{quote}\n\n{link}" if quote else f"{text}\n\n{link}"
        _send_logged(self, "notification", to_email, subject, html_body, text_body)
        return {"status": "sent", "to": to_email}
    except Exception as exc:
        _log_failure(self, "notification", to_email, exc, subject=subject)
        self.retry(exc=exc)


# ============================================================================
# HOUSEKEEPING
# ============================================================================


@shared_task(name="mail_log.prune")
def prune_mail_log():
    """Delete mail-log rows older than 90 days (M1). Daily, on `maintenance`."""
    from ..database import SessionLocal
    from ..services.mail_log import prune_mail_log as _prune

    db = SessionLocal()
    try:
        return {"deleted": _prune(db)}
    finally:
        db.close()


# ============================================================================
# DOCUMENT MAIL (email_low queue) — a quote's PDF to a customer (Q3)
# ============================================================================


def _document_failed_for_good(task, to_email, doc, to, user_id, error, subject_label):
    """A failure no retry can fix: the document is gone, or its PDF changed."""
    from ..database import SessionLocal
    from ..services import quote_email_service as qe
    from ..services.mail_log import record_mail

    record_mail(
        kind="document", status="failed", to_address=to_email, subject=subject_label, detail=error,
        task_id=getattr(task.request, "id", None), attempts=_attempt(task),
    )
    if doc is None:
        return
    db = SessionLocal()
    try:
        qe.after_failed(db, doc=db.get(type(doc), doc.id), to=to, user_id=user_id, error=error)
        db.commit()
    except Exception:
        db.rollback()
        import logging

        logging.getLogger(__name__).warning("Could not record the failed document email", exc_info=True)
    finally:
        db.close()


@shared_task(bind=True, queue="email_low", max_retries=3, default_retry_delay=60)
def send_document_email(
    self,
    to_email: str,
    *,
    document_id: str,
    company_id: str,
    user_id: Optional[str],
    to: list,
    cc: Optional[list] = None,
    copy_to_me: bool = False,
    subject: str,
    body: str,
    reminder: Optional[dict] = None,
    extras: Optional[list] = None,
):
    """Send one quote, invoice or credit note to a customer with its stored PDF attached.

    `reminder` is set when the message is a payment reminder for an invoice
    (D276): after the server accepted it, a reminder notice is written too.

    `to_email` is the To list as one string, only so the dispatcher's
    `queued` row has something to show; the lists are the arguments.

    The PDF is read from the store and checked against the hash written at
    finalize — a mismatch is not sent and is not retried. A server that
    refuses is retried like every other mail; the last failure tells the
    person who sent it. Once the server HAS accepted the message nothing
    below may send it again: the bookkeeping after it never raises into a
    retry.
    """
    import logging
    import uuid as _uuid

    from ..database import SessionLocal
    from ..models.company import Company
    from ..models.document import Document, DocumentVersion
    from ..models.user import User
    from ..services import mail_attachments
    from ..services import mail_layout_service as mail_layouts
    from ..services import quote_email_service as qe
    from ..services import quote_service as qs
    from ..services.email_service import Attachment, EmailService
    from ..services.mail_log import record_mail

    log = logging.getLogger(__name__)
    cc = list(cc or [])
    doc_id = _uuid.UUID(document_id)
    sender_id = _uuid.UUID(user_id) if user_id else None
    db = SessionLocal()
    doc = None
    label = None
    try:
        doc = db.get(Document, doc_id)
        version = (
            db.query(DocumentVersion).filter(DocumentVersion.document_id == doc_id).first() if doc is not None else None
        )
        if doc is None or version is None or str(doc.company_id) != str(company_id):
            _document_failed_for_good(
                self, to_email, None, to, sender_id,
                "The document could not be found, so nothing was sent.", None,
            )
            return {"status": "failed", "reason": "document not found"}
        label = qe.log_subject(doc)
        try:
            pdf = qe.fetch_pdf(version)
        except qe.StoredPdfMismatch:
            _document_failed_for_good(
                self, to_email, doc, to, sender_id,
                f"The stored PDF of this {qs.noun(doc)} no longer matches the file made at finalize, so it was not sent. "
                "Tell your administrator.",
                label,
            )
            return {"status": "failed", "reason": "pdf changed"}

        # DD6: a reminder letter goes before the invoice, anything else behind it.
        attachments = [Attachment(qe.attachment_name(doc), pdf)]
        letter = (reminder or {}).get("letter")
        try:
            if letter:
                attachments.insert(0, Attachment(letter["name"], mail_attachments.fetch(letter["key"], letter["sha256"])))
            for extra in extras or []:
                attachments.append(Attachment(extra["name"], mail_attachments.fetch(extra["key"], extra["sha256"])))
        except qs.QuoteError as error:
            _document_failed_for_good(self, to_email, doc, to, sender_id, f"{error} Nothing was sent.", label)
            return {"status": "failed", "reason": "attachment changed"}

        sender = db.get(User, sender_id) if sender_id else None
        company = db.get(Company, doc.company_id)
        # DD4: the company's email layout, if it chose one for this mail (a
        # payment reminder has its own choice). Should the layout fail to
        # render, the plain mail goes out rather than none.
        designed = None
        try:
            designed = mail_layouts.render_for(
                db, doc, version, sender=sender, subject=subject, message=body, reminder=reminder
            )
        except Exception:
            db.rollback()
            log.warning("The email layout could not be rendered; sending the plain mail", exc_info=True)
        page, layout = designed if designed else (None, None)
        used_layout = None if layout is None else {"id": str(layout.id), "name": layout.name, "version": layout.version}
        delivery = EmailService().deliver_message(
            to=to,
            subject=subject,
            html_body=page.html if page else qe.html_from_text(body),
            text_body=page.text if page else body,
            inline_images=page.images if page else (),
            cc=cc,
            bcc=[sender.email] if (copy_to_me and sender is not None) else [],
            reply_to=sender.email if sender is not None else None,
            from_name=company.display_name if company is not None else None,
            attachments=attachments,
        )
        if not delivery:
            raise MailSendFailed(
                getattr(delivery, "error", None) or "The mail server did not accept the message.", delivery
            )
        record_mail(
            kind="document", status="sent", to_address=to_email,
            from_address=getattr(delivery, "from_address", None), subject=label,
            transport=getattr(delivery, "transport", None),
            detail=getattr(delivery, "reply", None) or "accepted by the mail server",
            task_id=getattr(self.request, "id", None), attempts=_attempt(self),
        )
    except Exception as exc:
        db.rollback()
        _log_failure(self, "document", to_email, exc, subject=label)
        if _is_final_attempt(self) and doc is not None:
            try:
                qe.after_failed(db, doc=doc, to=to, user_id=sender_id, error=str(exc) or type(exc).__name__)
                db.commit()
            except Exception:
                db.rollback()
                log.warning("Could not record the failed quote email", exc_info=True)
        db.close()
        self.retry(exc=exc)
        return None

    # The server has the message. Whatever goes wrong from here is logged and
    # swallowed: a retry would send the customer a second copy.
    try:
        qe.after_accepted(
            db, doc=doc, version=version, to=to, cc=cc, copy_to_me=copy_to_me, user_id=sender_id,
            reply=getattr(delivery, "reply", None), layout=used_layout,
        )
        if reminder:
            from ..services import dunning_service

            dunning_service.record_notice(db, doc=doc, reminder=reminder, to=to, cc=cc, user_id=sender_id)
        db.commit()
    except Exception:
        db.rollback()
        log.warning("The document email was sent but its record could not be written", exc_info=True)
    finally:
        db.close()
    return {"status": "sent", "to": to_email}


@shared_task(bind=True, queue="email_low", max_retries=3, default_retry_delay=60)
def send_purchase_order_email(
    self,
    to_email: str,
    *,
    purchase_order_id: str,
    company_id: str,
    user_id: Optional[str],
    to: list,
    cc: Optional[list] = None,
    copy_to_me: bool = False,
    subject: str,
    body: str,
):
    """Send one issued purchase order to its supplier with its stored PDF.

    The same shape as `send_document_email`: the PDF is checked against its
    hash (a mismatch is neither sent nor retried), a refusing server is
    retried and the last failure tells the sender, and nothing after the
    server accepted the message can send it again.
    """
    import logging
    import uuid as _uuid

    from ..database import SessionLocal
    from ..models.company import Company
    from ..models.purchase_order import PurchaseOrder
    from ..models.user import User
    from ..services import mail_layout_service as mail_layouts
    from ..services import purchase_order_email_service as po_mail
    from ..services import purchase_order_print as order_print
    from ..services import quote_email_service as qe
    from ..services import quote_service as qs
    from ..services.email_service import Attachment, EmailService
    from ..services.mail_log import record_mail

    log = logging.getLogger(__name__)
    cc = list(cc or [])
    order_id = _uuid.UUID(purchase_order_id)
    sender_id = _uuid.UUID(user_id) if user_id else None
    db = SessionLocal()
    order = None
    label = None

    def give_up(reason: str) -> None:
        record_mail(
            kind="document", status="failed", to_address=to_email, subject=label, detail=reason,
            task_id=getattr(self.request, "id", None), attempts=_attempt(self),
        )
        if order is not None:
            try:
                po_mail.after_failed(db, order=order, to=to, user_id=sender_id, error=reason)
                db.commit()
            except Exception:
                db.rollback()
                log.warning("Could not record the failed purchase order email", exc_info=True)
        db.close()

    try:
        order = db.get(PurchaseOrder, order_id)
        if order is None or str(order.company_id) != str(company_id) or not order.pdf_key:
            order = None
            give_up("The order could not be found, so nothing was sent.")
            return {"status": "failed", "reason": "order not found"}
        label = po_mail.log_subject(order)
        if order.status != "issued":
            give_up("This order was cancelled before the email went out, so it was not sent.")
            return {"status": "failed", "reason": "not issued"}
        try:
            pdf = order_print.stored(order)
        except qs.QuoteError as error:
            give_up(str(error))
            return {"status": "failed", "reason": "pdf changed"}

        sender = db.get(User, sender_id) if sender_id else None
        company = db.get(Company, order.company_id)
        designed = None
        try:
            language = po_mail.language_of(db, order)
            net, _vat, gross = po_mail._amounts(db, order)
            designed = mail_layouts.render_for_order(
                db, order.company_id, language=language, number=order.number,
                date=order.order_date.isoformat(), amount=gross or net, net_only=gross is None,
                sender=sender, subject=subject, message=body,
                values=po_mail.values_for(db, order, sender, company, language),
            )
        except Exception:
            db.rollback()
            log.warning("The email layout could not be rendered; sending the plain mail", exc_info=True)
        page, layout = designed if designed else (None, None)
        used_layout = None if layout is None else {"id": str(layout.id), "name": layout.name, "version": layout.version}
        delivery = EmailService().deliver_message(
            to=to,
            subject=subject,
            html_body=page.html if page else qe.html_from_text(body),
            text_body=page.text if page else body,
            inline_images=page.images if page else (),
            cc=cc,
            bcc=[sender.email] if (copy_to_me and sender is not None) else [],
            reply_to=sender.email if sender is not None else None,
            from_name=company.display_name if company is not None else None,
            attachments=[Attachment(po_mail.attachment_name(order), pdf)],
        )
        if not delivery:
            raise MailSendFailed(
                getattr(delivery, "error", None) or "The mail server did not accept the message.", delivery
            )
        record_mail(
            kind="document", status="sent", to_address=to_email,
            from_address=getattr(delivery, "from_address", None), subject=label,
            transport=getattr(delivery, "transport", None),
            detail=getattr(delivery, "reply", None) or "accepted by the mail server",
            task_id=getattr(self.request, "id", None), attempts=_attempt(self),
        )
    except Exception as exc:
        db.rollback()
        _log_failure(self, "document", to_email, exc, subject=label)
        if _is_final_attempt(self) and order is not None:
            try:
                po_mail.after_failed(db, order=order, to=to, user_id=sender_id, error=str(exc) or type(exc).__name__)
                db.commit()
            except Exception:
                db.rollback()
                log.warning("Could not record the failed purchase order email", exc_info=True)
        db.close()
        self.retry(exc=exc)
        return None

    # The server has the message: a retry would send the supplier a second copy.
    try:
        po_mail.after_accepted(
            db, order=order, to=to, cc=cc, copy_to_me=copy_to_me, user_id=sender_id, layout=used_layout,
        )
        db.commit()
    except Exception:
        db.rollback()
        log.warning("The purchase order email was sent but its record could not be written", exc_info=True)
    finally:
        db.close()
    return {"status": "sent", "to": to_email}


@shared_task(bind=True, queue="email_low", max_retries=3, default_retry_delay=60)
def send_call_sheet_email(
    self,
    to_email: str,
    *,
    call_sheet_id: str,
    revision_number: int,
    company_id: str,
    user_id: Optional[str],
    to: str,
    subject: str,
    body: str,
    is_copy: bool = False,
):
    """Send one released call sheet revision to ONE address with its stored PDF attached.

    One message per address, so nobody sees who else got it. The PDF is read
    from the store and checked against the hash written at release; a mismatch
    is not sent and not retried. Once the server HAS accepted the message
    nothing below may send it again: the bookkeeping after it never raises
    into a retry. `is_copy` is the sender's own copy: it writes no log line.
    """
    import logging
    import uuid as _uuid

    from ..database import SessionLocal
    from ..models.call_sheet import CallSheet, CallSheetRevision
    from ..models.company import Company
    from ..models.user import User
    from ..services import callsheet_email_service as ce
    from ..services import mail_attachments
    from ..services import mail_layout_service as mail_layouts
    from ..services import quote_email_service as qe
    from ..services.email_service import Attachment, EmailService
    from ..services.mail_log import record_mail

    log = logging.getLogger(__name__)
    sender_id = _uuid.UUID(user_id) if user_id else None
    db = SessionLocal()
    row = rev = None
    label = None
    try:
        row = db.get(CallSheet, _uuid.UUID(call_sheet_id))
        rev = (
            db.query(CallSheetRevision)
            .filter(CallSheetRevision.call_sheet_id == row.id, CallSheetRevision.number == int(revision_number))
            .first()
            if row is not None
            else None
        )
        if row is None or rev is None or str(row.company_id) != str(company_id):
            record_mail(
                kind="call_sheet", status="failed", to_address=to_email,
                detail="The call sheet could not be found, so nothing was sent.",
                task_id=getattr(self.request, "id", None), attempts=_attempt(self),
            )
            return {"status": "failed", "reason": "call sheet not found"}
        label = ce.log_subject(row, rev)
        try:
            pdf = ce.fetch_pdf(rev)
        except qe.StoredPdfMismatch:
            error = "The stored PDF of this call sheet no longer matches the file made at release, so it was not sent. Tell your administrator."
            record_mail(
                kind="call_sheet", status="failed", to_address=to_email, subject=label, detail=error,
                task_id=getattr(self.request, "id", None), attempts=_attempt(self),
            )
            if not is_copy:
                ce.after_failed(db, row=row, rev=rev, to=to, user_id=sender_id, error=error, project_id=row.project_id)
                db.commit()
            return {"status": "failed", "reason": "pdf changed"}

        sender = db.get(User, sender_id) if sender_id else None
        company = db.get(Company, row.company_id)
        language = ce.mail_language(row)
        page = mail_layouts.dressed(
            db, row.company_id, "call_sheet", language, sender=sender, subject=subject, message=body,
            facts=lambda: ce.facts_of(db, row, rev, language),
        )
        delivery = EmailService().deliver_message(
            to=[to],
            subject=subject,
            html_body=page.html if page else qe.html_from_text(body),
            text_body=page.text if page else body,
            inline_images=page.images if page else (),
            cc=[],
            bcc=[],
            reply_to=sender.email if sender is not None else None,
            from_name=company.display_name if company is not None else None,
            attachments=[Attachment(ce.attachment_name(row, rev), pdf)],
        )
        if not delivery:
            raise MailSendFailed(
                getattr(delivery, "error", None) or "The mail server did not accept the message.", delivery
            )
        record_mail(
            kind="call_sheet", status="sent", to_address=to_email,
            from_address=getattr(delivery, "from_address", None), subject=label,
            transport=getattr(delivery, "transport", None),
            detail=getattr(delivery, "reply", None) or "accepted by the mail server",
            task_id=getattr(self.request, "id", None), attempts=_attempt(self),
        )
    except Exception as exc:
        db.rollback()
        _log_failure(self, "call_sheet", to_email, exc, subject=label)
        if _is_final_attempt(self) and row is not None and rev is not None and not is_copy:
            try:
                ce.after_failed(
                    db, row=row, rev=rev, to=to, user_id=sender_id, error=str(exc) or type(exc).__name__,
                    project_id=row.project_id,
                )
                db.commit()
            except Exception:
                db.rollback()
                log.warning("Could not record the failed call sheet email", exc_info=True)
        db.close()
        self.retry(exc=exc)
        return None

    # The server has the message. Whatever goes wrong from here is logged and
    # swallowed: a retry would send the crew member a second copy.
    try:
        if not is_copy:
            ce.after_accepted(db, row=row, rev=rev, to=to, user_id=sender_id)
            db.commit()
    except Exception:
        db.rollback()
        log.warning("The call sheet email was sent but its record could not be written", exc_info=True)
    finally:
        db.close()
    return {"status": "sent", "to": to_email}



@shared_task(bind=True, queue="email_low", max_retries=3, default_retry_delay=60)
def send_crew_link_email(
    self,
    to_email: str,
    *,
    link_id: str,
    company_id: str,
    user_id: Optional[str],
    to: str,
    subject: str,
    body: str,
    kind: str = "ask",
):
    """Send ONE crew member the message that carries their confirm link.

    One message per address. Once the server HAS accepted the message nothing
    below may send it again: the bookkeeping after it never raises into a retry.
    """
    import logging
    import uuid as _uuid

    from ..database import SessionLocal
    from ..models.company import Company
    from ..models.crew import CrewAssignment
    from ..models.crew_link import CrewLink
    from ..models.party import Party
    from ..models.user import User
    from ..services import crew_link_email_service as ce
    from ..services import crew_link_service as links
    from ..services import mail_attachments
    from ..services import mail_layout_service as mail_layouts
    from ..services import quote_email_service as qe
    from ..services.email_service import EmailService
    from ..services.mail_log import record_mail

    log = logging.getLogger(__name__)
    sender_id = _uuid.UUID(user_id) if user_id else None
    db = SessionLocal()
    link = assignment = None
    label = {
        "remind": "Crew confirm link reminder",
        "booked": "Crew booking confirmation",
        "filled": "Crew not needed this time",
    }.get(kind, "Crew confirm link")
    try:
        link = db.get(CrewLink, _uuid.UUID(link_id))
        assignment = db.get(CrewAssignment, link.assignment_id) if link is not None else None
        if link is None or assignment is None or str(link.company_id) != str(company_id) or link.revoked_at is not None:
            record_mail(
                kind="crew_link", status="failed", to_address=to_email, subject=label,
                detail="The link was replaced or removed, so nothing was sent.",
                task_id=getattr(self.request, "id", None), attempts=_attempt(self),
            )
            return {"status": "failed", "reason": "link not found"}
        sender = db.get(User, sender_id) if sender_id else None
        company = db.get(Company, link.company_id)
        terms = links.terms_for(db, assignment, creator=sender)

        def facts() -> dict:
            token = links.token_of(link)
            return {
                "summary": ce.mail_facts(terms, kind),
                # "Not this time" sends nobody to a page.
                "link": links.address(token) if token and kind != "filled" else None,
                "values": ce.mail_values(ce.person_of(db.get(Party, assignment.party_id)), terms.project_name, terms.language),
            }

        page = mail_layouts.dressed(
            db, link.company_id, "crew", terms.language, sender=sender, subject=subject, message=body, facts=facts
        )
        delivery = EmailService().deliver_message(
            to=[to],
            subject=subject,
            html_body=page.html if page else qe.html_from_text(body),
            text_body=page.text if page else body,
            inline_images=page.images if page else (),
            cc=[],
            bcc=[],
            reply_to=sender.email if sender is not None else None,
            from_name=company.display_name if company is not None else None,
            attachments=[],
        )
        if not delivery:
            raise MailSendFailed(
                getattr(delivery, "error", None) or "The mail server did not accept the message.", delivery
            )
        record_mail(
            kind="crew_link", status="sent", to_address=to_email,
            from_address=getattr(delivery, "from_address", None), subject=label,
            transport=getattr(delivery, "transport", None),
            detail=getattr(delivery, "reply", None) or "accepted by the mail server",
            task_id=getattr(self.request, "id", None), attempts=_attempt(self),
        )
    except Exception as exc:
        db.rollback()
        _log_failure(self, "crew_link", to_email, exc, subject=label)
        if _is_final_attempt(self) and link is not None and assignment is not None:
            try:
                ce.after_failed(
                    db, link=link, assignment=assignment, to=to, user_id=sender_id,
                    error=str(exc) or type(exc).__name__,
                )
                db.commit()
            except Exception:
                db.rollback()
                log.warning("Could not record the failed crew link email", exc_info=True)
        db.close()
        self.retry(exc=exc)
        return None

    # The server has the message; a retry would send a second copy.
    try:
        ce.after_accepted(db, link=link, assignment=assignment, to=to, user_id=sender_id, kind=kind)
        db.commit()
    except Exception:
        db.rollback()
        log.warning("The crew link email was sent but its record could not be written", exc_info=True)
    finally:
        db.close()
    return {"status": "sent"}


@shared_task(bind=True, queue="email_low", max_retries=3, default_retry_delay=60)
def send_call_sheet_update_email(self, to_email: str, *, delivery_id: str):
    """Send ONE crew member the approved call sheet: the stored PDF and their own link (CL1).

    A delivery that is already `sent` is skipped, so a duplicate task never mails twice. The
    approval's wording, the person's name and link are built at send time, and a stopped
    approval or a replaced link sends nothing. Once the server HAS accepted the message
    nothing below may send it again: the bookkeeping after it never raises into a retry.
    """
    import logging
    import uuid as _uuid

    from ..database import SessionLocal
    from ..models.call_sheet_approval import CallSheetDelivery
    from ..models.company import Company
    from ..models.user import User
    from ..services import callsheet_approval_service as approvals
    from ..services import callsheet_email_service as ce
    from ..services import crew_link_email_service as crews
    from ..services import mail_attachments
    from ..services import mail_layout_service as mail_layouts
    from ..services import quote_email_service as qe
    from ..services.email_service import Attachment, EmailService
    from ..services.mail_log import record_mail

    log = logging.getLogger(__name__)
    db = SessionLocal()
    delivery = message = None
    label = None
    try:
        delivery = db.get(CallSheetDelivery, _uuid.UUID(delivery_id))
        if delivery is None:
            record_mail(
                kind="call_sheet", status="failed", to_address=to_email,
                detail="The delivery could not be found, so nothing was sent.",
                task_id=getattr(self.request, "id", None), attempts=_attempt(self),
            )
            return {"status": "failed", "reason": "delivery not found"}
        if delivery.state == "sent":
            return {"status": "skipped", "reason": "already sent"}
        message = approvals.message_for(db, delivery)
        if message is None:
            delivery.state = "failed"
            delivery.error = "The approval was stopped or the link was replaced, so nothing was sent."
            db.commit()
            record_mail(
                kind="call_sheet", status="failed", to_address=to_email,
                detail=delivery.error, task_id=getattr(self.request, "id", None), attempts=_attempt(self),
            )
            return {"status": "failed", "reason": "approval stopped"}
        label = ce.log_subject(message.row, message.rev)
        try:
            pdf = ce.fetch_pdf(message.rev)
        except qe.StoredPdfMismatch:
            error = "The stored PDF of this call sheet no longer matches the file made at release, so it was not sent. Tell your administrator."
            record_mail(
                kind="call_sheet", status="failed", to_address=to_email, subject=label, detail=error,
                task_id=getattr(self.request, "id", None), attempts=_attempt(self),
            )
            approvals.after_failed(db, delivery, message, error)
            db.commit()
            return {"status": "failed", "reason": "pdf changed"}

        sender = db.get(User, message.approval.approved_by) if message.approval.approved_by else None
        company = db.get(Company, message.row.company_id)
        language = ce.mail_language(message.row)

        def facts() -> dict:
            out = ce.facts_of(db, message.row, message.rev, language, link=message.link)
            if message.person is not None:
                out["values"] = crews.mail_values(crews.person_of(message.person), out["values"]["project_name"], language)
            return out

        page = mail_layouts.dressed(
            db, message.row.company_id, "call_sheet", language, sender=sender, subject=message.subject,
            message=message.body, facts=facts,
        )
        sent = EmailService().deliver_message(
            to=[message.to],
            subject=message.subject,
            html_body=page.html if page else qe.html_from_text(message.body),
            text_body=page.text if page else message.body,
            inline_images=page.images if page else (),
            cc=[],
            bcc=[],
            reply_to=sender.email if sender is not None else None,
            from_name=company.display_name if company is not None else None,
            attachments=[Attachment(message.attachment_name, pdf)],
        )
        if not sent:
            raise MailSendFailed(getattr(sent, "error", None) or "The mail server did not accept the message.", sent)
        record_mail(
            kind="call_sheet", status="sent", to_address=to_email,
            from_address=getattr(sent, "from_address", None), subject=label,
            transport=getattr(sent, "transport", None),
            detail=getattr(sent, "reply", None) or "accepted by the mail server",
            task_id=getattr(self.request, "id", None), attempts=_attempt(self),
        )
    except Exception as exc:
        db.rollback()
        _log_failure(self, "call_sheet", to_email, exc, subject=label)
        if _is_final_attempt(self) and delivery is not None:
            try:
                delivery = db.get(CallSheetDelivery, delivery.id)
                approvals.after_failed(db, delivery, message, str(exc) or type(exc).__name__)
                db.commit()
            except Exception:
                db.rollback()
                log.warning("Could not record the failed call sheet update email", exc_info=True)
        db.close()
        self.retry(exc=exc)
        return None

    # The server has the message; a retry would send a second copy.
    try:
        approvals.after_accepted(db, delivery, message)
        db.commit()
    except Exception:
        db.rollback()
        log.warning("The call sheet update email was sent but its record could not be written", exc_info=True)
    finally:
        db.close()
    return {"status": "sent"}


@shared_task(bind=True, queue="email_low", max_retries=3, default_retry_delay=60)
def send_page_email(
    self,
    to_email: str,
    *,
    kind: str,
    entity_id: str,
    company_id: str,
    user_id: Optional[str],
    send_id: str,
    to: list,
    subject: str,
    body: str,
    attachment: dict,
    facts: dict,
    cc: Optional[list] = None,
    copy_to_me: bool = False,
):
    """Send an order confirmation, delivery note, equipment list or letter (DD7).

    The same shape as `send_purchase_order_email`: the PDF is checked against
    its hash, a page deleted or cancelled meanwhile does not go out, a refusing
    server is retried, and nothing after the server accepted the message can
    send it again.
    """
    import logging
    import uuid as _uuid

    from ..database import SessionLocal
    from ..models.company import Company
    from ..models.user import User
    from ..services import mail_attachments
    from ..services import mail_layout_service as mail_layouts
    from ..services import page_email_service as pages
    from ..services import quote_email_service as qe
    from ..services import quote_service as qs
    from ..services.email_service import Attachment, EmailService
    from ..services.mail_log import record_mail

    log = logging.getLogger(__name__)
    cc = list(cc or [])
    ids = dict(
        kind=kind, entity_id=_uuid.UUID(entity_id), company_id=_uuid.UUID(company_id),
        user_id=_uuid.UUID(user_id) if user_id else None, send_id=send_id,
    )
    label = facts["log_subject"]
    db = SessionLocal()

    def failed(reason: str) -> None:
        try:
            pages.after_failed(db, **ids, to=to, error=reason, subject=label, link=facts["link"])
            db.commit()
        except Exception:
            db.rollback()
            log.warning("Could not record the failed %s email", kind, exc_info=True)

    def give_up(reason: str) -> None:
        record_mail(
            kind="document", status="failed", to_address=to_email, subject=label, detail=reason,
            task_id=getattr(self.request, "id", None), attempts=_attempt(self),
        )
        failed(reason)
        db.close()

    try:
        row = db.get(pages.MODELS[kind], ids["entity_id"])
        if (
            row is None or row.company_id != ids["company_id"] or getattr(row, "status", None) == "cancelled"
            or getattr(row, "deleted_at", None) is not None
        ):
            give_up("It was deleted or cancelled before the email went out, so it was not sent.")
            return {"status": "failed", "reason": "gone"}
        try:
            pdf = mail_attachments.fetch(attachment["key"], attachment["sha256"])
        except qs.QuoteError as error:
            give_up(f"{error} Nothing was sent.")
            return {"status": "failed", "reason": "pdf changed"}

        sender = db.get(User, ids["user_id"]) if ids["user_id"] else None
        company = db.get(Company, ids["company_id"])
        designed = mail_layouts.render_for_page(
            db, ids["company_id"], kind, language=facts["language"], number=facts["number"], date=facts["date"],
            amount=facts["amount"], sender=sender, subject=subject, message=body, values=facts["values"],
        )
        page, layout = designed if designed else (None, None)
        used_layout = None if layout is None else {"id": str(layout.id), "name": layout.name, "version": layout.version}
        delivery = EmailService().deliver_message(
            to=to,
            subject=subject,
            html_body=page.html if page else qe.html_from_text(body),
            text_body=page.text if page else body,
            inline_images=page.images if page else (),
            cc=cc,
            bcc=[sender.email] if (copy_to_me and sender is not None) else [],
            reply_to=sender.email if sender is not None else None,
            from_name=company.display_name if company is not None else None,
            attachments=[Attachment(attachment["name"], pdf, attachment.get("mime") or "application/pdf")],
        )
        if not delivery:
            raise MailSendFailed(
                getattr(delivery, "error", None) or "The mail server did not accept the message.", delivery
            )
        record_mail(
            kind="document", status="sent", to_address=to_email,
            from_address=getattr(delivery, "from_address", None), subject=label,
            transport=getattr(delivery, "transport", None),
            detail=getattr(delivery, "reply", None) or "accepted by the mail server",
            task_id=getattr(self.request, "id", None), attempts=_attempt(self),
        )
    except Exception as exc:
        db.rollback()
        _log_failure(self, "document", to_email, exc, subject=label)
        if _is_final_attempt(self):
            failed(str(exc) or type(exc).__name__)
        db.close()
        self.retry(exc=exc)
        return None

    # The server has the message: a retry would send a second copy.
    try:
        pages.after_accepted(db, **ids, to=to, cc=cc, layout=used_layout)
        db.commit()
    except Exception:
        db.rollback()
        log.warning("The %s email was sent but its record could not be written", kind, exc_info=True)
    finally:
        db.close()
    return {"status": "sent", "to": to_email}
