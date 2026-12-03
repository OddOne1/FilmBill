"""Superadmin-only mail configuration.

**No public read path, by design.** This is the whole reason these fields
don't live on SiteSettings: `GET /site-settings` is unauthenticated (it
backs login-page branding), and a route that was never meant to carry
secrets must never start carrying them. Both endpoints here go through
`require_admin`.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..middleware.auth import get_current_user
from ..models.user import User, UserGlobalRole
from ..models.email_settings import EmailSettings
from ..models.mail_log import MailLog
from ..schemas.email_settings import (
    EmailSettingsResponse,
    EmailSettingsUpdate,
    MailConfigInEffect,
    MailFieldInEffect,
    MailLogEntry,
    MailLogPage,
    TestEmailRequest,
    TestEmailResponse,
)
from ..services import audit
from ..services.secrets_service import decrypt_secret, encrypt_secret
from ..services.email_config import (
    SMTP_SECURITY_IMPLICIT_TLS,
    SMTP_SECURITY_MODES,
    SMTP_SECURITY_NONE,
    resolve_mail_config,
)
from ..services.mail_log import MAIL_KINDS, MAIL_STATUSES, record_mail, transport_label
from .users import require_admin

logger = logging.getLogger(__name__)

router = APIRouter(tags=["email-settings"])

# Plain (non-secret) columns that a PATCH may write directly. Secrets are
# handled separately below — they must never be blanked by an omitted or
# empty form field.
PLAIN_FIELDS = (
    "mail_provider",
    "mail_from_address",
    "mail_from_name",
    "aws_mail_access_key_id",
    "aws_mail_region",
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_use_tls",
    "smtp_security",
)


def require_admin_or_404(current_user: User = Depends(get_current_user)) -> User:
    """The M1 routes answer 404 to anyone but an instance admin.

    404 rather than the 403 of the two older routes above: a route somebody
    may not use is a route that, as far as they are concerned, does not
    exist (CLAUDE.md, "missing permission → 404").
    """
    if current_user.role != UserGlobalRole.superadmin:
        raise HTTPException(status_code=404, detail="Not found")
    return current_user


def _get_or_create(db: Session) -> EmailSettings:
    row = db.query(EmailSettings).first()
    if not row:
        row = EmailSettings()
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _to_response(row: EmailSettings) -> EmailSettingsResponse:
    effective = resolve_mail_config(row)
    # "Using env fallback" is judged on the fields that actually decide
    # where mail goes, not on cosmetic ones like from-name.
    overridden = any(
        getattr(row, f) is not None
        for f in ("mail_provider", "mail_from_address", "smtp_host", "aws_mail_access_key_id")
    ) or row.smtp_password_encrypted is not None or row.aws_mail_secret_access_key_encrypted is not None

    return EmailSettingsResponse(
        mail_provider=row.mail_provider,
        mail_from_address=row.mail_from_address,
        mail_from_name=row.mail_from_name,
        aws_mail_access_key_id=row.aws_mail_access_key_id,
        aws_mail_secret_access_key_set=bool(row.aws_mail_secret_access_key_encrypted),
        aws_mail_region=row.aws_mail_region,
        smtp_host=row.smtp_host,
        smtp_port=row.smtp_port,
        smtp_user=row.smtp_user,
        smtp_password_set=bool(row.smtp_password_encrypted),
        smtp_use_tls=row.smtp_use_tls,
        smtp_security=row.smtp_security,
        effective_smtp_security=effective.smtp_security,
        effective_provider=effective.provider,
        effective_from_address=effective.from_address,
        effective_smtp_host=effective.smtp_host,
        using_env_fallback=not overridden,
    )


@router.get("/email-settings", response_model=EmailSettingsResponse)
def get_email_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return _to_response(_get_or_create(db))


@router.patch("/email-settings", response_model=EmailSettingsResponse)
def update_email_settings(
    body: EmailSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    row = _get_or_create(db)
    fields_set = body.model_fields_set

    for field in PLAIN_FIELDS:
        if field in fields_set:
            value = getattr(body, field)
            # Empty string means "clear this override, fall back to env" —
            # distinct from not sending the field at all, which leaves it be.
            if isinstance(value, str) and value.strip() == "":
                value = None
            setattr(row, field, value)

    if body.mail_provider is not None and body.mail_provider not in ("ses", "smtp"):
        raise HTTPException(status_code=400, detail="mail_provider must be 'ses' or 'smtp'")

    # validated AFTER the write loop above, same as mail_provider
    # right above it, so the two behave identically. An empty string has
    # already become None there, which is the legitimate "clear this
    # override" case and must not be rejected here.
    if row.smtp_security is not None and row.smtp_security not in SMTP_SECURITY_MODES:
        raise HTTPException(
            status_code=400,
            detail="smtp_security must be one of: " + ", ".join(SMTP_SECURITY_MODES),
        )

    # Secrets: only overwrite on a real non-empty value, or clear on the
    # explicit flag. A form that re-submits an empty password box must not
    # destroy a working credential.
    if body.smtp_password_clear:
        row.smtp_password_encrypted = None
    elif body.smtp_password and body.smtp_password.strip():
        row.smtp_password_encrypted = encrypt_secret(body.smtp_password)

    if body.aws_mail_secret_access_key_clear:
        row.aws_mail_secret_access_key_encrypted = None
    elif body.aws_mail_secret_access_key and body.aws_mail_secret_access_key.strip():
        row.aws_mail_secret_access_key_encrypted = encrypt_secret(body.aws_mail_secret_access_key)

    db.commit()
    db.refresh(row)
    return _to_response(row)


@router.post("/email-settings/test", response_model=TestEmailResponse)
def send_test_email(
    body: TestEmailRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Send a real message through whatever config is currently in effect.

    Sent synchronously rather than via Celery on purpose: the entire point
    is to surface the provider's own error text back to the admin, and a
    fire-and-forget task would swallow exactly the message they need.
    """
    from ..services.email_service import EmailService

    to_email = (body.to_email or "").strip()
    if not to_email or "@" not in to_email:
        raise HTTPException(status_code=400, detail="Enter a valid email address")

    subject = "FilmBill test email"
    # Constructed fresh so it picks up settings saved moments ago rather
    # than whatever the long-lived singleton resolved at import time.
    service = EmailService()
    # `deliver` never raises: a provider's auth error (SMTP 535 and friends)
    # comes back as its own text, which is the whole diagnostic value here.
    delivery = service.deliver(
        to_email,
        subject,
        "<html><body style=\"font-family: Arial, sans-serif;\">"
        "<h2>It works</h2>"
        "<p>Your FilmBill mail settings are configured correctly.</p>"
        "</body></html>",
        "Your FilmBill mail settings are configured correctly.",
    )
    where = server_label(service.config)
    record_mail(
        kind="test",
        status="sent" if delivery else "failed",
        to_address=to_email,
        from_address=delivery.from_address,
        subject=subject,
        transport=delivery.transport,
        detail=delivery.reply if delivery else delivery.error,
        attempts=1,
        user_id=current_user.id,
    )

    if not delivery:
        return TestEmailResponse(
            success=False,
            detail=f"{where} did not accept the test email: {delivery.error}",
            transport=delivery.transport,
            from_address=delivery.from_address,
        )
    return TestEmailResponse(
        success=True,
        detail=(
            f"Accepted by {where} as {delivery.from_address} for {to_email}. "
            f"The mail server's reply: {delivery.reply}. "
            "Accepted means the server took the message; it does not show that "
            "it arrived. See Recent mail below."
        ),
        transport=delivery.transport,
        from_address=delivery.from_address,
        reply=delivery.reply,
    )


