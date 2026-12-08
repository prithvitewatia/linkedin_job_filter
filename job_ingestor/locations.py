"""Decide whether a job's location falls inside the countries the user wants.

Every ATS describes location differently, so each adapter turns what its API
returns into ``JobLocation`` objects and this module resolves them to ISO 3166-1
alpha-2 country codes:

1. A structured country from the API (Lever ``country``, Ashby
   ``addressCountry``) is used when present and recognised.
2. Otherwise the free-text location is resolved with ``pycountry`` (country and
   subdivision names) and ``geonamescache`` (cities), in that order of
   precedence: a country name beats a subdivision, which beats a city.

A location that cannot be resolved is never guessed. It yields
``LocationMatch.UNRESOLVED`` so the caller can log it. "Remote - India"
resolves to India. A remote job with no country at all ("Remote", "Anywhere",
"Worldwide") is open to candidates in any country and therefore matches.

Regions such as "EMEA" or "Europe" are known not to include India, so they
resolve to a ``region:<name>`` marker that never matches an allowed country
(``NO_MATCH``). Regions that may include India ("APAC", "Worldwide") stay
unresolved so the job is logged for review instead of silently dropped.
"""
import enum
import functools
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Optional

import geonamescache
import pycountry

# A city name shared by several countries resolves to the most populous one only
# when it is at least this many times larger than the runner-up. Otherwise the
# name is ambiguous and left unresolved.
CITY_DOMINANCE_RATIO = 2
# geonames lists some two-letter alternate names ("Ca", "Ur") that collide with
# state and country abbreviations in strings such as "San Francisco, CA".
MIN_CITY_NAME_LENGTH = 3
# Weight of a city's population when it is matched by an alternate name.
ALTERNATE_NAME_WEIGHT = 0.5

# Whole-segment aliases that are not official ISO names. A two-letter ISO code is
# a country only when it is the entire location ("GB"); inside longer text it is
# not, because in "San Francisco, CA" the "CA" is a US state, not Canada.
# Periods are removed by ``_normalize``, so "U.S." is already "us".
_COUNTRY_ALIASES = {
    "us": "US", "usa": "US", "uk": "GB", "england": "GB", "scotland": "GB",
    "wales": "GB", "great britain": "GB", "uae": "AE", "the netherlands": "NL",
    "the bahamas": "BS", "the gambia": "GM", "korea": "KR",
    "washington dc": "US", "sf": "US", "nyc": "US",
}
# Words that describe the working arrangement or area, not the place.
_NOISE_WORDS = frozenset({
    "remote", "hybrid", "onsite", "on-site", "in-office", "office", "hq",
    "greater", "area", "metropolitan", "metro", "region", "ncr", "location",
    "locations", "blank",
})
# Phrases that name an area around a city, not a place of their own.
_NOISE_PHRASES = re.compile(r"\b(?:bay area|metro area|metropolitan area)\b")
# A leading preposition, as in "Remote in the US".
_LEADING_PREPOSITION = re.compile(r"^(?:in|within|from)\s+(?:the\s+)?")
# Marker for a location open to candidates in any country; it matches every policy.
ANYWHERE = "anywhere"
# Segments that mean "open to any country" when no country, region or city is named.
_ANYWHERE_SEGMENTS = frozenset({"anywhere", "worldwide", "global", "distributed"})
# Words that tie a job to a physical office, so it is not open to any country.
_ONSITE_WORDS = frozenset({"hybrid", "onsite", "on-site", "in-office", "office"})

# Regions that exclude every allowed country; they resolve to a "region:<name>"
# marker so the job counts as NO_MATCH instead of UNRESOLVED.
_REGIONS_EXCLUDING_INDIA = frozenset({
    "emea", "latam", "amer", "namer", "mena", "anz", "asean", "dach", "nordics",
    "benelux", "eu", "europe", "africa", "americas", "north america",
    "south america", "latin america", "middle east",
})
# Regions and catch-alls that may include India. They are ignored rather than
# looked up, because some collide with small towns in geonames (for example
# "APAC" is a town in Uganda), and leave the location unresolved.
_AMBIGUOUS_REGIONS = frozenset({
    "apac", "apj", "apjc", "asia", "asia pacific", "international",
})
# "Eastern US", "Southwest United States" and similar name part of the US.
_US_SUBREGION = re.compile(
    r"^(?:eastern|western|central|northern|southern|northeast|southeast|"
    r"northwest|southwest|midwest|midwestern)\s+(?:us|usa|united states)$"
    r"|^(?:us|usa|united states)\s+(?:east|west|north|south|central)"
    r"(?:\s+coast)?$"
)
_SEGMENT_SPLIT = re.compile(r"[,;/|()\[\]&]|\s[-–—]\s|\s(?:or|and)\s")
_HYPHEN_SPLIT = re.compile(r"\s*[-–—]\s*")


