from celery import Celery
from kombu import Queue
from kombu.exceptions import OperationalError

try:
    from ..config import settings
except ImportError:
    from config import settings

celery_app = Celery(
    "filmbill",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "apps.api.tasks.email_tasks",
        "apps.api.tasks.tax_id_tasks",
        "apps.api.tasks.recurring_tasks",
        "apps.api.tasks.calendar_tasks",
        "apps.api.tasks.callsheet_tasks",
        "apps.api.tasks.task_digest_tasks",
        "apps.api.tasks.vault_tasks",
    ],
)

# THIS app, in every thread — not only the one that imported this module.
#
# `shared_task` resolves a task through Celery's *current* app, which is
# thread-local; a thread that never set one gets Celery's global *default*
# app, and that one is created on demand with no configuration at all. Every
# mail is dispatched from a background thread (`send_task_safe` below), so
# every `.delay()` there went to an unconfigured app whose broker is AMQP on
# localhost. It still worked in production only because that failure fell
# into the retry branch of `_dispatch_task`, which borrows THIS app's
# producer — a failed connection attempt in front of every login code.
# Found by M1's tests, whose eager setting on this app did not apply to the
# request thread. `test_mail_log.py` pins it.
celery_app.set_default()

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    broker_connection_retry=True,
    broker_connection_max_retries=5,
    broker_pool_limit=0,  # Disable connection pooling in web process to avoid stale connections
    # A task is acked when it FINISHES, not when it is received.
    #
    # Celery's default acks a task the moment a worker picks it up. Every
    # deploy restarts the workers, so a job in flight was already acked and
    # simply vanished: nothing requeued it, and because the process was
    # killed rather than raising, the except/finally that would have
    # recorded the failure never ran either. Inherited from FreeFrame, where
    # that cost a production incident with no trace of it anywhere.
    #
    # reject_on_worker_lost completes the pair: without it a task whose
    # worker dies is marked failed rather than redelivered.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # With acks_late, prefetched-but-unstarted tasks are also redelivered on
    # a restart. Fetching one at a time keeps that set to the task actually
    # running.
    worker_prefetch_multiplier=1,
    # Define queues.
    #
    # NOTHING CONSUMES "default". docker-compose starts consumers for
    # `email_high,email_low` (email_worker) and `documents` (worker) only,
    # so a task with no route here is queued and then sits there forever,
    # silently. That exact bug hit FreeFrame four separate times; the
    # invariant is pinned by tests/test_celery_wiring.py.
    task_queues=(
        Queue("default"),
        Queue("email_high"),  # Magic codes, invites - immediate
        Queue("email_low"),   # Everything else that is mail
        # PDF rendering, e-invoice XML, archive packaging from P2 on. Its
        # own worker container because a long render must not sit in front
        # of a login code.
        Queue("documents"),
        # Periodic, network-bound housekeeping: the tax-identifier
        # re-checks from P1b-2 on. Its own queue and its own small worker,
        # because a batch of eight-second registry calls must not sit in
        # front of a PDF a user is waiting for, and must not delay a magic
        # code either. Low concurrency on purpose — the registers publish
        # concurrency limits and block addresses that exceed them.
        Queue("maintenance"),
    ),
    task_default_queue="default",
    # Route tasks to queues.
    #
    # Both forms where a task declares an explicit `name=`: Celery routes on
    # the task's NAME, so a module glob cannot match a task named
    # "build_document_pdf". The glob then covers anything added to that
    # module later without a name of its own.
    task_routes={
        "apps.api.tasks.email_tasks.send_magic_code_email": {"queue": "email_high"},
        "apps.api.tasks.email_tasks.send_invite_email": {"queue": "email_high"},
        # Both immediate and both security-relevant: a backup-address
        # code somebody is waiting on, and a notice that an account was
        # changed. email_low is for things that can arrive in a minute.
        "apps.api.tasks.email_tasks.send_backup_email_code_email": {"queue": "email_high"},
        "apps.api.tasks.email_tasks.send_security_notice_email": {"queue": "email_high"},
        "apps.api.tasks.email_tasks.*": {"queue": "email_low"},
        # Named, not globbed: both tax-ID tasks declare their own `name=`,
        # and Celery routes on the name — a `apps.api.tasks.tax_id_tasks.*`
        # glob would never match `tax_id_checks.run_due` and the task would
        # fall through to `default`, which NO container consumes. That is
        # the exact bug `tests/test_celery_wiring.py` exists for.
        "tax_id_checks.run_due": {"queue": "maintenance"},
        "tax_id_checks.check_one": {"queue": "maintenance"},
        # Named for the same reason as the two above: the email_tasks glob
        # would otherwise never see it — and it must not sit on email_low
        # in front of a login code anyway.
        "mail_log.prune": {"queue": "maintenance"},
        # D277: makes drafts, sends nothing; the maintenance worker is enough.
        "recurring_invoices.run_due": {"queue": "maintenance"},
        # N2: the daily task reminder. It mails through `email_low`, but the
        # job that decides who gets one belongs on the maintenance worker.
        "task_digest.run_due": {"queue": "maintenance"},
        # V2: writes in-app notices only; the maintenance worker is enough.
        "vault_expiry.run": {"queue": "maintenance"},
        # CAL2: network-bound writes to a person's calendar; short, so the
        # maintenance worker keeps up, and never in front of a login code.
        "calendar_push.sync_company": {"queue": "maintenance"},
        "calendar_push.sync_connection": {"queue": "maintenance"},
        "calendar_push.run_all": {"queue": "maintenance"},
        "calendar_push.cleanup": {"queue": "maintenance"},
        "calendar_busy.run_all": {"queue": "maintenance"},
        # CL1: an approved call sheet takes effect (delayed task) and the net under it.
        "callsheet_approvals.run": {"queue": "maintenance"},
        "callsheet_approvals.run_due": {"queue": "maintenance"},
    },
    # Rate limiting for email queues (SES limits)
    task_annotations={
        "apps.api.tasks.email_tasks.*": {"rate_limit": "10/s"},  # 10 emails per second
    },
)

