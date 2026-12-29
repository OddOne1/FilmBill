import logging
import re
import smtplib
from dataclasses import dataclass
from email import encoders
from email.mime.base import MIMEBase
from email.mime.image import MIMEImage
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Optional, Sequence
import boto3
from botocore.exceptions import ClientError
from ..config import settings
from .email_config import (
    load_mail_config,
    SMTP_SECURITY_IMPLICIT_TLS,
    SMTP_SECURITY_STARTTLS,
)

logger = logging.getLogger(__name__)


def email_logo_url() -> Optional[str]:
    """Absolute URL of the site's custom logo for use in an email body, or
    None when no logo is configured.

    Deliberately NOT `proxy_url_for` (routers/files.py): that returns a
    *relative*, token-authenticated URL that expires after 24 hours. Neither
    works in an email -- there is no current page for a relative URL to
    resolve against, and a 24h expiry breaks the image in every email older
    than a day. `/site-settings/logo-image` is unauthenticated and
    non-expiring for exactly this reason.

    `frontend_url` + "/api" is how the browser reaches this API in this
    deployment (Traefik routes the /api prefix to the api container) -- the
    same construction app/layout.tsx uses for the favicon.

    Uses logo_light_s3_key only: email bodies are read on a white
    background. Returning None (rather than a URL that 404s) is what lets
    callers omit the <img> entirely instead of showing a broken-image icon.
    """
    # Imported lazily to keep this module import-light for the Celery
    # workers, and to avoid a models <-> services import cycle.
    from ..database import SessionLocal
    from ..models.site_settings import SiteSettings

    db = SessionLocal()
    try:
        site_settings = db.query(SiteSettings).first()
        has_logo = bool(site_settings and site_settings.logo_light_s3_key)
    except Exception as e:
        # A branding lookup must never be the reason an email fails to send.
        logger.warning("Could not resolve email logo: %s", e)
        return None
    finally:
        db.close()

    if not has_logo:
        return None
    return f"{settings.frontend_url}/api/site-settings/logo-image"


