import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from routing.services.names import normalize_name  # noqa: E402
from routing.services.places import US_STATES  # noqa: E402

DATA = ROOT / "data"


def known() -> set[tuple[str, str]]:
    keys = set()
    for name in ("us_places.csv", "place_overrides.csv"):
        path = DATA / name
        if path.exists():
            keys |= {(r["state"], r["name"]) for r in csv.DictReader(path.open())}
    return keys


def matches(keys, state, n):
    return any((state, v) in keys for v in (n, n.removesuffix("CITY"), n + "CITY"))


def main() -> None:
    keys = known()
    missing = {}
    with (DATA / "fuel_prices.csv").open(newline="") as fh:
        for r in csv.DictReader(fh):
            state, city = r["State"].strip(), r["City"].strip()
            n = normalize_name(city)
            if state in US_STATES and not matches(keys, state, n):
                missing[(state, n)] = city
    print(f"{len(missing)} towns to geocode")

    out = DATA / "place_overrides.csv"
    new_file = not out.exists()
    with out.open("a", newline="") as fh:
        w = csv.writer(fh)
        if new_file:
            w.writerow(["state", "name", "lat", "lon"])
        for (state, n), city in sorted(missing.items()):
            q = urllib.parse.urlencode({
                "city": city, "state": state, "country": "USA", "format": "json", "limit": 1,
            })
            req = urllib.request.Request(
                f"https://nominatim.openstreetmap.org/search?{q}",
                headers={"User-Agent": "fuel-route-api-data-build/1.0"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                hits = json.load(resp)
            if hits:
                w.writerow([state, n, f"{float(hits[0]['lat']):.5f}", f"{float(hits[0]['lon']):.5f}"])
                print("ok  ", state, city)
            else:
                print("MISS", state, city)
            time.sleep(1.1)


if __name__ == "__main__":
    main()
