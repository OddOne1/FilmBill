"""Migration 0038's append-only triggers, not the model's (C1).

`models/call_sheet.py` attaches the trigger DDL to `after_create`, so the
suite's `create_all` schema has it (and `test_call_sheets_api.py` proves an
UPDATE and a DELETE are refused there). The migration writes its own copy for
the real database — the one that ships — so this upgrades a scratch database
to head and checks THAT schema: the four triggers are there and a TRUNCATE,
which fires the statement trigger even on an empty table, is refused.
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

from apps.api.models.call_sheet import APPEND_ONLY_TRIGGER_NAMES

API_DIR = Path(__file__).resolve().parents[1]


def test_the_migrated_call_sheet_history_is_append_only(pg_engine):
    base = os.environ["DATABASE_URL"]
    name = f"filmbill_c1mig_{uuid.uuid4().hex[:12]}"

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
                        "AND tgrelid IN ('call_sheet_revisions'::regclass, 'call_sheet_events'::regclass)"
                    )
                )
            }
        assert found == set(APPEND_ONLY_TRIGGER_NAMES)
        # Events alone; revisions only together with the events that point at
        # them, and the approvals and mails that point at the revisions (a foreign key
        # refuses it otherwise, for a reason of its own).
        for statement, table in (
            ("TRUNCATE call_sheet_events", "call_sheet_events"),
            ("TRUNCATE call_sheet_revisions, call_sheet_events, call_sheet_approvals, call_sheet_deliveries", "call_sheet_"),
        ):
            with pytest.raises(DBAPIError) as caught:
                with engine.begin() as conn:
                    conn.execute(text(statement))
            assert "is append-only; TRUNCATE is not permitted on it" in str(caught.value)
            assert table in str(caught.value)
        engine.dispose()
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