# Scheduled work. Dunning runs, recurring invoices and the archive sweeps
# arrive with the features that need them (SCOPE P6);
# tests/test_celery_wiring.py asserts that whatever lands here is routed to
# a queue some container actually consumes.
#
# The tax-identifier re-check runs hourly and does nothing unless something
# is due (D62). Hourly rather than daily because the initial series checks a
# new number again after a day, and a daily task would make "after a day"
# mean "between one and two days" depending on when the number was entered.
celery_app.conf.beat_schedule = {
    "tax-id-checks-run-due": {
        "task": "tax_id_checks.run_due",
        "schedule": 3600.0,
        # Expire a missed run rather than letting it pile up: if beat was
        # down for a day, running 24 identical selections in a row would
        # just fight over the same locks.
        "options": {"expires": 3000},
    },
    # The mail log keeps 90 days (M1). Daily; a missed run is simply done
    # by the next one.
    "mail-log-prune": {
        "task": "mail_log.prune",
        "schedule": 86400.0,
        "options": {"expires": 82800},
    },
    # Recurring invoices (D277): makes drafts for the schedules that are due.
    "recurring-invoices-run-due": {
        "task": "recurring_invoices.run_due",
        "schedule": 3600.0,
        "options": {"expires": 3000},
    },
    # N2: who is due a daily task reminder right now. Every 15 minutes: a
    # reminder may be set to any quarter of an hour, and a person is told once
    # per day and slot however often this runs (`task_digest_log`).
    "task-digest-run-due": {
        "task": "task_digest.run_due",
        "schedule": 900.0,
        "options": {"expires": 840},
    },
    # V2: documents that run out. Hourly, because a company's day starts at its
    # own midnight; a person is told once per version, date and reminder.
    "vault-expiry-run": {
        "task": "vault_expiry.run",
        "schedule": 3600.0,
        "options": {"expires": 3300},
    },
    # CAL2: every connected calendar, every five minutes. A change in FilmBill
    # is pushed within seconds by the commit listener; this run is the net
    # under it (what the listener cannot see) and the retry of what failed.
    "calendar-push-run-all": {
        "task": "calendar_push.run_all",
        "schedule": 300.0,
        "options": {"expires": 280},
    },
    # CAL3: every calendar that is read for busy days, every 15 minutes (Mathias: a delay in this
    # direction is acceptable). "Update now" and a new connection read at once.
    "calendar-busy-run-all": {
        "task": "calendar_busy.run_all",
        "schedule": 900.0,
        "options": {"expires": 840},
    },
    # CL1: approved call sheets. The delayed task of each approval does the work; this run
    # is the net under it (a task lost in a restart) every five minutes.
    "callsheet-approvals-run-due": {
        "task": "callsheet_approvals.run_due",
        "schedule": 300.0,
        "options": {"expires": 280},
    },
}


import threading
import logging
import uuid

_task_logger = logging.getLogger("celery.dispatch")


