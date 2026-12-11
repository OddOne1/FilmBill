"""Deleting a row together with everything that hangs off it.

Used for the few things FilmBill really deletes: a draft revision of a quote
(so that "Revise" can use its version number again) and a whole project that
never had a finalized document. Everything else is retired with `is_active`.

**Why this walks the schema instead of listing tables.** A project owns about
thirty tables and the list grows with every feature. A hand-written list is
right on the day it is written and silently incomplete after the next
migration: the delete then fails on a foreign key, or worse, leaves rows
behind. This walks the foreign keys of the models instead. A table that nobody
told about projects is still found, and `tests/test_purge.py` fails the build
when the walk reaches a table nobody has looked at (`KNOWN_PROJECT_TABLES`).

Only `RESTRICT` / `NO ACTION` keys are followed: those are the rows that
would stop the delete. `SET NULL` and `CASCADE` keys are the database's own
business and stay with it (a mail-log row loses its document id, nothing more).

The walk and the delete are separate calls on purpose. `plan()` reads and
changes nothing, so a caller can look at what would go (to refuse, or to show
the person a count) before `execute()` removes it, in the caller's
transaction. No commit here.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from sqlalchemy import Table, delete, update
from sqlalchemy.orm import Session

try:
    from ..database import Base
except ImportError:  # pragma: no cover
    from database import Base

_BLOCKING = {None, "", "RESTRICT", "NO ACTION"}

#: table name -> set of primary keys
Plan = dict[str, set[Any]]


def _children(parent: Table):
    """(child table, foreign key) pairs that would block deleting `parent` rows."""
    for table in Base.metadata.tables.values():
        for fk in table.foreign_keys:
            if fk.column.table is parent and (fk.ondelete or "").upper() in _BLOCKING:
                yield table, fk


def _pk(table: Table):
    columns = list(table.primary_key.columns)
    if len(columns) != 1:  # pragma: no cover - none today; fail loudly if one appears
        raise RuntimeError(f"{table.name} has a composite primary key; purge cannot walk it yet.")
    return columns[0]


def plan(db: Session, root: Table, ids: Iterable[Any]) -> Plan:
    """Every row that has to go with `ids` of `root`, by table. Reads only."""
    found: Plan = defaultdict(set)
    found[root.name] |= set(ids)
    frontier: list[tuple[Table, set[Any]]] = [(root, set(ids))]
    while frontier:
        table, parent_ids = frontier.pop()
        if not parent_ids:
            continue
        for child, fk in _children(table):
            pk = _pk(child)
            rows = db.query(pk).filter(fk.parent.in_(list(parent_ids))).all()
            fresh = {row[0] for row in rows} - found[child.name]
            if fresh:
                found[child.name] |= fresh
                frontier.append((child, fresh))
    return {name: ids for name, ids in found.items() if ids}


def execute(db: Session, found: Plan) -> dict[str, int]:
    """Delete what `plan` found, children first (the order `sorted_tables`
    gives from the foreign keys). Two kinds of link cannot be ordered and are
    emptied first, where they can be empty: a table pointing at itself (a
    group inside a group) and a key declared `use_alter`, which is how the
    models mark the one real cycle (a document and its billing-plan item).
    Any other link is left alone: setting it to NULL could collide with a
    unique index of its own. Returns the count per table."""
    for name in found:
        table = Base.metadata.tables[name]
        for fk in table.foreign_keys:
            circular = fk.column.table is table or bool(fk.use_alter)
            if circular and fk.parent.nullable and fk.column.table.name in found:
                db.execute(update(table).where(_pk(table).in_(list(found[name]))).values({fk.parent.name: None}))
    counts: dict[str, int] = {}
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in found:
            db.execute(delete(table).where(_pk(table).in_(list(found[table.name]))))
            counts[table.name] = len(found[table.name])
    db.flush()
    return counts