#: The app's own light accent and the text on it (`DEFAULT_LIGHT_TOKENS` in the web app).
_ACCENT, _ON_ACCENT = "#233e7e", "#f2ecda"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _luminance(colour: str) -> float:
    def channel(value: int) -> float:
        share = value / 255
        return share / 12.92 if share <= 0.04045 else ((share + 0.055) / 1.055) ** 2.4

    r, g, b = (channel(int(colour[i : i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def email_colours() -> dict[str, str]:
    """The colours of the login and account mails: the light accent of
    Settings, Branding, else the app's own.

    `accent` fills the button, `on_accent` is its text, `ink` is the accent as
    text on white (dark instead, when the accent is too pale to read there) and
    `tint` is the box behind a code. Only a `#rrggbb` value is used: the string
    goes into a style sheet."""
    from ..database import SessionLocal
    from ..models.site_settings import SiteSettings

    chosen: dict = {}
    db = SessionLocal()
    try:
        row = db.query(SiteSettings).first()
        chosen = ((row.theme_colors or {}).get("light") or {}) if row else {}
    except Exception as e:
        # A branding lookup must never be the reason an email fails to send.
        logger.warning("Could not resolve email colours: %s", e)
    finally:
        db.close()

    accent = str(chosen.get("accent") or "")
    if not _HEX.match(accent):
        accent, on_accent = _ACCENT, _ON_ACCENT
    else:
        on_accent = str(chosen.get("accentForeground") or "")
        if not _HEX.match(on_accent):
            on_accent = "#000000" if _luminance(accent) > 0.18 else "#ffffff"
    # 3:1 against white is what large or bold text needs.
    ink = accent if 1.05 / (_luminance(accent) + 0.05) >= 3 else "#1a1a1a"
    tint = "#" + "".join(f"{round(int(accent[i : i + 2], 16) * 0.08 + 255 * 0.92):02x}" for i in (1, 3, 5))
    return {"accent": accent, "on_accent": on_accent, "ink": ink, "tint": tint}


def _logo_img_tag() -> str:
    """A centered <img> for the top of an email body, or "" if no logo is
    configured. Inline styles only -- email clients strip <style> blocks."""
    url = email_logo_url()
    if not url:
        return ""
    return (
        '<div style="text-align: center; margin-bottom: 24px;">'
        f'<img src="{url}" alt="" '
        'style="max-height: 48px; max-width: 220px; border: 0;" />'
        "</div>"
    )


@dataclass
class Delivery:
    """What happened to one send, for the mail log (M1).

    Truthy when the server accepted the message, so every caller that
    checks `if not sent:` keeps working. `reply` is the server's own reply
    line ("250 2.0.0 OK …" or the SES message id); `error` the provider's
    error text. **Accepted is not delivered**: the server took the message,
    which says nothing about whether it reached the inbox.
    """

    ok: bool
    transport: Optional[str] = None
    from_address: Optional[str] = None
    reply: Optional[str] = None
    error: Optional[str] = None

    def __bool__(self) -> bool:
        return bool(self.ok)


@dataclass
class Attachment:
    """One file on a message (Q3: a quote's PDF)."""

    filename: str
    content: bytes
    mime_type: str = "application/pdf"


def _reply_text(code, resp) -> str:
    if isinstance(resp, (bytes, bytearray)):
        resp = resp.decode("utf-8", errors="replace")
    return f"{code} {resp}".strip()


class EmailService:
    """
    Email service that supports both AWS SES and standard SMTP.
    Auto-detects based on mail_provider setting in config.
    """
    
    def __init__(self):
        # Resolved per instance from the DB singleton, falling back to env
        # vars field-by-field (services/email_config.py). Note the module
        # still exports a long-lived `email_service` singleton at the bottom
        # of this file -- that one caches whatever config existed when the
        # process started, which is why `refresh()` exists and why the
        # settings-test endpoint constructs its own EmailService.
        self.config = load_mail_config()
        self.provider = self.config.provider
        self.from_address = self.config.from_address
        self.from_name = self.config.from_name
        #: Set by the last send: the server's reply line, or its error.
        self.last_reply: Optional[str] = None
        self.last_error: Optional[str] = None

    def transport_label(self) -> Optional[str]:
        """`smtp host:port security` or `ses region` — never a credential."""
        from .mail_log import transport_label

        return transport_label(self.config)

    def deliver(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: Optional[str] = None,
    ) -> Delivery:
        """`send_email`, reporting what the server said. Never raises."""
        self.last_reply = None
        self.last_error = None
        base = dict(
            transport=self.transport_label(),
            from_address=self.from_address,
        )
        try:
            ok = self.send_email(to_email, subject, html_body, text_body)
        except Exception as exc:
            return Delivery(ok=False, error=str(exc) or type(exc).__name__, **base)
        if ok:
            return Delivery(ok=True, reply=self.last_reply or "accepted (the server sent no reply text)", **base)
        return Delivery(
            ok=False,
            error=self.last_error or "The mail server did not accept the message.",
            **base,
        )

    def refresh(self) -> None:
        """Re-read configuration. Called after an admin saves new settings
        so a running worker doesn't keep using stale credentials until it
        restarts."""
        self.__init__()

    def _get_ses_client(self):
        """Create AWS SES client."""
        return boto3.client(
            "ses",
            aws_access_key_id=self.config.aws_access_key_id,
            aws_secret_access_key=self.config.aws_secret_access_key,
            region_name=self.config.aws_region,
        )
    
    def _send_via_ses(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: Optional[str] = None,
    ) -> bool:
        """Send email via AWS SES."""
        if not self.config.aws_access_key_id or not self.config.aws_secret_access_key:
            raise ValueError("AWS SES credentials not configured")
        
        ses = self._get_ses_client()
        
        body = {"Html": {"Charset": "UTF-8", "Data": html_body}}
        if text_body:
            body["Text"] = {"Charset": "UTF-8", "Data": text_body}
        
        try:
            response = ses.send_email(
                Source=f"{self.from_name} <{self.from_address}>",
                Destination={"ToAddresses": [to_email]},
                Message={
                    "Subject": {"Charset": "UTF-8", "Data": subject},
                    "Body": body,
                },
            )
            message_id = (response or {}).get("MessageId") if isinstance(response, dict) else None
            self.last_reply = f"SES accepted the message (MessageId {message_id})" if message_id else None
            return True
        except ClientError as e:
            self.last_error = e.response["Error"]["Message"]
            logger.warning("SES error sending to %s: %s", to_email, self.last_error)
            return False
    
    def _send_via_smtp(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: Optional[str] = None,
    ) -> bool:
        """Send email via SMTP server."""
        if not self.config.smtp_host:
            raise ValueError("SMTP host not configured")
        
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{self.from_name} <{self.from_address}>"
        msg["To"] = to_email
        
        if text_body:
            msg.attach(MIMEText(text_body, "plain"))
        msg.attach(MIMEText(html_body, "html"))
        
        return self._smtp_transmit(msg.as_string(), [to_email], to_email)

    def _smtp_transmit(self, message: str, recipients: list, label: str) -> bool:
        """Open the connection and hand `message` to `recipients`.

        One place for the three transports and the capture of the server's
        reply, shared by the plain mails and the document mail (Q3)."""
        # three transports, not two.
        #
        # This used to read `if smtp_use_tls: SMTP + starttls, else:
        # SMTP_SSL`, so the "else" was implicit TLS rather than "no TLS" and
        # there was NO way to reach a plaintext SMTP server at all. Against
        # Mailpit that fails with "[SSL: WRONG_VERSION_NUMBER] wrong version
        # number", which reads like a certificate problem and is in fact the
        # client speaking TLS to a server that never offered it. It would
        # fail the same way against any unencrypted relay on a trusted
        # network, which is a normal self-hosting arrangement.
        #
        # Production is unaffected either way: Microsoft 365 is STARTTLS on
        # 587, which is what the default maps to. See
        # services/email_config.smtp_security_from for how the old boolean
        # maps onto these three, and why it maps to what it DID rather than
        # to what its name suggested.
        mode = self.config.smtp_security

        try:
            if mode == SMTP_SECURITY_IMPLICIT_TLS:
                server = smtplib.SMTP_SSL(self.config.smtp_host, self.config.smtp_port)
            else:
                server = smtplib.SMTP(self.config.smtp_host, self.config.smtp_port)
                if mode == SMTP_SECURITY_STARTTLS:
                    server.starttls()

            if self.config.smtp_user and self.config.smtp_password:
                server.login(self.config.smtp_user, self.config.smtp_password)

            # The server's reply to the message itself ("250 2.0.0 OK queued
            # as …") is what the mail log and the test result show. smtplib's
            # sendmail() reads it inside data() and throws it away, so data()
            # is wrapped on this one connection to keep it — sendmail itself,
            # with its ESMTP options and refusal handling, is left as it is.
            replies = []
            real_data = server.data

            def _data(message):
                code, resp = real_data(message)
                replies.append(_reply_text(code, resp))
                return code, resp

            server.data = _data
            server.sendmail(self.from_address, recipients, message)
            if replies:
                self.last_reply = replies[-1]
            server.quit()
            return True
        except Exception as e:
            self.last_error = str(e) or type(e).__name__
            logger.warning("SMTP error sending to %s: %s", label, e)
            return False
    
    # ------------------------------------------------------------------
    # Mail with attachments, Cc/Bcc and Reply-To (Q3: a quote's PDF)
    # ------------------------------------------------------------------

    def build_message(
        self,
        *,
        to: Sequence[str],
        subject: str,
        html_body: str,
        text_body: Optional[str],
        cc: Sequence[str] = (),
        reply_to: Optional[str] = None,
        from_name: Optional[str] = None,
        attachments: Sequence[Attachment] = (),
        inline_images: Sequence[Any] = (),
    ) -> MIMEMultipart:
        """The MIME message. Bcc recipients are NOT in it: they are only
        recipients of the transaction (see `deliver_message`).

        `inline_images` (`cid`, `data`, `content_type`) are the pictures the
        HTML refers to as `cid:…`; they travel with it as related parts."""
        body = MIMEMultipart("alternative")
        if text_body:
            body.attach(MIMEText(text_body, "plain", "utf-8"))
        page = MIMEText(html_body, "html", "utf-8")
        if inline_images:
            related = MIMEMultipart("related", type="text/html")
            related.attach(page)
            for image in inline_images:
                subtype = image.content_type.split("/", 1)[1]
                part = MIMEImage(image.data, _subtype=subtype)
                part.add_header("Content-ID", f"<{image.cid}>")
                part.add_header("Content-Disposition", "inline", filename=f"{image.cid.split('@')[0]}.{subtype}")
                related.attach(part)
            body.attach(related)
        else:
            body.attach(page)
        if attachments:
            msg = MIMEMultipart("mixed")
            msg.attach(body)
            for item in attachments:
                maintype, _, subtype = item.mime_type.partition("/")
                # A mail client shows an attached picture as a picture only under its own main type; a stored
                # .eml or anything unknown goes as plain data (a nested message part would be opened by the server).
                if maintype not in ("application", "image", "text") or not subtype:
                    maintype, subtype = "application", "octet-stream"
                part = MIMEBase(maintype, subtype)
                part.set_payload(item.content)
                encoders.encode_base64(part)
                part.add_header("Content-Disposition", "attachment", filename=item.filename)
                msg.attach(part)
        else:
            msg = body
        msg["Subject"] = subject
        msg["From"] = formataddr((from_name or self.from_name or "", self.from_address))
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        if reply_to:
            msg["Reply-To"] = reply_to
        msg["Date"] = formatdate(localtime=False)
        domain = self.from_address.rpartition("@")[2] if self.from_address else None
        msg["Message-ID"] = make_msgid(domain=domain or None)
        return msg

    def deliver_message(
        self,
        *,
        to: Sequence[str],
        subject: str,
        html_body: str,
        text_body: Optional[str] = None,
        cc: Sequence[str] = (),
        bcc: Sequence[str] = (),
        reply_to: Optional[str] = None,
        from_name: Optional[str] = None,
        attachments: Sequence[Attachment] = (),
        inline_images: Sequence[Any] = (),
    ) -> Delivery:
        """Send one message to several people, with files. Never raises.

        Like `deliver`, reports what the server said. Header values are
        refused if they hold a line break: nothing here trusts a caller to
        have checked.
        """
        self.last_reply = None
        self.last_error = None
        base = dict(transport=self.transport_label(), from_address=self.from_address)
        try:
            for value in [subject, reply_to or "", from_name or "", *to, *cc, *bcc]:
                if "\r" in value or "\n" in value:
                    raise ValueError("A header value contained a line break.")
            recipients = list(dict.fromkeys([*to, *cc, *bcc]))
            msg = self.build_message(
                to=to, subject=subject, html_body=html_body, text_body=text_body, cc=cc,
                reply_to=reply_to, from_name=from_name, attachments=attachments, inline_images=inline_images,
            )
            if self.provider == "ses":
                ok = self._send_raw_via_ses(msg, recipients)
            elif self.provider == "smtp":
                if not self.config.smtp_host:
                    raise ValueError("SMTP host not configured")
                ok = self._smtp_transmit(msg.as_string(), recipients, ", ".join(to))
            else:
                raise ValueError(f"Unknown mail provider: {self.provider}")
        except Exception as exc:
            return Delivery(ok=False, error=str(exc) or type(exc).__name__, **base)
        if ok:
            return Delivery(ok=True, reply=self.last_reply or "accepted (the server sent no reply text)", **base)
        return Delivery(ok=False, error=self.last_error or "The mail server did not accept the message.", **base)

    def _send_raw_via_ses(self, msg, recipients: list) -> bool:
        if not self.config.aws_access_key_id or not self.config.aws_secret_access_key:
            raise ValueError("AWS SES credentials not configured")
        ses = self._get_ses_client()
        try:
            response = ses.send_raw_email(
                Source=self.from_address,
                Destinations=recipients,
                RawMessage={"Data": msg.as_string()},
            )
            message_id = (response or {}).get("MessageId") if isinstance(response, dict) else None
            self.last_reply = f"SES accepted the message (MessageId {message_id})" if message_id else None
            return True
        except ClientError as e:
            self.last_error = e.response["Error"]["Message"]
            logger.warning("SES error sending to %s: %s", recipients, self.last_error)
            return False

    def send_email(
        self,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: Optional[str] = None,
    ) -> bool:
        """
        Send email using configured provider (SES or SMTP).
        
        Args:
            to_email: Recipient email address
            subject: Email subject
            html_body: HTML content of the email
            text_body: Optional plain text fallback
            
        Returns:
            True if sent successfully, False otherwise
        """
        if self.provider == "ses":
            return self._send_via_ses(to_email, subject, html_body, text_body)
        elif self.provider == "smtp":
            return self._send_via_smtp(to_email, subject, html_body, text_body)
        else:
            raise ValueError(f"Unknown mail provider: {self.provider}")
    
    def send_invite_email(self, to_email: str, inviter_name: str, org_name: str, invite_link: str) -> bool:
        """Send organization invite email."""
        subject = f"You've been invited to join {org_name} on FilmBill"
        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            {_logo_img_tag()}
            <h2>You're invited!</h2>
            <p><strong>{inviter_name}</strong> has invited you to join <strong>{org_name}</strong> on FilmBill.</p>
            <p>
                <a href="{invite_link}" 
                   style="display: inline-block; padding: 12px 24px; background-color: #4F46E5; 
                          color: white; text-decoration: none; border-radius: 6px;">
                    Accept Invitation
                </a>
            </p>
            <p style="color: #666; font-size: 14px;">
                If you didn't expect this invitation, you can ignore this email.
            </p>
        </body>
        </html>
        """
        text_body = f"{inviter_name} has invited you to join {org_name} on FilmBill. Click here to accept: {invite_link}"
        return self.send_email(to_email, subject, html_body, text_body)
    
    def send_comment_notification(
        self, 
        to_email: str, 
        commenter_name: str, 
        asset_name: str, 
        comment_preview: str,
        asset_link: str
    ) -> bool:
        """Send notification when someone comments on an asset."""
        subject = f"New comment on {asset_name}"
        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            {_logo_img_tag()}
            <h2>New Comment</h2>
            <p><strong>{commenter_name}</strong> commented on <strong>{asset_name}</strong>:</p>
            <blockquote style="border-left: 3px solid #4F46E5; padding-left: 12px; color: #555;">
                {comment_preview}
            </blockquote>
            <p>
                <a href="{asset_link}" 
                   style="display: inline-block; padding: 12px 24px; background-color: #4F46E5; 
                          color: white; text-decoration: none; border-radius: 6px;">
                    View Comment
                </a>
            </p>
        </body>
        </html>
        """
        text_body = f"{commenter_name} commented on {asset_name}: {comment_preview}\n\nView: {asset_link}"
        return self.send_email(to_email, subject, html_body, text_body)
    
    def send_mention_notification(
        self,
        to_email: str,
        mentioner_name: str,
        asset_name: str,
        comment_preview: str,
        asset_link: str
    ) -> bool:
        """Send notification when someone mentions a user."""
        subject = f"{mentioner_name} mentioned you on {asset_name}"
        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            {_logo_img_tag()}
            <h2>You were mentioned</h2>
            <p><strong>{mentioner_name}</strong> mentioned you on <strong>{asset_name}</strong>:</p>
            <blockquote style="border-left: 3px solid #4F46E5; padding-left: 12px; color: #555;">
                {comment_preview}
            </blockquote>
            <p>
                <a href="{asset_link}" 
                   style="display: inline-block; padding: 12px 24px; background-color: #4F46E5; 
                          color: white; text-decoration: none; border-radius: 6px;">
                    View Comment
                </a>
            </p>
        </body>
        </html>
        """
        text_body = f"{mentioner_name} mentioned you on {asset_name}: {comment_preview}\n\nView: {asset_link}"
        return self.send_email(to_email, subject, html_body, text_body)
    
    def send_assignment_notification(
        self,
        to_email: str,
        assigner_name: str,
        asset_name: str,
        due_date: Optional[str],
        asset_link: str
    ) -> bool:
        """Send notification when user is assigned to review an asset."""
        due_text = f" (due {due_date})" if due_date else ""
        subject = f"You've been assigned to review {asset_name}{due_text}"
        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            {_logo_img_tag()}
            <h2>New Assignment</h2>
            <p><strong>{assigner_name}</strong> has assigned you to review <strong>{asset_name}</strong>.</p>
            {"<p><strong>Due date:</strong> " + due_date + "</p>" if due_date else ""}
            <p>
                <a href="{asset_link}" 
                   style="display: inline-block; padding: 12px 24px; background-color: #4F46E5; 
                          color: white; text-decoration: none; border-radius: 6px;">
                    Review Asset
                </a>
            </p>
        </body>
        </html>
        """
        text_body = f"{assigner_name} assigned you to review {asset_name}.{' Due: ' + due_date if due_date else ''}\n\nView: {asset_link}"
        return self.send_email(to_email, subject, html_body, text_body)
    
    def send_approval_notification(
        self,
        to_email: str,
        reviewer_name: str,
        asset_name: str,
        status: str,  # "approved" or "rejected"
        note: Optional[str],
        asset_link: str
    ) -> bool:
        """Send notification when an asset is approved or rejected."""
        status_emoji = "✅" if status == "approved" else "❌"
        subject = f"{status_emoji} {asset_name} has been {status}"
        html_body = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            {_logo_img_tag()}
            <h2>Asset {status.title()}</h2>
            <p><strong>{reviewer_name}</strong> has <strong>{status}</strong> <strong>{asset_name}</strong>.</p>
            {"<p><strong>Note:</strong> " + note + "</p>" if note else ""}
            <p>
                <a href="{asset_link}" 
                   style="display: inline-block; padding: 12px 24px; background-color: #4F46E5; 
                          color: white; text-decoration: none; border-radius: 6px;">
                    View Asset
                </a>
            </p>
        </body>
        </html>
        """
        text_body = f"{reviewer_name} {status} {asset_name}.{' Note: ' + note if note else ''}\n\nView: {asset_link}"
        return self.send_email(to_email, subject, html_body, text_body)


# Singleton instance
email_service = EmailService()
