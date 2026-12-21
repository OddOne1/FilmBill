"""The daily task reminder (N2): who is due one right now.

Every 15 minutes. Idempotent: a person is told once per slot per local day
(`task_digest_log`), so a second beat process, a retry or a restart cannot
send it twice.
"""

from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)

#: Named explicitly: Celery routes on the task's name, not its module.
RUN_DUE_NAME = "task_digest.run_due"


@shared_task(name=RUN_DUE_NAME)
def run_due() -> dict:
    from ..database import SessionLocal
    from ..services import task_digest_service

    db = SessionLocal()
    try:
        result = task_digest_service.run_due(db)
    finally:
        db.close()
    logger.info("task_digest.run_due %s", result)
    return result