# ─── M1: what is in effect right now ───────────────────────────────────────

#: How each encryption mode is named on screen.
SECURITY_LABELS = {
    "starttls": "STARTTLS",
    SMTP_SECURITY_IMPLICIT_TLS: "TLS",
    SMTP_SECURITY_NONE: "no encryption",
}

#: Every column "Use server defaults" clears — every mail setting, and
#: nothing that is not one. `id` and the timestamps are the row's own.
MAIL_COLUMNS = PLAIN_FIELDS + (
    "smtp_password_encrypted",
    "aws_mail_secret_access_key_encrypted",
)


def _saved(value) -> bool:
    """The same rule `email_config._pick` applies: None or blank is unset."""
    if value is None:
        return False
    if isinstance(value, str) and value.strip() == "":
        return False
    return True


def _server_default_label() -> str:
    env = resolve_mail_config(None)
    if env.provider == "ses":
        return f"Amazon SES, {env.aws_region}"
    return f"{env.smtp_host or '(no host)'}:{env.smtp_port}"


def server_label(config) -> str:
    """`smtp.office365.com:587 (STARTTLS)` / `Amazon SES (eu-central-1)`."""
    if config.provider == "ses":
        return f"Amazon SES ({config.aws_region})"
    security = SECURITY_LABELS.get(config.smtp_security, config.smtp_security)
    return f"{config.smtp_host or '(no host)'}:{config.smtp_port} ({security})"


