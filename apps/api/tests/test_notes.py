"""Notes and @mentions on a project, a stop or a day (N1). Real PostgreSQL.

What is asserted is what happens: who is told and who is not, what each role
reads, what a refusal says, and that the mail really reaches an SMTP server
through the real worker (CLAUDE.md 17b: the component that opens its own
connection must be shown to have run).
"""

from __future__ import annotations

import uuid

import pytest

from apps.api.models.activity import Notification, NotificationType
from apps.api.models.mail_log import MailLog
from apps.api.models.note import NoteMention, ProjectNote

from .company_factories import make_project_block
from .test_quote_email import mailserver, queue_only, run_worker  # noqa: F401
from .test_quotes_api import _h, world  # noqa: F401


def _url(world, tail=""):
    return f"/projects/{world['project']['id']}/notes{tail}"


def _uid(world, role):
    return str(world["people"][role].id)


def _mention(world, role):
    return f"@[{_uid(world, role)}]"


def _post(client, world, body, *, role="owner", expect=201, **extra):
    response = client.post(_url(world), headers=_h(world, role), json={"body": body, **extra})
    assert response.status_code == expect, response.text
    return response.json()


def _list(client, world, *, role="owner", **params):
    response = client.get(_url(world), headers=_h(world, role), params=params)
    assert response.status_code == 200, response.text
    return response.json()["notes"]


def _notices(world, role):
    world["db"].expire_all()
    return (
        world["db"].query(Notification)
        .filter(Notification.user_id == world["people"][role].id, Notification.type == NotificationType.note)
        .order_by(Notification.created_at).all()
    )


def _set_prefs(world, role, value):
    user = world["people"][role]
    user.preferences = {"notifications": {"mentions": value}}
    world["db"].commit()


def _strip(world, project_stop=None):
    """One strip with two days, optionally listed under a stop; returns the days."""
    from apps.api.models.project import Project, ProjectBlock, ProjectDay

    db = world["db"]
    project = db.get(Project, uuid.UUID(world["project"]["id"]))
    from datetime import date

    block = make_project_block(db, world["company"], project, start_date=date(2026, 7, 6), end_date=date(2026, 7, 7))
    if project_stop:
        block.stop_id = uuid.UUID(project_stop)
    db.commit()
    return db.query(ProjectDay).filter(ProjectDay.block_id == block.id).order_by(ProjectDay.date).all()


# ─── Writing and reading ────────────────────────────────────────────────────


def test_a_note_is_posted_listed_and_shows_its_author(pg_client, world):
    note = _post(pg_client, world, "Permit for the market square is in.")
    assert note["author"]["name"] == "Owner Tester" and note["can_edit"] and note["can_remove"]
    assert note["parts"] == [{"kind": "text", "text": "Permit for the market square is in.", "user_id": None, "former": False}]
    assert [n["id"] for n in _list(pg_client, world)] == [note["id"]]


def test_every_role_that_opens_the_project_reads_and_writes_but_the_tax_advisor_gets_404(pg_client, world):
    first = _post(pg_client, world, "For everybody")
    for role in ("owner", "admin", "accountant", "producer", "staff"):
        assert [n["id"] for n in _list(pg_client, world, role=role)] == [first["id"]]
    _post(pg_client, world, "From staff", role="staff")
    assert pg_client.get(_url(world), headers=_h(world, "tax_advisor")).status_code == 404
    assert pg_client.post(_url(world), headers=_h(world, "tax_advisor"), json={"body": "x"}).status_code == 404
    assert pg_client.get(_url(world, "/people"), headers=_h(world, "tax_advisor")).status_code == 404


def test_another_company_gets_404_on_every_route(pg_client, world):
    note = _post(pg_client, world, "Ours")
    h = _h(world, "stranger")
    assert pg_client.get(_url(world), headers=h).status_code == 404
    assert pg_client.get(_url(world, "/people"), headers=h).status_code == 404
    assert pg_client.post(_url(world), headers=h, json={"body": "x"}).status_code == 404
    assert pg_client.patch(_url(world, f"/{note['id']}"), headers=h, json={"body": "x"}).status_code == 404
    assert pg_client.post(_url(world, f"/{note['id']}/remove"), headers=h).status_code == 404


