from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass
from typing import Any

from .exceptions import NoFeasibleFuelPlan

EPS = 1e-9


@dataclass(frozen=True)
class Candidate:
    mile: float
    price: float
    ref: Any = None


@dataclass(frozen=True)
class Purchase:
    candidate: Candidate
    gallons: float
    cost: float
    arrival_fuel_gallons: float


@dataclass(frozen=True)
class FuelPlan:
    purchases: list[Purchase]
    total_gallons: float
    total_cost: float


def _nodes(candidates, origin, total_miles):
    destination = Candidate(mile=total_miles, price=-math.inf, ref="destination")
    on_route = sorted(
        (c for c in candidates if 0 < c.mile < total_miles), key=lambda c: (c.mile, c.price)
    )
    return [origin, *on_route, destination]


def _check_inputs(origin, range_miles, start_fuel_miles):
    if origin.mile != 0:
        raise ValueError("origin must be at mile 0")
    if not 0 <= start_fuel_miles <= range_miles + EPS:
        raise ValueError("start_fuel_miles must be within [0, range_miles]")


def _gap_error(nodes, range_miles):
    for a, b in zip(nodes, nodes[1:]):
        if b.mile - a.mile > range_miles + EPS:
            return NoFeasibleFuelPlan(
                f"No fuel station within {range_miles:.0f} miles after mile "
                f"{a.mile:.0f} of the route (next one is {b.mile - a.mile:.0f} miles away)."
            )
    return NoFeasibleFuelPlan("Not enough fuel at departure to reach the first station on the route.")


def plan(
    candidates: list[Candidate],
    *,
    origin: Candidate,
    total_miles: float,
    range_miles: float,
    mpg: float,
    start_fuel_miles: float = 0.0,
    stop_penalty: float = 0.0,
) -> FuelPlan:
    if stop_penalty <= 0:
        return greedy_min_cost(
            candidates, origin=origin, total_miles=total_miles, range_miles=range_miles,
            mpg=mpg, start_fuel_miles=start_fuel_miles,
        )
    _check_inputs(origin, range_miles, start_fuel_miles)
    nodes = _nodes(candidates, origin, total_miles)
    last = len(nodes) - 1
    R = range_miles

    miles = [n.mile for n in nodes]
    prices = [n.price for n in nodes]
    states: list[list[tuple]] = [[] for _ in nodes]
    states[0].append((start_fuel_miles, 0.0, None, 0, 0.0))

    for k in range(last):
        bucket_k = states[k]
        if not bucket_k:
            continue
        mile_k, price_k = miles[k], prices[k]
        can_buy = not math.isinf(price_k)
        price_per_mile = price_k / mpg
        window_end = bisect_right(miles, mile_k + R + EPS, lo=k + 1)
        for st in bucket_k:
            fuel, score0 = st[0], st[1]
            for m in range(k + 1, window_end):
                d = miles[m] - mile_k
                # fill up if k is cheaper than m, else just enough to get there (Khuller et al. 2007)
                if m != last and price_k < prices[m]:
                    buy = R - fuel
                else:
                    buy = d - fuel if d > fuel else 0.0
                if buy <= EPS:
                    if k != 0:
                        continue
                    score = score0
                elif not can_buy:
                    continue
                else:
                    score = score0 + buy * price_per_mile + stop_penalty
                _insert(states[m], (fuel + buy - d, score, st, m, buy), m, last, prices[m] / mpg)

    if not states[last]:
        raise _gap_error(nodes, R)

    best = min(states[last], key=lambda s: s[1])
    purchases: list[Purchase] = []
    node = best
    while node[2] is not None:
        parent, bought = node[2], node[4]
        if bought > EPS:
            c = nodes[parent[3]]
            gallons = bought / mpg
            purchases.append(Purchase(c, gallons, gallons * c.price, parent[0] / mpg))
        node = parent
    purchases.reverse()
    return FuelPlan(purchases, sum(p.gallons for p in purchases), sum(p.cost for p in purchases))


def _insert(bucket: list[tuple], new: tuple, node: int, last: int, price_per_mile: float) -> None:
    f_new, s_new = new[0], new[1]
    if node == last:
        if not bucket or s_new < bucket[0][1] - EPS:
            bucket[:] = [new]
        return
    v_new = s_new - f_new * price_per_mile
    for f, sc, *_ in bucket:
        if (f >= f_new - EPS and sc <= s_new + EPS) or (
            f <= f_new + EPS and sc - f * price_per_mile <= v_new + EPS
        ):
            return
    bucket[:] = [
        b for b in bucket
        if not ((f_new >= b[0] - EPS and s_new <= b[1] + EPS)
                or (f_new <= b[0] + EPS and v_new <= b[1] - b[0] * price_per_mile + EPS))
    ]
    bucket.append(new)


def greedy_min_cost(
    candidates: list[Candidate],
    *,
    origin: Candidate,
    total_miles: float,
    range_miles: float,
    mpg: float,
    start_fuel_miles: float = 0.0,
) -> FuelPlan:
    _check_inputs(origin, range_miles, start_fuel_miles)
    nodes = _nodes(candidates, origin, total_miles)
    purchases: list[Purchase] = []
    fuel, i, last = start_fuel_miles, 0, len(nodes) - 1
    while i != last:
        here = nodes[i]
        cheaper = cheapest = None
        for k in range(i + 1, len(nodes)):
            if nodes[k].mile > here.mile + range_miles + EPS:
                break
            if nodes[k].price < here.price:
                cheaper = k
                break
            if cheapest is None or nodes[k].price < nodes[cheapest].price:
                cheapest = k
        if cheaper is not None:
            nxt, buy = cheaper, max(0.0, (nodes[cheaper].mile - here.mile) - fuel)
        elif cheapest is not None:
            nxt, buy = cheapest, range_miles - fuel
        else:
            raise _gap_error(nodes, range_miles)
        if buy > EPS:
            if math.isinf(here.price):
                raise _gap_error([here], range_miles)
            g = buy / mpg
            purchases.append(Purchase(here, g, g * here.price, fuel / mpg))
        fuel = max(0.0, fuel + buy - (nodes[nxt].mile - here.mile))
        i = nxt
    return FuelPlan(purchases, sum(p.gallons for p in purchases), sum(p.cost for p in purchases))
