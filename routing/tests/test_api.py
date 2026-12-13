from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from routing.models import FuelStation
from routing.services import station_index
from routing.services.osrm import Route

START = (40.0, -97.0)
END = (40.0, -109.0)
ROUTE = Route(
    coordinates=[(round(-97.0 - i * 0.1, 1), 40.0) for i in range(121)],
    distance_miles=636.0,
    duration_seconds=636 / 65 * 3600,
)


def station(opis_id, lon, price, lat=40.02):
    return FuelStation(
        opis_id=opis_id, name=f"Stop {opis_id}", address="I-70", city="Town", state="KS",
        price=Decimal(price), latitude=lat, longitude=lon,
    )


@mock.patch("routing.services.osrm._request_route", return_value=ROUTE)
class TripApiTests(TestCase):
    def setUp(self):
        cache.clear()
        station_index.reset()
        FuelStation.objects.bulk_create([
            station(1, -97.0, "3.50"),
            station(2, -99.0, "2.90"),
            station(3, -101.5, "3.40"),
            station(4, -103.0, "3.10"),
            station(5, -100.0, "1.00", lat=42.0),
        ])

    def tearDown(self):
        station_index.reset()

    def get(self, **params):
        params.setdefault("start", f"{START[0]},{START[1]}")
        params.setdefault("finish", f"{END[0]},{END[1]}")
        return self.client.get(reverse("trip-plan"), params)

    def test_plan_shape_and_totals(self, osrm_mock):
        r = self.get()
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        fp = body["fuel_plan"]
        self.assertEqual(body["route"]["distance_miles"], 636.0)
        self.assertEqual(body["route"]["geometry"]["type"], "LineString")
        self.assertAlmostEqual(fp["total_gallons_purchased"], 63.6, places=1)
        self.assertAlmostEqual(
            fp["total_fuel_cost"], sum(s["cost"] for s in fp["stops"]), delta=0.05
        )
        self.assertEqual(fp["stops"][0]["type"], "origin")
        ids = {s["station"]["opis_id"] for s in fp["stops"]}
        self.assertIn(2, ids)
        self.assertNotIn(5, ids)
        self.assertIn("/api/v1/trip/map/", body["map_url"])
        self.assertEqual(body["meta"]["external_api_calls"], {"routing": 1, "geocoding": 0})

    def test_repeat_request_is_cached(self, osrm_mock):
        self.get()
        r = self.get()
        self.assertTrue(r.json()["meta"]["cached"])
        self.assertEqual(r.json()["meta"]["external_api_calls"]["routing"], 0)
        self.assertEqual(osrm_mock.call_count, 1)

    def test_changing_options_reuses_route(self, osrm_mock):
        self.get()
        self.get(stop_penalty=0)
        self.get(start_fuel=1)
        self.assertEqual(osrm_mock.call_count, 1)

    def test_post_json(self, osrm_mock):
        r = self.client.post(
            reverse("trip-plan"),
            {"start": "40.0,-97.0", "finish": "40.0,-109.0"},
            content_type="application/json",
        )
        self.assertEqual(r.status_code, 200)

    def test_map_view_renders_from_cache(self, osrm_mock):
        url = self.get().json()["map_url"]
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "leaflet")
        self.assertContains(r, 'id="plan-data"')
        self.assertEqual(osrm_mock.call_count, 1)

    def test_missing_params(self, osrm_mock):
        r = self.client.get(reverse("trip-plan"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("start", r.json()["errors"])

    def test_outside_usa(self, osrm_mock):
        r = self.get(finish="48.8566,2.3522")
        self.assertEqual(r.status_code, 400)
        self.assertIn("outside the USA", r.json()["error"])
        osrm_mock.assert_not_called()

    def test_infeasible_gap(self, osrm_mock):
        FuelStation.objects.filter(opis_id__in=[2, 3, 4]).delete()
        station_index.reset()
        r = self.get()
        self.assertEqual(r.status_code, 422)

    def test_health(self, osrm_mock):
        r = self.client.get(reverse("health"))
        self.assertEqual(r.json(), {"status": "ok", "stations_loaded": 5})
