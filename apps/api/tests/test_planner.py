"""The planner page's API (PL1). Real PostgreSQL.

What matters: projects that are switched off leave every layer; a layer a
person may not open never answers, however it is asked for; open tasks show
on their due date; a cut answer says so; and another company's projects and
entries never show.
"""

from datetime import date

from apps.api.models.company import CompanyRole
from apps.api.models.task import ProjectTask
from apps.api.services import planner_service

from .company_factories import (
    auth_headers,
    make_crew_assignment,
    make_party,
    make_project,
)
from .test_dashboard_calendar import END, START, _doc, _member, _strip, opens_a_page, world  # noqa: F401


def _events(client, world, user=None, company="company", expect=200, **params):
    params.setdefault("start", START.isoformat())
    params.setdefault("end", END.isoformat())
    response = client.get("/planner/events", headers=auth_headers(user or world["owner"], world[company]), params=params)
    assert response.status_code == expect, response.text
    return response.json()


def _setup(client, world, user=None, company="company"):
    response = client.get("/planner", headers=auth_headers(user or world["owner"], world[company]))
    assert response.status_code == 200, response.text
    return response.json()


def _task(world, title, due, project=None, status="open", company=None, owner=None):
    company = company or world["company"]
    row = ProjectTask(
        company_id=company.id, project_id=(project or world["project"]).id, title=title, due_date=due,
        status=status, owner_id=(owner or world["owner"]).id, created_by_id=world["owner"].id,
    )
    world["db"].add(row)
    world["db"].commit()
    return row


def _facts(body):
    return [(e["date"], e["kind"], e["label"]) for e in body["events"]]


def _everything(world):
    """Two projects, each with a day, a booked person, a task and a due invoice."""
    second = make_project(world["db"], world["company"], name="Zweites", project_number="PRJ-2")
    for number, (project, day) in enumerate(((world["project"], 3), (second, 10)), start=1):
        block = _strip(world, day, day, project=project)
        person = make_party(world["db"], world["company"], name=f"Person {number}", is_crew=True)
        make_crew_assignment(world["db"], world["company"], project, block, person, status="booked", dates=[date(2026, 6, day)])
        _task(world, f"Aufgabe {number}", date(2026, 6, day), project=project)
        _doc(world, "invoice", "finalized", f"RE-{number}", project_id=project.id, due_date=date(2026, 6, day))
    world["db"].commit()
    return second


def test_setup_lists_projects_and_layers(pg_client, world):
    make_project(world["db"], world["company"], name="Alt", project_number="PRJ-9", status="archived")
    make_project(world["db"], world["other"], name="Fremd", project_number="PRJ-1")
    world["db"].commit()
    body = _setup(pg_client, world)
    assert [p["name"] for p in body["projects"]] == ["Spot Sommer"]
    assert body["layers"] == ["days", "crew", "gear", "due", "tasks", "entries"]


def test_every_project_shows_until_it_is_switched_off(pg_client, world):
    second = _everything(world)
    everything = _facts(_events(pg_client, world))
    assert {kind for _, kind, _ in everything} == {"day", "crew_day", "task_due", "invoice_due"}
    assert len(everything) == 8
    off = _events(pg_client, world, hide=[str(second.id)])
    assert {e["project_id"] for e in off["events"]} == {str(world["project"].id)}
    assert len(off["events"]) == 4
    assert off["truncated"] is False


def test_a_document_without_a_project_stays_when_projects_are_switched_off(pg_client, world):
    _doc(world, "invoice", "finalized", "RE-7", due_date=date(2026, 6, 8))
    body = _events(pg_client, world, hide=[str(world["project"].id)])
    assert _facts(body) == [("2026-06-08", "invoice_due", "RE-7")]


def test_only_the_layers_asked_for_answer(pg_client, world):
    _everything(world)
    body = _events(pg_client, world, layer=["tasks", "crew"])
    assert {e["kind"] for e in body["events"]} == {"task_due", "crew_day"}


def test_staff_never_get_crew_or_money_however_they_ask(pg_client, world):
    _everything(world)
    staff = _member(world, CompanyRole.staff)
    assert _setup(pg_client, world, staff)["layers"] == ["days", "gear", "tasks", "entries"]
    body = _events(pg_client, world, staff, layer=["crew", "due", "tasks"])
    assert {e["kind"] for e in body["events"]} == {"task_due"}


def test_done_tasks_and_archived_projects_are_left_out_and_late_ones_marked(pg_client, world):
    archived = make_project(world["db"], world["company"], name="Alt", project_number="PRJ-9", status="archived")
    _task(world, "Offen", date(2026, 6, 2))
    _task(world, "Fertig", date(2026, 6, 2), status="done")
    _task(world, "Vergessen", date(2026, 6, 2), project=archived)
    body = _events(pg_client, world, layer=["tasks"])
    assert [(e["label"], e["detail"], e["status"]) for e in body["events"]] == [("Offen", "Spot Sommer", "overdue")]


def test_another_companys_projects_never_show(pg_client, world):
    foreign = make_project(world["db"], world["other"], name="Fremd", project_number="PRJ-1")
    _task(world, "Ihre", date(2026, 6, 2), project=foreign, company=world["other"])
    _task(world, "Unsere", date(2026, 6, 2))
    assert [e["label"] for e in _events(pg_client, world)["events"]] == ["Unsere"]
    assert [e["label"] for e in _events(pg_client, world, company="other")["events"]] == ["Ihre"]


def test_a_cut_answer_says_so(pg_client, world, monkeypatch):
    for day in (1, 2, 3):
        _task(world, f"A{day}", date(2026, 6, day))
    monkeypatch.setattr(planner_service, "MAX_EVENTS", 2)
    body = _events(pg_client, world, layer=["tasks"])
    assert [e["label"] for e in body["events"]] == ["A1", "A2"]
    assert body["truncated"] is True