def test_an_empty_or_overlong_note_is_refused_in_words(pg_client, world):
    assert "empty" in _post(pg_client, world, "   ", expect=422)["detail"]
    too_long = pg_client.post(_url(world), headers=_h(world), json={"body": "x" * 4001})
    assert too_long.status_code == 422, "refused by the schema before the service"
    assert _list(pg_client, world) == []
    exactly = _post(pg_client, world, "x" * 4000)
    assert len(exactly["body"]) == 4000


# ─── Mentions ───────────────────────────────────────────────────────────────


def test_a_mention_tells_exactly_the_mentioned_person_once_and_not_the_author(pg_client, world, queue_only):
    note = _post(pg_client, world, f"{_mention(world, 'producer')} can you chase it? {_mention(world, 'owner')}")
    producer = _notices(world, "producer")
    assert len(producer) == 1 and "mentioned you" in producer[0].title and "Spot Sommer 2026" in producer[0].title
    assert producer[0].link == f"/projects/{world['project']['id']}?tab=documents&sub=notes&note={note['id']}"
    assert producer[0].body.startswith("@Producer Tester can you chase it?")
    assert _notices(world, "owner") == [], "the author is never told about their own mention"
    assert _notices(world, "staff") == [] and _notices(world, "admin") == []
    parts = [p for p in note["parts"] if p["kind"] == "mention"]
    assert [p["text"] for p in parts] == ["Producer Tester", "Owner Tester"]


def test_an_edit_tells_only_the_people_it_adds(pg_client, world, queue_only):
    note = _post(pg_client, world, f"Hello {_mention(world, 'producer')}")
    edited = pg_client.patch(
        _url(world, f"/{note['id']}"), headers=_h(world),
        json={"body": f"Hello {_mention(world, 'producer')} and {_mention(world, 'admin')}"},
    )
    assert edited.status_code == 200 and edited.json()["edited_at"] is not None
    assert len(_notices(world, "producer")) == 1, "already told, not told again"
    assert len(_notices(world, "admin")) == 1
    again = pg_client.patch(_url(world, f"/{note['id']}"), headers=_h(world), json={"body": f"{_mention(world, 'admin')} again"})
    assert again.status_code == 200 and len(_notices(world, "admin")) == 1
    world["db"].expire_all()
    assert world["db"].query(NoteMention).filter(NoteMention.note_id == uuid.UUID(note["id"])).count() == 2


def test_only_the_author_can_edit_a_note(pg_client, world):
    note = _post(pg_client, world, "Mine")
    refused = pg_client.patch(_url(world, f"/{note['id']}"), headers=_h(world, "admin"), json={"body": "Changed"})
    assert refused.status_code == 422 and "wrote" in refused.json()["detail"]


def test_a_person_from_another_company_cannot_be_mentioned(pg_client, world):
    stranger = f"@[{world['stranger'].id}]"
    refused = _post(pg_client, world, f"hello {stranger}", expect=422)
    assert "not on this company's team" in refused["detail"]
    assert _list(pg_client, world) == []


def test_the_people_list_offers_members_who_can_read_the_note(pg_client, world):
    everyone = pg_client.get(_url(world, "/people"), headers=_h(world)).json()["people"]
    names = {p["name"] for p in everyone}
    assert {"Owner Tester", "Staff Tester", "Producer Tester"} <= names and "Tax_Advisor Tester" not in names
    management = pg_client.get(_url(world, "/people"), headers=_h(world), params={"management_only": "true"}).json()["people"]
    assert "Staff Tester" not in {p["name"] for p in management} and "Producer Tester" in {p["name"] for p in management}


# ─── Management-only ────────────────────────────────────────────────────────


def test_a_management_only_note_is_hidden_from_staff_by_the_query_and_cannot_mention_them(pg_client, world, queue_only):
    secret = _post(pg_client, world, "Fee is 12 000, do not tell the crew", management_only=True)
    assert [n["id"] for n in _list(pg_client, world, role="producer")] == [secret["id"]]
    assert _list(pg_client, world, role="staff") == []
    assert pg_client.patch(_url(world, f"/{secret['id']}"), headers=_h(world, "staff"), json={"body": "x"}).status_code == 404
    assert pg_client.post(_url(world, f"/{secret['id']}/remove"), headers=_h(world, "staff")).status_code == 404
    refused = _post(pg_client, world, f"{_mention(world, 'staff')} psst", management_only=True, expect=422)
    assert "management-only" in refused["detail"] and "Staff Tester" in refused["detail"]
    # Staff may not write one either.
    assert "can write a management-only note" in _post(pg_client, world, "x", role="staff", management_only=True, expect=422)["detail"]


