from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from django.conf import settings

from .names import normalize_name

US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO",
    "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA",
    "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
}

@lru_cache(maxsize=1)
def _load() -> dict[tuple[str, str], tuple[float, float]]:
    places: dict[tuple[str, str], tuple[float, float]] = {}
    for path in (Path(settings.PLACE_OVERRIDES_CSV), Path(settings.PLACES_CSV)):
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                key = (row["state"], row["name"])
                places.setdefault(key, (float(row["lat"]), float(row["lon"])))
    return places


def lookup(city: str, state: str) -> tuple[float, float] | None:
    state = state.strip().upper()
    if state not in US_STATES:
        return None
    places = _load()
    name = normalize_name(city)
    hit = places.get((state, name))
    if hit:
        return hit
    for variant in (name.removesuffix("CITY"), name + "CITY"):
        hit = places.get((state, variant))
        if hit:
            return hit
    return None
