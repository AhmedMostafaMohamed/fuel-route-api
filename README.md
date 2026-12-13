# Fuel Route API

Takes a start and finish location in the USA and returns the route, the cheapest places to fuel up (500 mi range, 10 mpg) and the total fuel cost.

![map](docs/map.png)

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py import_fuel_stations
python manage.py runserver
```

## Usage

```
GET /api/v1/trip/?start=Chicago, IL&finish=Denver, CO
```

Locations can be `City, ST`, `lat,lon` or a place name.

Optional params: `start_fuel` (0-1, default 0), `stop_penalty` (default 10), `corridor_miles` (default 10).

The response has a `map_url` that opens the route on a map.

A Bruno collection is in `bruno/` (open the folder in Bruno and pick the `local` environment).

## Notes

- Routing uses the free OSRM API, one call per route. Results are cached.
- The fuel CSV has no coordinates, so stations are placed at their city's location using US Census data, loaded once at import.
- Fuel stops are picked to minimize fuel cost plus a small penalty per stop, so it doesn't stop every few miles to save a cent.

## Tests

```bash
python manage.py test routing
```
