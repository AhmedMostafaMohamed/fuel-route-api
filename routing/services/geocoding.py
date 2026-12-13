from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from . import places
from .exceptions import LocationNotFound, LocationOutsideUSA, UpstreamServiceError
from .http import record_call, session

logger = logging.getLogger(__name__)

_LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")

STATE_NAMES = {
    "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR", "CALIFORNIA": "CA",
    "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE", "DISTRICT OF COLUMBIA": "DC",
    "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID", "ILLINOIS": "IL",
    "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS", "KENTUCKY": "KY", "LOUISIANA": "LA",
    "MAINE": "ME", "MARYLAND": "MD", "MASSACHUSETTS": "MA", "MICHIGAN": "MI",
    "MINNESOTA": "MN", "MISSISSIPPI": "MS", "MISSOURI": "MO", "MONTANA": "MT",
    "NEBRASKA": "NE", "NEVADA": "NV", "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ",
    "NEW MEXICO": "NM", "NEW YORK": "NY", "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND",
    "OHIO": "OH", "OKLAHOMA": "OK", "OREGON": "OR", "PENNSYLVANIA": "PA",
    "RHODE ISLAND": "RI", "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD", "TENNESSEE": "TN",
    "TEXAS": "TX", "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA",
    "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
}

_US_BOXES = (
    (24.3, 49.5, -125.0, -66.8),
    (51.0, 71.6, -180.0, -129.9),
    (18.8, 22.4, -160.6, -154.6),
)


@dataclass(frozen=True)
class Location:
    query: str
    label: str
    lat: float
    lon: float
    source: str

    @property
    def point(self) -> tuple[float, float]:
        return (self.lat, self.lon)


def in_usa(lat: float, lon: float) -> bool:
    return any(a <= lat <= b and c <= lon <= d for a, b, c, d in _US_BOXES)


def _parse_city_state(text: str) -> tuple[str, str] | None:
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if parts and parts[-1].upper() in ("USA", "US", "UNITED STATES"):
        parts = parts[:-1]
    if len(parts) != 2:
        return None
    city, state = parts
    state = re.sub(r"\s+\d{5}(-\d{4})?$", "", state).upper()
    state = STATE_NAMES.get(state, state)
    return (city, state) if state in places.US_STATES else None


def _region_code(text: str) -> str | None:
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) >= 2:
        token = re.sub(r"\s+\d{5}(-\d{4})?$", "", parts[-1]).upper()
        if re.fullmatch(r"[A-Z]{2}", token) and token not in ("US",):
            return token
    return None


def resolve(text: str) -> Location:
    text = (text or "").strip()
    if not text:
        raise LocationNotFound("Location must not be empty.")

    m = _LATLON.match(text)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise LocationNotFound(f"'{text}' is not a valid 'lat,lon' pair.")
        if not in_usa(lat, lon):
            raise LocationOutsideUSA(f"'{text}' is outside the USA.")
        return Location(text, f"{lat:.5f},{lon:.5f}", lat, lon, "coordinates")

    region = _region_code(text)
    if region and region not in places.US_STATES:
        raise LocationOutsideUSA(f"'{text}' is outside the USA ('{region}' is not a US state).")

    city_state = _parse_city_state(text)
    if city_state:
        coords = places.lookup(*city_state)
        if coords:
            return Location(text, f"{city_state[0].title()}, {city_state[1]}", *coords, "gazetteer")

    return _nominatim(text)


def _nominatim(text: str) -> Location:
    key = f"geocode:{text.lower()}"
    cached = cache.get(key)
    if cached:
        return cached

    cfg = settings.ROUTING
    record_call("geocoding")
    try:
        resp = session().get(
            f"{cfg['NOMINATIM_BASE_URL']}/search",
            # not limited to the US, otherwise "London" silently becomes London, KY
            params={"q": text, "format": "jsonv2", "limit": 1, "addressdetails": 1},
            timeout=cfg["HTTP_TIMEOUT_SECONDS"],
        )
        resp.raise_for_status()
        hits = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise UpstreamServiceError(f"Geocoding service error: {exc}") from exc

    if not hits:
        raise LocationNotFound(
            f"Could not find '{text}' in the USA. Try 'City, ST' or 'lat,lon'."
        )
    hit = hits[0]
    country = (hit.get("address") or {}).get("country_code", "").lower()
    if country != "us":
        name = hit.get("display_name", text)
        raise LocationOutsideUSA(
            f"'{text}' resolved to {name}, which is outside the USA. "
            f"For a US place with that name, add the state, e.g. '{text}, TX'."
        )
    lat, lon = float(hit["lat"]), float(hit["lon"])
    loc = Location(text, hit.get("display_name", text), lat, lon, "nominatim")
    cache.set(key, loc, timeout=60 * 60 * 24 * 30)
    return loc
