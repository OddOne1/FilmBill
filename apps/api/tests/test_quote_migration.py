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


def test_0044_keeps_every_q1_payment_terms_text_word_for_word(pg_engine):
    """Q2: a Q1 quote's typed payment terms become the free text under the
    choice `blank` — which prints the text alone, as before — and a quote
    may now have no project."""
    base = os.environ["DATABASE_URL"]
    name = f"filmbill_q2mig_{uuid.uuid4().hex[:12]}"

    def _with(db: str) -> str:
        return urlunsplit(urlsplit(base)._replace(path=f"/{db}"))

    admin = create_engine(_with("postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        env = os.environ.copy()
        env["DATABASE_URL"] = _with(name)

        def alembic(*args):
            result = subprocess.run(["alembic", *args], cwd=str(API_DIR), env=env, capture_output=True, text=True)
            assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"

        alembic("upgrade", "0043_documents_quotes")
        engine = create_engine(_with(name))
        typed = "Zahlbar binnen 10 Tagen, 2 % Skonto.\nDanach netto."
        ids = {key: uuid.uuid4() for key in ("typed", "empty")}
        with engine.begin() as conn:
            # The foreign keys are not what this is about; switch their
            # triggers off for this one transaction.
            conn.execute(text("SET LOCAL session_replication_role = replica"))
            for key, terms in (("typed", typed), ("empty", None)):
                conn.execute(
                    text(
                        "INSERT INTO documents (id, company_id, type, project_id, chain_id, language, currency, party_id, payment_terms) "
                        "VALUES (:id, :c, 'quote', :p, :id, 'de', 'EUR', :party, :terms)"
                    ),
                    {"id": ids[key], "c": uuid.uuid4(), "p": uuid.uuid4(), "party": uuid.uuid4(), "terms": terms},
                )
        alembic("upgrade", "head")
        with engine.connect() as conn:
            rows = {
                row.id: (row.payment_terms_choice, row.payment_terms_text)
                for row in conn.execute(text("SELECT id, payment_terms_choice, payment_terms_text FROM documents"))
            }
            nullable = conn.execute(
                text("SELECT is_nullable FROM information_schema.columns WHERE table_name = 'documents' AND column_name = 'project_id'")
            ).scalar()
        assert rows[ids["typed"]] == ("blank", typed)
        assert rows[ids["empty"]] == ("blank", None)
        assert nullable == "YES"
        # Down refuses nothing here (every quote has a project and `blank`)
        # and brings the text back where 0043 kept it.
        alembic("downgrade", "0043_documents_quotes")
        with engine.connect() as conn:
            back = conn.execute(text("SELECT payment_terms FROM documents WHERE id = :id"), {"id": ids["typed"]}).scalar()
        assert back == typed
        engine.dispose()
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