class LocationMatch(enum.Enum):
    MATCH = "match"
    NO_MATCH = "no_match"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class JobLocation:
    """One location of a job as published by the ATS.

    ``country_code`` is an ISO alpha-2 code taken from a structured API field,
    when the API provides one. ``raw`` is the human-readable text.
    """
    raw: str
    country_code: Optional[str] = None


def _normalize(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(ascii_text.casefold().replace(".", "").split())


def country_code_from_structured(value: Optional[str]) -> Optional[str]:
    """Map a country value from a structured API field to an alpha-2 code.

    Accepts a name or an ISO alpha-2/alpha-3 code. Returns None when the value
    is empty or not a recognised country, so the caller falls back to the text.
    """
    if not value or not value.strip():
        return None
    try:
        return pycountry.countries.lookup(value.strip()).alpha_2
    except LookupError:
        return None


@dataclass(frozen=True)
class _Gazetteer:
    countries: dict          # normalised name -> alpha-2
    subdivisions: dict       # normalised name -> frozenset of alpha-2
    cities: dict             # normalised name -> {alpha-2: largest population}


@functools.cache
def _gazetteer() -> _Gazetteer:
    countries = dict(_COUNTRY_ALIASES)
    for country in pycountry.countries:
        for attr in ("name", "official_name", "common_name"):
            name = getattr(country, attr, None)
            if name:
                countries[_normalize(name)] = country.alpha_2

    subdivisions = {}
    for subdivision in pycountry.subdivisions:
        key = _normalize(subdivision.name)
        subdivisions[key] = subdivisions.get(key, frozenset()) | {subdivision.country_code}

    return _Gazetteer(countries, subdivisions, _city_index())


def _city_index() -> dict:
    """Index cities by name with the population that backs each name.

    An alternate name counts for ``ALTERNATE_NAME_WEIGHT`` of the city's
    population, so it is less authoritative than a primary name but still
    resolves historical names: "Calcutta" is Kolkata, not the small town of
    that name in South Africa, and "Philadelphia" is the US city, not an
    alternate name of Amman.
    """
    cities = {}
    for city in geonamescache.GeonamesCache().get_cities().values():
        code, population = city["countrycode"], city["population"]
        names = [(city["name"], population)]
        names += [(n, population * ALTERNATE_NAME_WEIGHT) for n in city["alternatenames"]]
        for name, weight in names:
            key = _normalize(name)
            if len(key) < MIN_CITY_NAME_LENGTH:
                continue
            by_country = cities.setdefault(key, {})
            by_country[code] = max(by_country.get(code, 0), weight)
    return cities


@dataclass(frozen=True)
class _ParsedText:
    segments: list           # place-name segments, noise and open-to-any words removed
    open_to_any: bool        # "Remote", "Anywhere", "Worldwide" or "Global" was present
    ambiguous_region: bool   # a region that may include any country was present


def _is_known(segment: str) -> bool:
    gazetteer = _gazetteer()
    return (segment in gazetteer.countries or segment in gazetteer.subdivisions
            or segment in gazetteer.cities)


def _parse(text: str) -> _ParsedText:
    state = {"segments": [], "open_to_any": False, "ambiguous": False, "onsite": False}
    normalized = _NOISE_PHRASES.sub(" ", _normalize(text))
    for part in _SEGMENT_SPLIT.split(normalized):
        _parse_part(part, state)
    return _ParsedText(
        state["segments"], state["open_to_any"] and not state["onsite"], state["ambiguous"]
    )


def _parse_part(part: str, state: dict) -> None:
    # Words with digits are street numbers, postcodes and floors ("WC2E", "94108").
    words = [w for w in part.split() if not any(c.isdigit() for c in w)]
    state["onsite"] = state["onsite"] or any(w in _ONSITE_WORDS for w in words)
    remote = "remote" in words
    segment = " ".join(w for w in words if w not in _NOISE_WORDS)
    segment = _LEADING_PREPOSITION.sub("", segment)
    if segment in _ANYWHERE_SEGMENTS or (not segment and remote):
        state["open_to_any"] = True
    elif segment in _AMBIGUOUS_REGIONS:
        state["ambiguous"] = True
    elif _US_SUBREGION.match(segment):
        state["segments"].append("united states")
    elif _HYPHEN_SPLIT.search(segment) and not _is_known(segment):
        # "US-Remote", "IN-Bengaluru", "London-UK": parts joined by a hyphen.
        for piece in _HYPHEN_SPLIT.split(segment):
            _parse_part(piece, state)
    elif segment:
        state["segments"].append(segment)


def _dominant_country(by_country: dict) -> Optional[str]:
    ranked = sorted(by_country.items(), key=lambda item: item[1], reverse=True)
    if len(ranked) == 1 or ranked[0][1] >= CITY_DOMINANCE_RATIO * ranked[1][1]:
        return ranked[0][0]
    return None


def _is_country_code(text: str) -> bool:
    return len(text) == 2 and text.isalpha() and pycountry.countries.get(alpha_2=text.upper()) is not None


def _is_us_state_code(segment: str) -> bool:
    """A bare two-letter US state or district code, as in "Remote - OR"."""
    return (len(segment) == 2 and segment.isalpha()
            and pycountry.subdivisions.get(code=f"US-{segment.upper()}") is not None)


def resolve_countries(text: str) -> frozenset:
    """Resolve free-text location to alpha-2 codes; empty when unresolved.

    Fallbacks, used only when no country is found: a region that excludes every
    allowed country resolves to a ``region:<name>`` marker, and a location open
    to any country ("Remote", "Anywhere") resolves to ``ANYWHERE``. A region
    that may include an allowed country (APAC) is never open to any country.
    """
    gazetteer = _gazetteer()
    whole = _normalize(text)
    if _is_country_code(whole):
        return frozenset({whole.upper()})
    parsed = _parse(text)
    regions = frozenset(
        f"region:{s}" for s in parsed.segments if s in _REGIONS_EXCLUDING_INDIA
    )
    segments = [s for s in parsed.segments if s not in _REGIONS_EXCLUDING_INDIA]

    found = {gazetteer.countries[s] for s in segments if s in gazetteer.countries}
    if not found:
        for segment in segments:
            codes = gazetteer.subdivisions.get(segment, frozenset())
            if len(codes) == 1:
                found |= codes
    if not found:
        for segment in segments:
            by_country = gazetteer.cities.get(segment)
            if by_country:
                code = _dominant_country(by_country)
                if code:
                    found.add(code)
    if not found:
        found = {"US" for s in segments if _is_us_state_code(s)}
    if found:
        return frozenset(found)
    if regions:
        return regions
    if parsed.open_to_any and not parsed.ambiguous_region and not segments:
        return frozenset({ANYWHERE})
    return frozenset()


def resolve_location(location: JobLocation) -> frozenset:
    if location.country_code:
        return frozenset({location.country_code})
    return resolve_countries(location.raw)


class LocationPolicy:
    """Accepts jobs located in, or remote from, any of the allowed countries."""

    def __init__(self, allowed_country_codes: Iterable[str]):
        allowed = frozenset(allowed_country_codes)
        if not allowed:
            raise ValueError("At least one allowed country code is required.")
        for code in allowed:
            if pycountry.countries.get(alpha_2=code) is None:
                raise ValueError(f"Not an ISO 3166-1 alpha-2 country code: {code!r}")
        self.allowed = allowed

    def classify(self, locations: Iterable[JobLocation]) -> LocationMatch:
        """MATCH if any location is in an allowed country. Otherwise UNRESOLVED
        if any location (or the lack of one) could not be resolved, else NO_MATCH.
        """
        unresolved = False
        seen_any = False
        for location in locations:
            seen_any = True
            codes = resolve_location(location)
            if not codes:
                unresolved = True
            elif ANYWHERE in codes or codes & self.allowed:
                return LocationMatch.MATCH
        if unresolved or not seen_any:
            return LocationMatch.UNRESOLVED
        return LocationMatch.NO_MATCH

    @staticmethod
    def unresolved(locations: Iterable[JobLocation]) -> list:
        """The raw text of every location that resolves to no country."""
        return [location.raw for location in locations if not resolve_location(location)]
