"""The dashboard layout (DASH1). Real PostgreSQL.

What is asserted is what the page relies on:

* a person who never customized is shown the default for their role, and a
  saved layout comes back exactly as saved (order, sizes, settings);
* one layout per person per company — never another person's, never another
  company's — and a person outside the company is refused with the same 404
  as for every other company route (rule 6);
* a saved layout grants nothing: a widget the role may not use is refused on
  save and dropped on read, even when the stored row was edited by hand;
* a layout that cannot be saved says why, in a sentence for the person.
"""

import pytest

from apps.api.models.company import CompanyMembership, CompanyRole
from apps.api.models.dashboard import UserDashboard
from apps.api.models.site_settings import SiteSettings
from apps.api.services import dashboard_service

from .company_factories import auth_headers, grant, make_company, make_superadmin, make_user


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    other = make_company(pg_db, "Other Films GmbH", address_country="AT")
    owner = make_user(pg_db, "dash-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    grant(pg_db, other, owner, CompanyRole.staff)
    pg_db.commit()
    return {"db": pg_db, "company": company, "other": other, "owner": owner}


def _member(world, role):
    user = make_user(world["db"], f"dash-{role.value}@example.com")
    grant(world["db"], world["company"], user, role)
    world["db"].commit()
    return user


def _h(world, user=None, company="company"):
    return auth_headers(user or world["owner"], world[company])


def _get(client, world, **kw):
    response = client.get("/dashboard", headers=_h(world, **kw))
    assert response.status_code == 200, response.text
    return response.json()


def _put(client, world, widgets, expect=200, **kw):
    response = client.put("/dashboard", headers=_h(world, **kw), json={"widgets": widgets})
    assert response.status_code == expect, response.text
    return response.json()


def _w(id, type, size="M", **settings):
    return {"id": id, "type": type, "size": size, "settings": settings}


def _types(body):
    return [w["type"] for w in body["widgets"]]


# ─── Defaults ───────────────────────────────────────────────────────────────


def test_a_person_who_never_customized_gets_the_default_of_their_role(pg_client, world):
    owner = _get(pg_client, world)
    assert owner["is_default"] is True
    assert _types(owner) == ["todos", "my_tasks", "calendar", "budget_overview", "my_schedule", "notifications"]

    advisor = _get(pg_client, world, user=_member(world, CompanyRole.tax_advisor))
    assert advisor["is_default"] is True
    assert _types(advisor) == ["notifications"]

    # Nothing is stored until a person saves.
    assert world["db"].query(UserDashboard).count() == 0


def test_every_default_widget_starts_a_third_wide(pg_client, world):
    # Three to a row on a wide screen; a person who wants one wider says so.
    assert {w["size"] for w in _get(pg_client, world)["widgets"]} == {"S"}


def test_a_shortcuts_widget_saved_before_it_was_removed_is_dropped_and_cannot_be_added_again(pg_client, world):
    _put(pg_client, world, [_w("a", "notifications")])
    row = world["db"].query(UserDashboard).one()
    row.layout = {
        "widgets": [
            {"id": "a", "type": "shortcuts", "size": "S", "settings": {}},
            {"id": "b", "type": "notifications", "size": "M", "settings": {"rows": 5}},
        ]
    }
    world["db"].commit()

    assert _types(_get(pg_client, world)) == ["notifications"]
    body = _put(pg_client, world, [_w("a", "shortcuts")], expect=422)
    assert body["detail"].startswith("One widget is not available to you.")


def test_the_catalogue_lists_every_widget_the_person_may_add_with_its_options(pg_client, world):
    catalogue = {entry["type"]: entry for entry in _get(pg_client, world)["catalogue"]}
    assert set(catalogue) == set(dashboard_service.REGISTRY)
    notifications = catalogue["notifications"]
    assert notifications["sizes"] == ["S", "M", "L"]
    assert notifications["settings"] == [{"key": "rows", "kind": "choice", "choices": [3, 5, 10], "default": 5}]
    assert catalogue["todos"]["settings"] == [
        {"key": "rows", "kind": "choice", "choices": [3, 5, 10, 20], "default": 5},
        {"key": "project", "kind": "project", "choices": [], "default": "all"},
    ]
    assert catalogue["calendar"]["settings"] == [
        {"key": "calendar", "kind": "choice", "choices": ["company", "projects", "people", "equipment", "mine"], "default": "projects"},
        {"key": "project", "kind": "project", "choices": [], "default": "all"},
        {"key": "days", "kind": "choice", "choices": ["on", "off"], "default": "on"},
        {"key": "due", "kind": "choice", "choices": ["on", "off"], "default": "on"},
        {"key": "names", "kind": "choice", "choices": ["names", "titles"], "default": "names"},
    ]
    assert catalogue["budget_overview"]["settings"] == [
        {"key": "rows", "kind": "choice", "choices": [3, 5, 10], "default": 5},
        {"key": "project", "kind": "project", "choices": [], "default": "all"},
    ]
    # The sidebar covers navigation; there is no shortcuts widget any more.
    assert "shortcuts" not in catalogue


# ─── Save, read back, reset ─────────────────────────────────────────────────


def test_a_saved_layout_comes_back_in_the_saved_order_with_sizes_and_settings(pg_client, world):
    layout = [
        _w("a", "notifications", "L", rows=10),
        _w("b", "my_schedule", "S"),
        _w("c", "notifications", "M", rows=3),  # the same widget twice
    ]
    saved = _put(pg_client, world, layout)
    assert saved["is_default"] is False
    again = _get(pg_client, world)
    assert again["is_default"] is False
    assert [(w["id"], w["type"], w["size"], w["settings"]) for w in again["widgets"]] == [
        ("a", "notifications", "L", {"rows": 10}),
        ("b", "my_schedule", "S", {"rows": 5}),
        ("c", "notifications", "M", {"rows": 3}),
    ]


def test_saving_twice_keeps_one_row_and_an_empty_dashboard_is_allowed(pg_client, world):
    _put(pg_client, world, [_w("a", "notifications")])
    _put(pg_client, world, [])
    assert world["db"].query(UserDashboard).count() == 1
    body = _get(pg_client, world)
    assert body["widgets"] == [] and body["is_default"] is False


def test_reset_returns_to_the_default_and_removes_the_row(pg_client, world):
    _put(pg_client, world, [_w("a", "notifications")])
    response = pg_client.delete("/dashboard", headers=_h(world))
    assert response.status_code == 200, response.text
    assert response.json()["is_default"] is True
    assert _types(response.json()) == ["todos", "my_tasks", "calendar", "budget_overview", "my_schedule", "notifications"]
    assert world["db"].query(UserDashboard).count() == 0


def test_a_missing_setting_gets_the_widgets_own_default(pg_client, world):
    saved = _put(pg_client, world, [_w("a", "notifications")])
    assert saved["widgets"][0]["settings"] == {"rows": 5}


# ─── Whose layout it is ─────────────────────────────────────────────────────


def test_one_layout_per_person_and_per_company(pg_client, world):
    _put(pg_client, world, [_w("a", "notifications", "L")])

    # Another person in the same company still sees their own default.
    colleague = _member(world, CompanyRole.producer)
    assert _get(pg_client, world, user=colleague)["is_default"] is True

    # The same person in their other company has their own dashboard too:
    # there they are staff, so the default is the staff default.
    elsewhere = _get(pg_client, world, company="other")
    assert elsewhere["is_default"] is True
    assert _types(elsewhere) == ["my_tasks", "calendar", "my_schedule", "notifications"]

    # Saving there does not touch the first company's layout.
    _put(pg_client, world, [_w("z", "notifications", "S")], company="other")
    here = _get(pg_client, world)
    assert [w["id"] for w in here["widgets"]] == ["a"]
    assert world["db"].query(UserDashboard).count() == 2


def test_a_person_outside_the_company_gets_404_on_every_verb(pg_client, world):
    stranger = make_user(world["db"], "dash-stranger@example.com")
    world["db"].commit()
    headers = auth_headers(stranger, world["company"])
    assert pg_client.get("/dashboard", headers=headers).status_code == 404
    assert pg_client.put("/dashboard", headers=headers, json={"widgets": []}).status_code == 404
    assert pg_client.delete("/dashboard", headers=headers).status_code == 404
    assert world["db"].query(UserDashboard).count() == 0


# ─── A saved layout grants nothing ──────────────────────────────────────────


def test_the_budget_overview_is_for_people_who_may_open_budgets_in_the_real_registry(pg_client, world):
    for role in (CompanyRole.staff, CompanyRole.tax_advisor):
        person = _member(world, role)
        body = _put(pg_client, world, [_w("a", "budget_overview")], expect=422, user=person)
        assert body["detail"] == "One widget is not available to you. Remove it and save again."
    accountant = _member(world, CompanyRole.accountant)
    assert _put(pg_client, world, [_w("a", "budget_overview")], user=accountant)["widgets"][0]["type"] == "budget_overview"


@pytest.fixture
def restricted_widget(monkeypatch):
    """A widget that needs a permission staff do not hold, added to the real
    registry for the duration of one test."""
    widget = dashboard_service.Widget("invoices_probe", "invoices.view")
    monkeypatch.setitem(dashboard_service.REGISTRY, widget.type, widget)
    return widget


def test_a_widget_the_role_may_not_use_is_refused_on_save(pg_client, world, restricted_widget):
    staff = _member(world, CompanyRole.staff)
    body = _put(pg_client, world, [_w("a", "invoices_probe")], expect=422, user=staff)
    assert body["detail"] == "One widget is not available to you. Remove it and save again."
    assert "invoices_probe" not in {e["type"] for e in _get(pg_client, world, user=staff)["catalogue"]}
    # The owner may.
    assert _put(pg_client, world, [_w("a", "invoices_probe")])["widgets"][0]["type"] == "invoices_probe"


def test_a_widget_is_dropped_when_the_role_loses_the_permission_but_stays_stored(pg_client, world, restricted_widget):
    _put(pg_client, world, [_w("a", "invoices_probe"), _w("b", "notifications")])
    membership = world["db"].query(CompanyMembership).filter_by(company_id=world["company"].id, user_id=world["owner"].id).one()
    membership.role = CompanyRole.staff
    world["db"].commit()

    assert _types(_get(pg_client, world)) == ["notifications"]
    stored = world["db"].query(UserDashboard).one()
    assert [w["type"] for w in stored.layout["widgets"]] == ["invoices_probe", "notifications"]

    # Given the permission back, the widget is where it was.
    membership.role = CompanyRole.owner
    world["db"].commit()
    assert _types(_get(pg_client, world)) == ["invoices_probe", "notifications"]


def test_a_hand_edited_row_is_cleaned_on_read(pg_client, world):
    _put(pg_client, world, [_w("a", "notifications")])
    row = world["db"].query(UserDashboard).one()
    row.layout = {
        "widgets": [
            {"id": "a", "type": "notifications", "size": "XXL", "settings": {"rows": 999, "evil": "x"}},
            {"id": "b", "type": "no_such_widget", "size": "M", "settings": {}},
            {"id": "a", "type": "notifications", "size": "S", "settings": {}},  # id repeated
            "not even an object",
        ]
    }
    world["db"].commit()
    body = _get(pg_client, world)
    assert body["widgets"] == [{"id": "a", "type": "notifications", "size": "S", "settings": {"rows": 5}}]


# ─── What cannot be saved, and what the person is told ──────────────────────


@pytest.mark.parametrize(
    "widgets, message",
    [
        ([_w("a", "notifications"), _w("a", "notifications")], "Each widget on your dashboard needs its own short id."),
        ([_w("bad id!", "notifications")], "Each widget on your dashboard needs its own short id."),
        ([_w("a", "no_such_widget")], "One widget is not available to you."),
        ([_w("a", "notifications", rows=7)], "One widget has an option it cannot take."),
        ([_w(f"w{i}", "notifications") for i in range(25)], "Your dashboard holds at most 24 widgets."),
    ],
)
def test_a_layout_that_cannot_be_saved_says_why_and_stores_nothing(pg_client, world, widgets, message):
    body = _put(pg_client, world, widgets, expect=422)
    assert body["detail"].startswith(message)
    assert world["db"].query(UserDashboard).count() == 0


def test_an_unknown_size_is_refused_by_the_schema(pg_client, world):
    _put(pg_client, world, [_w("a", "notifications", "XXL")], expect=422)
    assert world["db"].query(UserDashboard).count() == 0


# ─── Which calendars a person is offered (COMP1) ────────────────────────────


def _calendar_choices(body):
    entry = next(e for e in body["catalogue"] if e["type"] == "calendar")
    return next(s for s in entry["settings"] if s["key"] == "calendar")["choices"]


def test_a_calendar_the_person_may_not_open_is_not_offered_and_cannot_be_saved(pg_client, world):
    tax_advisor = _member(world, CompanyRole.tax_advisor)
    assert _calendar_choices(_get(pg_client, world)) == ["company", "projects", "people", "equipment", "mine"]
    # The tax advisor holds neither the crew list nor the equipment list.
    assert _calendar_choices(_get(pg_client, world, user=tax_advisor)) == ["company", "projects", "mine"]
    staff = _member(world, CompanyRole.staff)
    assert _calendar_choices(_get(pg_client, world, user=staff)) == ["company", "projects", "equipment", "mine"]
    refused = _put(pg_client, world, [_w("a", "calendar", calendar="people")], user=staff, expect=422)
    assert refused["detail"].startswith("One widget has an option it cannot take.")
    saved = _put(pg_client, world, [_w("a", "calendar", calendar="equipment")], user=staff)
    assert saved["widgets"][0]["settings"]["calendar"] == "equipment"


def test_a_stored_calendar_the_person_lost_the_right_to_reads_back_as_the_default(pg_client, world):
    staff = _member(world, CompanyRole.staff)
    _put(pg_client, world, [_w("a", "calendar", calendar="equipment")], user=staff)
    row = world["db"].query(UserDashboard).filter(UserDashboard.user_id == staff.id).one()
    row.layout = {"widgets": [{"id": "a", "type": "calendar", "size": "S", "settings": {"calendar": "people"}}]}
    world["db"].commit()
    assert _get(pg_client, world, user=staff)["widgets"][0]["settings"]["calendar"] == "projects"
