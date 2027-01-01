"""Links to a map and to directions, and reading a pasted coordinate pair (L1).

Pure: no database, no FastAPI, no network. Every link is built from what the
location record already holds — **no key, no account, no request to any
outside service** (SCOPE, L1). Opening the link is the only moment a map
provider is involved, and that happens in the person's own browser.

* `map_link(place)` — a short OpenStreetMap link, `osm.org/go/<code>?m`, from
  the coordinates when both exist, else `osm.org/search?query=…` from the
  address, else `None`.
* `google_map_link(place)` — the same place on Google Maps,
  `maps.google.com/?q=…`, chosen the same way.
* `directions_link(origin, destination, provider)` — directions on
  OpenStreetMap (routing by the open OSRM engine) or on Google Maps, each end
  the coordinates when both exist, else the address; `None` when either end
  has nothing to point at.
* `parse_coordinates(text)` — "48.2082, 16.3738", "48.2082 16.3738" or
  "48.2082;16.3738", a decimal comma tolerated ("48,2082; 16,3738"); returns
  a `ParsedCoordinates` with both numbers, or with a `refusal` sentence.

Coordinates are kept to **six decimals** (about 0.1 m), which is what the
database column holds: a pair copied from a map's right-click menu has
fourteen, and refusing it would be refusing the most common way of getting
one. The rounding is half-up and happens here, once.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Optional, Protocol
from urllib.parse import quote

import osm_shortlink

# A map link is only an address in a URL: no key, no account, no library or
# service of the provider, so the open-source rule holds (docs/licences.md).
# OpenStreetMap is what FilmBill itself uses (search, embedded view); Google
# Maps is offered beside it because crews navigate with it (Mathias, D375),
# and Google learns of a place only when somebody opens that link.
MAP_SHORT_URL = "https://osm.org/go/"
MAP_SEARCH_URL = "https://osm.org/search?query="
MAP_DIRECTIONS_URL = "https://osm.org/directions?engine=fossgis_osrm_car"
GOOGLE_PLACE_URL = "https://maps.google.com/?q="
GOOGLE_DIRECTIONS_URL = "https://maps.google.com/?saddr="
MAP_ZOOM = 17

#: Which maps a printed sheet links to (`companies.map_provider`).
MAP_PROVIDERS: tuple[str, ...] = ("both", "google", "osm")
DEFAULT_MAP_PROVIDER = "both"
#: The names the links are printed with; Google first, crews navigate with it.
MAP_NAMES: dict[str, str] = {"google": "Google Maps", "osm": "OpenStreetMap"}

#: Six decimals, the database column's scale.
COORDINATE_PLACES = Decimal("0.000001")
LATITUDE_RANGE = (Decimal("-90"), Decimal("90"))
LONGITUDE_RANGE = (Decimal("-180"), Decimal("180"))

EXAMPLE = "48.2082, 16.3738"


class Place(Protocol):
    """What a link is built from. A `Location` row satisfies it, and so does
    the plain `PlaceData` below that the tests use."""

    latitude: Optional[Decimal]
    longitude: Optional[Decimal]
    street: Optional[str]
    street2: Optional[str]
    zip: Optional[str]
    city: Optional[str]
    country: Optional[str]


@dataclass(frozen=True)
class PlaceData:
    latitude: Optional[Decimal] = None
    longitude: Optional[Decimal] = None
    street: Optional[str] = None
    street2: Optional[str] = None
    zip: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None


@dataclass(frozen=True)
class ParsedCoordinates:
    latitude: Optional[Decimal] = None
    longitude: Optional[Decimal] = None
    #: The sentence to show when the text is not a pair. None when it is.
    refusal: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.refusal is None


# ─── Reading a pasted pair ──────────────────────────────────────────────────

_NUMBER = r"[+-]?\d+(?:[.,]\d+)?"
#: Two numbers separated by a semicolon, a comma, or whitespace. A decimal
#: comma is allowed in either number, so "48,2082, 16,3738" is read as two
#: numbers with decimal commas — the regex tries the longest first number.
_PAIR = re.compile(rf"^\s*({_NUMBER})\s*(?:[;,]\s*|\s+)({_NUMBER})\s*$")
_ANY_NUMBER = re.compile(_NUMBER)


def _number(text: str) -> Decimal:
    return Decimal(text.replace(",", "."))


def _plain(value: Decimal) -> str:
    """`48.208200` → `48.2082`; `16.000000` → `16`; never an exponent."""
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _in(value: Decimal, bounds: tuple[Decimal, Decimal]) -> bool:
    return bounds[0] <= value <= bounds[1]


def parse_coordinates(text: Optional[str]) -> ParsedCoordinates:
    """A latitude and a longitude from pasted text, or the sentence why not."""
    if text is None or not text.strip():
        return ParsedCoordinates(
            refusal=f"There are no coordinates here. Paste a latitude and a longitude, for example {EXAMPLE}."
        )
    match = _PAIR.match(text)
    if match is None:
        if len(_ANY_NUMBER.findall(text)) == 1:
            return ParsedCoordinates(
                refusal=(
                    "These coordinates have only one number. Paste a latitude and a longitude, "
                    f"for example {EXAMPLE}."
                )
            )
        return ParsedCoordinates(
            refusal=(
                "These coordinates could not be read. Paste two numbers, the latitude first, "
                f"for example {EXAMPLE}."
            )
        )
    try:
        latitude = _number(match.group(1))
        longitude = _number(match.group(2))
    except InvalidOperation:  # pragma: no cover - the regex admits only digits
        return ParsedCoordinates(refusal=f"These coordinates could not be read. Paste them like {EXAMPLE}.")
    if not _in(latitude, LATITUDE_RANGE):
        swapped = _in(longitude, LATITUDE_RANGE) and _in(latitude, LONGITUDE_RANGE)
        hint = (
            " It looks like the longitude came first: the latitude goes first."
            if swapped
            else " The latitude goes first, the longitude second."
        )
        return ParsedCoordinates(
            refusal=f"The latitude {_plain(latitude)} is outside -90 to 90.{hint} For example {EXAMPLE}."
        )
    if not _in(longitude, LONGITUDE_RANGE):
        return ParsedCoordinates(
            refusal=(
                f"The longitude {_plain(longitude)} is outside -180 to 180. "
                f"Check the second number, for example {EXAMPLE}."
            )
        )
    return ParsedCoordinates(
        latitude=latitude.quantize(COORDINATE_PLACES, rounding=ROUND_HALF_UP),
        longitude=longitude.quantize(COORDINATE_PLACES, rounding=ROUND_HALF_UP),
    )


def coordinates_text(latitude: Optional[Decimal], longitude: Optional[Decimal]) -> Optional[str]:
    """"Latitude 48.2082, Longitude 16.3738" — what the form shows back."""
    if latitude is None or longitude is None:
        return None
    return f"Latitude {_plain(latitude)}, Longitude {_plain(longitude)}"


# ─── Links ──────────────────────────────────────────────────────────────────


def _clean(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    value = " ".join(value.split())
    return value or None


def address_text(place: Place) -> Optional[str]:
    """"Spitalgasse 23, 1090 Wien, AT" — street, second line, zip and city,
    country code; whatever exists, in that order. None when nothing does."""
    town = " ".join(part for part in (_clean(place.zip), _clean(place.city)) if part)
    parts = [_clean(place.street), _clean(place.street2), town or None, _clean(place.country)]
    present = [part for part in parts if part]
    return ", ".join(present) if present else None


def _coordinates(place: Optional[Place]) -> Optional[tuple[str, str]]:
    """Latitude and longitude as plain text when BOTH exist, else None."""
    if place is None or place.latitude is None or place.longitude is None:
        return None
    return _plain(Decimal(place.latitude)), _plain(Decimal(place.longitude))


def _target(place: Optional[Place]) -> Optional[str]:
    """Coordinates when BOTH exist, else the address, else None."""
    if place is None:
        return None
    pair = _coordinates(place)
    if pair is not None:
        return f"{pair[0]},{pair[1]}"
    return address_text(place)


def _encode(text: str) -> str:
    return quote(text, safe="")


def map_link(place: Optional[Place]) -> Optional[str]:
    """OpenStreetMap: the short link, with `?m` for a marker on the place."""
    if _coordinates(place) is not None:
        code = osm_shortlink.encode(float(place.longitude), float(place.latitude), zoom=MAP_ZOOM)
        return f"{MAP_SHORT_URL}{code}?m"
    target = _target(place)
    if target is None:
        return None
    return MAP_SEARCH_URL + _encode(target)


def google_map_link(place: Optional[Place]) -> Optional[str]:
    target = _target(place)
    if target is None:
        return None
    return GOOGLE_PLACE_URL + quote(target, safe=",")


def _chosen(provider: str) -> tuple[str, ...]:
    return (provider,) if provider in MAP_NAMES else tuple(MAP_NAMES)


def _named(links: list[tuple[str, Optional[str]]]) -> list[dict[str, str]]:
    return [{"provider": key, "label": MAP_NAMES[key], "url": url} for key, url in links if url]


def place_links(place: Optional[Place], provider: str) -> list[dict[str, str]]:
    """The links a sheet prints for a place: one per chosen map."""
    build = {"google": google_map_link, "osm": map_link}
    return _named([(key, build[key](place)) for key in _chosen(provider)])


def route_links(
    origin: Optional[Place], destination: Optional[Place], provider: str
) -> list[dict[str, str]]:
    """The same for directions."""
    return _named([(key, directions_link(origin, destination, key)) for key in _chosen(provider)])


def directions_link(
    origin: Optional[Place], destination: Optional[Place], provider: str = DEFAULT_MAP_PROVIDER
) -> Optional[str]:
    start = _target(origin)
    end = _target(destination)
    if start is None or end is None:
        return None
    if provider != "osm":
        return f"{GOOGLE_DIRECTIONS_URL}{quote(start, safe=',')}&daddr={quote(end, safe=',')}"
    if _coordinates(origin) is not None and _coordinates(destination) is not None:
        # Two positions: OpenStreetMap's own `route=lat,lon;lat,lon` form.
        return f"{MAP_DIRECTIONS_URL}&route={_encode(start)}%3B{_encode(end)}"
    # An address on either end: the page looks it up from `from` and `to`.
    return f"{MAP_DIRECTIONS_URL}&from={_encode(start)}&to={_encode(end)}"


# ─── Pasted Google / Apple Maps links (L1b) ─────────────────────────────────

#: Share links that only redirect: the server may open these once to learn
#: where they point (`services/map_link_resolver.py`). Nothing else is ever
#: fetched.
SHORT_LINK_HOSTS: frozenset[str] = frozenset({"maps.app.goo.gl", "goo.gl", "maps.apple"})
#: Hosts whose full links carry a position and are read without a request.
MAP_HOSTS: frozenset[str] = frozenset(
    {
        "google.com",
        "www.google.com",
        "maps.google.com",
        "google.at",
        "www.google.at",
        "google.de",
        "www.google.de",
        "maps.apple.com",
        "maps.apple",
        "consent.google.com",
    }
)

_PIN = re.compile(rf"!3d({_NUMBER.replace('[.,]', '[.]')})!4d({_NUMBER.replace('[.,]', '[.]')})")
_AT = re.compile(r"/@([+-]?\d+(?:\.\d+)?),([+-]?\d+(?:\.\d+)?)")
_POINT_PARAMS: tuple[str, ...] = ("q", "query", "ll", "sll", "coordinate", "center", "destination", "daddr")
_TEXT_PARAMS: tuple[str, ...] = ("q", "query", "address", "daddr", "destination")


# ─── Splitting a place text into name and address (E-fixes) ─────────────────

#: A part that is a postcode and a city: "1010 Wien", "10115 Berlin",
#: "8001 Zürich", also written "A-1010 Wien". Four or five digits first.
_POSTCODE_CITY = re.compile(r"^(?:(?:A|D|CH)-)?(\d{4,5})\s+(\S.*)$", re.IGNORECASE)
#: A part that reads as a street with a house number: "Herrengasse 14",
#: "Philharmoniker Str. 4", "Währinger Gürtel 18-20", "Hauptstraße 3/2/7".
_STREET_NUMBER = re.compile(r"\s\d+[a-zA-Z]?(?:\s?[-/]\s?\d+[a-zA-Z]?)*$")

#: Country names as Google and Apple write them in a place's address (the
#: link's language decides which), to an ISO code. Only names listed here are
#: read as a country; anything else makes the address unclear.
COUNTRY_NAMES: dict[str, str] = {
    **{n: "AT" for n in ("austria", "österreich", "osterreich", "autriche", "austria", "rakousko", "ausztria")},
    **{n: "DE" for n in ("germany", "deutschland", "allemagne", "germania", "německo", "nemecko", "németország")},
    **{n: "CH" for n in ("switzerland", "schweiz", "suisse", "svizzera", "švýcarsko")},
    **{n: "LI" for n in ("liechtenstein",)},
    **{n: "IT" for n in ("italy", "italien", "italia", "italie")},
    **{n: "FR" for n in ("france", "frankreich", "francia")},
    **{n: "CZ" for n in ("czechia", "czech republic", "tschechien", "česko", "cesko", "tschechische republik")},
    **{n: "SK" for n in ("slovakia", "slowakei", "slovensko")},
    **{n: "HU" for n in ("hungary", "ungarn", "magyarország")},
    **{n: "SI" for n in ("slovenia", "slowenien", "slovenija")},
    **{n: "HR" for n in ("croatia", "kroatien", "hrvatska")},
    **{n: "NL" for n in ("netherlands", "niederlande", "nederland", "the netherlands")},
    **{n: "BE" for n in ("belgium", "belgien", "belgique", "belgië")},
    **{n: "LU" for n in ("luxembourg", "luxemburg")},
    **{n: "PL" for n in ("poland", "polen", "polska")},
    **{n: "DK" for n in ("denmark", "dänemark", "danmark")},
}


@dataclass(frozen=True)
class AddressParts:
    street: Optional[str] = None
    zip: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None


def _parts(text: Optional[str]) -> list[str]:
    return [" ".join(p.split()) for p in (text or "").split(",") if p.strip()]


def split_address(text: Optional[str]) -> AddressParts:
    """"Herrengasse 14, 1010 Wien, Österreich" → street, postcode, city,
    country. Only where the pattern is clear: at most one part before the
    "postcode city" part (the street), at most one after it (a country this
    module knows). Anything else — no postcode, two parts before it, an
    unknown country — puts the whole text into street and leaves the rest
    empty. A field is never guessed."""
    parts = _parts(text)
    if not parts:
        return AddressParts()
    whole = AddressParts(street=", ".join(parts))
    found = [i for i, p in enumerate(parts) if _POSTCODE_CITY.match(p)]
    if len(found) != 1:
        return whole
    at = found[0]
    before, after = parts[:at], parts[at + 1 :]
    if len(before) > 1 or len(after) > 1:
        return whole
    country = None
    if after:
        country = COUNTRY_NAMES.get(after[0].casefold())
        if country is None:
            return whole
    match = _POSTCODE_CITY.match(parts[at])
    return AddressParts(street=before[0] if before else None, zip=match.group(1), city=match.group(2).strip(), country=country)


def split_place(text: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """A Google place text, "Hotel Sacher, Philharmoniker Str. 4, 1010 Wien",
    → (name, address text). The first part is the name, the rest the
    address — unless the text is an address only ("Stephansplatz 3, 1010
    Wien": a street with a number, then a postcode), which has no name."""
    parts = _parts(text)
    if not parts:
        return None, None
    if len(parts) == 1:
        return parts[0], None
    if _STREET_NUMBER.search(parts[0]) and _POSTCODE_CITY.match(parts[1]):
        return None, ", ".join(parts)
    return parts[0], ", ".join(parts[1:])


@dataclass(frozen=True)
class MapLinkInfo:
    """What a pasted map link says. Either a position (and perhaps a name or
    an address text), or `short = True` (it must be opened once to learn
    more), or a `refusal` sentence. E-fixes: the address text split into
    street, postcode, city and country where the pattern is clear
    (`split_address`)."""

    latitude: Optional[Decimal] = None
    longitude: Optional[Decimal] = None
    name: Optional[str] = None
    address: Optional[str] = None
    provider: Optional[str] = None
    short: bool = False
    refusal: Optional[str] = None
    street: Optional[str] = None
    zip: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None

    @property
    def has_position(self) -> bool:
        return self.latitude is not None and self.longitude is not None


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    return (urlsplit(url).hostname or "").lower()


def _point(text: Optional[str]) -> Optional[ParsedCoordinates]:
    if not text:
        return None
    parsed = parse_coordinates(text.replace("+", " "))
    return parsed if parsed.ok else None


def parse_map_url(url: Optional[str]) -> MapLinkInfo:
    """Read a pasted Google or Apple Maps link without any request.

    Position, in this order: the place pin `!3d…!4d…` (where the place IS),
    then the view centre `/@lat,lng` (where the map was LOOKING), then a
    coordinate in `q`, `query`, `ll`, `sll`, `coordinate`, `center`,
    `destination` or `daddr`, then a pair in the path (`/search/48.2,16.3`).
    A name comes from `/place/<name>/`, an address text from a `q`/`address`
    that is not a coordinate. A consent page's `continue` link is read
    instead of the page.
    """
    from urllib.parse import parse_qs, unquote, unquote_plus, urlsplit

    if url is None or not url.strip():
        return MapLinkInfo(refusal="There is no link here. Paste a link from Google Maps or Apple Maps.")
    url = url.strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    query = parse_qs(parts.query)
    if host == "consent.google.com" and query.get("continue"):
        return parse_map_url(query["continue"][0])
    if host in SHORT_LINK_HOSTS:
        if host == "goo.gl" and not parts.path.startswith("/maps"):
            return MapLinkInfo(refusal="This short link is not a map link. Paste a link from Google Maps or Apple Maps.")
        return MapLinkInfo(short=True, provider="apple" if "apple" in host else "google")
    if host not in MAP_HOSTS and host not in SHORT_LINK_HOSTS:
        return MapLinkInfo(
            refusal=f"“{host or url}” is not a Google Maps or Apple Maps link. Paste a link from one of the two, or the coordinates."
        )
    provider = "apple" if "apple" in host else "google"
    if provider == "google" and not parts.path.startswith("/maps") and host != "maps.google.com":
        return MapLinkInfo(refusal="This Google link is not a map. Open the place in Google Maps and copy that link.")
    path = unquote(parts.path)

    name = None
    place_address = None
    place = re.search(r"/place/([^/@]+)", parts.path)
    if place:
        candidate = unquote_plus(place.group(1)).strip()
        if candidate and _point(candidate) is None:
            name, place_address = split_place(candidate)

    latitude = longitude = None
    pin = _PIN.search(url)
    at = _AT.search(path)
    if pin:
        found = _point(f"{pin.group(1)}, {pin.group(2)}")
    elif at:
        found = _point(f"{at.group(1)}, {at.group(2)}")
    else:
        found = None
        for key in _POINT_PARAMS:
            for value in query.get(key, []):
                found = _point(value)
                if found:
                    break
            if found:
                break
        if found is None:
            tail = re.search(r"/(?:search|place|dir)/([+-]?\d+(?:\.\d+)?),\+?\s*([+-]?\d+(?:\.\d+)?)", path)
            if tail:
                found = _point(f"{tail.group(1)}, {tail.group(2)}")
    if found is not None:
        latitude, longitude = found.latitude, found.longitude

    def _text(key: str) -> Optional[str]:
        for value in query.get(key, []):
            if value.strip() and _point(value) is None:
                return " ".join(value.split())
        return None

    address = place_address
    if provider == "apple":
        # Apple: `name` or `q` is the place's NAME, `address` its address.
        name = name or _text("name") or _text("q")
        address = address or _text("address") or _text("daddr")
    elif address is None:
        for key in _TEXT_PARAMS:
            address = _text(key)
            if address:
                break

    if latitude is None and name is None and address is None:
        return MapLinkInfo(
            provider=provider,
            refusal="This map link does not say where the place is. Open the place itself in the map and copy that link.",
        )
    split = split_address(address)
    return MapLinkInfo(
        latitude=latitude, longitude=longitude, name=name, address=address, provider=provider,
        street=split.street, zip=split.zip, city=split.city, country=split.country,
    )


#: Half the width of the map view around a pin, in degrees (about 500 m).
EMBED_SPAN = Decimal("0.005")


def embed_link(latitude: Optional[Decimal], longitude: Optional[Decimal]) -> Optional[str]:
    """An OpenStreetMap view of the pin, for an iframe — no key, no account.
    None without both coordinates."""
    if latitude is None or longitude is None:
        return None
    lat, lng = Decimal(latitude), Decimal(longitude)
    box = ",".join(
        _plain(v) for v in (lng - EMBED_SPAN, lat - EMBED_SPAN, lng + EMBED_SPAN, lat + EMBED_SPAN)
    )
    return (
        "https://www.openstreetmap.org/export/embed.html?bbox="
        + quote(box, safe="")
        + "&layer=mapnik&marker="
        + quote(f"{_plain(lat)},{_plain(lng)}", safe="")
    )