def _task_label(task):
    """A name for the log line that cannot itself throw.

    `task.name` only exists on a registered Celery task. When the thing
    handed to send_task_safe is NOT one -- which is exactly the case worth
    logging about -- reading `.name` raises inside the error handler, so the
    real failure is replaced by a second traceback from the code trying to
    report it. That happened for real: a decorator that had drifted onto the
    wrong function left process_asset a plain function, and the resulting
    AttributeError was reported only as a crash in this logger.
    """
    return getattr(task, "name", None) or getattr(task, "__name__", None) or repr(task)


def _mail_log_queued(task, args, kwargs):
    """For a mail task: write its `queued` row and return the task id to use.

    The id is chosen HERE, before the broker sees the task, so the worker's
    `sent`/`failed` and this dispatcher's `failed` all land on the same row
    (M1). None for anything that is not a mail task — those keep `.delay()`.
    Never raises: `record_mail` does not, and the rest cannot.
    """
    try:
        from ..services.mail_log import kind_for_task, record_mail
    except ImportError:  # pragma: no cover - top-level import style
        from services.mail_log import kind_for_task, record_mail

    kind = kind_for_task(getattr(task, "name", None), args, kwargs)
    if kind is None:
        return None, None
    task_id = str(uuid.uuid4())
    to_address = args[0] if args else kwargs.get("to_email")
    extra = {}
    if kind in ("document", "call_sheet"):
        # A document mail names the document, the person and the company it
        # belongs to, so its quote can list it (Q3). UUIDs travel as strings.
        # A call sheet mail has no `document_id` (that column points at
        # `documents`): it names the person and the company only.
        for key in ("document_id", "purchase_order_id", "user_id", "company_id"):
            if kwargs.get(key):
                extra[key] = uuid.UUID(str(kwargs[key]))
    record_mail(kind=kind, status="queued", to_address=to_address, task_id=task_id, attempts=0, **extra)
    return task_id, kind


def _mail_log_not_queued(task_id, kind, args, kwargs, cause):
    if task_id is None:
        return
    try:
        from ..services.mail_log import record_mail
    except ImportError:  # pragma: no cover
        from services.mail_log import record_mail
    to_address = args[0] if args else kwargs.get("to_email")
    record_mail(
        kind=kind,
        status="failed",
        to_address=to_address,
        task_id=task_id,
        detail=f"could not be queued: {cause}",
    )


def _dispatch_task(task, args, kwargs):
    """Actually send the task to Celery broker (runs in background thread)."""
    task_id, kind = _mail_log_queued(task, args, kwargs)
    try:
        if task_id is None:
            task.delay(*args, **kwargs)
        else:
            task.apply_async(args=args, kwargs=kwargs, task_id=task_id)
    except (OperationalError, ConnectionError, OSError):
        try:
            with celery_app.producer_or_acquire() as producer:
                if task_id is None:
                    task.apply_async(args=args, kwargs=kwargs, producer=producer)
                else:
                    task.apply_async(args=args, kwargs=kwargs, producer=producer, task_id=task_id)
        except Exception as exc:
            _task_logger.warning(
                "Failed to dispatch task %s after retry", _task_label(task), exc_info=True
            )
            _mail_log_not_queued(task_id, kind, args, kwargs, str(exc) or type(exc).__name__)
    except Exception as exc:
        # exc_info because the label alone does not say WHY. "Failed to
        # dispatch task process_asset" with no traceback is what turned a
        # one-line bug into a production outage nobody could see the cause
        # of; the AttributeError underneath names it immediately.
        _task_logger.warning(
            "Failed to dispatch task %s", _task_label(task), exc_info=True
        )
        _mail_log_not_queued(task_id, kind, args, kwargs, str(exc) or type(exc).__name__)


def send_task_safe(task, *args, **kwargs):
    """Send a Celery task in a background thread so it never blocks the API response.

    Broker connections can take seconds (especially with pool_limit=0).
    This ensures the API returns immediately while the task is dispatched async.
    """
    thread = threading.Thread(
        target=_dispatch_task,
        args=(task, args, kwargs),
        daemon=True,
    )
    thread.start()

# Scheduled tasks knowingly left on the unconsumed `default` queue.
#
# Empty, and it must stay a deliberate, reviewed set rather than a place to
# park a broken wiring. tests/test_celery_wiring.py asserts every OTHER
# scheduled task reaches a consumed queue and pins this set exactly, so a
# name cannot be added quietly — which is how the same bug survived four
# separate discoveries in FreeFrame.
KNOWN_UNROUTED: set[str] = set()
