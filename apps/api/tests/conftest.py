"""
Test configuration for the FilmBill API.

Uses a mock-based database approach because the models use PostgreSQL-specific
UUID types that are incompatible with SQLite. All DB interactions are mocked
so tests can run without a live database or S3.
"""
import os
import sys
import uuid
import pytest
from datetime import datetime, timezone
from contextlib import contextmanager
from unittest.mock import patch, MagicMock

# Set required environment variables BEFORE importing the app modules.
# This must happen before any import of apps.api.config or apps.api.main.
os.environ.setdefault("DATABASE_URL", "postgresql://user:pass@localhost:5432/filmbill_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("S3_BUCKET", "filmbill-test")
os.environ.setdefault("S3_ENDPOINT", "http://localhost:9000")
os.environ.setdefault("S3_ACCESS_KEY", "testkey")
os.environ.setdefault("S3_SECRET_KEY", "testsecret")
os.environ.setdefault("S3_REGION", "us-east-1")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-key-for-tests-only")
os.environ.setdefault("FRONTEND_URL", "http://localhost:3100")
os.environ.setdefault("GOTENBERG_URL", "http://localhost:3000")

# ── The suite gets its own Redis database ────────────────────────────────────
#
# Whatever REDIS_URL points at, the tests use database index 15 of that server
# and never the one the application is using. Run from a shell where Redis is
# unreachable this changes nothing; run inside `filmbill_api`, where it IS
# reachable, it is what stops the suite from reading and writing a live dev
# instance's keys — and, with the fixture below, what stops one test's rate
# limit from being another test's 429.
_TEST_REDIS_DB = 15


def _redis_url_for_tests(url: str) -> str:
    """Point `url` at the test database, keeping host, auth and options."""
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{_TEST_REDIS_DB}"))


os.environ["REDIS_URL"] = _redis_url_for_tests(os.environ["REDIS_URL"])


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    """Every test starts with an empty rate-limit window.

    This suite used to be green only because it ran where Redis was
    unreachable and both limiters fail open. Run where Redis answers, 30 of
    327 tests returned 429 instead of what they asserted —
    `test_setup_superadmin.py` alone fires 7 POSTs at
    `/setup/create-superadmin` against a cap of 3 per 600s, so the last four
    were testing the limiter, not the endpoint, and said so in a way nobody
    saw. That is CLAUDE.md 17b exactly: a harness kinder than production.

    The counters are deleted rather than the limiter disabled, so what runs
    in a test is the real `check_rate_limit` and the real
    `GlobalRateLimitMiddleware` — a test that DOES want to prove the cap
    (test_rate_limit.py) still can, and a 429 that appears from now on is a
    real one.

    Both key shapes are cleared: `rl:` from
    `redis_service.check_rate_limit`, and the `grl:` the global middleware
    spells out itself. Unreachable Redis is a no-op, which is what keeps this
    working in CI, where there is no Redis on the other end.
    """
    def _clear():
        try:
            from apps.api.services.redis_service import get_redis

            r = get_redis()
            keys = [k for pattern in ("rl:*", "grl:*") for k in r.scan_iter(pattern)]
            if keys:
                r.delete(*keys)
        except Exception:
            # No Redis here — then there are no counters to clear, and the
            # limiter is failing open anyway.
            pass

    _clear()
    yield
    _clear()


@pytest.fixture(autouse=True)
def no_outside_address_lookup(monkeypatch):
    """E-fixes: a pasted map link with a position asks Nominatim for the
    address. No test may reach the real one, so every test starts with the
    lookup pointed at a port nothing listens on — the lookup still RUNS
    (and fails quietly, which is its own behaviour under test). The tests of
    the lookup itself point it at a real local server instead
    (`test_map_link_address.py`)."""
    from apps.api.config import settings
    from apps.api.services import nominatim

    monkeypatch.setattr(settings, "nominatim_url", "http://127.0.0.1:9/reverse")
    nominatim.reset()
    yield
    nominatim.reset()


_FAKE_HASH = "$2b$12$fakehashfortestsonlythisisnotrealatall000000000000000"


def _make_user(
    user_id: uuid.UUID | None = None,
    email: str = "test@example.com",
    name: str = "Test User",
    password: str = "testpassword123",
) -> MagicMock:
    """Create a mock User object.

    We use a fake password hash so this function works even when the local
    bcrypt installation is incompatible with passlib.
    """
    from apps.api.models.user import UserStatus, UserGlobalRole

    u = MagicMock()
    u.id = user_id or uuid.uuid4()
    u.email = email
    u.name = name
    # Split explicitly. `name` is a computed property on the real model, and
    # UserResponse serialises first_name/last_name as well — a MagicMock left
    # on either one fails response validation with a 500 rather than
    # misbehaving visibly.
    first, _, last = name.partition(" ")
    u.first_name = first or None
    u.last_name = last or first
    # Store a fake hash — tests that need verify() must mock it themselves.
    u.password_hash = _FAKE_HASH
    u.status = UserStatus.active
    u.avatar_url = None
    u.created_at = datetime.now(timezone.utc)
    u.deleted_at = None
    # `superuser`, not `user`: unrestricted except on admin-only endpoints,
    # which is what a general-purpose fixture should be. `user` is the
    # restrictive bottom tier and belongs only in tests about that tier.
    u.role = UserGlobalRole.superuser
    u.email_verified = False
    u.preferences = {}
    # Every MagicMock attribute is truthy, so leaving these unset routes any
    # login through this fixture into the 2FA branch.
    u.two_factor_enabled = False
    u.totp_secret_encrypted = None
    u.backup_codes_hashed = None
    # Explicit for the same reason as the fields above, plus one of its own:
    # this is validated against Literal["totp", "email"] on the way out, so
    # leaving it unset fails serialisation rather than just misbehaving.
    u.two_factor_method = None
    # And `require_2fa`, which is not a User field at all: this suite's
    # mock_db returns ONE object from every `.first()`, so the site-settings
    # lookup inside /auth/login gets this same stub. Without it that lookup
    # reads a truthy MagicMock and every plain login is forced into 2FA
    # enrolment.
    u.require_2fa = False
    u.invite_token = None
    # explicit for the same reason as the 2FA fields above: every
    # MagicMock attribute is a truthy object, and get_current_user now
    # compares a token's `tv` claim against this. Left unset, no mock user
    # could ever authenticate.
    u.token_version = 0
    # explicit for the same reason as every field above it: on a real
    # User these three are a column and two derived properties, and on a
    # MagicMock they are truthy objects. Left unset, `backup_email_state`
    # fails UserResponse's Literal and every /auth/me in the suite 500s.
    #
    # The default is a user who has FINISHED setup, so the gate never blocks
    # a test of something unrelated. The gate's own tests set these
    # deliberately — see test_account_setup_gate.py.
    u.backup_email = "backup@example.org"
    u.backup_email_verified_at = datetime.now(timezone.utc)
    u.account_gate_waived_at = None
    u.must_set_password = False
    u.backup_email_state = "verified"
    u.account_setup_required = False
    u.deleted_at = None
    return u


def _make_mock_db() -> MagicMock:
    """Return a fresh mock Session."""
    db = MagicMock()
    db.query.return_value = db
    db.filter.return_value = db
    db.first.return_value = None
    db.all.return_value = []
    db.add.return_value = None
    db.flush.return_value = None
    db.commit.return_value = None
    db.refresh.return_value = None
    db.close.return_value = None
    return db


@pytest.fixture
def mock_db():
    """Provide a fresh mock DB session for each test."""
    return _make_mock_db()


@pytest.fixture
def client(mock_db):
    """A TestClient with the database and S3 mocked, and the setup guard satisfied.

    **Why the guard is set explicitly.** `SetupGuardMiddleware` runs before any
    route, so it has no dependency to take — it opens its own session through
    `apps.api.database.SessionLocal`, which is the **ambient** database named
    by `DATABASE_URL`. That made this suite's result depend on what happened to
    be in that database:

      * no tables at all (CI, and any machine with no dev stack up) → the
        guard's query raises, it fails open, everything passes;
      * a dev database with tables and no superadmin → **503 to every
        request**, and 258 tests fail;
      * the same database with one superadmin row → everything passes again.

    All three were observed from the same commit within an hour. It is the
    same shape as the Redis problem P0b-0 §0 fixed — a suite that reads its
    answer off its surroundings — and worse in one respect: the configuration
    that passes is the one where the middleware never runs.

    `_setup_complete` is therefore set here, and restored afterwards because it
    is a process global and a suite that inherits it is a suite whose result
    depends on test order.

    This is the one place the fixture is deliberately kinder than production,
    so it carries the obligation rule 17b attaches: the thing switched off is
    made real elsewhere. `test_setup_guard.py` drives the actual middleware
    against a database that says "no superadmin" — the state this line stands
    in for, and which nothing tested at all before P0b-2.

    `SessionLocal` itself is left alone. `AccountGateMiddleware` also opens its
    own session, and `test_account_setup_gate.py` already patches
    `get_user_by_id` to point that lookup wherever it means to — which is the
    honest way to exercise it, and which a blanket mock here would quietly
    override.
    """
    from apps.api.middleware import setup_guard

    previous_setup_complete = setup_guard._setup_complete
    setup_guard._setup_complete = True

    with patch("apps.api.services.s3_service.ensure_bucket_exists"):
        with patch("apps.api.services.s3_service.get_s3_client", return_value=MagicMock()):
            from fastapi.testclient import TestClient
            from apps.api.main import app
            from apps.api.database import get_db

            app.dependency_overrides[get_db] = lambda: mock_db
            client = TestClient(app, raise_server_exceptions=False)
            yield client
            app.dependency_overrides.clear()

    setup_guard._setup_complete = previous_setup_complete


@pytest.fixture
def staged_2fa_setup():
    """In-memory stand-in for the Redis enrolment staging.

    A dict rather than a fakeredis: the three functions are the whole
    contract between /auth/2fa/setup and /auth/2fa/confirm-setup, and
    patching them keeps a test's assertions about what was staged readable
    as a dict rather than as a JSON blob under a key prefix.

    Yields the store itself, so a test can assert what setup staged and can
    plant a staged enrolment for a confirm it does not want to run setup
    for. Any test touching either endpoint needs this — without it the real
    functions reach for a Redis that is not there.
    """
    store = {}

    def _store(user_id, method, secret_encrypted):
        store[str(user_id)] = {"method": method, "secret": secret_encrypted}

    def _read(user_id):
        return store.get(str(user_id))

    def _clear(user_id):
        store.pop(str(user_id), None)

    # `clear_2fa_setup_code` is stubbed alongside the three staging
    # functions, for the same reason they are: confirm-setup now also drops
    # any outstanding ENROLMENT code, and an unstubbed call reaches a Redis
    # that is not there and 500s a confirm that had already committed.
    # Belongs here rather than in each test, exactly like
    # `clear_pending_2fa_setup` one line above it.
    with patch("apps.api.routers.auth.store_pending_2fa_setup", side_effect=_store), \
         patch("apps.api.routers.auth.read_pending_2fa_setup", side_effect=_read), \
         patch("apps.api.routers.auth.clear_pending_2fa_setup", side_effect=_clear), \
         patch("apps.api.routers.auth.clear_2fa_setup_code"):
        yield store


@pytest.fixture
def test_user(mock_db):
    """A mock user for use in auth-dependent tests."""
    return _make_user()


@pytest.fixture
def auth_headers(client, mock_db, test_user):
    """
    Simulate auth by:
    1. Patching get_user_by_email to return None on first call (no existing user)
       then the new user on subsequent calls.
    2. Letting the real hash/verify/JWT logic run.
    3. Returning Bearer headers.
    """
    from apps.api.services.auth_service import create_access_token, create_refresh_token
    # Directly generate a valid token for the test user
    token = create_access_token(str(test_user.id), test_user.token_version)

    # Make get_current_user resolve to test_user
    from apps.api.middleware.auth import get_current_user
    from apps.api.main import app

    app.dependency_overrides[get_current_user] = lambda: test_user
    yield {"Authorization": f"Bearer {token}"}
    # Cleanup: remove get_current_user override but keep get_db override
    app.dependency_overrides.pop(get_current_user, None)


# ─── A real database, for the tests that cannot use a double ────────────────
#
# CLAUDE.md 17b, stated for this suite: **a MagicMock session cannot prove
# that a query filters by `company_id`.** It returns whatever `.first()` was
# told to return, for every filter and for none. Every cross-company test
# written against the `mock_db` fixture above would pass against a router with
# the scoping deleted, which makes it a test of the harness and not of the
# system — the exact shape that bit FreeFrame three times in one day.
#
# So the company-scoping, permission-matrix, 2FA-policy, session-invalidation
# and expiry tests run against Postgres. Real tables, real foreign keys, real
# `WHERE company_id = ...`. Where there is no Postgres they SKIP rather than
# pass, because a green line for a check that did not run is worse than a
# missing one.
#
# The scratch database is created and dropped by these fixtures and is NOT the
# one `DATABASE_URL` names — that database is left alone so that CI's
# `alembic upgrade head` step, which runs after pytest against the very same
# URL, still meets an empty schema.

#: Every table whose triggers refuse DELETE, so the teardown can clear it.
#:
#: A list rather than one name, because P1b added the second one
#: (`party_vat_checks`, the evidence for a reverse charge) and a teardown
#: that knew about only the first failed with "current transaction is
#: aborted" — which reads as a database problem rather than as a missing
#: name. Adding an append-only table means adding it here.
_APPEND_ONLY_TABLES = (
    "audit_events", "party_vat_checks", "call_sheet_revisions", "call_sheet_events",
    "document_versions", "document_dispatches",
)

#: The scratch database's name. Distinct from anything a person would run a
#: dev stack on, and dropped at both ends of the session so a crashed run
#: cannot poison the next one.
#:
#: **Per process**, which is not decoration. It used to be one fixed name,
#: and two pytest runs against the same Postgres — a full suite in one
#: terminal and a single file in another, which is what happens all day —
#: then fought over it: the second run's `DROP DATABASE IF EXISTS` fails
#: because the first is connected, the `except` below treats that as "no
#: database", and **441 real-database checks turned into skips** while the
#: run still exited 0. Locally that is only visible in `-rs` output; the
#: numbers look plausible and nothing says why. CI is a single run and
#: `_no_postgres` fails there rather than skipping, so the trap was
#: laptop-only — which is the kind that survives longest.
_SCRATCH_DB = f"filmbill_pytest_scratch_{os.getpid()}"

#: The marker every test that needs a real database carries.
#:
#: Applied automatically in `pytest_collection_modifyitems` below, from the
#: fixtures a test actually requests, rather than written on each test by
#: hand. A marker somebody has to remember is a marker that is missing from
#: the next test, and the thing it exists to count would then be undercounted
#: in exactly the direction that hides a problem.
REAL_DB_MARKER = "realdb"

#: The fixtures that mean "this test talks to Postgres".
_REAL_DB_FIXTURES = frozenset({"pg_engine", "pg_db", "pg_client"})


def pytest_collection_modifyitems(items):
    """Mark every test that requests a real-database fixture.

    So that `pytest -m realdb` is an honest count of the checks that only a
    real database can perform, which is what CI asserts did not silently
    turn into skips.
    """
    for item in items:
        if _REAL_DB_FIXTURES & set(getattr(item, "fixturenames", ())):
            item.add_marker(REAL_DB_MARKER)


def _no_postgres(reason: str) -> None:
    """Skip locally, FAIL in CI. A skip in CI is not a green.

    This is the guard CLAUDE.md's harness rule asks for, stated for the one
    resource the suite cannot fake. Three separate times a FilmBill or
    FreeFrame check reported green because it had not run:

      * the rate limiter failing open where Redis was unreachable;
      * `SetupGuardMiddleware`'s result depending on the ambient database,
        where the all-green configuration was the one in which the middleware
        never ran;
      * `test_smtp_security_modes` passing because no environment it ran in
        set the variable it was about.

    Locally a skip is right: somebody running the web tests on a laptop with
    no stack up should not be told their change is broken. In CI it is not:
    CI is the one place that is configured on purpose, a missing service
    there is a misconfiguration rather than a circumstance, and a company-
    scoping test that skipped is a cross-company leak nobody checked for.

    `CI` is the variable GitHub Actions sets on every runner, and every other
    CI system sets as well.
    """
    if os.environ.get("CI"):
        pytest.fail(
            "This test needs a real PostgreSQL database and there is none. "
            f"{reason}\n"
            "In CI that is a misconfiguration, not a circumstance — a "
            "company-scoping or uniqueness test that SKIPS is a check nobody "
            "performed, so it fails here instead (CLAUDE.md, the harness "
            "rule). Give the job a `postgres` service and point "
            "DATABASE_URL at it; `.github/workflows/ci.yml` does, and is the "
            "example to copy.",
            pytrace=False,
        )
    pytest.skip(
        "no PostgreSQL for the real-database suite, so these checks did NOT "
        f"run: {reason}. Start the dev stack and run the suite against it "
        "— `docker compose -f docker-compose.dev.yml up -d postgres redis` "
        "— or let CI do it, where an absent database fails instead of "
        "skipping."
    )


def _with_database(url: str, name: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    return urlunsplit(urlsplit(url)._replace(path=f"/{name}"))


@pytest.fixture(scope="session")
def pg_engine():
    """An engine on a scratch database with every table created, or skip."""
    from sqlalchemy import create_engine, text

    base_url = os.environ["DATABASE_URL"]
    # Connect to `postgres`, the maintenance database every server has, to
    # issue CREATE DATABASE — which cannot run inside a transaction, hence
    # AUTOCOMMIT.
    admin = create_engine(
        _with_database(base_url, "postgres"), isolation_level="AUTOCOMMIT"
    )
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{_SCRATCH_DB}"'))
            conn.execute(text(f'CREATE DATABASE "{_SCRATCH_DB}"'))
    except Exception as exc:  # pragma: no cover - environment-dependent
        admin.dispose()
        _no_postgres(f"{base_url.rsplit('@', 1)[-1]} did not answer: {exc}")

    from apps.api.database import Base
    import apps.api.models  # noqa: F401  — registers every table on Base

    # A pool big enough for the concurrency tests. The default is 5 + 10
    # overflow, and `test_number_series.py` runs 20 threads each holding a
    # session for the length of one allocation — on the default pool five of
    # them would spend 30 seconds waiting for a connection and then raise
    # `TimeoutError`, which is a failure of the harness reported as a failure
    # of the engine. `pool_pre_ping` because a connection abandoned by a
    # worker that a previous test's `join(timeout=…)` gave up on must not be
    # handed to the next test mid-transaction.
    engine = create_engine(
        _with_database(base_url, _SCRATCH_DB),
        pool_size=30,
        max_overflow=20,
        pool_pre_ping=True,
    )
    Base.metadata.create_all(engine)

    yield engine

    engine.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{_SCRATCH_DB}"'))
    admin.dispose()


@pytest.fixture
def pg_db(pg_engine):
    """A real Session, with the APP's own `SessionLocal` pointed at it too.

    Overriding `get_db` is not enough on its own. `AccountGateMiddleware` and
    `SetupGuardMiddleware` open their own sessions through
    `apps.api.database.SessionLocal` — they run before any route, so there is
    no dependency for them to take — and a test whose middleware talks to a
    different database than its handler is not testing the app it ships.

    `setup_guard._setup_complete` is reset around each test because it is a
    process-global cache: one test creating a superadmin would otherwise
    switch the guard off for every test that follows, including the ones that
    are meant to meet it.
    """
    from sqlalchemy import text
    from sqlalchemy.orm import sessionmaker

    import apps.api.database as database
    from apps.api.database import Base
    from apps.api.middleware import setup_guard

    Session = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    previous = (database.engine, database.SessionLocal, setup_guard._setup_complete)
    database.engine = pg_engine
    database.SessionLocal = Session
    setup_guard._setup_complete = False

    session = Session()
    try:
        yield session
    finally:
        session.close()
        # Truncate in reverse dependency order so foreign keys never block it.
        #
        # `audit_events` refuses DELETE: migration 0009 puts a trigger on it,
        # and the model attaches the same DDL to `after_create` so this
        # scratch schema has it too. Clearing the table between tests
        # therefore has to switch the triggers off — which is EXACTLY the hole
        # `models/audit.py` names: the table's owner can disable its own
        # triggers, so the claim is tamper-evidence against the application,
        # not tamper-proofing. Doing it here, in the open, is honest about
        # that; `test_audit_events.py` asserts the triggers are on and that
        # they fire, through the same role the application uses.
        with pg_engine.begin() as conn:
            for table in _APPEND_ONLY_TABLES:
                conn.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER USER"))
            try:
                # `documents.billing_item_id` -> `billing_plan_items` -> `billing_plans`
                # -> `documents` is a cycle (P3), and `sorted_tables` leaves the
                # foreign key that closes it out of its order. Cut it first.
                conn.execute(text("UPDATE documents SET billing_item_id = NULL"))
                for table in reversed(Base.metadata.sorted_tables):
                    conn.execute(table.delete())
            finally:
                for table in _APPEND_ONLY_TABLES:
                    conn.execute(
                        text(f"ALTER TABLE {table} ENABLE TRIGGER USER")
                    )
        database.engine, database.SessionLocal, setup_guard._setup_complete = previous


@pytest.fixture
def pg_client(pg_db):
    """A TestClient wired to the real session above.

    S3 is still patched: nothing in the company layer touches a bucket, and
    an unreachable MinIO would fail the app's lifespan rather than the test.
    """
    with patch("apps.api.services.s3_service.ensure_bucket_exists"), \
         patch("apps.api.services.s3_service.get_s3_client", return_value=MagicMock()):
        from fastapi.testclient import TestClient

        from apps.api.database import get_db
        from apps.api.main import app

        app.dependency_overrides[get_db] = lambda: pg_db
        client = TestClient(app, raise_server_exceptions=False)
        yield client
        app.dependency_overrides.clear()


# ─── Driving the instance-wide 2FA switch from a test ────────────────────────


@contextmanager
def require_2fa(value: bool):
    """Set `site_settings.require_2fa` for the duration, at BOTH readers.

    There are genuinely two, and P0b-1 is what made the difference matter:

      * `_login_outcome` asks `two_factor_required_for`, which lives in
        `services/site_settings_service.py` and consults the company roles as
        well as the switch;
      * `send_magic_code` keeps its own direct `require_2fa_enabled` import,
        because that gate is instance-wide policy about which credentials this
        install offers at all and deliberately did NOT become per-person.

    Patching only the router's name — which is what these tests did before —
    left the login branch reading the mock session, where every attribute is a
    truthy MagicMock, so every plain login came back as forced 2FA enrolment.
    The tests caught it, which is the point; this helper is the fix, and it
    keeps the REAL `two_factor_required_for` in the path so its role branch is
    still the thing being exercised.
    """
    with patch(
        "apps.api.services.site_settings_service.require_2fa_enabled",
        return_value=value,
    ), patch("apps.api.routers.auth.require_2fa_enabled", return_value=value):
        yield
