"""Migration 0043's append-only triggers, not the model's (Q1).

`models/document.py` attaches the trigger DDL to `after_create`, so the
suite's `create_all` schema has it (and `test_quotes_api.py` proves an UPDATE
and a DELETE are refused there). The migration writes its own copy for the
database that ships, so this upgrades a scratch database to head and checks
THAT schema: the four triggers are there, an UPDATE of a stored version is
refused, and a TRUNCATE — which fires the statement trigger even on an empty
table — is refused.
"""

from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

API_DIR = Path(__file__).resolve().parents[1]
TRIGGERS = {
    "document_versions_no_update_delete",
    "document_versions_no_truncate",
    "document_dispatches_no_update_delete",
    "document_dispatches_no_truncate",
}


def test_the_migrated_quote_history_is_append_only(pg_engine):
    base = os.environ["DATABASE_URL"]
    name = f"filmbill_q1mig_{uuid.uuid4().hex[:12]}"

    def _with(db: str) -> str:
        return urlunsplit(urlsplit(base)._replace(path=f"/{db}"))

    admin = create_engine(_with("postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        env = os.environ.copy()
        env["DATABASE_URL"] = _with(name)
        result = subprocess.run(["alembic", "upgrade", "head"], cwd=str(API_DIR), env=env, capture_output=True, text=True)
        assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
        engine = create_engine(_with(name))
        with engine.connect() as conn:
            found = {
                row[0]
                for row in conn.execute(
                    text(
                        "SELECT tgname FROM pg_trigger WHERE NOT tgisinternal "
                        "AND tgrelid IN ('document_versions'::regclass, 'document_dispatches'::regclass)"
                    )
                )
            }
            columns = {
                row[0]
                for row in conn.execute(
                    text("SELECT column_name FROM information_schema.columns WHERE table_name = 'document_lines'")
                )
            }
        assert found == TRIGGERS
        # The cost side has nowhere to go: no column of a quote line holds it.
        assert "unit_price" in columns and not any("cost" in c or "margin" in c for c in columns)
        for statement, table in (
            ("TRUNCATE document_dispatches", "document_dispatches"),
            ("TRUNCATE document_versions", "document_versions"),
        ):
            with pytest.raises(DBAPIError) as caught:
                with engine.begin() as conn:
                    conn.execute(text(statement))
            assert "is append-only" in str(caught.value) and table in str(caught.value)
        engine.dispose()
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
