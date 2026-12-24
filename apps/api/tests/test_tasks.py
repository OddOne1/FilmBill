"""Tasks of a project (N2) and the daily reminder. Real PostgreSQL.

What is asserted is what happens: who may read and tick and change what, who is
told and who is not, what a refusal says, what the starter list adds, and — for
the reminder — which slot is due when, what it lists, that it is sent once, and
that the mail really reaches an SMTP server through the real worker (CLAUDE.md
17b: the component that opens its own connection must be shown to have run).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

import pytest

from apps.api.models.activity import Notification, NotificationType
from apps.api.models.audit import AuditEvent
from apps.api.models.mail_log import MailLog
from apps.api.models.project import Project
from apps.api.models.task import ProjectTask, TaskDigestLog
from apps.api.services import task_digest_service as digest
from apps.api.services.task_service import Reminder, effective_reminder

from .test_quote_email import mailserver, queue_only, run_worker  # noqa: F401
from .test_quotes_api import _h, world  # noqa: F401

TODAY = datetime.now(timezone.utc).date()


def _url(world, tail=""):
    return f"/projects/{world['project']['id']}/tasks{tail}"


def _uid(world, role):
    return str(world["people"][role].id)


def _add(client, world, title="Book the permit", *, role="owner", expect=201, **extra):
    response = client.post(_url(world), headers=_h(world, role), json={"title": title, **extra})
    assert response.status_code == expect, response.text
    return response.json()


def _list(client, world, *, role="owner"):
    response = client.get(_url(world), headers=_h(world, role))
    assert response.status_code == 200, response.text
    return response.json()


def _notices(world, role):
    world["db"].expire_all()
    return (
        world["db"].query(Notification)
        .filter(Notification.user_id == world["people"][role].id, Notification.type == NotificationType.task)
        .order_by(Notification.created_at).all()
    )


def _prefs(world, role, **values):
    user = world["people"][role]
    user.preferences = {**(user.preferences or {}), **values}
    world["db"].commit()


def _audit(world, action):
    world["db"].expire_all()
    return world["db"].query(AuditEvent).filter(AuditEvent.action == action).all()


# ─── Writing and reading ────────────────────────────────────────────────────


def test_a_task_belongs_to_its_creator_by_default_and_shows_who_made_it(pg_client, world):
    task = _add(pg_client, world, due_date=str(TODAY + timedelta(days=3)))
    assert task["owner"]["name"] == "Owner Tester" and task["created_by"]["name"] == "Owner Tester"
    assert task["status"] == "open" and task["overdue"] is False and task["can_edit"] and task["can_remove"]
    listed = _list(pg_client, world)
    assert [t["id"] for t in listed["tasks"]] == [task["id"]]
    assert (listed["open_count"], listed["overdue_count"], listed["done_count"]) == (1, 0, 0)


def test_every_role_that_opens_the_project_reads_and_writes_but_the_tax_advisor_gets_404(pg_client, world):
    first = _add(pg_client, world)
    for role in ("owner", "admin", "accountant", "producer", "staff"):
        assert [t["id"] for t in _list(pg_client, world, role=role)["tasks"]] == [first["id"]], "staff see ALL tasks, not only theirs"
    _add(pg_client, world, "From staff", role="staff")
    h = _h(world, "tax_advisor")
    assert pg_client.get(_url(world), headers=h).status_code == 404
    assert pg_client.post(_url(world), headers=h, json={"title": "x"}).status_code == 404
    assert pg_client.get(_url(world, "/people"), headers=h).status_code == 404
    assert pg_client.get("/tasks/mine", headers=h).status_code == 404


def test_another_company_gets_404_on_every_route(pg_client, world):
    task = _add(pg_client, world)
    h = _h(world, "stranger")
    assert pg_client.get(_url(world), headers=h).status_code == 404
    assert pg_client.post(_url(world), headers=h, json={"title": "x"}).status_code == 404
    assert pg_client.post(_url(world, "/starter"), headers=h).status_code == 404
    for tail, method in ((f"/{task['id']}", "patch"), (f"/{task['id']}/done", "post"), (f"/{task['id']}/reopen", "post"), (f"/{task['id']}/remove", "post")):
        response = getattr(pg_client, method)(_url(world, tail), headers=h, **({"json": {"title": "x"}} if method == "patch" else {}))
        assert response.status_code == 404, (method, tail)
    assert pg_client.get(f"/projects/{world['project']['id']}/task-reminders", headers=h).status_code == 404


def test_refusals_say_whose_problem_it_is(pg_client, world):
    assert "no title" in _add(pg_client, world, "   ", expect=422)["detail"]
    other_company_person = str(world["stranger"].id)
    assert "cannot be given a task" in _add(pg_client, world, owner_id=other_company_person, expect=422)["detail"]
    tax = _add(pg_client, world, owner_id=_uid(world, "tax_advisor"), expect=422)
    assert "cannot be given a task" in tax["detail"], "a person who cannot read the tasks cannot own one"
    assert _add(pg_client, world, stop_id=str(uuid.uuid4()), expect=404)
    task = _add(pg_client, world)
    cleared = pg_client.patch(_url(world, f"/{task['id']}"), headers=_h(world), json={"owner_id": None})
    assert cleared.status_code == 422 and "needs an owner" in cleared.json()["detail"]
    assert _list(pg_client, world)["open_count"] == 1, "nothing was created by the refused calls"


def test_a_task_may_be_given_to_another_person_and_without_a_due_date(pg_client, world):
    task = _add(pg_client, world, owner_id=_uid(world, "staff"))
    assert task["owner"]["name"] == "Staff Tester" and task["due_date"] is None and task["overdue"] is False


def test_only_the_fields_that_are_sent_change_and_null_clears_the_date(pg_client, world):
    task = _add(pg_client, world, "Original", details="d", due_date=str(TODAY + timedelta(days=5)), owner_id=_uid(world, "staff"))
    only_title = pg_client.patch(_url(world, f"/{task['id']}"), headers=_h(world), json={"title": "Renamed"}).json()
    assert (only_title["title"], only_title["details"], only_title["due_date"], only_title["owner"]["name"]) == ("Renamed", "d", task["due_date"], "Staff Tester")
    cleared = pg_client.patch(_url(world, f"/{task['id']}"), headers=_h(world), json={"due_date": None}).json()
    assert cleared["due_date"] is None and cleared["title"] == "Renamed"


def test_overdue_means_open_and_dated_before_today_and_an_undated_task_never_is(pg_client, world):
    # "Today" is the company's, in its own time zone, at the moment the test runs.
    # A UTC date fixed at import is already yesterday for a Vienna company from
    # 23:00 UTC, and for everybody once the suite has run past midnight.
    today = effective_reminder(world["company"], None).today()
    late = _add(pg_client, world, "Late", due_date=str(today - timedelta(days=1)))
    on_time = _add(pg_client, world, "Today", due_date=str(today))
    undated = _add(pg_client, world, "Whenever")
    listed = _list(pg_client, world)
    by_id = {t["id"]: t for t in listed["tasks"]}
    assert (by_id[late["id"]]["overdue"], by_id[on_time["id"]]["overdue"], by_id[undated["id"]]["overdue"]) == (True, False, False)
    assert listed["overdue_count"] == 1
    assert [t["title"] for t in listed["tasks"]] == ["Late", "Today", "Whenever"], "dated first, soonest first, undated last"
    pg_client.post(_url(world, f"/{late['id']}/done"), headers=_h(world))
    after = _list(pg_client, world)
    assert after["overdue_count"] == 0 and after["done_count"] == 1
    assert [t["title"] for t in after["tasks"]][-1] == "Late", "done tasks sink below the open ones"


# ─── Ticking, and who may change what ───────────────────────────────────────


def test_staff_can_tick_and_reopen_anybodys_task_and_the_task_says_who_did_and_the_creator_is_told(pg_client, world, queue_only):
    task = _add(pg_client, world, "Chase the permit", owner_id=_uid(world, "producer"))
    done = pg_client.post(_url(world, f"/{task['id']}/done"), headers=_h(world, "staff"))
    assert done.status_code == 200
    body = done.json()
    assert body["status"] == "done" and body["done_by"]["name"] == "Staff Tester" and body["done_at"]
    told = _notices(world, "owner")
    assert len(told) == 1 and "Staff Tester ticked off your task: Chase the permit" == told[0].title
    assert told[0].link.startswith(f"/projects/{world['project']['id']}?tab=overview")
    assert _notices(world, "staff") == [], "the person who ticked is not told"
    assert [n.title for n in _notices(world, "producer")] == ["Owner Tester gave you a task: Chase the permit"], "the owner of the task hears about the tick only through the creator"
    reopened = pg_client.post(_url(world, f"/{task['id']}/reopen"), headers=_h(world, "staff")).json()
    assert reopened["status"] == "open" and reopened["done_by"] is None and reopened["done_at"] is None
    assert "reopened your task" in _notices(world, "owner")[-1].title
    assert queue_only == [], "ticking mails nobody: the daily reminder carries it"


def test_ticking_your_own_task_tells_nobody_and_ticking_twice_tells_once(pg_client, world):
    mine = _add(pg_client, world, "Mine")
    pg_client.post(_url(world, f"/{mine['id']}/done"), headers=_h(world))
    assert _notices(world, "owner") == []
    theirs = _add(pg_client, world, "Theirs")
    for _ in range(2):
        assert pg_client.post(_url(world, f"/{theirs['id']}/done"), headers=_h(world, "admin")).status_code == 200
    assert len(_notices(world, "owner")) == 1


def test_staff_change_and_delete_only_their_own_tasks_and_a_producer_anybodys(pg_client, world):
    theirs = _add(pg_client, world, "Owner's task")
    mine = _add(pg_client, world, "Staff's task", role="staff")
    edit = pg_client.patch(_url(world, f"/{theirs['id']}"), headers=_h(world, "staff"), json={"title": "Hijacked"})
    assert edit.status_code == 422 and "Only the person who made a task" in edit.json()["detail"]
    assert pg_client.post(_url(world, f"/{theirs['id']}/remove"), headers=_h(world, "staff")).status_code == 422
    seen_by_staff = {t["id"]: t for t in _list(pg_client, world, role="staff")["tasks"]}
    assert seen_by_staff[theirs["id"]]["can_edit"] is False and seen_by_staff[mine["id"]]["can_edit"] is True
    assert pg_client.patch(_url(world, f"/{mine['id']}"), headers=_h(world, "staff"), json={"title": "Better"}).status_code == 200
    assert pg_client.patch(_url(world, f"/{mine['id']}"), headers=_h(world, "producer"), json={"title": "Producer edit"}).status_code == 200
    assert pg_client.post(_url(world, f"/{mine['id']}/remove"), headers=_h(world, "producer")).status_code == 204
    assert [t["title"] for t in _list(pg_client, world)["tasks"]] == ["Owner's task"]


def test_a_new_owner_is_told_unless_they_gave_it_to_themselves_or_switched_the_category_off(pg_client, world):
    _prefs(world, "admin", notifications={"tasks": "all_off"})
    _add(pg_client, world, "For staff", owner_id=_uid(world, "staff"))
    _add(pg_client, world, "For admin", owner_id=_uid(world, "admin"))
    _add(pg_client, world, "For me")
    assert [n.title for n in _notices(world, "staff")] == ["Owner Tester gave you a task: For staff"]
    assert _notices(world, "admin") == [], "switched off in the settings"
    assert _notices(world, "owner") == []
    task = _add(pg_client, world, "Move me")
    pg_client.patch(_url(world, f"/{task['id']}"), headers=_h(world), json={"owner_id": _uid(world, "producer")})
    assert [n.title for n in _notices(world, "producer")] == ["Owner Tester gave you a task: Move me"]


def test_the_notice_is_in_the_language_the_person_reads(pg_client, world):
    _prefs(world, "staff", language="de")
    _add(pg_client, world, "Genehmigung holen", owner_id=_uid(world, "staff"))
    assert _notices(world, "staff")[0].title == "Neue Aufgabe von Owner Tester: Genehmigung holen"


def test_every_change_writes_an_audit_event(pg_client, world):
    task = _add(pg_client, world, "Audited", owner_id=_uid(world, "staff"))
    pg_client.patch(_url(world, f"/{task['id']}"), headers=_h(world), json={"title": "Audited again"})
    pg_client.patch(_url(world, f"/{task['id']}"), headers=_h(world), json={"owner_id": _uid(world, "producer")})
    pg_client.post(_url(world, f"/{task['id']}/done"), headers=_h(world, "staff"))
    pg_client.post(_url(world, f"/{task['id']}/reopen"), headers=_h(world, "staff"))
    pg_client.post(_url(world, f"/{task['id']}/remove"), headers=_h(world))
    for action in ("task.created", "task.changed", "task.assigned", "task.done", "task.reopened", "task.deleted"):
        events = _audit(world, action)
        assert len(events) == 1 and str(events[0].entity_id) == task["id"], action
    assert _audit(world, "task.done")[0].user_id == world["people"]["staff"].id, "the audit says who ticked"
    assert _audit(world, "task.assigned")[0].changes["owner_id"][1] == _uid(world, "producer")


def test_a_task_can_belong_to_a_stop_of_this_project_only(pg_client, world):
    stop = pg_client.post(f"/projects/{world['project']['id']}/stops", headers=_h(world), json={"name": "Graz"}).json()
    task = _add(pg_client, world, stop_id=stop["id"])
    assert task["stop_id"] == stop["id"] and task["stop_name"] == "Graz"
    other = pg_client.post("/projects", headers=_h(world), json={"name": "Other", "start_date": "2026-09-01"}).json()
    foreign = pg_client.post(f"/projects/{other['id']}/stops", headers=_h(world), json={"name": "Wien"}).json()
    assert _add(pg_client, world, stop_id=foreign["id"], expect=404)
    assert [t["id"] for t in pg_client.get(_url(world), headers=_h(world), params={"stop_id": stop["id"]}).json()["tasks"]] == [task["id"]]


def test_a_project_that_is_discarded_takes_its_tasks_with_it(pg_client, world):
    _add(pg_client, world)
    assert pg_client.post(f"/projects/{world['project']['id']}/discard", headers=_h(world)).status_code == 200
    world["db"].expire_all()
    assert world["db"].query(ProjectTask).count() == 0


# ─── Starter tasks ──────────────────────────────────────────────────────────


def test_the_starter_list_adds_three_dated_tasks_from_the_first_day_and_never_twice(pg_client, world):
    first = pg_client.post(_url(world, "/starter"), headers=_h(world))
    assert first.status_code == 200
    added = {t["title"]: t["due_date"] for t in first.json()["added"]}
    assert added == {
        "Filming permit applied for and approved": "2026-05-11",
        "Production insurance certificate received": "2026-05-18",
        "Location contract signed": "2026-05-22",
    }, "21, 14 and 10 days before the project's first day (2026-06-01)"
    assert all(t["owner"]["name"] == "Owner Tester" for t in first.json()["added"])
    second = pg_client.post(_url(world, "/starter"), headers=_h(world)).json()
    assert second["added"] == [] and len(second["skipped"]) == 3
    assert _list(pg_client, world)["open_count"] == 3


def test_a_renamed_starter_task_is_not_added_again_and_a_typed_one_counts_as_there(pg_client, world):
    pg_client.post(_url(world, "/starter"), headers=_h(world))
    permit = next(t for t in _list(pg_client, world)["tasks"] if "permit" in t["title"])
    pg_client.patch(_url(world, f"/{permit['id']}"), headers=_h(world), json={"title": "Permit from the city"})
    pg_client.post(_url(world, f"/{[t for t in _list(pg_client, world)['tasks'] if 'insurance' in t['title']][0]['id']}/remove"), headers=_h(world))
    again = pg_client.post(_url(world, "/starter"), headers=_h(world)).json()
    assert [t["title"] for t in again["added"]] == ["Production insurance certificate received"], "only the deleted one comes back"
    _add(pg_client, world, "location contract signed")  # same words, other case, typed by hand
    third = pg_client.post(_url(world, "/starter"), headers=_h(world)).json()
    assert third["added"] == []


def test_the_starter_titles_follow_the_language_of_the_person(pg_client, world):
    _prefs(world, "owner", language="de")
    added = pg_client.post(_url(world, "/starter"), headers=_h(world)).json()["added"]
    assert sorted(t["title"] for t in added) == [
        "Drehgenehmigung beantragt und erteilt",
        "Motivvertrag unterschrieben",
        "Versicherungsbestätigung für die Produktion liegt vor",
    ]


# ─── My tasks ───────────────────────────────────────────────────────────────


def test_my_tasks_lists_only_my_open_tasks_overdue_first_over_every_open_project(pg_client, world):
    _add(pg_client, world, "Later", due_date=str(TODAY + timedelta(days=9)))
    _add(pg_client, world, "Overdue", due_date=str(TODAY - timedelta(days=2)))
    _add(pg_client, world, "Not mine", owner_id=_uid(world, "staff"))
    done = _add(pg_client, world, "Done")
    pg_client.post(_url(world, f"/{done['id']}/done"), headers=_h(world))
    second = pg_client.post("/projects", headers=_h(world), json={"name": "Second", "start_date": "2026-09-01"}).json()
    pg_client.post(f"/projects/{second['id']}/tasks", headers=_h(world), json={"title": "On the second"})
    mine = pg_client.get("/tasks/mine", headers=_h(world)).json()
    assert [t["title"] for t in mine["tasks"]] == ["Overdue", "Later", "On the second"]
    assert (mine["open_count"], mine["overdue_count"]) == (3, 1)
    assert mine["tasks"][0]["overdue"] is True and mine["tasks"][2]["project_name"] == "Second"
    one = pg_client.get("/tasks/mine", headers=_h(world), params={"limit": 1}).json()
    assert [t["title"] for t in one["tasks"]] == ["Overdue"] and one["open_count"] == 3
    only = pg_client.get("/tasks/mine", headers=_h(world), params={"project_id": second["id"]}).json()
    assert [t["title"] for t in only["tasks"]] == ["On the second"]
    assert [t["title"] for t in pg_client.get("/tasks/mine", headers=_h(world, "staff")).json()["tasks"]] == ["Not mine"]


def test_my_tasks_leaves_out_an_archived_project(pg_client, world):
    _add(pg_client, world, "On a closed project")
    project = world["db"].get(Project, uuid.UUID(world["project"]["id"]))
    project.status = "archived"
    world["db"].commit()
    assert pg_client.get("/tasks/mine", headers=_h(world)).json()["tasks"] == []


def test_the_my_tasks_widget_is_offered_to_everybody_who_reads_tasks(pg_client, world):
    for role, offered in (("owner", True), ("staff", True), ("tax_advisor", False)):
        catalogue = pg_client.get("/dashboard", headers=_h(world, role)).json()
        types = [w["type"] for w in catalogue.get("catalogue", [])]
        assert ("my_tasks" in types) is offered, role


# ─── The reminder settings ──────────────────────────────────────────────────


def test_the_company_reminder_starts_at_seven_and_one_day_ahead_in_the_companys_zone(pg_client, world):
    body = pg_client.get("/company/task-reminders", headers=_h(world, "staff")).json()
    assert (body["time"], body["lead_days"], body["timezone"]) == ("07:00:00", 1, world["company"].timezone)


def test_only_the_owner_and_admin_set_the_company_reminder(pg_client, world):
    put = lambda role, **b: pg_client.put("/company/task-reminders", headers=_h(world, role), json=b)  # noqa: E731
    assert put("producer", time="06:30:00", lead_days=2).status_code == 404
    assert put("staff", time="06:30:00", lead_days=2).status_code == 404
    ok = put("admin", time="06:30:00", lead_days=2)
    assert ok.status_code == 200 and ok.json()["time"] == "06:30:00" and ok.json()["lead_days"] == 2
    assert pg_client.get("/company/task-reminders", headers=_h(world)).json()["lead_days"] == 2
    assert "company's time zone" in put("owner", time="06:30:00", lead_days=2, timezone="Europe/Vienna").json()["detail"]
    assert "both" in put("owner", lead_days=2).json()["detail"]
    assert put("owner", time="07:00:00", lead_days=15).status_code == 422, "more than two weeks ahead is refused"
    zero = put("owner", time="07:00:00", lead_days=0)
    assert zero.status_code == 200 and zero.json()["lead_days"] == 0, "0 days ahead is a value, not 'unset'"


def test_a_project_overrides_each_part_on_its_own_and_an_empty_part_follows_the_company(pg_client, world):
    url = f"/projects/{world['project']['id']}/task-reminders"
    assert pg_client.put(url, headers=_h(world, "staff"), json={"lead_days": 3}).status_code == 404
    assert pg_client.put(url, headers=_h(world, "producer"), json={"timezone": "Nowhere/Land"}).status_code == 422
    assert "time zone is not known" in pg_client.put(url, headers=_h(world, "producer"), json={"timezone": "Nowhere/Land"}).json()["detail"]
    zone = pg_client.put(url, headers=_h(world, "producer"), json={"timezone": "America/Los_Angeles"}).json()
    assert zone["own"] == {"time": None, "timezone": "America/Los_Angeles", "lead_days": None}
    assert zone["effective"]["time"] == "07:00:00" and zone["effective"]["timezone"] == "America/Los_Angeles"
    back = pg_client.put(url, headers=_h(world, "producer"), json={}).json()
    assert back["own"] == {"time": None, "timezone": None, "lead_days": None} and back["effective"]["timezone"] == world["company"].timezone


# ─── The daily reminder: which slot is due when ─────────────────────────────


def _utc(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=timezone.utc)


def test_a_slot_is_due_from_its_time_for_six_hours_in_its_own_zone():
    vienna = Reminder(time(7, 0), "Europe/Vienna", 1)
    assert digest.due_day(vienna, _utc(2026, 1, 15, 5, 59)) is None, "06:59 in Vienna"
    assert digest.due_day(vienna, _utc(2026, 1, 15, 6, 0)) == date(2026, 1, 15), "07:00 in Vienna (winter, UTC+1)"
    assert digest.due_day(vienna, _utc(2026, 1, 15, 11, 59)) == date(2026, 1, 15)
    assert digest.due_day(vienna, _utc(2026, 1, 15, 12, 0)) is None, "13:00: the window is over"
    assert digest.due_day(vienna, _utc(2026, 7, 15, 5, 0)) == date(2026, 7, 15), "summer time moves it: 07:00 is 05:00 UTC"
    assert digest.due_day(vienna, _utc(2026, 7, 15, 4, 59)) is None


def test_the_same_instant_is_a_different_day_in_a_different_zone_and_a_late_slot_survives_midnight():
    los_angeles = Reminder(time(7, 0), "America/Los_Angeles", 1)
    assert digest.due_day(los_angeles, _utc(2026, 1, 15, 15, 0)) == date(2026, 1, 15)
    assert digest.due_day(los_angeles, _utc(2026, 1, 15, 6, 0)) is None
    late = Reminder(time(22, 0), "UTC", 1)
    assert digest.due_day(late, _utc(2026, 1, 16, 1, 0)) == date(2026, 1, 15), "01:00 belongs to yesterday's 22:00 slot"
    assert digest.due_day(late, _utc(2026, 1, 16, 4, 0)) is None


def test_an_unknown_zone_is_never_due_and_does_not_crash():
    assert digest.due_day(Reminder(time(7, 0), "Nowhere/Land", 1), _utc(2026, 1, 15, 7, 0)) is None


def test_a_project_follows_the_company_part_by_part(pg_client, world):
    company = world["company"]
    company.timezone, company.task_reminder_time, company.task_reminder_lead_days = "Europe/Vienna", time(8, 30), 2
    project = world["db"].get(Project, uuid.UUID(world["project"]["id"]))
    assert effective_reminder(company, project).key == "08:30|Europe/Vienna|2"
    project.task_reminder_timezone = "Europe/London"
    assert effective_reminder(company, project).key == "08:30|Europe/London|2"
    project.task_reminder_time, project.task_reminder_lead_days = time(6, 0), 0
    assert effective_reminder(company, project).key == "06:00|Europe/London|0", "lead 0 is a value, not 'unset'"


# ─── The daily reminder: what is sent ───────────────────────────────────────

NOW = datetime.now(timezone.utc).replace(hour=7, minute=30, second=0, microsecond=0)
DAY = NOW.date()


def _task(world, title, *, owner="owner", due=None, status="open", creator="owner", project=None):
    row = ProjectTask(
        company_id=world["company"].id,
        project_id=uuid.UUID(project or world["project"]["id"]),
        title=title,
        owner_id=world["people"][owner].id,
        created_by_id=world["people"][creator].id,
        due_date=due,
        status=status,
    )
    world["db"].add(row)
    world["db"].commit()
    return row


def _run(world, now=NOW):
    world["db"].expire_all()
    return digest.run_due(world["db"], now)


def test_the_reminder_lists_overdue_today_coming_up_and_undated_and_leaves_the_rest_out(pg_client, world, queue_only):
    _task(world, "Overdue one", due=DAY - timedelta(days=2))
    _task(world, "Due today", due=DAY)
    _task(world, "Tomorrow", due=DAY + timedelta(days=1))
    _task(world, "Far away", due=DAY + timedelta(days=2))
    _task(world, "No date at all")
    _task(world, "Finished", due=DAY - timedelta(days=1), status="done")
    _task(world, "Somebody else's", owner="staff", due=DAY)
    assert _run(world)["reminders"] == 2, "the owner, and staff for the one task given to them"
    note = next(n for n in _notices(world, "owner") if n.title.startswith("Your tasks"))
    assert note.title == "Your tasks: 1 overdue, 1 due today, 1 coming up, 1 without a date"
    for wanted in ("Overdue one", "Due today", "Tomorrow", "No date at all"):
        assert wanted in note.body, wanted
    for unwanted in ("Far away", "Finished", "Somebody else's"):
        assert unwanted not in note.body, unwanted
    assert note.body.index("Overdue:") < note.body.index("Due today:") < note.body.index("Coming up:") < note.body.index("No due date:")
    assert note.link == f"/projects/{world['project']['id']}?tab=overview"


def test_a_task_without_a_due_date_still_reaches_its_owner(pg_client, world, queue_only):
    _task(world, "No date", owner="producer")
    assert _run(world)["reminders"] == 1
    assert _notices(world, "producer")[0].title == "Your tasks: 1 without a date"


def test_the_look_ahead_is_the_projects_days_ahead(pg_client, world, queue_only):
    world["company"].task_reminder_lead_days = 3
    world["db"].commit()
    _task(world, "In three days", due=DAY + timedelta(days=3))
    _task(world, "In four days", due=DAY + timedelta(days=4))
    _run(world)
    body = _notices(world, "owner")[0].body
    assert "In three days" in body and "In four days" not in body


def test_nothing_to_say_sends_nothing_and_logs_nothing(pg_client, world, queue_only):
    _task(world, "Far away", due=DAY + timedelta(days=30))
    _task(world, "Finished", status="done")
    assert _run(world) == {"reminders": 0, "mails": 0}
    assert _notices(world, "owner") == [] and queue_only == []
    assert world["db"].query(TaskDigestLog).count() == 0, "a task made later in the window must still get its reminder"
    _task(world, "Made later", due=DAY)
    assert _run(world)["reminders"] == 1


def test_a_person_is_told_once_per_slot_per_day_however_often_the_job_runs(pg_client, world, queue_only):
    _task(world, "Due", due=DAY)
    assert _run(world)["reminders"] == 1
    assert _run(world, NOW + timedelta(minutes=15))["reminders"] == 0
    assert _run(world, NOW + timedelta(hours=3))["reminders"] == 0
    assert len(_notices(world, "owner")) == 1 and len(queue_only) == 1
    assert _run(world, NOW + timedelta(days=1))["reminders"] == 1, "tomorrow is a new day"
    assert world["db"].query(TaskDigestLog).count() == 2


def test_nothing_is_sent_before_the_time_or_after_the_window(pg_client, world, queue_only):
    _task(world, "Due", due=DAY)
    assert _run(world, NOW.replace(hour=6, minute=59))["reminders"] == 0
    assert _run(world, NOW.replace(hour=13, minute=0))["reminders"] == 0
    assert _run(world, NOW.replace(hour=7, minute=0))["reminders"] == 1


def test_a_project_with_its_own_time_zone_is_reminded_at_its_own_time_and_the_other_project_is_not(pg_client, world, queue_only):
    second = pg_client.post("/projects", headers=_h(world), json={"name": "Second", "start_date": "2026-09-01"}).json()
    pg_client.put(f"/projects/{second['id']}/task-reminders", headers=_h(world), json={"timezone": "Asia/Tokyo", "time": "16:30:00"})
    _task(world, "First project", due=DAY)
    _task(world, "Second project", due=DAY, project=second["id"])
    # 07:30 UTC is 16:30 in Tokyo and 07:30 in the company's UTC: both are due at this instant.
    assert _run(world)["reminders"] == 2
    bodies = sorted(n.body for n in _notices(world, "owner"))
    assert len(bodies) == 2 and any("First project" in b and "Second project" not in b for b in bodies)
    world["db"].query(TaskDigestLog).delete()
    world["db"].query(Notification).delete()
    world["db"].commit()
    # 13:15 UTC: the company's window (07:00-13:00 UTC) is over, Tokyo's (16:30-22:30 local = 07:30-13:30 UTC) is not.
    assert _run(world, NOW.replace(hour=13, minute=15))["reminders"] == 1, "only Tokyo's window is still open at 13:15 UTC"
    assert "Second project" in _notices(world, "owner")[0].body and "First project" not in _notices(world, "owner")[0].body


def test_news_lists_tasks_given_to_you_and_your_tasks_ticked_by_a_colleague_but_never_your_own_actions(pg_client, world, queue_only):
    mine = _add(pg_client, world, "Chase", owner_id=_uid(world, "owner"), role="staff")  # staff gave the owner a task
    made = _add(pg_client, world, "Order lunch", owner_id=_uid(world, "staff"))  # the owner made it
    pg_client.post(_url(world, f"/{made['id']}/done"), headers=_h(world, "staff"))  # staff ticked it
    own = _add(pg_client, world, "Own doing")
    pg_client.post(_url(world, f"/{own['id']}/done"), headers=_h(world))  # the owner ticked their own
    _run(world, datetime.now(timezone.utc).replace(hour=7, minute=30) + timedelta(seconds=1))
    note = next(n for n in _notices(world, "owner") if n.title.startswith("Your tasks"))
    assert "Given to you:" in note.body and "Chase" in note.body and "from Staff Tester" in note.body
    assert "Ticked off by a colleague:" in note.body and "Order lunch" in note.body and "by Staff Tester" in note.body
    assert "Own doing" not in note.body
    assert mine["id"]


def test_a_reminder_only_tells_what_changed_since_the_last_one(pg_client, world, queue_only):
    now = datetime.now(timezone.utc).replace(hour=7, minute=30)
    task = _add(pg_client, world, "Given", owner_id=_uid(world, "owner"), role="staff")
    _run(world, now)
    first = next(n for n in _notices(world, "owner") if n.title.startswith("Your tasks"))
    assert "Given to you:" in first.body
    _run(world, now + timedelta(days=1))
    second = [n for n in _notices(world, "owner") if n.title.startswith("Your tasks")][-1]
    assert "Given to you:" not in second.body, "already told yesterday"
    assert task["id"]


def test_a_person_who_may_no_longer_read_tasks_or_left_gets_nothing(pg_client, world, queue_only):
    _task(world, "For the tax advisor", owner="tax_advisor", due=DAY)
    _task(world, "For a member who left", owner="accountant", due=DAY)
    from apps.api.models.company import CompanyMembership

    membership = world["db"].query(CompanyMembership).filter_by(user_id=world["people"]["accountant"].id).one()
    membership.revoked_at = datetime.now(timezone.utc)
    world["db"].commit()
    assert _run(world)["reminders"] == 0
    assert _notices(world, "tax_advisor") == [] and _notices(world, "accountant") == []


def test_an_archived_project_sends_no_reminder(pg_client, world, queue_only):
    _task(world, "Due", due=DAY)
    world["db"].get(Project, uuid.UUID(world["project"]["id"])).status = "archived"
    world["db"].commit()
    assert _run(world)["reminders"] == 0


def test_the_category_gates_the_notice_and_the_mail_separately(pg_client, world, queue_only):
    for role in ("owner", "admin", "producer"):
        _task(world, f"For {role}", owner=role, due=DAY)
    _prefs(world, "owner", notifications={"tasks": "all_on"})
    _prefs(world, "admin", notifications={"tasks": "in_app"})
    _prefs(world, "producer", notifications={"tasks": "all_off"})
    assert _run(world)["reminders"] == 2
    assert len(_notices(world, "owner")) == 1 and len(_notices(world, "admin")) == 1 and _notices(world, "producer") == []
    assert [a[0] for _t, a, _k in queue_only] == ["q1-owner@example.com"], "only all_on is mailed"


def test_the_reminder_is_written_in_the_language_the_person_reads(pg_client, world, queue_only):
    _prefs(world, "owner", language="de")
    _task(world, "Genehmigung", due=DAY - timedelta(days=1))
    _task(world, "Ohne Datum")
    _run(world)
    note = _notices(world, "owner")[0]
    assert note.title == "Aufgaben: 1 überfällig, 1 ohne Datum"
    assert "Überfällig:" in note.body and "Ohne Fälligkeitsdatum:" in note.body
    assert queue_only[0][2]["button"] == "Projekt öffnen" and queue_only[0][2]["subject"] == note.title


def test_a_long_list_ends_with_how_many_more_there_are(pg_client, world, queue_only):
    for n in range(13):
        _task(world, f"Chore {n:02d}", due=DAY)
    _run(world)
    body = _notices(world, "owner")[0].body
    assert body.count("• Chore") == 10 and "… and 3 more" in body


# ─── The mail really goes out through the worker ────────────────────────────


def test_the_reminder_mail_reaches_the_smtp_server_with_the_list_and_is_logged(pg_client, world, mailserver, run_worker):
    _task(world, "Sign the location contract", due=DAY - timedelta(days=1))
    _task(world, "Print call sheets")
    assert _run(world)["mails"] == 1
    assert len(mailserver.messages) == 1 and mailserver.messages[0]["rcpts"] == ["q1-owner@example.com"]
    message = mailserver.parsed(0)
    text = message.get_body(("plain",)).get_content()
    assert "Sign the location contract" in text and "Print call sheets" in text and "No due date:" in text
    assert message["Subject"] == "Your tasks: 1 overdue, 1 without a date"
    world["db"].expire_all()
    row = world["db"].query(MailLog).filter(MailLog.kind == "notification").one()
    assert row.status == "sent" and row.to_address == "q1-owner@example.com"
    assert _run(world)["mails"] == 0 and len(mailserver.messages) == 1, "the second run mails nobody"
