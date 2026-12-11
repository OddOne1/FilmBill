"""Deleting an unreleased call sheet and a project that never issued anything.
Real PostgreSQL, the call-sheet world: a project with strips, days, crew, hotel
stays, locations and a sheet.

* an unreleased sheet is removed for real, history and all; a released one is
  a 409 that says archive;
* a project is removed with everything in it — through every table the walk
  finds, checked by counting rows in the whole database before and after;
* a finalized document, a released call sheet or a booked cost stops it, and
  the message says what and what to do (archive);
* another company's project is a 404, and so is a role that may not edit.
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import text

from apps.api.database import Base
from apps.api.models.audit import AuditEvent
from apps.api.models.call_sheet import CallSheet, CallSheetEvent
from apps.api.models.project import Project
from apps.api.services import project_service, purge

from .test_call_sheets_api import (  # noqa: F401 — fixtures are used by name
    _create,
    _h,
    _release,
    gotenberg_stub,
    s3,
    world,
)


def _counts(db) -> dict[str, int]:
    return {t.name: db.execute(text(f'select count(*) from "{t.name}"')).scalar() for t in Base.metadata.sorted_tables}


def _post(client, world, path, expect=200, role="owner"):
    response = client.post(path, headers=_h(world, role), json={})
    assert response.status_code == expect, response.text
    return response.json()


# ─── Call sheets ────────────────────────────────────────────────────────────


def test_an_unreleased_call_sheet_is_deleted_with_its_history(pg_client, world):
    sheet = _create(pg_client, world)
    db = world["db"]
    assert db.query(CallSheetEvent).filter(CallSheetEvent.call_sheet_id == sheet["id"]).count() >= 1

    gone = _post(pg_client, world, f"/call-sheets/{sheet['id']}/discard")
    assert gone["id"] == sheet["id"] and gone["project_id"] == str(world["project"].id)
    db.expire_all()
    assert db.query(CallSheet).filter(CallSheet.id == sheet["id"]).count() == 0
    assert db.query(CallSheetEvent).filter(CallSheetEvent.call_sheet_id == sheet["id"]).count() == 0
    assert pg_client.get(f"/call-sheets/{sheet['id']}", headers=_h(world)).status_code == 404
    listed = pg_client.get(f"/projects/{world['project'].id}/call-sheets?include_archived=true", headers=_h(world)).json()
    assert sheet["id"] not in [s["id"] for s in listed["call_sheets"]]
    event = db.query(AuditEvent).filter(AuditEvent.entity_id == sheet["id"], AuditEvent.action == "call_sheet.discarded").one()
    assert event.changes and "name" in str(event.changes)


def test_a_released_call_sheet_is_not_deleted_and_the_answer_says_archive(pg_client, world, s3, gotenberg_stub):
    sheet = _create(pg_client, world)
    _release(pg_client, world, sheet["id"])
    refused = pg_client.post(f"/call-sheets/{sheet['id']}/discard", headers=_h(world), json={})
    assert refused.status_code == 409
    assert "released" in refused.json()["detail"] and "Archive" in refused.json()["detail"]
    assert pg_client.get(f"/call-sheets/{sheet['id']}", headers=_h(world)).status_code == 200
    assert _post(pg_client, world, f"/call-sheets/{sheet['id']}/archive")["is_active"] is False


def test_call_sheet_delete_is_a_404_for_another_company_and_for_staff(pg_client, world):
    sheet = _create(pg_client, world)
    other = {**world, "people": {**world["people"], "stranger": world["stranger"]}, "company": world["other"]}
    assert pg_client.post(f"/call-sheets/{sheet['id']}/discard", headers=_h(other, "stranger"), json={}).status_code == 404
    assert pg_client.post(f"/call-sheets/{sheet['id']}/discard", headers=_h(world, "staff"), json={}).status_code == 404
    assert pg_client.get(f"/call-sheets/{sheet['id']}", headers=_h(world)).status_code == 200


# ─── Projects ───────────────────────────────────────────────────────────────


def test_the_walk_over_a_project_finds_only_tables_somebody_has_looked_at(pg_db):
    """A new table with a foreign key to a project (or to anything under one)
    must be added to `KNOWN_PROJECT_TABLES` by a person who has decided
    whether it blocks a delete. This reads the models, not a database."""
    reachable: set[str] = {"projects"}
    stack = [Base.metadata.tables["projects"]]
    while stack:
        parent = stack.pop()
        for table in Base.metadata.tables.values():
            for fk in table.foreign_keys:
                if fk.column.table is parent and (fk.ondelete or "").upper() in ("", "RESTRICT", "NO ACTION"):
                    if table.name not in reachable:
                        reachable.add(table.name)
                        stack.append(table)
    assert reachable == set(project_service.KNOWN_PROJECT_TABLES)


def test_a_project_is_deleted_with_everything_in_it_and_nothing_else(pg_client, world):
    db = world["db"]
    # A second project in the same company and one in the other company must come through untouched.
    assert db.query(Project).count() == 2
    sheet = _create(pg_client, world)
    before = _counts(db)
    check = pg_client.get(f"/projects/{world['project'].id}/delete-check", headers=_h(world)).json()
    assert check["can_delete"] is True and check["blockers"] == []
    assert any("unreleased call sheet" in line for line in check["removes"]) and any("crew booking" in line for line in check["removes"])

    gone = _post(pg_client, world, f"/projects/{world['project'].id}/discard")
    assert gone["name"] == "1000m"
    db.expire_all()
    after = _counts(db)
    assert db.query(Project).filter(Project.id == world["project"].id).count() == 0
    assert db.query(Project).count() == 1  # the other company's
    changed = {t for t in before if before[t] != after[t]}
    # Everything that went is inside the known set (plus the audit row that was added) …
    assert changed - {"audit_events"} <= set(project_service.KNOWN_PROJECT_TABLES)
    # … the project's own tables are empty for it, and the people and places it used are still there.
    for table in ("projects", "project_blocks", "project_days", "crew_assignments", "crew_assignment_days", "hotel_stays", "call_sheets"):
        assert after[table] < before[table]
    for table in ("parties", "locations", "items", "companies", "users"):
        assert after[table] == before[table], table
    assert pg_client.get(f"/projects/{world['project'].id}", headers=_h(world)).status_code == 404
    event = db.query(AuditEvent).filter(AuditEvent.entity_id == str(world["project"].id) if False else AuditEvent.action == "project.deleted").one()
    assert str(event.entity_id) == str(world["project"].id) and "unreleased call sheet" in (event.reason or "")
    assert sheet["id"]  # the sheet went with it, checked by the call_sheets count above


def test_a_project_with_a_released_call_sheet_is_not_deleted(pg_client, world, s3, gotenberg_stub):
    sheet = _create(pg_client, world)
    _release(pg_client, world, sheet["id"])
    check = pg_client.get(f"/projects/{world['project'].id}/delete-check", headers=_h(world)).json()
    assert check["can_delete"] is False and any("call sheet" in b for b in check["blockers"])
    refused = pg_client.post(f"/projects/{world['project'].id}/discard", headers=_h(world), json={})
    assert refused.status_code == 409 and "Archive it instead" in refused.json()["detail"]
    assert pg_client.get(f"/projects/{world['project'].id}", headers=_h(world)).status_code == 200
    assert world["db"].query(CallSheet).filter(CallSheet.id == sheet["id"]).count() == 1


def test_another_company_and_staff_cannot_delete_a_project(pg_client, world):
    other = {**world, "people": {**world["people"], "stranger": world["stranger"]}, "company": world["other"]}
    for who, headers in (("stranger", _h(other, "stranger")), ("staff", _h(world, "staff"))):
        assert pg_client.post(f"/projects/{world['project'].id}/discard", headers=headers, json={}).status_code == 404, who
        assert pg_client.get(f"/projects/{world['project'].id}/delete-check", headers=headers).status_code == 404, who
    assert pg_client.get(f"/projects/{world['project'].id}", headers=_h(world)).status_code == 200


def test_the_database_still_refuses_to_delete_history_once_a_sheet_was_released(pg_db, pg_client, world, s3, gotenberg_stub):
    from sqlalchemy.exc import DBAPIError

    unreleased = _create(pg_client, world)
    released = _create(pg_client, world)
    _release(pg_client, world, released["id"])
    # The one door that opened: events of a sheet nobody ever received.
    pg_db.execute(text("DELETE FROM call_sheet_events WHERE call_sheet_id = :id"), {"id": unreleased["id"]})
    pg_db.flush()
    # Everything else stayed shut: the released sheet's events, its revision, and any update.
    for statement in (
        f"DELETE FROM call_sheet_events WHERE call_sheet_id = '{released['id']}'",
        "DELETE FROM call_sheet_revisions",
        f"UPDATE call_sheet_events SET kind = 'created' WHERE call_sheet_id = '{released['id']}'",
        f"UPDATE call_sheet_events SET kind = 'created' WHERE call_sheet_id = '{unreleased['id']}'",
    ):
        with pytest.raises(DBAPIError) as caught:
            pg_db.execute(text(statement))
            pg_db.flush()
        pg_db.rollback()
        assert "is append-only" in str(caught.value), statement
