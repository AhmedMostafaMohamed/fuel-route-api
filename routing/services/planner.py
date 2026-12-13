from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass

import numpy as np
from django.conf import settings
from django.core.cache import cache

from . import geo, geocoding, optimizer, osrm
from .http import count_calls
from .station_index import get_index

logger = logging.getLogger(__name__)

ROUTE_CACHE_TTL = 60 * 60 * 24
DENSIFY_STEP_MILES = 0.5
GEOMETRY_STEP_MILES = 0.25


@dataclass(frozen=True)
class TripOptions:
    corridor_miles: float
    start_fuel: float
    stop_penalty: float

    @classmethod
    def build(cls, corridor_miles=None, start_fuel=None, stop_penalty=None):
        cfg = settings.ROUTING
        return cls(
            corridor_miles=float(cfg["DEFAULT_CORRIDOR_MILES"] if corridor_miles is None else corridor_miles),
            start_fuel=float(start_fuel or 0.0),
            stop_penalty=float(cfg["DEFAULT_STOP_PENALTY_USD"] if stop_penalty is None else stop_penalty),
        )


def plan_trip(start: str, finish: str, options: TripOptions | None = None) -> dict:
    options = options or TripOptions.build()
    started = time.perf_counter()
    with count_calls() as calls:
        origin = geocoding.resolve(start)
        dest = geocoding.resolve(finish)
        key = _cache_key(origin, dest, options)
        result = cache.get(key)
        cached = result is not None
        if not cached:
            result = _compute(origin, dest, options)
            cache.set(key, result, ROUTE_CACHE_TTL)

    result = {**result, "meta": {
        **result["meta"],
        "cached": cached,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "external_api_calls": {"routing": calls["routing"], "geocoding": calls["geocoding"]},
    }}
    return result


def _cache_key(origin, dest, options: TripOptions) -> str:
    raw = (
        f"{origin.lat:.5f},{origin.lon:.5f}|{dest.lat:.5f},{dest.lon:.5f}|"
        f"{options.corridor_miles:g}|{options.start_fuel:g}|{options.stop_penalty:g}"
    )
    return "trip:" + hashlib.sha1(raw.encode()).hexdigest()


def _compute(origin: geocoding.Location, dest: geocoding.Location, options: TripOptions) -> dict:
    cfg = settings.ROUTING
    range_miles = float(cfg["VEHICLE_RANGE_MILES"])
    mpg = float(cfg["MILES_PER_GALLON"])

    route = osrm.fetch_route(origin.point, dest.point)

    coords = np.asarray(route.coordinates, dtype=float)
    lons, lats = coords[:, 0], coords[:, 1]
    # polyline length is a bit off from OSRM's distance, scale it so mile markers add up
    cum = geo.cumulative_miles(lats, lons)
    scale = route.distance_miles / cum[-1] if cum[-1] > 0 else 1.0

    d_lats, d_lons = geo.densify(lats, lons, DENSIFY_STEP_MILES)
    d_cum = geo.cumulative_miles(d_lats, d_lons) * scale

    index = get_index()
    corridor = index.along_route(d_lats, d_lons, d_cum, options.corridor_miles)

    nearest = index.nearest(origin.lat, origin.lon)
    origin_candidate = optimizer.Candidate(
        mile=0.0,
        price=nearest[2] if nearest else float("inf"),
        ref=("origin", nearest[0] if nearest else None, nearest[1] if nearest else None),
    )
    candidates = _dedupe([
        optimizer.Candidate(c.mile, c.price, ("en_route", c.station_id, c.off_route_miles))
        for c in corridor
        if not nearest or c.station_id != nearest[0]
    ])

    fuel_plan = optimizer.plan(
        candidates,
        origin=origin_candidate,
        total_miles=route.distance_miles,
        range_miles=range_miles,
        mpg=mpg,
        start_fuel_miles=options.start_fuel * range_miles,
        stop_penalty=options.stop_penalty,
    )

    stops = _serialize_stops(fuel_plan, range_miles, mpg)
    geometry = geo.thin(coords, cum * scale, GEOMETRY_STEP_MILES)
    geometry = np.round(geometry, 5).tolist()

    return {
        "start": _loc(origin),
        "finish": _loc(dest),
        "route": {
            "distance_miles": round(route.distance_miles, 1),
            "duration_hours": round(route.duration_seconds / 3600, 2),
            "geometry": {"type": "LineString", "coordinates": geometry},
        },
        "fuel_plan": {
            "vehicle": {
                "range_miles": range_miles,
                "miles_per_gallon": mpg,
                "tank_gallons": range_miles / mpg,
            },
            "start_fuel_gallons": round(options.start_fuel * range_miles / mpg, 2),
            "total_fuel_needed_gallons": round(route.distance_miles / mpg, 2),
            "total_gallons_purchased": round(fuel_plan.total_gallons, 2),
            "total_fuel_cost": round(fuel_plan.total_cost, 2),
            "average_price_per_gallon": (
                round(fuel_plan.total_cost / fuel_plan.total_gallons, 3)
                if fuel_plan.total_gallons else None
            ),
            "number_of_stops": len(stops),
            "stations_considered": len(candidates),
            "corridor_miles": options.corridor_miles,
            "stop_penalty_usd": options.stop_penalty,
            "stops": stops,
        },
        "meta": {"routing_provider": "OSRM", "station_count": len(index)},
    }


def _dedupe(candidates: list[optimizer.Candidate]) -> list[optimizer.Candidate]:
    best: dict[int, optimizer.Candidate] = {}
    for c in candidates:
        bucket = int(c.mile * 2)
        cur = best.get(bucket)
        if cur is None or (c.price, c.ref[2]) < (cur.price, cur.ref[2]):
            best[bucket] = c
    return list(best.values())


def _serialize_stops(fuel_plan: optimizer.FuelPlan, range_miles: float, mpg: float) -> list[dict]:
    from routing.models import FuelStation

    ids = [p.candidate.ref[1] for p in fuel_plan.purchases if p.candidate.ref[1] is not None]
    stations = FuelStation.objects.in_bulk(ids)
    out = []
    for n, p in enumerate(fuel_plan.purchases, start=1):
        kind, station_id, off_route = p.candidate.ref
        s = stations[station_id]
        out.append({
            "stop_number": n,
            "type": kind,
            "mile_marker": round(p.candidate.mile, 1),
            "off_route_miles": round(off_route, 1),
            "price_per_gallon": round(float(s.price), 3),
            "gallons": round(p.gallons, 2),
            "cost": round(p.cost, 2),
            "fuel_on_arrival_gallons": round(p.arrival_fuel_gallons, 2),
            "station": {
                "id": s.pk,
                "opis_id": s.opis_id,
                "name": s.name,
                "address": s.address,
                "city": s.city,
                "state": s.state,
                "lat": s.latitude,
                "lon": s.longitude,
            },
        })
    return out


def _loc(loc: geocoding.Location) -> dict:
    return {"query": loc.query, "label": loc.label, "lat": loc.lat, "lon": loc.lon, "resolved_by": loc.source}
