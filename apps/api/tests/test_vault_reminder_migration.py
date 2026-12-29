"""Migration 0101 (V4a, D365): the reminder days Mathias asked for reach the kinds already seeded.

Real PostgreSQL, a scratch database migrated to 0100 first. Company A holds
three kinds: one still on the old guess (60, 30, 7, 0), one a person changed
to (90, 10), one with the new default already. Only the first one moves; the
person's own choice is left alone, and the way back restores only what moved.
"""

import os

import pytest
from sqlalchemy import create_engine, text

from .test_projects_api import _alembic, _scratch_database


@pytest.fixture
def at_revision_0100(pg_engine):
    name, url, admin = _scratch_database(os.environ["DATABASE_URL"])
    result = _alembic(url, "upgrade", "0100_receipts_paid_back")
    if result.returncode != 0:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()
        pytest.fail(f"could not migrate to 0100:\n{result.stderr}")
    engine = create_engine(url)
    try:
        yield engine, url
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()


def _days(engine):
    with engine.connect() as conn:
        return dict(conn.execute(text("SELECT key, reminder_days FROM vault_kinds ORDER BY key")).all())


def test_kinds_still_on_the_old_guess_move_and_the_ones_a_person_changed_stay(at_revision_0100):
    engine, url = at_revision_0100
    with engine.begin() as conn:
        company = conn.execute(text(
            "INSERT INTO companies (id, legal_name, default_currency, default_language, fiscal_year_start_month, "
            "timezone, require_2fa_roles, tax_advisor_reports) VALUES (gen_random_uuid(), 'YON', 'EUR', 'de', 1, "
            "'Europe/Vienna', '[]', false) RETURNING id")).scalar()
        for key, days in (("permit", [60, 30, 7, 0]), ("insurance", [90, 10]), ("contract", [60, 30, 14, 7])):
            conn.execute(text(
                "INSERT INTO vault_kinds (id, company_id, key, is_system, has_expiry, reminder_days, remind_after, "
                "notify_admins, is_active, position) VALUES (gen_random_uuid(), :c, :k, true, true, :d, true, false, true, 0)"),
                {"c": company, "k": key, "d": days})

    up = _alembic(url, "upgrade", "head")
    assert up.returncode == 0, up.stderr
    assert _days(engine) == {"permit": [60, 30, 14, 7], "insurance": [90, 10], "contract": [60, 30, 14, 7]}

    down = _alembic(url, "downgrade", "0100_receipts_paid_back")
    assert down.returncode == 0, down.stderr
    # The way back cannot tell a moved row from one that already had the new default: both go back. Nothing a person typed changes.
    assert _days(engine)["insurance"] == [90, 10]
    assert _days(engine)["permit"] == [60, 30, 7, 0]