def test_a_tax_advisor_has_no_planner_and_long_periods_are_refused(pg_client, world):
    advisor = _member(world, CompanyRole.tax_advisor)
    response = pg_client.get("/planner", headers=auth_headers(advisor, world["company"]))
    assert response.status_code == 404
    _events(pg_client, world, end="2026-12-31", expect=422)


# ─── Tasks over every project, and without one (PL2) ────────────────────────


def _call(client, world, method, path, user=None, company="company", expect=200, **kwargs):
    response = client.request(method, path, headers=auth_headers(user or world["owner"], world[company]), **kwargs)
    assert response.status_code == expect, response.text
    return response.json() if response.content else None


def test_a_general_task_is_made_listed_ticked_and_removed(pg_client, world):
    made = _call(pg_client, world, "POST", "/tasks", expect=201, json={"title": "Renew insurance", "due_date": "2026-06-05"})
    assert made["project_id"] is None and made["project_name"] is None
    _task(world, "Permit", date(2026, 6, 9))
    listed = _call(pg_client, world, "GET", "/tasks")
    assert [(t["title"], t["project_name"]) for t in listed["tasks"]] == [("Renew insurance", None), ("Permit", "Spot Sommer")]
    assert listed["more_done"] is False
    _call(pg_client, world, "PATCH", f"/tasks/{made['id']}", json={"title": "Renew the insurance"})
    assert _call(pg_client, world, "POST", f"/tasks/{made['id']}/done")["status"] == "done"
    assert _call(pg_client, world, "POST", f"/tasks/{made['id']}/reopen")["status"] == "open"
    _call(pg_client, world, "POST", f"/tasks/{made['id']}/remove", expect=204)
    assert [t["title"] for t in _call(pg_client, world, "GET", "/tasks")["tasks"]] == ["Permit"]


def test_a_general_task_shows_in_the_calendar_and_on_my_tasks_whatever_is_switched_off(pg_client, world):
    _call(pg_client, world, "POST", "/tasks", expect=201, json={"title": "Renew insurance", "due_date": "2026-06-05"})
    body = _events(pg_client, world, layer=["tasks"], hide=[str(world["project"].id)])
    assert [(e["label"], e["link"], e["project_id"]) for e in body["events"]] == [("Renew insurance", "/planner?tab=tasks", None)]
    mine = _call(pg_client, world, "GET", "/tasks/mine")
    assert [(t["title"], t["project_id"]) for t in mine["tasks"]] == [("Renew insurance", None)]
    one_project = _call(pg_client, world, "GET", "/tasks/mine", params={"project_id": str(world["project"].id)})
    assert one_project["tasks"] == []


def test_a_task_can_be_made_for_a_project_from_the_planner(pg_client, world):
    made = _call(pg_client, world, "POST", "/tasks", expect=201, json={"title": "Book van", "project_id": str(world["project"].id)})
    assert made["project_name"] == "Spot Sommer"


def test_general_tasks_stay_in_their_company(pg_client, world):
    theirs = _call(pg_client, world, "POST", "/tasks", company="other", expect=201, json={"title": "Theirs"})
    assert _call(pg_client, world, "GET", "/tasks")["tasks"] == []
    for suffix in ("done", "reopen", "remove"):
        _call(pg_client, world, "POST", f"/tasks/{theirs['id']}/{suffix}", expect=404)
    _call(pg_client, world, "PATCH", f"/tasks/{theirs['id']}", expect=404, json={"title": "Mine now"})
    foreign = make_project(world["db"], world["other"], name="Fremd", project_number="PRJ-1")
    world["db"].commit()
    _call(pg_client, world, "POST", "/tasks", expect=404, json={"title": "Stolen", "project_id": str(foreign.id)})


def test_the_tax_advisor_reads_no_tasks(pg_client, world):
    advisor = _member(world, CompanyRole.tax_advisor)
    _call(pg_client, world, "GET", "/tasks", advisor, expect=404)


def test_the_daily_reminder_carries_general_tasks(pg_client, world):
    from datetime import datetime, timezone

    from apps.api.models.activity import Notification
    from apps.api.services import task_digest_service

    world["company"].timezone = "UTC"
    world["db"].commit()
    _call(pg_client, world, "POST", "/tasks", expect=201, json={"title": "Renew insurance", "due_date": "2026-06-05"})
    result = task_digest_service.run_due(world["db"], now=datetime(2026, 6, 5, 7, 30, tzinfo=timezone.utc))
    assert result["reminders"] == 1
    sent = world["db"].query(Notification).filter(Notification.user_id == world["owner"].id).one()
    assert "• Renew insurance" in sent.body and "()" not in sent.body
    assert sent.link == "/planner?tab=tasks"


def test_a_booking_names_the_person_it_is_for(pg_client, world):
    block = _strip(world, 3, 3)
    person = make_party(world["db"], world["company"], name="Ana", is_crew=True)
    make_crew_assignment(world["db"], world["company"], world["project"], block, person, status="booked", dates=[date(2026, 6, 3)])
    body = _events(pg_client, world, layer=["crew"])
    assert [(e["person"], e["subject_id"]) for e in body["events"]] == [("Ana", str(person.id))]


def test_every_planner_entry_opens_a_page_that_exists(pg_client, world):
    _everything(world)
    events = _events(pg_client, world)["events"]
    assert {"day", "crew_day", "invoice_due", "task_due"} <= {e["kind"] for e in events}
    for event in events:
        assert opens_a_page(event["link"]), (event["kind"], event["link"])
