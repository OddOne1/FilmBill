"""The document vault, second slice (V2): kinds as data and the expiry reminders.

Real PostgreSQL. The reminder job is called with a stated "now", and one test
runs the job as the beat schedule does (the registered Celery task, by its
name, against the database) so that a schedule entry nobody serves cannot pass
for a working reminder (CLAUDE.md rule 17b).
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from datetime import date, datetime, time, timedelta, timezone

import pytest

from apps.api.models.audit import AuditEvent
from apps.api.models.activity import Notification, NotificationType
from apps.api.models.company import Company
from apps.api.models.user import User
from apps.api.models.vault import VaultExpiryNotice, VaultFile, VaultKind
from apps.api.services import vault_expiry_service

from .company_factories import make_project_block, make_project_stop
from .test_quotes_api import _h, world  # noqa: F401
from .test_vault import PDF, _folders, _named, _open_project, _setup, _share, _upload, _user, s3  # noqa: F401

#: Noon today, never a fixed date: the file lists and counts judge "expired" by the real day.
NOON = datetime.combine(date.today(), time(12, 0), tzinfo=timezone.utc)
TODAY = NOON.date()


def _in(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def _run(world, now=NOON):
    world["db"].expire_all()
    result = vault_expiry_service.run_expiry(world["db"], now=now)
    world["db"].expire_all()
    return result


def _notices(world, role):
    return (
        world["db"].query(Notification)
        .filter(Notification.user_id == world["people"][role].id, Notification.type == NotificationType.vault)
        .order_by(Notification.created_at)
        .all()
    )


def _permit(client, world, folders, expires, role="owner", folder="Permits", **form):
    return _upload(client, world, folders[folder]["id"], role=role, expires_on=expires, **form)["file"]


# ─── Kinds ──────────────────────────────────────────────────────────────────


def test_a_company_gets_the_standard_kinds_once_and_everybody_may_read_them(pg_client, world, s3):
    kinds = pg_client.get("/vault/kinds", headers=_h(world, "staff")).json()["kinds"]
    assert [k["key"] for k in kinds][:3] == ["permit", "contract", "insurance"]
    assert all(k["is_system"] and k["name"] is None for k in kinds) and len(kinds) == 10
    insurance = next(k for k in kinds if k["key"] == "insurance")
    assert insurance["notify_admins"] is True and insurance["has_expiry"] is True
    assert len(pg_client.get("/vault/kinds", headers=_h(world)).json()["kinds"]) == 10  # not seeded twice
    world["db"].expire_all()
    assert world["db"].query(VaultKind).filter_by(company_id=world["company"].id).count() == 10


def test_only_owner_and_admin_change_kinds_and_a_standard_kind_keeps_its_name(pg_client, world, s3):
    kinds = {k["key"]: k for k in pg_client.get("/vault/kinds", headers=_h(world)).json()["kinds"]}
    permit = kinds["permit"]
    for role in ("producer", "accountant", "staff", "tax_advisor"):
        refused = pg_client.patch(f"/vault/kinds/{permit['id']}", headers=_h(world, role), json={"has_expiry": False})
        assert refused.status_code in (403, 404), (role, refused.status_code)
        assert pg_client.post("/vault/kinds", headers=_h(world, role), json={"name": "Crew visa"}).status_code in (403, 404)
    ok = pg_client.patch(f"/vault/kinds/{permit['id']}", headers=_h(world, "admin"), json={"reminder_days": [14, 14, 3], "remind_after": False})
    assert ok.status_code == 200 and ok.json()["reminder_days"] == [14, 3] and ok.json()["remind_after"] is False
    renamed = pg_client.patch(f"/vault/kinds/{permit['id']}", headers=_h(world), json={"name": "Licence"})
    assert renamed.status_code == 422, renamed.text
    assert "cannot be changed" in renamed.json()["detail"]
    hidden = pg_client.patch(f"/vault/kinds/{permit['id']}", headers=_h(world), json={"is_active": False})
    assert hidden.status_code == 422 and "cannot be put away" in hidden.json()["detail"]
    too_long = pg_client.patch(f"/vault/kinds/{permit['id']}", headers=_h(world), json={"reminder_days": [400]})
    assert too_long.status_code == 422 and "from 0 to 365" in too_long.json()["detail"]


def test_a_company_makes_its_own_kind_uses_it_and_puts_it_away_without_losing_files(pg_client, world, s3):
    made = pg_client.post("/vault/kinds", headers=_h(world), json={"name": "Crew visa", "reminder_days": [30, 10]})
    assert made.status_code == 201, made.text
    kind = made.json()
    assert kind["key"].startswith("custom_") and kind["is_system"] is False and kind["reminder_days"] == [30, 10]
    assert pg_client.post("/vault/kinds", headers=_h(world), json={"name": "  crew   VISA "}).status_code == 422
    folders = _setup(pg_client, world)
    doc = _upload(pg_client, world, folders["Permits"]["id"], kind=kind["key"], expires_on=_in(90))["file"]
    assert doc["kind"] == kind["key"]
    put_away = pg_client.patch(f"/vault/kinds/{kind['id']}", headers=_h(world), json={"is_active": False})
    assert put_away.status_code == 200 and put_away.json()["in_use"] == 1
    assert kind["key"] not in {k["key"] for k in pg_client.get("/vault/kinds", headers=_h(world)).json()["kinds"]}
    assert kind["key"] in {k["key"] for k in pg_client.get("/vault/kinds?all=true", headers=_h(world)).json()["kinds"]}
    refused = _upload(pg_client, world, folders["Permits"]["id"], kind=kind["key"], filename="two.pdf", expect=422)
    assert "kind of document" in refused["detail"]
    assert pg_client.get(f"/vault/files/{doc['id']}", headers=_h(world)).json()["kind"] == kind["key"]  # the old file keeps it
    world["db"].expire_all()
    audit = [a.action for a in world["db"].query(AuditEvent).all()]
    assert "vault.kind_created" in audit and "vault.kind_updated" in audit


# ─── The reminder job ───────────────────────────────────────────────────────


def test_a_reminder_is_written_once_for_each_step_and_never_twice(pg_client, world, s3):
    folders = _setup(pg_client, world)
    doc = _permit(pg_client, world, folders, _in(8), role="producer", filename="drone.pdf")
    # 8 days left: the 60 and 30 day reminders are behind it, so one notice says so now
    assert _run(world)["notifications"] == 1
    first = _notices(world, "producer")
    assert [n.title for n in first] == ["drone.pdf expires in 8 days"]
    assert first[0].link.endswith(f"folder={folders['Permits']['id']}&file={doc['id']}") and "tab=documents&sub=files" in first[0].link
    assert first[0].read is False and "Permit" in first[0].body
    _run(world, NOON + timedelta(hours=5))  # the same day again: nothing
    assert len(_notices(world, "producer")) == 1
    _run(world, NOON + timedelta(days=1))  # 7 days left
    _run(world, NOON + timedelta(days=1, hours=3))
    _run(world, NOON + timedelta(days=8))  # the day itself: no reminder (D365, Mathias: 60, 30, 14, 7 and once after)
    assert len(_notices(world, "producer")) == 2
    _run(world, NOON + timedelta(days=9))  # the day after
    assert [n.title for n in _notices(world, "producer")] == [
        "drone.pdf expires in 8 days", "drone.pdf expires in 7 days", f"drone.pdf expired on {TODAY + timedelta(days=8):%-d %b %Y}",
    ]
    _run(world, NOON + timedelta(days=20))  # long after: nothing more, ever
    assert len(_notices(world, "producer")) == 3


def test_a_document_stored_late_gets_only_the_tightest_reminder(pg_client, world, s3):
    folders = _setup(pg_client, world)
    _permit(pg_client, world, folders, _in(5), role="producer")
    assert _run(world)["notifications"] == 1
    assert [n.title for n in _notices(world, "producer")] == ["permit.pdf expires in 5 days"]
    rows = world["db"].query(VaultExpiryNotice).filter_by(user_id=world["people"]["producer"].id).all()
    assert sorted((r.days, r.sent) for r in rows) == [(7, True), (14, False), (30, False), (60, False)]
    _run(world, NOON + timedelta(days=1))
    assert len(_notices(world, "producer")) == 1  # 4 days left: nothing new is due


def test_the_job_runs_as_the_schedule_runs_it(pg_client, world, s3):
    """The beat entry names a task the worker has, on a queue a container serves, and running it writes the notice."""
    from apps.api.tasks.celery_app import celery_app

    for module in celery_app.conf.include:  # what a worker imports at start
        __import__(module)
    entry = celery_app.conf.beat_schedule["vault-expiry-run"]
    assert entry["task"] == "vault_expiry.run" and entry["task"] in celery_app.tasks
    assert celery_app.amqp.router.route({}, entry["task"])["queue"].name == "maintenance"
    folders = _setup(pg_client, world)
    _permit(pg_client, world, folders, (date.today() + timedelta(days=3)).isoformat(), role="producer")
    result = celery_app.tasks[entry["task"]].apply().get()
    assert result["notifications"] >= 1 and result["failed"] == 0
    assert any("expires in 3 days" in n.title for n in _notices(world, "producer"))


def test_nobody_hears_of_a_document_in_a_folder_they_cannot_open(pg_client, world, s3):
    folders = _setup(pg_client, world)
    _share(pg_client, world, folders["Permits"]["id"], [{"user_id": _user(world, "staff"), "role": None, "level": "edit"}])
    _permit(pg_client, world, folders, _in(2), role="staff", filename="staff-upload.pdf")
    _share(pg_client, world, folders["Permits"]["id"], [])  # staff is taken off the list again
    _run(world)
    assert _notices(world, "staff") == []  # a reminder carries the name; the folder does not exist for them now
    _share(pg_client, world, folders["Permits"]["id"], [{"user_id": _user(world, "staff"), "role": None, "level": "view"}])
    _run(world, NOON + timedelta(hours=2))
    assert [n.title for n in _notices(world, "staff")] == ["staff-upload.pdf expires in 2 days"]


def test_insurance_is_also_told_to_every_admin_and_owner_and_other_kinds_are_not(pg_client, world, s3):
    folders = _setup(pg_client, world)
    _upload(pg_client, world, folders["Insurance"]["id"], role="producer", kind="insurance", expires_on=_in(6), filename="hiscox.pdf")
    _permit(pg_client, world, folders, _in(6), role="producer", filename="permit.pdf")
    _run(world)
    assert sorted(n.title for n in _notices(world, "producer")) == ["hiscox.pdf expires in 6 days", "permit.pdf expires in 6 days"]
    for role in ("owner", "admin"):
        assert [n.title for n in _notices(world, role)] == ["hiscox.pdf expires in 6 days"], role
    assert _notices(world, "accountant") == []


def test_a_document_no_longer_needed_or_in_the_trash_is_never_reminded(pg_client, world, s3):
    folders = _setup(pg_client, world)
    quiet = _permit(pg_client, world, folders, _in(2), role="producer", filename="old.pdf")
    gone = _permit(pg_client, world, folders, _in(2), role="producer", filename="deleted.pdf")
    kept = _permit(pg_client, world, folders, _in(2), role="producer", filename="kept.pdf")
    off = pg_client.patch(f"/vault/files/{quiet['id']}", headers=_h(world), json={"no_longer_needed": True})
    assert off.status_code == 200 and off.json()["no_longer_needed"] is True and off.json()["expiry_state"] == "none"
    pg_client.delete(f"/vault/files/{gone['id']}", headers=_h(world))
    _run(world)
    assert [n.title for n in _notices(world, "producer")] == ["kept.pdf expires in 2 days"]
    # and it no longer counts as expiring anywhere
    counts = _named(_folders(pg_client, world), "Permits")
    assert counts["soon_count"] == 1
    found = pg_client.get("/vault/search?expiring=true", headers=_h(world)).json()["files"]
    assert [f["name"] for f in found] == [kept["name"]]


def test_a_corrected_date_starts_the_reminders_again(pg_client, world, s3):
    folders = _setup(pg_client, world)
    doc = _permit(pg_client, world, folders, _in(2), role="producer", filename="renew.pdf")
    _run(world)
    assert len(_notices(world, "producer")) == 1
    patched = pg_client.patch(f"/vault/files/{doc['id']}/versions/1", headers=_h(world), json={"expires_on": _in(400)})
    assert patched.status_code == 200
    _run(world, NOON + timedelta(hours=1))
    assert len(_notices(world, "producer")) == 1  # a year away: nothing due
    pg_client.patch(f"/vault/files/{doc['id']}/versions/1", headers=_h(world), json={"expires_on": _in(1)})
    _run(world, NOON + timedelta(hours=2))
    assert [n.title for n in _notices(world, "producer")][-1] == "renew.pdf expires tomorrow"


def test_a_new_version_with_a_later_date_stops_the_warnings_about_the_old_one(pg_client, world, s3):
    folders = _setup(pg_client, world)
    doc = _permit(pg_client, world, folders, _in(2), role="producer", filename="renewed.pdf")
    renewed = pg_client.post(
        f"/vault/files/{doc['id']}/versions", headers=_h(world, "producer"), files={"file": ("v2.pdf", PDF + b"2")}, data={"expires_on": _in(365)},
    )
    assert renewed.status_code == 201, renewed.text
    _run(world)
    assert _notices(world, "producer") == []


def test_the_day_is_the_companys_day_and_the_words_are_the_readers_language(pg_client, world, s3):
    folders = _setup(pg_client, world)
    _permit(pg_client, world, folders, "2026-12-29", role="producer", filename="visa.pdf")
    world["db"].query(Company).filter_by(id=world["company"].id).update({"timezone": "Pacific/Auckland"})
    world["db"].query(User).filter_by(id=world["people"]["producer"].id).update({"preferences": {"language": "de"}})
    world["db"].commit()
    late_utc = datetime(2026, 12, 28, 23, 0, tzinfo=timezone.utc)  # already the 29th at the company
    _run(world, late_utc)
    assert [n.title for n in _notices(world, "producer")] == ["visa.pdf läuft heute ab"]
    assert vault_expiry_service.company_today(world["db"].get(Company, world["company"].id), late_utc) == date(2026, 12, 29)


def test_a_bad_time_zone_name_does_not_stop_the_reminders():
    company = SimpleNamespace(timezone="Mars/Olympus")
    assert vault_expiry_service.company_today(company, NOON) == TODAY


def test_the_steps_that_are_due():
    due = vault_expiry_service.due_reminders
    assert due(61, [60, 30, 7, 0], True) == []
    assert due(30, [60, 30, 7, 0], True) == [60, 30]
    assert due(0, [60, 30, 7, 0], True) == [60, 30, 7, 0]
    assert due(-1, [60, 30, 7, 0], True) == [60, 30, 7, 0, -1]
    assert due(-1, [60, 30, 7, 0], False) == [60, 30, 7, 0]
    assert due(5, [], True) == []


def test_the_default_steps_are_the_ones_mathias_asked_for():
    """60, 30, 14 and 7 days before and once after; nothing on the day itself (D365)."""
    from apps.api.models.vault import DEFAULT_REMINDER_DAYS

    due = vault_expiry_service.due_reminders
    steps = list(DEFAULT_REMINDER_DAYS)
    assert steps == [60, 30, 14, 7]
    assert due(14, steps, True) == [60, 30, 14]
    assert due(7, steps, True) == [60, 30, 14, 7]
    assert due(0, steps, True) == [60, 30, 14, 7] and due(-1, steps, True) == [60, 30, 14, 7, -1]


# ─── Does the document outlast the shoot? ───────────────────────────────────


def test_a_document_that_runs_out_before_the_last_shoot_day_says_so(pg_client, world, s3):
    from apps.api.models.project import Project

    db, company = world["db"], world["company"]
    project = db.get(Project, uuid.UUID(world["project"]["id"]))
    stop = make_project_stop(db, company, project, name="Graz")
    block = make_project_block(db, company, project, start_date=date(2027, 3, 1), end_date=date(2027, 3, 3))
    block.stop_id = stop.id
    make_project_block(db, company, project, start_date=date(2027, 5, 10), end_date=date(2027, 5, 10))  # a later, other strip
    db.commit()
    every = _open_project(pg_client, world)["folders"]
    # The project and each of its stops have a folder called Permits: tell them apart by the stop.
    folders = {f["name"]: f for f in every if f["stop_id"] is None}
    stop_permits = next(f for f in every if f["stop_id"] and f["name"] == "Permits")
    short = _upload(pg_client, world, folders["Permits"]["id"], kind="permit", expires_on="2027-04-01", filename="short.pdf")["file"]
    long = _upload(pg_client, world, folders["Permits"]["id"], kind="permit", expires_on="2027-06-01", filename="long.pdf")["file"]
    stop_doc = _upload(pg_client, world, stop_permits["id"], kind="permit", expires_on="2027-03-02", filename="graz.pdf")["file"]
    stop_ok = _upload(pg_client, world, stop_permits["id"], kind="permit", expires_on="2027-03-04", filename="graz-ok.pdf")["file"]
    fetched = {f["name"]: f for f in pg_client.get(f"/vault/folders/{folders['Permits']['id']}", headers=_h(world)).json()["files"]}
    assert fetched["short.pdf"]["ends_before_shoot"] == "2027-05-10"  # the project's last shoot day
    assert fetched["long.pdf"]["ends_before_shoot"] is None
    stop_files = {f["name"]: f for f in pg_client.get(f"/vault/folders/{stop_permits['id']}", headers=_h(world)).json()["files"]}
    assert stop_files["graz.pdf"]["ends_before_shoot"] == "2027-03-03"  # that stop's own last shoot day
    assert stop_files["graz-ok.pdf"]["ends_before_shoot"] is None
    for doc in (short, long, stop_doc, stop_ok):
        assert doc["id"]


def test_a_document_with_no_shoot_days_or_no_date_is_never_flagged(pg_client, world, s3):
    folders = _setup(pg_client, world)
    _upload(pg_client, world, folders["Permits"]["id"], kind="permit", expires_on="2027-04-01", filename="a.pdf")
    _upload(pg_client, world, folders["Permits"]["id"], kind="permit", filename="b.pdf")
    files = pg_client.get(f"/vault/folders/{folders['Permits']['id']}", headers=_h(world)).json()["files"]
    assert [f["ends_before_shoot"] for f in files] == [None, None]


# ─── Who is told ────────────────────────────────────────────────────────────


def test_the_person_told_defaults_to_the_uploader_and_only_a_manager_changes_it(pg_client, world, s3):
    folders = _setup(pg_client, world)
    doc = _permit(pg_client, world, folders, _in(30), role="producer")
    assert doc["owner_user_id"] == _user(world, "producer") and doc["owner_name"]
    other = pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world, "producer"), json={"owner_user_id": _user(world, "admin")})
    assert other.status_code == 403 and "owner or admin" in other.json()["detail"]
    changed = pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world), json={"owner_user_id": _user(world, "admin")})
    assert changed.status_code == 200 and changed.json()["owner_user_id"] == _user(world, "admin")
    stranger = pg_client.patch(f"/vault/files/{doc['id']}", headers=_h(world), json={"owner_user_id": str(world["stranger"].id)})
    assert stranger.status_code == 422 and "not a member" in stranger.json()["detail"]
    _run(world, NOON + timedelta(days=24))
    assert _notices(world, "producer") == [] and len(_notices(world, "admin")) == 1
