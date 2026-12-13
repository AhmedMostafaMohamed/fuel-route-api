from __future__ import annotations

import numpy as np

EARTH_RADIUS_MILES = 3958.7613


def to_unit_xyz(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    lat, lon = np.radians(lat), np.radians(lon)
    cos_lat = np.cos(lat)
    return np.column_stack((cos_lat * np.cos(lon), cos_lat * np.sin(lon), np.sin(lat)))


def miles_to_chord(miles: float) -> float:
    return 2.0 * np.sin(miles / (2.0 * EARTH_RADIUS_MILES))


def chord_to_miles(chord: np.ndarray) -> np.ndarray:
    return 2.0 * EARTH_RADIUS_MILES * np.arcsin(np.clip(chord / 2.0, 0.0, 1.0))


def haversine_miles(lat1, lon1, lat2, lon2) -> np.ndarray:
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))


def cumulative_miles(lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
    seg = haversine_miles(lats[:-1], lons[:-1], lats[1:], lons[1:])
    return np.concatenate(([0.0], np.cumsum(seg)))


def densify(lats: np.ndarray, lons: np.ndarray, max_step_miles: float):
    seg = haversine_miles(lats[:-1], lons[:-1], lats[1:], lons[1:])
    pieces = np.maximum(1, np.ceil(seg / max_step_miles).astype(int))
    if (pieces == 1).all():
        return lats, lons
    seg_idx = np.repeat(np.arange(len(pieces)), pieces)
    offsets = np.arange(len(seg_idx)) - np.repeat(np.cumsum(pieces) - pieces, pieces)
    t = offsets / pieces[seg_idx]
    out_lat = lats[seg_idx] + (lats[seg_idx + 1] - lats[seg_idx]) * t
    out_lon = lons[seg_idx] + (lons[seg_idx + 1] - lons[seg_idx]) * t
    return np.append(out_lat, lats[-1]), np.append(out_lon, lons[-1])


def thin(coords: np.ndarray, cum_miles: np.ndarray, min_step_miles: float) -> np.ndarray:
    buckets = np.floor(cum_miles / min_step_miles).astype(np.int64)
    keep = np.flatnonzero(np.diff(buckets, prepend=-1))
    if keep[-1] != len(cum_miles) - 1:
        keep = np.append(keep, len(cum_miles) - 1)
    return coords[keep]
