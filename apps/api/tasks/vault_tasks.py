"""Reminders for documents that run out (V2).

Hourly. Idempotent: a person is told once per document version, date and
reminder (`vault_expiry_notices`), so a second beat process, a retry or a
restart cannot tell anyone twice. Hourly rather than daily because a
company's day starts at its own midnight, wherever that is.
"""

from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)

#: Named explicitly: Celery routes on the task's name, not its module.
RUN_EXPIRY_NAME = "vault_expiry.run"


@shared_task(name=RUN_EXPIRY_NAME)
def run_expiry() -> dict:
    from ..database import SessionLocal
    from ..services import vault_expiry_service

    db = SessionLocal()
    try:
        result = vault_expiry_service.run_expiry(db)
    finally:
        db.close()
    logger.info("vault_expiry.run %s", result)
    return result
