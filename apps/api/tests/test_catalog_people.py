"""CAT-1 part 3: the people on a crew role, and the Equipment list's filters.

Real PostgreSQL. A crew role is a labor item ("Producer"); the People tab
lists every crew contact who holds it — active role, active crew contact —
with the Team chip, confirmed or self-reported, and the own day rate else the
typical one. Who may see it is who may see crew (`parties.view`, D111); the
rates are cost data (`budgets.view`).
"""

import pytest

from apps.api.models.company import CompanyRole
from apps.api.models.site_settings import SiteSettings
from apps.api.services import catalog_service, number_series, tax_service
from apps.api.services.permissions import PERMISSIONS

from .company_factories import (
    auth_headers,
    grant,
    make_company,
    make_crew_role,
    make_device,
    make_item,
    make_party,
    make_superadmin,
    make_user,
)


@pytest.fixture
def world(pg_db):
    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "YON Studio OG", address_country="AT")
    owner = make_user(pg_db, "people-owner@example.com")
    grant(pg_db, company, owner, CompanyRole.owner)
    tax_service.seed_tax_configuration(pg_db, company=company)
    catalog_service.seed_catalog(pg_db, company=company)
    number_series.seed_number_series(pg_db, company_id=company.id)
    pg_db.commit()

    producer = make_item(pg_db, company, sku="CREW-PROD", name_de="Producer", name_en=None, kind="labor",
                         bill_rate_day="900.00", cost_rate_day="600.00")
    gaffer = make_item(pg_db, company, sku="CREW-GAF", name_de="Gaffer", name_en=None, kind="labor",
                       bill_rate_day=None, cost_rate_day="400.00")

    def person(first, last, **kwargs):
        row = make_party(pg_db, company, type="person", name=f"{first} {last}", is_crew=True, **kwargs)
        row.first_name, row.last_name = first, last
        pg_db.commit()
        return row

    anna = person("Anna", "Berger")
    anna.user_id = owner.id  # a team member (R2)
    pg_db.commit()
    ben = person("Ben", "Adler")
    clara = person("Clara", "Zach")
    dora = person("Dora", "Moser", is_active=False)

    make_crew_role(pg_db, company, anna, producer, own_day_rate="700.00")
    self_reported = make_crew_role(pg_db, company, ben, producer)
    self_reported.confirmed = False
    # Clara is active crew and HAD the role: it is retired. Only the role's
    # own is_active filter keeps her off the list.
    retired = make_crew_role(pg_db, company, clara, producer)
    retired.is_active = False
    make_crew_role(pg_db, company, clara, gaffer)
    # Dora holds it, but she is no longer an active contact.
    make_crew_role(pg_db, company, dora, producer)
    pg_db.commit()
    return {"company": company, "owner": owner, "producer": producer, "gaffer": gaffer,
            "anna": anna, "ben": ben, "clara": clara}


def _h(world, user=None):
    return auth_headers(user or world["owner"], world["company"])


def _member(pg_db, world, role):
    user = make_user(pg_db, f"people-member-{role.value}@example.com")
    grant(pg_db, world["company"], user, role)
    pg_db.commit()
    return user


def _people(pg_client, world, item, headers=None, query=""):
    return pg_client.get(f"/catalog/items/{item.id}/people{query}", headers=headers or _h(world))


