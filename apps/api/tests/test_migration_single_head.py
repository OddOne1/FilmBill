"""The migration chain has exactly one head.

Two threads wrote revision 0050 against 0049 and both merged (2026-12-11), so
main briefly had two heads and `alembic upgrade head` refuses to run on a
server with two. The "migrations match the models" check does not notice: it
runs `upgrade head` only after the heads were already joined by hand. This
reads the real revision files, the same ones the server will run.
"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

API = Path(__file__).resolve().parents[1]


def _script() -> ScriptDirectory:
    cfg = Config(str(API / "alembic.ini"))
    cfg.set_main_option("script_location", str(API / "alembic"))
    return ScriptDirectory.from_config(cfg)


def test_the_migration_chain_has_one_head():
    heads = _script().get_heads()
    assert len(heads) == 1, f"Two or more migration heads: {sorted(heads)}. Join them with a merge revision."


def test_every_revision_id_fits_the_version_column():
    too_long = [r.revision for r in _script().walk_revisions() if len(r.revision) > 32]
    assert too_long == [], f"Revision ids over 32 characters break alembic_version: {too_long}"
