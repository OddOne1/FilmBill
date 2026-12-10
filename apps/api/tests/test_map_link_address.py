"""E-fixes part 2: a pasted map link fills the address.

1. The link itself, with no request: Google place texts and Apple's
   `address=` / `name=` / `q=` split into name, street, postcode, city and
   country where the pattern is clear — the whole text into street where not.
2. OpenStreetMap Nominatim for the fields still empty: a real HTTP server on
   this machine plays Nominatim, so the request really runs and what it
   carries is read off the wire (only the coordinates, rule 17b).
3. The distance to a position the form already holds.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from apps.api.billing.planning.map_links import parse_map_url, split_address
from apps.api.config import settings
from apps.api.services import nominatim

# ─── 1. The link alone ──────────────────────────────────────────────────────

#: (id, url, name, street, zip, city, country)
LINKS = [
    (
        "google-place-de",
        "https://www.google.com/maps/place/Hotel+Sacher+Wien,+Philharmoniker+Str.+4,+1010+Wien,+%C3%96sterreich/@48.2038,16.3692,17z/data=!3m1!4b1!4m9!3m8!1s0x0:0x0!8m2!3d48.2039!4d16.3695",
        "Hotel Sacher Wien", "Philharmoniker Str. 4", "1010", "Wien", "AT",
    ),
    (
        "google-place-en",
        "https://www.google.com/maps/place/Caf%C3%A9+Central,+Herrengasse+14,+1010+Vienna,+Austria/@48.2104,16.3654,17z",
        "Café Central", "Herrengasse 14", "1010", "Vienna", "AT",
    ),
    (
        "google-place-berlin-percent20",
        "https://www.google.de/maps/place/Hotel%20Adlon%20Kempinski,%20Unter%20den%20Linden%2077,%2010117%20Berlin,%20Deutschland/@52.5163,13.3806,17z",
        "Hotel Adlon Kempinski", "Unter den Linden 77", "10117", "Berlin", "DE",
    ),
    (
        "google-place-zurich-fr",
        "https://www.google.com/maps/place/Kunsthaus,+Heimplatz+1,+8001+Z%C3%BCrich,+Suisse/@47.3703,8.5481,17z",
        "Kunsthaus", "Heimplatz 1", "8001", "Zürich", "CH",
    ),
    (
        "google-place-no-country",
        "https://www.google.com/maps/place/AKH+Wien,+W%C3%A4hringer+G%C3%BCrtel+18-20,+1090+Wien/@48.2207,16.3456,17z/data=!3d48.2209537!4d16.3477019",
        "AKH Wien", "Währinger Gürtel 18-20", "1090", "Wien", None,
    ),
    (
        "google-place-address-only",
        "https://www.google.com/maps/place/Stephansplatz+3,+1010+Wien/@48.2085,16.3731,17z",
        None, "Stephansplatz 3", "1010", "Wien", None,
    ),
    (
        "google-place-no-street-number",
        "https://www.google.com/maps/place/Prater,+1020+Wien/@48.2166,16.3958,15z",
        "Prater", None, "1020", "Wien", None,
    ),
    (
        "google-place-name-only",
        "https://www.google.com/maps/place/Stephansdom/@48.2085,16.3731,17z",
        "Stephansdom", None, None, None, None,
    ),
    (
        "google-place-unclear-two-parts-before-postcode",
        "https://www.google.com/maps/place/Studio+Nord,+Halle+3,+Industriestra%C3%9Fe+5,+2100+Korneuburg/@48.34,16.33,17z",
        "Studio Nord", "Halle 3, Industriestraße 5, 2100 Korneuburg", None, None, None,
    ),
    (
        "google-place-unknown-country",
        "https://www.google.com/maps/place/Hotel+X,+Main+Street+1,+1010+Wien,+Atlantis/@48.2,16.3,17z",
        "Hotel X", "Main Street 1, 1010 Wien, Atlantis", None, None, None,
    ),
    (
        "google-query-address",
        "https://www.google.com/maps/search/?api=1&query=Spitalgasse+23,+1090+Wien",
        None, "Spitalgasse 23", "1090", "Wien", None,
    ),
    (
        "google-query-no-postcode",
        "https://www.google.com/maps/search/?api=1&query=Spitalgasse+23+Wien",
        None, "Spitalgasse 23 Wien", None, None, None,
    ),
    (
        "apple-address-q",
        "https://maps.apple.com/?address=Stephansplatz%203,%201010%20Wien,%20%C3%96sterreich&ll=48.2085,16.3731&q=Stephansdom",
        "Stephansdom", "Stephansplatz 3", "1010", "Wien", "AT",
    ),
    (
        "apple-name-param",
        "https://maps.apple.com/place?address=Unter+den+Linden+77,+10117+Berlin,+Germany&coordinate=52.5163,13.3806&name=Hotel+Adlon",
        "Hotel Adlon", "Unter den Linden 77", "10117", "Berlin", "DE",
    ),
    (
        "apple-q-only",
        "https://maps.apple.com/?ll=48.2082,16.3738&q=Stephansdom",
        "Stephansdom", None, None, None, None,
    ),
    (
        "apple-a-prefixed-postcode",
        "https://maps.apple.com/?address=Mariahilfer%20Stra%C3%9Fe%2010,%20A-1070%20Wien&ll=48.2,16.35&q=Shop",
        "Shop", "Mariahilfer Straße 10", "1070", "Wien", None,
    ),
]


@pytest.mark.parametrize("case", LINKS, ids=[c[0] for c in LINKS])
def test_a_link_says_name_street_postcode_city_country(case):
    _id, url, name, street, zip_, city, country = case
    got = parse_map_url(url)
    assert got.refusal is None, got.refusal
    assert (got.name, got.street, got.zip, got.city, got.country) == (name, street, zip_, city, country)


def test_the_table_notices_a_field_in_the_wrong_place():
    got = parse_map_url(LINKS[0][1])
    assert (got.street, got.city) != ("1010", "Philharmoniker Str. 4")


@pytest.mark.parametrize(
    "text",
    ["Herrengasse 14, Wien", "London SW1A 1AA", "1 Infinite Loop, Cupertino, CA 95014, United States", "1010 Wien, 1020 Wien"],
)
def test_an_unclear_address_goes_whole_into_street(text):
    got = split_address(text)
    assert (got.street, got.zip, got.city, got.country) == (", ".join(p.strip() for p in text.split(",")), None, None, None)


# ─── 2. Nominatim, played by a real local server ────────────────────────────


class _Nominatim(BaseHTTPRequestHandler):
    asked: list[str] = []
    headers_seen: list[dict] = []
    answer: dict = {}

    def do_GET(self):  # noqa: N802
        type(self).asked.append(self.path)
        type(self).headers_seen.append(dict(self.headers))
        payload = json.dumps(type(self).answer).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


VIENNA = {
    "address": {
        "road": "Spitalgasse", "house_number": "23", "postcode": "1090", "city": "Wien", "country_code": "at",
    }
}


@pytest.fixture
def lookup(monkeypatch):
    _Nominatim.asked, _Nominatim.headers_seen, _Nominatim.answer = [], [], VIENNA
    server = HTTPServer(("127.0.0.1", 0), _Nominatim)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "nominatim_url", f"http://127.0.0.1:{server.server_address[1]}/reverse")
    nominatim.reset()
    yield _Nominatim
    server.shutdown()


@pytest.fixture
def member(pg_db):
    from apps.api.models.company import CompanyRole
    from apps.api.models.site_settings import SiteSettings

    from .company_factories import auth_headers, grant, make_company, make_superadmin, make_user

    pg_db.add(SiteSettings(org_name="YON Studio", require_2fa=False))
    make_superadmin(pg_db)
    company = make_company(pg_db, "Linkfirma OG", address_country="AT")
    user = make_user(pg_db, "links@example.com")
    grant(pg_db, company, user, CompanyRole.owner)
    pg_db.commit()
    return auth_headers(user, company)


def _resolve(pg_client, member, url, **more):
    got = pg_client.post("/locations/resolve-link", headers=member, json={"url": url, **more})
    assert got.status_code == 200, got.text
    return got.json()


def test_the_lookup_fills_only_the_empty_fields_and_sends_only_the_coordinates(pg_client, member, lookup):
    # The link has a name and a pin, no address at all.
    read = _resolve(pg_client, member, "https://www.google.com/maps/place/Spital/@48.2,16.3,17z/data=!3d48.2193!4d16.3517")
    assert (read["name"], read["street"], read["zip"], read["city"], read["country"]) == (
        "Spital", "Spitalgasse 23", "1090", "Wien", "AT",
    )
    assert read["looked_up"] == ["street", "zip", "city", "country"]
    assert read["lookup_note"] is None
    # What left the server: exactly the coordinates and three switches.
    assert len(lookup.asked) == 1
    sent = parse_qs(urlsplit(lookup.asked[0]).query)
    assert sent == {"lat": ["48.219300"], "lon": ["16.351700"], "format": ["jsonv2"], "addressdetails": ["1"], "zoom": ["18"]}
    assert lookup.headers_seen[0]["User-Agent"] == "FilmBill (+https://github.com/OddOne1/FilmBill; self-hosted production software)"


def test_the_lookup_never_replaces_what_the_link_said(pg_client, member, lookup):
    # The link gives street and city but no postcode: only the postcode is looked up.
    _Nominatim.answer = {"address": {"road": "Andere Gasse", "house_number": "1", "postcode": "1090", "city": "Graz", "country_code": "at"}}
    read = _resolve(
        pg_client, member,
        "https://maps.apple.com/?address=Spitalgasse%2023,%20Wien&ll=48.2193,16.3517&q=Spital",
    )
    # "Spitalgasse 23, Wien" has no postcode: whole text is the street.
    assert (read["street"], read["zip"], read["city"]) == ("Spitalgasse 23, Wien", "1090", "Graz")
    assert read["looked_up"] == ["zip", "city", "country"]


def test_no_lookup_when_the_link_already_has_street_postcode_and_city(pg_client, member, lookup):
    read = _resolve(pg_client, member, LINKS[0][1])
    assert (read["street"], read["zip"], read["city"]) == ("Philharmoniker Str. 4", "1010", "Wien")
    assert lookup.asked == []
    assert read["looked_up"] == []


def test_one_request_per_point_then_the_cache(pg_client, member, lookup):
    url = "https://www.google.com/maps/@48.2193,16.3517,15z"
    _resolve(pg_client, member, url)
    _resolve(pg_client, member, url)
    assert len(lookup.asked) == 1


def test_when_the_lookup_cannot_connect_the_links_fields_stay_and_a_note_says_so(pg_client, member):
    # The autouse fixture points the lookup at a port nothing listens on.
    read = _resolve(pg_client, member, "https://www.google.com/maps/place/Prater,+1020+Wien/@48.2166,16.3958,15z")
    assert read["ok"] is True
    assert (read["name"], read["street"], read["zip"], read["city"]) == ("Prater", None, "1020", "Wien")
    assert read["lookup_note"] == "Address lookup not available on this server."
    assert read["looked_up"] == []


def test_the_distance_to_the_position_the_form_holds(pg_client, member, lookup):
    read = _resolve(pg_client, member, "https://www.google.com/maps/@48.2082,16.3738,15z", current_coordinates="48.2082, 16.3692")
    assert (read["distance_m"], read["distance_text"]) == (341, "341 m apart")
    far = _resolve(pg_client, member, "https://www.google.com/maps/@48.3062,14.2858,15z", current_coordinates="48.2082, 16.3738")
    assert far["distance_text"] == "155.0 km apart"
    none = _resolve(pg_client, member, "https://www.google.com/maps/@48.2082,16.3738,15z", current_coordinates="not a pair")
    assert (none["distance_m"], none["distance_text"]) == (None, None)
