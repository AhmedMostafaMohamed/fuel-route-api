from __future__ import annotations

import logging
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from .exceptions import NoRouteFound, UpstreamServiceError
from .http import record_call, session

logger = logging.getLogger(__name__)
METERS_PER_MILE = 1609.344


@dataclass(frozen=True)
class Route:
    coordinates: list[tuple[float, float]]
    distance_miles: float
    duration_seconds: float


ROUTE_CACHE_TTL = 60 * 60 * 24


def fetch_route(start: tuple[float, float], finish: tuple[float, float]) -> Route:
    key = f"osrm:{start[0]:.5f},{start[1]:.5f};{finish[0]:.5f},{finish[1]:.5f}"
    route = cache.get(key)
    if route is None:
        record_call("routing")
        route = _request_route(start, finish)
        cache.set(key, route, ROUTE_CACHE_TTL)
    return route


def _request_route(start: tuple[float, float], finish: tuple[float, float]) -> Route:
    cfg = settings.ROUTING
    url = (
        f"{cfg['OSRM_BASE_URL']}/route/v1/driving/"
        f"{start[1]:.6f},{start[0]:.6f};{finish[1]:.6f},{finish[0]:.6f}"
    )
    params = {"overview": "full", "geometries": "geojson", "steps": "false", "alternatives": "false"}
    logger.info("OSRM request %s", url)
    try:
        resp = session().get(url, params=params, timeout=cfg["HTTP_TIMEOUT_SECONDS"])
    except requests.RequestException as exc:
        raise UpstreamServiceError(f"Routing service unreachable: {exc}") from exc

    try:
        payload = resp.json()
    except ValueError:
        raise UpstreamServiceError(f"Routing service returned HTTP {resp.status_code}")

    code = payload.get("code")
    if code in ("NoRoute", "NoSegment"):
        raise NoRouteFound("No drivable route exists between these locations.")
    if resp.status_code != 200 or code != "Ok" or not payload.get("routes"):
        raise UpstreamServiceError(
            f"Routing service error: {payload.get('message') or code or resp.status_code}"
        )

    route = payload["routes"][0]
    return Route(
        coordinates=[tuple(c) for c in route["geometry"]["coordinates"]],
        distance_miles=route["distance"] / METERS_PER_MILE,
        duration_seconds=route["duration"],
    )