# ─── Replies ────────────────────────────────────────────────────────────────


def test_a_reply_tells_the_author_of_the_note_and_takes_its_scope_and_visibility(pg_client, world, queue_only):
    days = _strip(world)
    first = _post(pg_client, world, "Call time moved?", role="producer", day_id=str(days[0].id))
    reply = _post(pg_client, world, "Yes, 07:00.", parent_id=first["id"])
    assert reply["day_id"] == first["day_id"] and reply["parent_id"] == first["id"]
    told = _notices(world, "producer")
    assert len(told) == 1 and "replied to your note" in told[0].title
    assert "07:00" in told[0].body
    refused = _post(pg_client, world, "no", parent_id=reply["id"], expect=422)
    assert "first note of a conversation" in refused["detail"]


def test_a_reply_to_a_note_the_person_cannot_see_is_404(pg_client, world):
    secret = _post(pg_client, world, "Management", management_only=True)
    response = pg_client.post(_url(world), headers=_h(world, "staff"), json={"body": "hi", "parent_id": secret["id"]})
    assert response.status_code == 404


# ─── Stops and days ─────────────────────────────────────────────────────────


def test_notes_are_listed_by_project_stop_and_day_and_a_stops_list_includes_its_days(pg_client, world):
    stop = pg_client.post(f"/projects/{world['project']['id']}/stops", headers=_h(world), json={"name": "Graz"}).json()
    other = pg_client.post(f"/projects/{world['project']['id']}/stops", headers=_h(world), json={"name": "Linz"}).json()
    days = _strip(world, project_stop=stop["id"])
    on_project = _post(pg_client, world, "Whole project")
    on_stop = _post(pg_client, world, "About Graz", stop_id=stop["id"])
    on_day = _post(pg_client, world, "Graz, first day", day_id=str(days[0].id))
    on_other = _post(pg_client, world, "About Linz", stop_id=other["id"])
    ids = lambda rows: [n["id"] for n in rows]  # noqa: E731
    assert ids(_list(pg_client, world, project_level="true")) == [on_project["id"]]
    assert ids(_list(pg_client, world, stop_id=stop["id"])) == [on_stop["id"], on_day["id"]]
    assert ids(_list(pg_client, world, stop_id=other["id"])) == [on_other["id"]]
    assert ids(_list(pg_client, world, day_id=str(days[0].id))) == [on_day["id"]]
    assert on_day["day_stop_id"] == stop["id"] and on_day["day_date"] == days[0].date.isoformat()


def test_both_a_stop_and_a_day_is_refused_and_a_foreign_stop_is_404(pg_client, world):
    stop = pg_client.post(f"/projects/{world['project']['id']}/stops", headers=_h(world), json={"name": "Graz"}).json()
    days = _strip(world)
    assert "stop or to a day" in _post(pg_client, world, "x", stop_id=stop["id"], day_id=str(days[0].id), expect=422)["detail"]
    _post(pg_client, world, "x", stop_id=str(uuid.uuid4()), expect=404)


def test_a_removed_day_leaves_the_note_on_the_project_saying_which_day_it_was(pg_client, world):
    from apps.api.models.project import ProjectDay

    days = _strip(world)
    note = _post(pg_client, world, "Rain plan", day_id=str(days[1].id))
    world["db"].query(ProjectDay).filter(ProjectDay.id == days[1].id).delete()
    world["db"].commit()
    shown = _list(pg_client, world)[0]
    assert shown["id"] == note["id"] and shown["day_id"] is None and shown["day_removed"] is True
    assert shown["day_date"] == days[1].date.isoformat()


# ─── Removing ───────────────────────────────────────────────────────────────


