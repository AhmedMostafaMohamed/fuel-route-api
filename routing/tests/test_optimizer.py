import itertools
import math
import random

from django.test import SimpleTestCase

from routing.services.exceptions import NoFeasibleFuelPlan
from routing.services.optimizer import Candidate, greedy_min_cost, plan

R, MPG = 500.0, 10.0
EMPTY_ORIGIN = Candidate(0, math.inf, "origin")


def run(cands, total, **kw):
    kw.setdefault("origin", EMPTY_ORIGIN)
    return plan(cands, total_miles=total, range_miles=R, mpg=MPG, **kw)


def brute_force(cands, origin, total, start_fuel, penalty, step=10.0):
    nodes = [origin, *sorted(cands, key=lambda c: c.mile), Candidate(total, 0, "dest")]
    levels = [i * step for i in range(int(R / step) + 1)]
    best = {start_fuel: 0.0}
    for here, nxt in itertools.pairwise(nodes):
        d = nxt.mile - here.mile
        new = {}
        for fuel, score in best.items():
            for target in levels:
                if target < fuel or target < d:
                    continue
                buy = target - fuel
                if buy and math.isinf(here.price):
                    continue
                s = score + buy / MPG * here.price + (penalty if buy else 0)
                f = target - d
                if s < new.get(f, math.inf):
                    new[f] = s
        best = new
    return min(best.values())


class OptimizerTests(SimpleTestCase):
    def test_short_trip_buys_exactly_what_it_needs(self):
        p = run([], 300, origin=Candidate(0, 3.0, "o"))
        self.assertEqual(len(p.purchases), 1)
        self.assertAlmostEqual(p.total_gallons, 30)
        self.assertAlmostEqual(p.total_cost, 90)

    def test_full_start_tank_needs_no_purchase(self):
        p = run([], 450, origin=Candidate(0, 3.0, "o"), start_fuel_miles=500)
        self.assertEqual(p.purchases, [])
        self.assertEqual(p.total_cost, 0)

    def test_buys_just_enough_to_reach_cheaper_station(self):
        cands = [Candidate(100, 2.0, "cheap")]
        p = run(cands, 400, origin=Candidate(0, 4.0, "o"))
        self.assertEqual([x.candidate.ref for x in p.purchases], ["o", "cheap"])
        self.assertAlmostEqual(p.purchases[0].gallons, 10)
        self.assertAlmostEqual(p.purchases[1].gallons, 30)
        self.assertAlmostEqual(p.total_cost, 10 * 4 + 30 * 2)

    def test_fills_up_at_cheap_station_before_expensive_stretch(self):
        cands = [Candidate(400, 5.0, "expensive")]
        p = run(cands, 800, origin=Candidate(0, 2.0, "o"))
        self.assertAlmostEqual(p.purchases[0].gallons, 50)
        self.assertAlmostEqual(p.purchases[1].gallons, 30)
        self.assertAlmostEqual(p.total_cost, 100 + 150)

    def test_never_exceeds_tank_and_total_gallons_match_distance(self):
        rnd = random.Random(7)
        cands = [Candidate(m, round(rnd.uniform(2.5, 4.0), 3), i) for i, m in enumerate(range(40, 2800, 37))]
        p = run(cands, 2800, origin=Candidate(0, 3.5, "o"))
        self.assertAlmostEqual(p.total_gallons, 280)
        for x in p.purchases:
            self.assertLessEqual(x.arrival_fuel_gallons + x.gallons, 50 + 1e-6)

    def test_gap_longer_than_range_is_infeasible(self):
        with self.assertRaises(NoFeasibleFuelPlan):
            run([Candidate(100, 3.0, "a"), Candidate(700, 3.0, "b")], 900, origin=Candidate(0, 3, "o"))

    def test_empty_tank_without_origin_fuel_is_infeasible(self):
        with self.assertRaises(NoFeasibleFuelPlan):
            run([Candidate(50, 3.0, "a")], 300)

    def test_zero_penalty_matches_greedy_oracle(self):
        rnd = random.Random(1)
        for _ in range(200):
            total = rnd.uniform(100, 3000)
            miles = sorted(rnd.uniform(1, total - 1) for _ in range(rnd.randint(5, 60)))
            cands = [Candidate(m, round(rnd.uniform(2.5, 4.5), 3), i) for i, m in enumerate(miles)]
            origin = Candidate(0, round(rnd.uniform(2.5, 4.5), 3), "o")
            start = rnd.choice([0, 0, 250, 500])
            try:
                g = greedy_min_cost(cands, origin=origin, total_miles=total, range_miles=R, mpg=MPG,
                                    start_fuel_miles=start)
            except NoFeasibleFuelPlan:
                with self.assertRaises(NoFeasibleFuelPlan):
                    run(cands, total, origin=origin, start_fuel_miles=start)
                continue
            d = run(cands, total, origin=origin, start_fuel_miles=start)
            self.assertAlmostEqual(d.total_cost, g.total_cost, places=6)

    def test_penalty_objective_matches_brute_force(self):
        rnd = random.Random(3)
        for _ in range(40):
            total = rnd.randrange(300, 1500, 10)
            miles = sorted(rnd.sample(range(10, total, 10), rnd.randint(3, 10)))
            cands = [Candidate(m, rnd.choice([2.8, 2.9, 3.0, 3.1, 3.3]), i) for i, m in enumerate(miles)]
            origin = Candidate(0, 3.2, "o")
            penalty = rnd.choice([0, 5, 10, 25])
            try:
                d = run(cands, total, origin=origin, stop_penalty=penalty)
            except NoFeasibleFuelPlan:
                continue
            got = d.total_cost + penalty * len(d.purchases)
            self.assertAlmostEqual(got, brute_force(cands, origin, total, 0, penalty), places=6)

    def test_penalty_reduces_stops(self):
        rnd = random.Random(5)
        cands = [Candidate(m, round(rnd.uniform(2.8, 3.2), 3), i) for i, m in enumerate(range(5, 2000, 5))]
        origin = Candidate(0, 3.0, "o")
        free = run(cands, 2000, origin=origin, stop_penalty=0)
        costly = run(cands, 2000, origin=origin, stop_penalty=20)
        self.assertLess(len(costly.purchases), len(free.purchases))
        self.assertGreaterEqual(costly.total_cost, free.total_cost - 1e-9)
