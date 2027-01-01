"""Migration 0108 (D382): companies move to "both maps" unless somebody had
changed the setting. Real PostgreSQL, a scratch database migrated to 0107.

Three companies: one on the untouched default, one a person set back to
Google Maps (the audit log says so), one on OpenStreetMap. Only the first
moves.
"""

import os

import pytest
from sqlalchemy import create_engine, text

from .test_projects_api import _alembic, _scratch_database


@pytest.fixture
def at_revision_0107(pg_engine):
    name, url, admin = _scratch_database(os.environ["DATABASE_URL"])
    result = _alembic(url, "upgrade", "0107_surcharge_switches")
    if result.returncode != 0:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()
        pytest.fail(f"could not migrate to 0107:\n{result.stderr}")
    engine = create_engine(url)
    try:
        yield engine, url
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()


def _maps(engine):
    with engine.connect() as conn:
        return dict(conn.execute(text("SELECT legal_name, map_provider FROM companies")).all())


def test_the_untouched_default_moves_to_both_and_a_choice_stays(at_revision_0107):
    engine, url = at_revision_0107
    with engine.begin() as conn:
        ids = {}
        for company, provider in (("untouched", "google"), ("chose google", "google"), ("chose osm", "osm")):
            ids[company] = conn.execute(text(
                "INSERT INTO companies (id, legal_name, default_currency, default_language, fiscal_year_start_month, "
                "timezone, require_2fa_roles, tax_advisor_reports, map_provider) VALUES (gen_random_uuid(), :n, "
                "'EUR', 'de', 1, 'Europe/Vienna', '[]', false, :p) RETURNING id"), {"n": company, "p": provider}).scalar()
        conn.execute(text(
            "INSERT INTO audit_events (id, company_id, entity_type, entity_id, action, changes) VALUES "
            "(gen_random_uuid(), :c, 'companies', :c, 'company.updated', "
            """'{"map_provider": ["osm", "google"]}')"""), {"c": ids["chose google"]})

    up = _alembic(url, "upgrade", "0108_map_provider_both")
    assert up.returncode == 0, up.stderr
    assert _maps(engine) == {"untouched": "both", "chose google": "google", "chose osm": "osm"}

    down = _alembic(url, "downgrade", "0107_surcharge_switches")
    assert down.returncode == 0, down.stderr
    assert _maps(engine) == {"untouched": "google", "chose google": "google", "chose osm": "osm"}