def test_removing_a_note_keeps_the_thread_and_drops_the_text(pg_client, world):
    first = _post(pg_client, world, "Original", role="producer")
    _post(pg_client, world, "Answer", parent_id=first["id"])
    assert pg_client.post(_url(world, f"/{first['id']}/remove"), headers=_h(world, "staff")).status_code == 422
    assert pg_client.post(_url(world, f"/{first['id']}/remove"), headers=_h(world, "owner")).status_code == 204
    rows = _list(pg_client, world)
    assert [(n["removed"], n["body"], n["parts"]) for n in rows] == [(True, "", []), (False, "Answer", rows[1]["parts"])]
    assert pg_client.post(_url(world, f"/{first['id']}/remove"), headers=_h(world)).status_code == 404


# ─── Settings gate the notification and the mail ────────────────────────────


def test_off_suppresses_the_notice_and_the_mail_and_in_app_only_suppresses_just_the_mail(pg_client, world, queue_only):
    _set_prefs(world, "producer", "all_off")
    _set_prefs(world, "admin", "in_app")
    _set_prefs(world, "accountant", "all_on")
    _post(pg_client, world, f"{_mention(world, 'producer')} {_mention(world, 'admin')} {_mention(world, 'accountant')}")
    assert _notices(world, "producer") == []
    assert len(_notices(world, "admin")) == 1 and len(_notices(world, "accountant")) == 1
    mailed = sorted(kwargs["subject"] for _task, args, kwargs in queue_only)
    to = sorted(args[0] for _task, args, _kwargs in queue_only)
    assert to == ["q1-accountant@example.com"] and len(mailed) == 1


def test_a_person_who_chose_never_by_mail_gets_the_in_app_notice_only(pg_client, world, queue_only):
    user = world["people"]["staff"]
    user.preferences = {"notifications": {"email_frequency": "never"}}
    world["db"].commit()
    _post(pg_client, world, _mention(world, "staff"))
    assert len(_notices(world, "staff")) == 1 and queue_only == []


# ─── The mail really goes out through the worker ────────────────────────────


def test_the_mention_mail_reaches_the_smtp_server_with_a_link_and_is_logged(pg_client, world, mailserver, run_worker):
    note = _post(pg_client, world, f"{_mention(world, 'producer')} please call the town hall")
    assert len(mailserver.messages) == 1 and mailserver.messages[0]["rcpts"] == ["q1-producer@example.com"]
    message = mailserver.parsed(0)
    body = message.get_body(("plain",)).get_content()
    assert "please call the town hall" in body
    assert f"http://localhost:3100/projects/{world['project']['id']}?tab=documents&sub=notes&note={note['id']}" in body
    assert "mentioned you on Spot Sommer 2026" in message["Subject"]
    world["db"].expire_all()
    row = world["db"].query(MailLog).filter(MailLog.kind == "notification").one()
    assert row.status == "sent" and row.to_address == "q1-producer@example.com"


def test_a_management_only_note_never_puts_its_text_in_the_mail(pg_client, world, mailserver, run_worker):
    _post(pg_client, world, f"{_mention(world, 'accountant')} the fee is 12 000", management_only=True)
    assert len(mailserver.messages) == 1
    message = mailserver.parsed(0)
    assert "12 000" not in message.get_body(("plain",)).get_content()
    assert "12 000" not in message.get_body(("html",)).get_content()
    assert "note" in message["Subject"].lower() or "mentioned" in message["Subject"].lower()


def test_the_mail_is_written_in_the_language_the_person_reads(pg_client, world, mailserver, run_worker):
    user = world["people"]["producer"]
    user.preferences = {"language": "de"}
    world["db"].commit()
    _post(pg_client, world, _mention(world, "producer"))
    assert mailserver.parsed(0)["Subject"].startswith("Erwähnung von Owner Tester: Spot Sommer 2026")
    assert _notices(world, "producer")[0].title.startswith("Erwähnung von")


# ─── Deleting the project takes its notes with it ───────────────────────────


def test_a_project_that_is_discarded_takes_its_notes_and_mentions_with_it(pg_client, world, queue_only):
    first = _post(pg_client, world, f"{_mention(world, 'producer')} hi")
    _post(pg_client, world, "reply", parent_id=first["id"])
    assert pg_client.post(f"/projects/{world['project']['id']}/discard", headers=_h(world)).status_code == 200
    world["db"].expire_all()
    assert world["db"].query(ProjectNote).count() == 0 and world["db"].query(NoteMention).count() == 0
