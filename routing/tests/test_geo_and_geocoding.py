import numpy as np
from django.test import SimpleTestCase

from routing.services import geo, geocoding, places
from routing.services.exceptions import LocationOutsideUSA
from routing.services.names import normalize_name


class GeoTests(SimpleTestCase):
    def test_haversine_chicago_denver(self):
        d = geo.haversine_miles(41.8781, -87.6298, 39.7392, -104.9903)
        self.assertAlmostEqual(float(d), 920, delta=5)

    def test_densify_caps_segment_length(self):
        lats, lons = np.array([40.0, 40.0]), np.array([-100.0, -99.0])
        dl, dn = geo.densify(lats, lons, 0.5)
        steps = geo.haversine_miles(dl[:-1], dn[:-1], dl[1:], dn[1:])
        self.assertLessEqual(steps.max(), 0.5 + 1e-9)
        self.assertEqual((dl[0], dn[-1]), (40.0, -99.0))

    def test_chord_round_trip(self):
        self.assertAlmostEqual(float(geo.chord_to_miles(np.array(geo.miles_to_chord(10)))), 10, places=6)


class NameTests(SimpleTestCase):
    def test_variants_normalise_identically(self):
        self.assertEqual(normalize_name("St. Louis"), normalize_name("Saint Louis"))
        self.assertEqual(normalize_name("Mc Calla"), normalize_name("McCalla"))
        self.assertEqual(normalize_name("Fort Worth"), normalize_name("Ft Worth"))


class GeocodingTests(SimpleTestCase):
    def test_lat_lon(self):
        loc = geocoding.resolve("41.8781, -87.6298")
        self.assertEqual((loc.lat, loc.lon, loc.source), (41.8781, -87.6298, "coordinates"))

    def test_lat_lon_outside_usa_rejected(self):
        with self.assertRaises(LocationOutsideUSA):
            geocoding.resolve("51.5072,-0.1276")

    def test_non_us_region_code_rejected_without_network(self):
        for text in ("Toronto, ON", "Calgary, AB", "Vancouver, BC"):
            with self.assertRaises(LocationOutsideUSA):
                geocoding.resolve(text)

    def test_city_state_offline(self):
        for text in ("Chicago, IL", "chicago, illinois", "Chicago, IL, USA", "St. Louis, MO 63101"):
            loc = geocoding.resolve(text)
            self.assertEqual(loc.source, "gazetteer", text)
        self.assertAlmostEqual(geocoding.resolve("Denver, CO").lat, 39.76, delta=0.1)

    def test_places_lookup(self):
        self.assertIsNotNone(places.lookup("Big Cabin", "OK"))
        self.assertIsNone(places.lookup("Calgary", "AB"))


class NominatimFallbackTests(SimpleTestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()

    def _mock(self, hits):
        from unittest import mock

        resp = mock.Mock(status_code=200)
        resp.json.return_value = hits
        resp.raise_for_status.return_value = None
        fake_session = mock.Mock(get=mock.Mock(return_value=resp))
        return mock.patch("routing.services.geocoding.session", return_value=fake_session)

    def test_foreign_best_match_is_rejected(self):
        hits = [{"lat": "51.5", "lon": "-0.12", "display_name": "London, England, United Kingdom",
                 "address": {"country_code": "gb"}}]
        with self._mock(hits), self.assertRaises(LocationOutsideUSA):
            geocoding.resolve("London")

    def test_us_best_match_is_accepted(self):
        hits = [{"lat": "40.758", "lon": "-73.9855", "display_name": "Times Square, New York, United States",
                 "address": {"country_code": "us"}}]
        with self._mock(hits):
            loc = geocoding.resolve("Times Square")
        self.assertEqual(loc.source, "nominatim")
        self.assertAlmostEqual(loc.lat, 40.758)
