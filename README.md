# Spotter Fuel Route Optimizer

A Django REST API for planning driving routes across the United States and identifying cost-effective refueling stops based on vehicle range, fuel consumption, and fuel station prices.

The application combines geospatial queries, greedy fuel optimization, and multi-layer Redis caching to deliver efficient route planning with minimal external routing API usage. A browser-based interface visualizes the driving route, recommended stops, fuel consumption, and estimated refueling costs.

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white) ![Django](https://img.shields.io/badge/Django-REST%20API-092E20?logo=django) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white) ![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white) ![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

## Highlights

- Route planning between US locations with driving distance, duration, and GeoJSON geometry.
- Cost-effective fuel stop selection under a 500-mile maximum vehicle range and 10 MPG fuel efficiency.
- PostGIS spatial filtering and geographic positioning of fuel stations along a route.
- Resumable CSV import with station deduplication, geocoding, and provider quota handling.
- Multi-layer Redis caching, batched cache operations, lazy HTTP client initialization, and distributed locking for candidate cache misses.
- Structured API errors, request validation, configurable throttling, health checks, and OpenAPI documentation.
- Docker Compose deployment with Gunicorn, PostgreSQL/PostGIS, Redis, and WhiteNoise static file serving.
- Interactive Leaflet map with route visualization and refueling recommendations.

## Performance

The backend was optimized incrementally using measured execution times and Locust load tests.

| Metric | Initial benchmark | Optimized benchmark | Reduction |
| --- | ---: | ---: | ---: |
| Average backend execution | 617.49 ms | 44.61 ms | 92.78% |
| HTTP P50 latency | 96 ms | 44 ms | 54.17% |
| HTTP P95 latency | 920 ms | 93 ms | 89.89% |
| HTTP P99 latency | 2,500 ms | 120 ms | 95.20% |

### Latest benchmark results

| Metric | Result |
| --- | ---: |
| Average end-to-end HTTP response (sequential) | 78.15 ms |
| Minimum backend execution (sequential) | 25.55 ms |
| Maximum backend execution (sequential) | 195.44 ms |
| Sequential measured requests (excluding warm-up) | 20 |
| External provider calls across 21 cached requests | 0 |
| Latest Locust sample size | 592 requests |
| Latest Locust P95 | 93 ms |
| Latest Locust P99 | 120 ms |

The average backend execution time improved approximately **13.84x** relative to the initial benchmark.

### Optimization progression

| Optimization stage | Average backend execution |
| --- | ---: |
| Initial implementation | 617.49 ms |
| Station-position caching | 113.17 ms |
| Batched Redis operations | 90.43 ms |
| Lazy HTTP client initialization | 80.18 ms |
| Candidate caching and subsequent improvements | 44.61 ms |

> Benchmark scope: local Docker environment, repeated New York–Chicago route, warm routing caches. Sequential timings and HTTP load-test percentiles are separate measurements. Earlier and later tests used different configurations, so reductions are indicative rather than controlled comparisons. The latest percentile output does not independently establish the failure rate. Cold-cache performance and production capacity are not established by these benchmarks.

## Architecture

```mermaid
flowchart TD
    U[Browser / Postman] --> W[Gunicorn / Django REST Framework]
    W --> P[RoutePlanner]
    P --> G[GeocodingService]
    P --> R[RoutingService]
    G --> H[ORSClient]
    R --> H
    H --> E[External geocoding and routing provider]
    G --> C[(Redis)]
    R --> C
    P --> C
    P --> S[FuelStationRepository]
    S --> D[(PostgreSQL / PostGIS)]
    P --> T[RouteGeometry]
    T --> C
    P --> F[FuelOptimizer]
    F --> P
    P --> W
```

### Component responsibilities

| Component | Responsibility |
| --- | --- |
| `routing/views.py` | HTTP endpoints, request validation, error mapping, and API documentation |
| `routing/serializer.py` | Request and response contracts |
| `routing/services/planner.py` | Route orchestration, candidate caching, and optimization |
| `routing/services/client.py` | Lazy HTTP client, request counting, timeout and provider error handling |
| `routing/services/geocoder.py` | Address normalization, concurrent geocoding, and caching |
| `routing/services/router.py` | Driving route retrieval and caching |
| `routing/services/geometry.py` | Spatial positioning and batched station-position caching |
| `fuel/repositories.py` | Spatial queries and indexed station retrieval |
| `fuel/optimizer.py` | Fuel stop selection and purchase quantity calculation |
| `fuel/models.py` | Fuel station data and geographic storage |

### Technology stack

Python 3.13, Django, Django REST Framework, GeoDjango, PostgreSQL 17, PostGIS 3.5, Redis 7, django-redis, HTTPX, pyproj, GDAL, Gunicorn, WhiteNoise, Docker Compose, drf-spectacular, Leaflet, OpenStreetMap, and Locust.

## Project structure

```text
.
├── config/
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── routing/
│   ├── services/
│   │   ├── client.py
│   │   ├── geocoder.py
│   │   ├── router.py
│   │   ├── geometry.py
│   │   └── planner.py
│   ├── exceptions.py
│   ├── serializer.py
│   ├── urls.py
│   └── views.py
├── fuel/
│   ├── management/commands/import_fuel_stations.py
│   ├── models.py
│   ├── repositories.py
│   └── optimizer.py
├── data/
├── templates/index.html
├── static/
│   ├── css/styles.css
│   └── js/map.js
├── tests/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── locustfile.py
└── manage.py
```

## Getting started

### Prerequisites

- Docker and Docker Compose
- A valid API key with access to the configured geocoding and routing services
- The supplied fuel price CSV dataset

### 1. Clone the repository

```bash
git clone https://github.com/yefryortiz210-create/spotter-fuel-route-optimizer.git
cd spotter-fuel-route-optimizer
```

### 2. Configure environment variables

Create a `.env` file in the project root. The following is a local development example; replace all placeholder secrets.

```dotenv
DJANGO_SECRET_KEY=replace-with-a-generated-secret
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_HTTPS_ENABLED=False
DJANGO_LOG_LEVEL=INFO

POSTGRES_DB=spotter
POSTGRES_USER=spotter
POSTGRES_PASSWORD=replace-with-a-local-password
POSTGRES_HOST=db
POSTGRES_PORT=5432
REDIS_URL=redis://redis:6379/0

ORS_API_KEY=replace-with-your-api-key
ORS_BASE_URL=https://api.heigit.org
ROUTING_TIMEOUT_SECONDS=10
ROUTE_CANDIDATE_CACHE_TTL=3600
API_ANON_RATE=120/min
API_USER_RATE=300/min
```

The provider URL must match the endpoints and credentials supported by your account. Keep `.env` outside version control. HTTPS and security settings must be adapted to the deployment environment.

### 3. Build and initialize the application

```bash
docker compose build web
docker compose up -d db redis
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py collectstatic --noinput
docker compose up -d web
```

These commands assume the current Compose development bind mount (`.:/app`), which makes collected static files available to the web container. An immutable production image should collect static files during its build or deployment process.

### 4. Import fuel station data

Place the supplied CSV at `data/fuel-prices-for-be-assessment.csv`, then run:

```bash
docker compose exec web python manage.py import_fuel_stations data/fuel-prices-for-be-assessment.csv
```

The importer reads the CSV, validates US state abbreviations and prices, deduplicates station IDs, resolves addresses to geographic coordinates, and stores stations in PostGIS. Existing records can serve as checkpoints when an import is interrupted.

For a smaller initial import:

```bash
docker compose exec web python manage.py import_fuel_stations data/fuel-prices-for-be-assessment.csv --limit 100
```

To inspect supported import options:

```bash
docker compose exec web python manage.py import_fuel_stations --help
```

Initial geocoding is an offline data preparation step and may require substantial provider quota. A partial import does not guarantee nationwide station coverage or a feasible fuel plan for every route.

### 5. Open the application

| Service | URL |
| --- | --- |
| Web interface | http://localhost:8000/ |
| Swagger UI | http://localhost:8000/api/docs/ |
| ReDoc | http://localhost:8000/api/redoc/ |
| OpenAPI schema | http://localhost:8000/api/schema/ |
| Health check | http://localhost:8000/api/v1/health/ |

## API reference

Base URL: `http://localhost:8000/api/v1`

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/health/` | Check database and cache availability |
| GET | `/geocode/?address=Chicago,IL` | Resolve a US address |
| POST | `/routes/` | Calculate a driving route |
| POST | `/routes/optimize/` | Calculate a route and refueling plan |
| GET | `/fuel-stations/?state=TX&page=1&page_size=10` | List fuel stations sorted by price |

### Optimize a route

```http
POST /api/v1/routes/optimize/
Content-Type: application/json
```

```json
{
  "start": "New York, NY",
  "finish": "Chicago, IL",
  "mpg": 10,
  "max_range_miles": 500,
  "initial_fuel_gallons": 50,
  "corridor_miles": 2
}
```

| Field | Default | Description |
| --- | ---: | --- |
| `start` | Required | US starting location |
| `finish` | Required | US destination |
| `mpg` | 10 | Fixed fuel efficiency in miles per gallon |
| `max_range_miles` | 500 | Fixed maximum vehicle range |
| `initial_fuel_gallons` | 50 | Starting fuel, between 0 and 50 gallons |
| `corridor_miles` | 2 | Station search corridor, between 0.1 and 10 miles |

Example using PowerShell:

```powershell
$body = @{
    start = "New York, NY"
    finish = "Chicago, IL"
    initial_fuel_gallons = 50
} | ConvertTo-Json

$result = Invoke-RestMethod `
    -Uri "http://localhost:8000/api/v1/routes/optimize/" `
    -Method Post `
    -ContentType "application/json" `
    -Body $body

$result.fuel_plan
$result.metadata
```

### Response contract

The optimization response includes:

| Field | Description |
| --- | --- |
| `start`, `finish` | Resolved labels and coordinates |
| `distance_miles`, `duration_hours` | Estimated driving distance and time |
| `distance_meters`, `duration_seconds` | Provider distance and duration |
| `route_geometry` | GeoJSON driving route |
| `vehicle` | Vehicle range, efficiency, tank capacity, and initial fuel |
| `fuel_plan` | Selected stops, purchase quantities, estimated costs, and remaining fuel |
| `optimization` | Candidate count, strategy, corridor and detour assumptions |
| `metadata` | External API call count and backend execution time in milliseconds |

See Swagger UI for the complete schema and request examples. Coordinates use GeoJSON order: longitude, latitude.

### Error handling

| HTTP status | Meaning |
| --- | --- |
| 400 | Invalid request parameters |
| 404 | Address or route not found |
| 422 | No feasible refueling plan with available stations |
| 429 | Application rate limit exceeded |
| 502 | Routing provider or processing failure |
| 503 | Provider configuration, quota, or service availability issue |
| 504 | External provider timeout |

Domain errors use a structured `error.code` and `error.message` response. Standard DRF validation and throttling errors may use their native response format.

## Fuel optimization strategy

The optimizer works on a fixed driving route rather than searching all possible roads.

1. Resolve starting and destination locations and obtain the driving route.
2. Retrieve candidate fuel stations within the configured route corridor using PostGIS.
3. Estimate each station's position along the route and distance from it.
4. Sort candidates by route position and consider reachable fuel prices.
5. If a cheaper station is reachable within tank capacity, purchase only the additional fuel required to reach it. Otherwise, purchase enough fuel to reach the destination or fill the tank, whichever requires less fuel.
6. Verify that each required leg is reachable and return the selected stops and purchase costs.

Vehicle assumptions:

- Maximum driving range: **500 miles**.
- Fuel efficiency: **10 MPG**.
- Tank capacity: **50 gallons**.
- The vehicle starts with 50 gallons unless otherwise specified.

The reported refueling cost is the cost of fuel purchased during the journey; it does not include the acquisition cost of fuel already in the tank. The strategy is cost-oriented under the fixed-route model and does not establish global real-world optimality when station detours and other operating costs are considered.

## Caching and external API efficiency

| Cache layer | Lifetime | Purpose |
| --- | --- | --- |
| Geocoding | 7 days | Reuse resolved addresses |
| Driving routes | 24 hours | Reuse driving geometry and distance |
| Station positions | 24 hours | Reuse geographic calculations keyed by route and coordinates |
| Route candidates | Configurable; 1 hour in the example | Avoid repeated spatial queries and geometry initialization |
| Browser last result | 5 minutes | Avoid redundant submissions with identical inputs |

Candidate cache hits retrieve current station records and stored prices by indexed ID. Batch Redis operations reduce cache round trips. Lazy HTTP initialization avoids constructing a provider client when no external call is needed. Distributed locking reduces duplicate work on ordinary candidate cache misses.

### External call budget

| Scenario | Expected external requests |
| --- | ---: |
| Fully cached geocoding and route | 0 |
| Cached addresses, uncached driving route | 1 |
| One uncached address, uncached driving route | 2 |
| Fully uncached route with distinct addresses | 3 |

The ordinary successful cold-cache path is designed to require at most two geocoding requests and one directions request. No per-station routing requests are required during online optimization. Offline CSV geocoding and browser map tile requests are separate from this budget. The zero-call warm-cache scenario was verified across 21 consecutive requests; the live cold-cache scenario still requires verification with available provider quota.

## Testing

Run the automated test suite:

```bash
docker compose exec web python manage.py test tests -v 2
```

Run configuration, migration, and API schema checks:

```bash
docker compose exec web python manage.py check
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py spectacular --file schema.yaml --validate
```

The suite covers routing, geocoding, geographic calculations, fuel optimization, API validation, and provider error handling. A previous regression run passed 78 tests; rerun the current suite after all changes to establish the final test count and status.

### Load testing

Install Locust in a local Python environment if needed:

```bash
python -m pip install locust
```

Run the existing load-test scenario:

```bash
python -m locust -f locustfile.py --headless --host=http://127.0.0.1:8000 -u 10 -r 2 -t 120s
```

Or start the interactive dashboard:

```bash
python -m locust -f locustfile.py --host=http://127.0.0.1:8000 --web-host=127.0.0.1 --web-port=8090
```

Open http://127.0.0.1:8090/. Warm the test route before measuring cached performance. For isolated local capacity testing, temporarily increase the application throttle if necessary, then restore normal limits. Do not clear routing caches or consume external quota unnecessarily during load testing.

## Assumptions and limitations

- Fuel prices come from the supplied dataset, not live retail price feeds. Where duplicate prices lack timestamps, the importer retains the lowest valid price under its deduplication policy.
- Stations are geocoded from address data. Geographic accuracy and coverage depend on provider results; a previously observed mismatched station coordinate requires final verification and correction before relying on the recommendations.
- The optimizer estimates station positions along a fixed route. Actual station access roads, driving detours, and their fuel costs are not included.
- Routes may be infeasible if the imported station dataset lacks reachable stations.
- Candidate cache membership can temporarily omit newly imported or newly eligible stations until expiration. Existing cached records are checked for removal or coordinate changes, but immediate dataset-wide invalidation and lock-expiration behavior warrant additional verification.
- Provider quotas can prevent uncached geocoding and routing. Cached requests can continue when the required data remains available.
- Local warm-cache benchmarks do not establish cold-cache performance, nationwide data completeness, or production-scale capacity.
- The Compose configuration is intended for local demonstration. Public deployment requires appropriate HTTPS termination, secret management, monitoring, operational rate limits, and deployment-specific hardening.

## Design decisions

The project separates HTTP transport, orchestration, geographic calculations, database access, and fuel optimization so each concern can be tested and evolved independently. PostGIS performs spatial filtering close to the data; Redis reduces repeated work; and the optimizer operates on a compact set of candidate stations. Gunicorn provides a multithreaded WSGI runtime without coupling business logic to the deployment model.

The emphasis is on measurable performance, explicit assumptions, and maintainable code rather than unnecessary infrastructure complexity.

## Demonstration

A short Loom walkthrough will demonstrate the API using Postman, the interactive map, the service architecture, and the measured caching and performance results. Add the recording link here after recording and verifying it.

---

Built as a backend engineering assessment with an emphasis on correctness, performance, reliability, and practical product design.
