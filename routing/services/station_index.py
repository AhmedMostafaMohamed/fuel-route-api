from __future__ import annotations

import threading
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from . import geo

_lock = threading.Lock()
_index: "StationIndex | None" = None


@dataclass(frozen=True)
class CorridorStation:
    station_id: int
    mile: float
    off_route_miles: float
    price: float


class StationIndex:
    def __init__(self, ids, lats, lons, prices):
        self.ids = np.asarray(ids, dtype=np.int64)
        self.lats = np.asarray(lats, dtype=float)
        self.lons = np.asarray(lons, dtype=float)
        self.prices = np.asarray(prices, dtype=float)
        self.xyz = geo.to_unit_xyz(self.lats, self.lons) if len(self.ids) else np.empty((0, 3))
        self._station_tree: cKDTree | None = None

    def __len__(self) -> int:
        return len(self.ids)

    def along_route(
        self,
        route_lats: np.ndarray,
        route_lons: np.ndarray,
        route_cum_miles: np.ndarray,
        corridor_miles: float,
    ) -> list[CorridorStation]:
        if not len(self):
            return []
        tree = cKDTree(geo.to_unit_xyz(route_lats, route_lons))
        chord, idx = tree.query(self.xyz, k=1, distance_upper_bound=geo.miles_to_chord(corridor_miles))
        hit = np.isfinite(chord)
        off = geo.chord_to_miles(chord[hit])
        miles = route_cum_miles[idx[hit]]
        return [
            CorridorStation(int(i), float(m), float(o), float(p))
            for i, m, o, p in zip(self.ids[hit], miles, off, self.prices[hit])
        ]

    def nearest(self, lat: float, lon: float) -> tuple[int, float, float] | None:
        if not len(self):
            return None
        tree = self._tree()
        chord, i = tree.query(geo.to_unit_xyz(np.array([lat]), np.array([lon]))[0])
        return int(self.ids[i]), float(geo.chord_to_miles(np.array(chord))), float(self.prices[i])

    def _tree(self) -> cKDTree:
        if self._station_tree is None:
            self._station_tree = cKDTree(self.xyz)
        return self._station_tree


def get_index() -> StationIndex:
    global _index
    if _index is None:
        with _lock:
            if _index is None:
                from routing.models import FuelStation

                rows = list(FuelStation.objects.values_list("id", "latitude", "longitude", "price"))
                if rows:
                    ids, lats, lons, prices = zip(*rows)
                else:
                    ids = lats = lons = prices = ()
                _index = StationIndex(ids, lats, lons, [float(p) for p in prices])
    return _index


def reset() -> None:
    global _index
    with _lock:
        _index = None