def mail_config_in_effect(row: Optional[EmailSettings]) -> MailConfigInEffect:
    """What `load_mail_config()` resolves to, field by field, with origins.

    Built from `resolve_mail_config` itself, so the box can never disagree
    with what a send uses: the values are the resolver's, and only the
    "saved here / server default" label is worked out here, by the same
    None-or-blank rule the resolver applies.
    """
    effective = resolve_mail_config(row)
    env = resolve_mail_config(None)

    def origin(*columns) -> str:
        if row is None:
            return "server_default"
        return "saved" if any(_saved(getattr(row, c)) for c in columns) else "server_default"

    def secret_origin(column) -> str:
        if row is None:
            return "server_default"
        # A stored secret that no longer decrypts falls back to the
        # environment in the resolver; it is a server default here too.
        return "saved" if decrypt_secret(getattr(row, column)) else "server_default"

    fields = [
        MailFieldInEffect(field="provider", label="Provider", value=effective.provider, origin=origin("mail_provider")),
    ]
    if effective.provider == "ses":
        fields += [
            MailFieldInEffect(field="aws_region", label="Region", value=effective.aws_region, origin=origin("aws_mail_region")),
            MailFieldInEffect(field="aws_access_key_id", label="Access key ID", value=effective.aws_access_key_id, origin=origin("aws_mail_access_key_id")),
            MailFieldInEffect(
                field="aws_secret_access_key",
                label="Secret access key",
                value="set" if effective.aws_secret_access_key else "not set",
                origin=secret_origin("aws_mail_secret_access_key_encrypted"),
            ),
        ]
    else:
        fields += [
            MailFieldInEffect(field="smtp_host", label="Host", value=effective.smtp_host, origin=origin("smtp_host")),
            MailFieldInEffect(field="smtp_port", label="Port", value=str(effective.smtp_port) if effective.smtp_port is not None else None, origin=origin("smtp_port")),
            MailFieldInEffect(
                field="smtp_security",
                label="Security",
                value=SECURITY_LABELS.get(effective.smtp_security, effective.smtp_security),
                origin=origin("smtp_security", "smtp_use_tls"),
            ),
            MailFieldInEffect(field="smtp_user", label="User name", value=effective.smtp_user, origin=origin("smtp_user")),
            MailFieldInEffect(
                field="smtp_password",
                label="Password",
                value="set" if effective.smtp_password else "not set",
                origin=secret_origin("smtp_password_encrypted"),
            ),
        ]
    fields += [
        MailFieldInEffect(field="from_address", label="From address", value=effective.from_address, origin=origin("mail_from_address")),
        MailFieldInEffect(field="from_name", label="From name", value=effective.from_name, origin=origin("mail_from_name")),
    ]

    if effective.provider != env.provider:
        overrides = True
    elif effective.provider == "ses":
        overrides = effective.aws_region != env.aws_region
    else:
        overrides = (effective.smtp_host, effective.smtp_port) != (env.smtp_host, env.smtp_port)
    default = _server_default_label()
    return MailConfigInEffect(
        provider=effective.provider,
        transport=transport_label(effective),
        fields=fields,
        server_default=default,
        overrides_server_default=overrides,
        override_note=(
            f"These saved settings override the server's default ({default})." if overrides else None
        ),
    )


@router.get("/email-settings/effective", response_model=MailConfigInEffect)
def get_mail_config_in_effect(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin_or_404),
):
    """The box "In effect right now" on Settings → Email & SMTP."""
    return mail_config_in_effect(db.query(EmailSettings).first())


@router.post("/email-settings/use-server-defaults", response_model=MailConfigInEffect)
def use_server_defaults(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin_or_404),
):
    """Clear every saved mail setting so the server's environment applies.

    Clears exactly the mail columns of the one `email_settings` row and
    nothing else — site settings, branding and the rest are other tables.
    Audited, in this transaction. The row itself stays: a later save fills
    it again.
    """
    row = db.query(EmailSettings).first()
    if row is not None:
        before = audit.snapshot(row, PLAIN_FIELDS)
        before["smtp_password_set"] = row.smtp_password_encrypted is not None
        before["aws_mail_secret_access_key_set"] = row.aws_mail_secret_access_key_encrypted is not None
        for column in MAIL_COLUMNS:
            setattr(row, column, None)
        after = audit.snapshot(row, PLAIN_FIELDS)
        after["smtp_password_set"] = False
        after["aws_mail_secret_access_key_set"] = False
        audit.record(
            db,
            audit.actor_from(request, user=current_user),
            row,
            "email_settings_reset_to_server_defaults",
            before=before,
            after=after,
        )
        db.commit()
        db.refresh(row)
    return mail_config_in_effect(row)


# ─── M1: the mail log ──────────────────────────────────────────────────────


@router.get("/mail-log", response_model=MailLogPage)
def list_mail_log(
    kind: Optional[str] = Query(None),
    status_: Optional[str] = Query(None, alias="status"),
    q: Optional[str] = Query(None, max_length=200),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin_or_404),
):
    """Recent mail, newest first. Admin only; there are no write routes.

    The only place that says why a mail was not sent (`not_sent` rows).
    """
    if kind is not None and kind not in MAIL_KINDS:
        raise HTTPException(status_code=400, detail="Choose one of the listed kinds of mail.")
    if status_ is not None and status_ not in MAIL_STATUSES:
        raise HTTPException(status_code=400, detail="Choose one of the listed statuses.")
    query = db.query(MailLog)
    if kind:
        query = query.filter(MailLog.kind == kind)
    if status_:
        query = query.filter(MailLog.status == status_)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                MailLog.to_address.ilike(like),
                MailLog.subject.ilike(like),
                MailLog.detail.ilike(like),
            )
        )
    total = query.count()
    rows = (
        query.order_by(MailLog.created_at.desc(), MailLog.updated_at.desc(), MailLog.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return MailLogPage(
        items=[MailLogEntry.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
