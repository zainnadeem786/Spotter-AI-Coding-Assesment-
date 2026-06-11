# USA Fuel Route Optimizer

A Django REST API that calculates a driving route between two USA locations,
recommends cost-effective fuel stops from the supplied assessment dataset, and
estimates total fuel usage and cost.

## Tech Stack

- Python 3.13
- Django 6.0.6
- Django REST Framework 3.17.1
- SQLite
- OpenRouteService for endpoint geocoding and driving directions
- `geonamescache` for offline city-centroid station coordinates
- `python-dotenv` for local environment configuration

## Project Structure

```text
config/                 Django settings and root URLs
routing/
  management/commands/  Fuel import command
  migrations/           Database migrations
  services/             Routing, geocoding, import, geometry, and optimization
  tests/                Core unit and API validation tests
data/
  fuel-prices-for-be-assessment.csv
manage.py
requirements.txt
.env.example
```

## Setup

The commands below assume the repository root as the current directory.

### Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

### macOS/Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Create a free OpenRouteService API key at
[openrouteservice.org](https://openrouteservice.org/) and set it in `.env`:

```dotenv
ORS_API_KEY=your_real_api_key
```

Never commit the `.env` file.

The default ORS reliability settings are:

```dotenv
ORS_TIMEOUT_SECONDS=30
ORS_MAX_RETRIES=2
ORS_RETRY_BACKOFF_SECONDS=0.5
```

Each directions attempt has a 30-second timeout. A timed-out connection,
connection failure, HTTP 429, or transient HTTP 5xx response is retried up to
two times with a short exponential backoff. Other client errors are returned
immediately.

## Database and Fuel Import

Apply migrations:

```powershell
python manage.py migrate
```

Import the supplied CSV into SQLite:

```powershell
python manage.py import_fuel_stations
```

The command is idempotent. A stable composite key collapses exact duplicate
station rows, and running the command again updates matching stations instead
of creating duplicates. A custom CSV path can be supplied with `--path`:

```powershell
python manage.py import_fuel_stations --path data/another-file.csv
```

To load prices without city-centroid enrichment:

```powershell
python manage.py import_fuel_stations --skip-geocoding
```

## Run the API

```powershell
python manage.py runserver
```

The endpoint is then available at:

```text
POST http://127.0.0.1:8000/api/route/optimize/
```

## API Request

```json
{
  "start": "New York, NY",
  "finish": "Chicago, IL"
}
```

Both values are required, must be different, and should identify locations in
the USA.

## Sample Response

Values below are illustrative because live route distance and fuel choices
depend on OpenRouteService and the imported price snapshot.

```json
{
  "start": "New York, NY",
  "finish": "Chicago, IL",
  "total_distance_miles": 790.42,
  "estimated_duration_minutes": 720.5,
  "vehicle_range_miles": 500.0,
  "fuel_efficiency_mpg": 10.0,
  "total_fuel_required_gallons": 79.04,
  "total_fuel_cost": 255.18,
  "route": {
    "geometry": [
      [-74.006, 40.7128],
      [-87.6298, 41.8781]
    ],
    "map_url": "https://www.openstreetmap.org/directions?...",
    "provider": "openrouteservice"
  },
  "fuel_stops": [
    {
      "station_id": "123",
      "name": "EXAMPLE TRAVEL CENTER",
      "address": "I-80, EXIT 1",
      "city": "Example",
      "state": "PA",
      "price_per_gallon": 3.199,
      "distance_from_start_miles": 35.2,
      "distance_from_route_miles": 2.1,
      "gallons": 50.0,
      "cost": 159.95
    }
  ],
  "metadata": {
    "route_api_calls": 1,
    "geocoded_station_candidates": 120,
    "station_coordinate_method": "cached city centroid"
  },
  "assumptions": [
    "Fuel is estimated in driving segments no longer than 500 miles at 10 MPG."
  ]
}
```

Errors use a consistent shape:

```json
{
  "error": {
    "code": "external_provider_error",
    "detail": "OpenRouteService directions timed out after 3 attempts with a 30-second timeout. Please try the request again shortly."
  }
}
```

Provider/configuration failures return HTTP 503. Locations that cannot be
resolved return HTTP 422. Request validation failures return HTTP 400.

## Optimization Algorithm

1. Geocode the request's start and finish in the USA.
2. Request one complete driving route from OpenRouteService.
3. Load coordinate-enriched fuel stations from SQLite within the route's
   bounding area.
4. Project each candidate station onto the route geometry to estimate its
   route progress and off-route distance.
5. Split the trip into segments of at most 500 miles.
6. For the first segment, prefer a low-cost practical station near the origin.
   For later segments, prefer a station shortly before the next 500-mile range
   limit.
7. Rank practical candidates using fuel price, estimated detour fuel cost, and
   proximity to the desired refueling point.
8. Calculate segment gallons at 10 MPG and sum the segment costs.

This is a deterministic, explainable heuristic. It avoids a large route graph
or repeated directions calls while respecting the vehicle range.

The ORS directions request asks only for the route summary and geometry needed
by the optimizer. Turn-by-turn instructions and elevation are disabled, and
ORS geometry simplification is enabled to reduce response size and processing
time for long routes.

## Geocoding Strategy

The supplied CSV has no latitude/longitude columns.

- During import, each unique `City, State` is matched against the bundled
  GeoNames city dataset.
- Matches are stored in `GeocodeCache` and copied to station rows, so the same
  location is not repeatedly resolved.
- User-entered endpoints are geocoded through OpenRouteService and persisted in
  the same cache.
- Unmatched station rows remain in the database for average-price fallback but
  are excluded from route proximity calculations.
- No request attempts to geocode all 8,000+ stations.

This keeps setup and response time practical for a take-home project. A
production system should import authoritative station coordinates or run a
rate-limited background job to enrich unresolved locations.

## External Calls and Caching

On the first request for a new location pair:

- Up to two ORS geocoding calls are made, one per uncached endpoint.
- Exactly one logical ORS directions operation is made.
- That same request may be attempted up to three times only when a timeout,
  connection error, rate limit, or transient server error occurs. No alternate
  routes or station-by-station directions calls are made.

Endpoint geocodes are persisted in SQLite. Complete optimization responses are
cached in Django's in-process cache for 15 minutes. Repeating the same pair
within that window makes no external call in the same application process.

## Assumptions and Limitations

- The vehicle range is 500 miles and efficiency is 10 MPG.
- Fuel cost is estimated per route segment; it does not simulate partial tank
  inventory or changing fuel load.
- The vehicle is assumed able to reach the first near-origin recommendation.
- City centroids are approximate and do not represent exact station entrances.
- Off-route distance is geometric, not a separately routed driving detour.
- Detour miles affect ranking but are not added to the primary route distance
  or reported fuel requirement.
- Fuel prices are treated as the supplied dataset snapshot.
- If a segment has no coordinate-enriched candidate, its cost uses the
  database-wide average price and the response states that fallback.
- SQLite and in-process caching are suitable for the assessment, not a
  horizontally scaled production deployment.

## Tests

Run the complete test suite:

```powershell
python manage.py test -v 2
```

Coverage includes:

- Assessment CSV field mapping and price normalization
- Fuel gallons and cost calculation
- Multi-segment station selection
- Short-trip station pricing
- Request validation
- API view/service integration

## Postman Demo

1. Run migrations and `python manage.py import_fuel_stations`.
2. Put a valid `ORS_API_KEY` in `.env`.
3. Start Django with `python manage.py runserver`.
4. In Postman, create a `POST` request to
   `http://127.0.0.1:8000/api/route/optimize/`.
5. Set `Content-Type: application/json`.
6. Send:

```json
{
  "start": "New York, NY",
  "finish": "Chicago, IL"
}
```
