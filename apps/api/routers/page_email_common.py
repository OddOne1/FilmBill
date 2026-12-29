"""The two calls behind the send window of a page made beside the documents (DD7)."""

from __future__ import annotations

from typing import Callable

from fastapi import Request
from sqlalchemy.orm import Session

from ..middleware.company import Membership
from ..schemas.quote import EarlierSend, EmailDraft, EmailSuggestion, SendEmailRequest
from ..services import page_email_service as pages
from . import quotes as base


def draft(db: Session, membership: Membership, page_of: Callable[[], pages.Page]) -> EmailDraft:
    """The send window's starting point. Sends and stores nothing."""
    data = base._run(db, lambda: pages.compose(db, membership, page_of()))
    return EmailDraft(
        **{**data, "suggestions": [EmailSuggestion(**s) for s in data["suggestions"]],
           "earlier": [EarlierSend(**e) for e in data["earlier"]]},
    )


def send(
    db: Session, membership: Membership, request: Request, body: SendEmailRequest,
    page_of: Callable[[], pages.Page],
) -> None:
    """Queue the PDF for sending; the mail worker sends it and records what happened."""
    from ..tasks.celery_app import send_task_safe
    from ..tasks.email_tasks import send_page_email

    job = base._run(
        db,
        lambda: pages.queue(
            db, membership, page_of(), to=body.to, cc=body.cc, subject=body.subject, body=body.body,
            copy_to_me=body.copy_to_me, send_again=body.send_again, actor=base._actor(request, membership),
            confirm_large=body.confirm_large,
        ),
    )
    # After the commit: the worker must find the page as it was checked.
    send_task_safe(send_page_email, ", ".join(job["to"]), **job)
