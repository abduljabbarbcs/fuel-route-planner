# Fuel Route Planner

A Django REST API that takes a start and finish location in the USA and returns:

- the driving route (as GeoJSON, plus a ready-made interactive map),
- the most cost-effective places to refuel along it, given a 500-mile range,
- the total money spent on fuel at 10 miles per gallon.

Built with Django 6.1 and Django REST framework. Fuel prices come from the supplied
`data/fuel-prices-for-be-assessment.csv`.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate   # Python 3.12+
pip install -r requirements/dev.txt
python manage.py migrate
python manage.py import_fuel_stations                 # loads the CSV (about 1 second)
python manage.py runserver
```

Then open or call:

```
GET http://127.0.0.1:8000/api/v1/route-plan/?start=New York, NY&finish=Los Angeles, CA
GET http://127.0.0.1:8000/api/v1/route-plan/map/?start=New York, NY&finish=Los Angeles, CA
```

## API

### `GET /api/v1/route-plan/`

| Parameter | Required | Accepted forms |
|-----------|----------|----------------|
| `start`   | yes      | `City, ST` (`Chicago, IL`, `Chicago, Illinois`), `lat,lon` (`41.88,-87.63`), or a free-form US address |
| `finish`  | yes      | same as `start` |

Response (abridged):

```json
{
  "start":  {"query": "Chicago, IL", "name": "Chicago, IL", "latitude": 41.83755, "longitude": -87.6818},
  "finish": {"query": "Miami, FL", "name": "Miami, FL", "latitude": 25.78398, "longitude": -80.21017},
  "distance_miles": 1344.4,
  "duration_hours": 25.35,
  "total_fuel_cost": "240.41",
  "total_gallons_purchased": "84.44",
  "vehicle": {"range_miles": 500.0, "miles_per_gallon": 10.0, "tank_gallons": 50.0, "initial_tank_fraction": 1.0},
  "fuel_stops": [
    {
      "order": 1, "opis_id": 123, "name": "Thorntons #155", "address": "...",
      "city": "Louisville", "state": "KY", "latitude": 38.2, "longitude": -85.7,
      "route_latitude": 38.21, "route_longitude": -85.74,
      "price_per_gallon": "2.906", "mile_marker": 296.0, "detour_miles": 0.6,
      "gallons": "6.60", "cost": "19.18"
    }
  ],
  "map_url": "http://127.0.0.1:8000/api/v1/route-plan/map/?start=Chicago%2C+IL&finish=Miami%2C+FL",
  "route": {"type": "FeatureCollection", "features": ["route LineString", "start", "fuel stops", "finish"]}
}
```

`route` is standard GeoJSON, so it can be dropped straight onto any map
(for example https://geojson.io). `map_url` renders the same plan on a Leaflet map.

Errors always have the same shape:

```json
{"error": {"code": "location_not_found", "message": "Could not find the location 'Gotham'. ..."}}
```

| Status | Code | When |
|--------|------|------|
| 400 | `invalid_request`, `invalid_location` | missing/blank parameter, impossible coordinates |
| 404 | `location_not_found` | the location could not be resolved |
| 422 | `location_outside_usa`, `route_not_found`, `no_feasible_fuel_plan` | valid input, no plan possible |
| 502 | `upstream_unavailable` | the routing or geocoding service failed |

## How it works

1. **Resolve the endpoints, offline when possible.** `City, ST` is looked up in a bundled
   gazetteer (`data/us_places.csv`, about 40,000 US places) and `lat,lon` is used as-is, so
   neither costs an API call. Only a free-form address falls back to Nominatim
   (one call per such location).
2. **Fetch the route: one call.** A single request to the free
   [OSRM](https://project-osrm.org) API returns distance, duration and full geometry.
3. **Find stations along the route.** The fuel stations live in an in-memory grid index.
   The route is sampled every mile and stations within 5 miles are collected, each tagged
   with its mile marker along the route.
4. **Choose where to buy.** An exact, linear-time solution to the classic "gas station
   problem" picks the minimum-cost purchases (`apps/routing/services/optimizer.py`).
   The result is the strict minimum cost. Because that can include very small top-ups
   that save only a few cents, an optional setting (`MIN_SAVING_PER_STOP_USD`, off by
   default) skips any stop that saves less than the given amount.
5. **Cache.** Plans are cached per start/finish pair, so a repeated request makes no
   external call at all.

External calls per request: **1** for `City, ST` or coordinate inputs, at most **3** when
both endpoints are free-form addresses, **0** on a cache hit. The server's own work for a
2,800-mile coast-to-coast route is about 60 ms; the rest is the routing API's response time.

## Assumptions

- **The vehicle sets off with a full tank** and may arrive empty, so the total cost is the
  fuel bought on the way. A trip under 500 miles therefore needs no stop and costs $0.00.
  `INITIAL_TANK_FRACTION` changes the starting level.
- **Stations are located by city.** The CSV has no coordinates and its addresses are
  highway exits, which geocoders handle poorly, so each station is placed at its city's
  centre. "On the route" means within `MAX_STATION_DETOUR_MILES` (5) of it, and the short
  detour to the pump is not added to the trip distance. On the map each stop is drawn at
  the point where the route passes closest to it (`route_latitude`/`route_longitude`),
  since truck stops sit at highway exits; `latitude`/`longitude` remain the city centre.
  A dashed `station_link` line joins the two. It is a straight connector, not a road
  route: routing to a city-level position would add API calls and still not reach the pump.
- **Duplicate rows.** The CSV repeats some station ids with different prices; the cheapest
  row per id is kept. Rows for Canadian provinces are skipped.

## Configuration

Nothing is hardcoded: every value above, plus the service URLs, routing profile, timeouts,
cache lifetime, map tiles and security options, is read from an environment variable.
[`.env.example`](.env.example) lists all of them with their defaults. For local overrides
copy it to `.env`; real environment variables take precedence over the file.

```bash
cp .env.example .env      # optional: the app runs with no configuration at all
```

## Project layout

```
config/                 settings, root URLs, WSGI/ASGI
apps/core/              geometry helpers, gazetteer, domain exceptions
apps/stations/          FuelStation model, CSV importer + command, spatial index
apps/routing/services/  geocoding, routing provider, corridor search, optimizer, planner
apps/routing/api/       views, input serializer, response presenter, error handler
data/                   fuel prices CSV and the offline gazetteer
scripts/                one-off script that built the gazetteer
```

The service layer has no HTTP or framework knowledge: views validate input and call
`get_route_plan`, and domain errors are mapped to HTTP statuses in one place. The routing
and geocoding providers sit behind small protocols, so swapping OSRM for another service
is a single new class.

## Production notes

Local development needs no configuration. With `DJANGO_DEBUG=false` the app refuses to
start without `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS`, and turns on HTTPS redirect
and HSTS. `python manage.py check --deploy` passes cleanly in that mode.

- **Content Security Policy** uses Django's built-in CSP support (new in Django 6.0):
  everything is denied by default, the map page's inline script and style carry a
  per-response nonce, and Leaflet is pinned with subresource-integrity hashes.
- **Cache** is per-process memory by default; set `REDIS_URL` to share it between workers.
- **Data integrity**: price and coordinate ranges are enforced by database constraints,
  and the importer validates the whole file before replacing any data.
- **Deprecations**: the test suite treats every warning as an error, so a Django upgrade
  that deprecates something used here fails the tests immediately.

## Tests

```bash
pytest          # 227 tests, about a second, no network access needed
ruff check . && ruff format --check .
```

Tests were written before the code they cover. External HTTP is stubbed with `responses`;
the optimizer is additionally checked against an independent textbook implementation on
randomised routes.

## Data sources

- Routing: OSRM public demo server (OpenStreetMap data, ODbL). For production use,
  point `OSRM_BASE_URL` at a self-hosted instance; the demo server has no uptime guarantee.
- Geocoding fallback: OpenStreetMap Nominatim.
- Gazetteer: US Census Bureau Gazetteer files (public domain) supplemented with
  GeoNames postal data (CC BY 4.0).