def test_the_people_who_hold_a_role_with_their_rate_and_which_applies(pg_client, world):
    response = _people(pg_client, world, world["producer"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rates_visible"] is True
    # Sorted by last name: Adler, Berger. Clara's role is retired, Dora is
    # not an active contact.
    assert [(p["name"], p["is_team_member"], p["confirmed"], p["rate_source"], p["own_day_rate"],
             p["typical_day_rate"], p["effective_day_rate"]) for p in body["people"]] == [
        ("Ben Adler", False, False, "typical", None, "600.00", "600.00"),
        ("Anna Berger", True, True, "own", "700.00", "600.00", "700.00"),
    ]
    assert [p["name"] for p in _people(pg_client, world, world["gaffer"]).json()["people"]] == ["Clara Zach"]


def test_confirmed_or_self_reported(pg_client, world):
    confirmed = _people(pg_client, world, world["producer"], query="?confirmed=true").json()["people"]
    assert [p["name"] for p in confirmed] == ["Anna Berger"]
    reported = _people(pg_client, world, world["producer"], query="?confirmed=false").json()["people"]
    assert [p["name"] for p in reported] == ["Ben Adler"]


def test_list_rows_carry_the_people_count(pg_client, pg_db, world):
    rows = pg_client.get("/catalog/items?kind=labor", headers=_h(world)).json()["items"]
    assert {row["name_de"]: row["people_count"] for row in rows} == {"Gaffer": 1, "Producer": 2}
    detail = pg_client.get(f"/catalog/items/{world['producer'].id}", headers=_h(world)).json()
    assert detail["people_count"] == 2
    make_device(pg_db, world["company"], name="Alexa 35")
    lens = pg_client.get("/catalog/items?kind=equipment_rental", headers=_h(world)).json()["items"]
    assert lens
    assert all(row["people_count"] is None for row in lens)


def test_staff_see_the_role_but_no_people_and_no_count(pg_client, pg_db, world):
    staff = _member(pg_db, world, CompanyRole.staff)
    headers = _h(world, staff)
    rows = pg_client.get("/catalog/items?kind=labor", headers=headers).json()["items"]
    assert sorted(row["name_de"] for row in rows) == ["Gaffer", "Producer"]  # the roles ARE served
    assert {row["people_count"] for row in rows} == {None}
    assert _people(pg_client, world, world["producer"], headers).status_code == 404


def test_rates_are_withheld_without_budgets_view(pg_client, pg_db, world, monkeypatch):
    producer = _member(pg_db, world, CompanyRole.producer)
    monkeypatch.setitem(PERMISSIONS, "budgets.view", {CompanyRole.owner})
    body = _people(pg_client, world, world["producer"], _h(world, producer)).json()
    assert body["rates_visible"] is False
    assert [p["name"] for p in body["people"]] == ["Ben Adler", "Anna Berger"]
    assert {(p["own_day_rate"], p["typical_day_rate"], p["effective_day_rate"]) for p in body["people"]} == {(None, None, None)}
    assert [p["rate_source"] for p in body["people"]] == ["typical", "own"]


@pytest.mark.parametrize(
    "role, sees",
    [
        (CompanyRole.admin, True),
        (CompanyRole.producer, True),
        (CompanyRole.accountant, True),
        (CompanyRole.staff, False),
        (CompanyRole.tax_advisor, False),
    ],
    ids=lambda value: value.value if isinstance(value, CompanyRole) else str(value),
)
def test_the_people_permission_matrix(pg_client, pg_db, world, role, sees):
    response = _people(pg_client, world, world["producer"], _h(world, _member(pg_db, world, role)))
    assert response.status_code == (200 if sees else 404)
    if sees:
        assert len(response.json()["people"]) == 2


def test_only_a_crew_role_has_people_and_another_companys_is_not_found(pg_client, pg_db, world):
    lens = make_item(pg_db, world["company"], sku="LENS", name_de="Lens", kind="equipment_rental")
    assert _people(pg_client, world, lens).status_code == 404
    other = make_company(pg_db, "Other Films GmbH", address_country="AT")
    theirs = make_item(pg_db, other, sku="THEIR-PROD", name_de="Producer", kind="labor")
    pg_db.commit()
    assert _people(pg_client, world, theirs).status_code == 404


# ─── The Equipment list: owned / not owned, and sorting ─────────────────────


def test_the_equipment_list_filters_owned_and_sorts(pg_client, pg_db, world):
    make_device(pg_db, world["company"], name="Alexa 35", quantity_owned=2, category="Camera")
    make_device(pg_db, world["company"], name="SkyPanel", quantity_owned=6, category="Light")
    retired = make_device(pg_db, world["company"], name="Old Dolly", quantity_owned=1, category="Grip")
    retired.is_active = False
    pg_db.commit()
    make_item(pg_db, world["company"], sku="CRANE", name_de="Hired crane", kind="equipment_rental")

    def names(query):
        response = pg_client.get(f"/catalog/items?kind=equipment_rental&{query}", headers=_h(world))
        assert response.status_code == 200, response.text
        return [row["name_de"] for row in response.json()["items"]]

    assert names("owned=true&sort=name") == ["Alexa 35", "SkyPanel"]
    # Not owned: never owned, and no longer owned (the retired ownership).
    assert names("owned=false&sort=name&include_inactive=true") == ["Hired crane", "Old Dolly"]
    assert names("owned=true&sort=owned") == ["SkyPanel", "Alexa 35"]
    assert names("sort=category&include_inactive=true")[:3] == ["Alexa 35", "Old Dolly", "SkyPanel"]


def test_the_owned_filter_needs_devices_view(pg_client, pg_db, world, monkeypatch):
    producer = _member(pg_db, world, CompanyRole.producer)
    monkeypatch.setitem(PERMISSIONS, "devices.view", {CompanyRole.owner})
    response = pg_client.get("/catalog/items?kind=equipment_rental&owned=true", headers=_h(world, producer))
    assert response.status_code == 404
    assert pg_client.get("/catalog/items?kind=equipment_rental", headers=_h(world, producer)).status_code == 200
