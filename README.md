# RideCompare – Smart Ride Fare Comparator

**KVS / RSBVP Science Exhibition Software & Mathematical Modelling Project**

RideCompare is a full-stack mobility modelling application built with Python 3.12, Flask, SQLite, Leaflet.js, and Chart.js. It compares estimated fares across Uber-inspired, Ola-inspired, and Rapido-inspired pricing models for Bike, Auto, and Cab categories using geographical road routes and transparent mathematical equations.

> **Data Policy Notice:** All provider fares shown by RideCompare are model-based estimates calculated from configurable pricing parameters. RideCompare does not scrape private mobile applications or claim simulated prices are real-time commercial quotations.

---

## Current Progress: Milestone 10 Implemented (Offline Exhibition Demo Mode & Deployment Configuration)

### Implemented in Milestone 1
- Modular project layout separating Flask factory, web routes, REST API routes, and packages for services, fare/recommendation/simulation engines, and SQLite persistence.
- Environment-based configuration (`ridecompare/config.py`, `.env.example`) keeping server API keys and provider settings strictly server-side.
- Working REST endpoints:
  - `GET /api/health` – service health, version, and milestone readiness flags.
  - `GET /api/config` – safe public provider/vehicle configuration and data policy notice.
- Responsive light-theme mobility dashboard skeleton (`base.html`, `index.html`, `analytics.html`, `history.html`, `research.html`, `about.html`, `styles.css`, `app.js`).

### Implemented in Milestone 2 & Milestone 3 (Google Maps Platform)
- **Server-side Location Search (`ridecompare/services/location_service.py`):**
  - Integrates **Places API (New)** (`places:searchText`, `places:autocomplete`, and `places/{place_id}` Place Details) with `GOOGLE_MAPS_SERVER_KEY` kept strictly on the backend, WGS84 coordinate validation (`ridecompare/services/geo_validation.py`), and bounded TTL caching (`ridecompare/services/cache.py`). Also retains configurable Nominatim fallback.
  - `GET /api/locations/search?q=...`, `GET /api/locations/autocomplete?q=...`, and `GET /api/locations/details?place_id=...`.
- **Server-side Road Routing & Similarity Filtering (`ridecompare/services/routing_service.py`, `ridecompare/services/route_similarity.py`):**
  - Integrates **Google Routes API** (`directions/v2:computeRoutes` with `computeAlternativeRoutes: true` and `GEO_JSON_LINESTRING`) converting metres to kilometres and duration seconds to minutes, validating GeoJSON `LineString` geometry, and filtering near-duplicate alternatives via bidirectional arc-length geometric overlap (`40 m` tolerance, `90%` threshold) without straight-line fallbacks.
  - `POST /api/routes` validating JSON coordinates and returning route distance, duration, summary, geometry, and distinct clickable alternatives.
- **Trip Planner & Google Maps JavaScript API (`index.html`, `app.js`, `styles.css`):**
  - Debounced autocomplete dropdowns with keyboard navigation, place coordinate resolution, swap-and-recalculate support, loading/error states, **Google Maps JavaScript API** dynamic library rendering (`google.maps.importLibrary`) with Leaflet fallback, auto-fitted bounds, and interactive alternative route selection via both route chips and clickable map polylines.

### Implemented in Milestone 4 (Mathematical Fare Calculation Engine)
> **Disclaimer:** All fares calculated by RideCompare are mathematical estimates based on configurable model assumptions. Actual provider fares may differ. RideCompare does not scrape provider applications or represent these values as live commercial quotations.

- **Centralized Pricing Assumptions (`ridecompare/pricing_config.py`):**
  Stores illustrative `Decimal` coefficients in INR for all **9 provider-category combinations** (`Uber-inspired`, `Ola-inspired`, `Rapido-inspired` × `Bike`, `Auto`, `Cab`):

  | Provider Model | Vehicle | Base (INR) | Per km (INR) | Per min (INR) | Minimum (INR) | Additional Fixed (INR) |
  |---|---|---:|---:|---:|---:|---:|
  | Uber-inspired | Bike | 15.00 | 5.00 | 1.00 | 25.00 | 0.00 |
  | Uber-inspired | Auto | 25.00 | 9.00 | 1.50 | 35.00 | 0.00 |
  | Uber-inspired | Cab | 50.00 | 12.00 | 2.00 | 75.00 | 0.00 |
  | Ola-inspired | Bike | 12.00 | 5.50 | 0.90 | 25.00 | 0.00 |
  | Ola-inspired | Auto | 20.00 | 9.50 | 1.40 | 35.00 | 0.00 |
  | Ola-inspired | Cab | 45.00 | 12.50 | 1.80 | 75.00 | 0.00 |
  | Rapido-inspired | Bike | 10.00 | 5.00 | 0.80 | 20.00 | 0.00 |
  | Rapido-inspired | Auto | 18.00 | 9.00 | 1.30 | 30.00 | 0.00 |
  | Rapido-inspired | Cab | 40.00 | 11.50 | 1.80 | 70.00 | 0.00 |

- **Mathematical Formula (`ridecompare/services/fare_service.py`):**
  Using `Decimal` currency rounding (`ROUND_HALF_UP` to 2 decimal places):
  1. `Distance Charge = Distance (km) × Rate per km`
  2. `Time Charge = Estimated Duration (minutes) × Rate per minute`
  3. `Raw Fare = Base Fare + Distance Charge + Time Charge`
  4. `Fare Before Demand = max(Raw Fare, Minimum Fare)`
  5. `Fare After Demand = Fare Before Demand × Demand Multiplier` *(default `1.0`, validated in `[1.0, 2.0]`)*
  6. `Final Fare = Fare After Demand + Additional Fixed Charges`
- **Example Calculation (Uber-inspired Bike, `10.0 km`, `25.0 min`, `1.5x` demand):**
  - `Distance Charge` = `10.0 × 5.00` = `₹50.00`
  - `Time Charge` = `25.0 × 1.00` = `₹25.00`
  - `Raw Fare` = `15.00 + 50.00 + 25.00` = `₹90.00`
  - `Fare Before Demand` = `max(90.00, 25.00)` = `₹90.00` (`Minimum Fare Adjustment = ₹0.00`)
  - `Fare After Demand` = `90.00 × 1.5` = `₹135.00` (`Demand Adjustment = +₹45.00`)
  - `Final Fare` = `135.00 + 0.00` = **`₹135.00`**
- **REST API & Dashboard Integration (`POST /api/compare`, `index.html`, `app.js`):**
  - `POST /api/compare` accepts validated `distance_km` + `duration_minutes` (or `pickup` + `destination`), optional `vehicle`, and optional `demand_multiplier` (`1.0`–`2.0`), returning full component breakdowns for all 9 combinations.
  - The Compare Rides dashboard renders backend-calculated provider cards for the selected vehicle alongside a full 9-combination breakdown table, updating live on route selection, vehicle switching, or demand multiplier changes.

### Implemented in Milestone 5 (Intelligent Recommendation Algorithm)
- **Recommendation Service (`ridecompare/services/recommendation_service.py`) & `POST /api/recommend`:**
  - Evaluates all available distinct routes × all three provider models (`Uber-inspired`, `Ola-inspired`, `Rapido-inspired`) strictly within the **selected vehicle category** (`Bike`, `Auto`, or `Cab`) using `FareService` and the active demand multiplier.
  - **Cheapest Ride:** Identifies the lowest estimated fare among valid `(provider, route)` candidates, reports the savings vs the most expensive candidate, and reports all tied options when fares are equal.
  - **Fastest Route:** Identifies the route with the lowest Google Routes API duration (never inventing provider-specific ETA differences on the same route) and returns all tied routes when durations are equal.
  - **Best Overall (Normalized Multi-Factor Scoring):**
    - Min-max normalization (assigning `0.0000` when `max == min` to prevent zero division):
      - `P = (Fare - Minimum Fare) / (Maximum Fare - Minimum Fare)`
      - `T = (Duration - Minimum Duration) / (Maximum Duration - Minimum Duration)`
    - Proposed full model: `Score = 0.50P + 0.30T + 0.20C` (lower is better).
    - **Availability Limitation:** Because RideCompare has no verified live provider availability data, `C` is marked `unavailable`, excluded from active scoring, and the active weights are renormalized over `0.50 + 0.30 = 0.80`:
      - `Active Score = (0.50P + 0.30T) / 0.80` -> **Price: `62.5%`**, **Travel time: `37.5%`**.
  - **Worked Example (`Cab`, `1.0x` demand, 2 routes):**
    - Route 0 (`Connaught Cir`, `10.0 km`, `25.0 min`): Uber `₹220.00`, Ola `₹215.00`, Rapido `₹200.00`
    - Route 1 (`Outer Ring Rd`, `12.0 km`, `20.0 min`): Uber `₹234.00`, Ola `₹231.00`, Rapido `₹214.00`
    - `Min Fare = ₹200.00`, `Max Fare = ₹234.00`; `Min Duration = 20.0 min`, `Max Duration = 25.0 min`.
    - **Cheapest:** `Rapido · Cab` on Route 0 (`₹200.00`, saving `₹34.00` vs `₹234.00`).
    - **Fastest:** `Outer Ring Rd` (`20.0 min`, shared by Uber, Ola, and Rapido).
    - **Best Overall (`Rapido · Cab` on Route 1):**
      - `P = (214 - 200) / (234 - 200) = 14 / 34 = 0.4118`
      - `T = (20 - 20) / (25 - 20) = 0.0000`
      - `Active Score = (0.50 × 0.4118 + 0.30 × 0.0000) / 0.80 = 0.2574` (lower than Route 0 Rapido's `0.3750`).

### Implemented in Milestone 7 (Interactive Dynamic Transportation Scenario Simulator)
> **Simulation Assumptions Disclaimer:** Traffic and weather multipliers in RideCompare are illustrative simulation assumptions, not live traffic/weather measurements or commercial provider pricing rules.

- **Centralized Simulation Assumptions (`ridecompare/simulation_config.py`):**
  - **Traffic Multipliers:** `Normal = 1.00`, `Moderate = 1.20`, `Heavy = 1.50`
  - **Weather Multipliers:** `Clear = 1.00`, `Rainy = 1.15`
  - **Demand Multiplier:** `1.0x` to `2.0x` (validated and applied once inside `FareService`).
- **Duration & Impact Equations (`ridecompare/services/simulation_service.py`):**
  - `Simulated Duration = Baseline Duration × Traffic Multiplier × Weather Multiplier` *(original Google Routes API distance and geometry remain unchanged; no additional routing calls are made)*
  - `Additional Delay = Simulated Duration − Baseline Duration`
  - `Delay Percentage = (Additional Delay / Baseline Duration) × 100` *(safely returns `0.0%` when baseline duration is `0`)*
- **Fare & Recommendation Recalculation (`POST /api/simulate`):**
  - Reuses `FareService` with original distance, simulated duration, and selected demand multiplier across all available distinct routes and all 9 `(provider, vehicle)` combinations per route.
  - Reuses `RecommendationService` with simulated route durations and recalculated fares to produce updated **Cheapest Ride**, **Fastest Route**, and **Best Overall** rankings alongside full **Baseline vs Simulated** comparisons.
- **Dashboard Simulator UI (`index.html`, `app.js`):**
  - Provides Traffic selector, Weather selector, Demand Multiplier slider/input, **Run Simulation**, and **Reset to Baseline** controls, displaying stale-input warnings whenever parameters change before re-running.

### Implemented in Milestone 8 (SQLite Database, Journey History & Analytics Dashboard)
- **SQLite Persistence Layer (`ridecompare/db/database.py`):**
  - Built-in Python `sqlite3` storage defaulting to `instance/data/ridecompare.db` (ignored in `.gitignore`, never storing API keys).
  - Enforces `PRAGMA foreign_keys = ON` on every connection, uses atomic transactions (`DatabaseManager.transaction()`), indexes, parameterized queries, and tracks schema versions via `schema_migrations` (`CURRENT_SCHEMA_VERSION = 1`).
  - **Schema tables & relationships:**
    - `journeys`: Primary baseline comparison record (pickup/destination names & coordinates, `selected_route_index`, `route_name`, `distance_km`, `baseline_duration_minutes`, `selected_vehicle`, `demand_multiplier`, `fare_model_version`, `routes_snapshot_json`, `recommendations_json`, `submission_token`, `comparison_fingerprint`, `created_at`).
    - `fare_results` (`journey_id` -> `journeys.id` `ON DELETE CASCADE`): Stores all 9 `(provider, vehicle)` baseline breakdown components (`base_fare`, `distance_charge`, `time_charge`, `minimum_fare`, `minimum_fare_applied`, `minimum_fare_adjustment`, `demand_multiplier`, `demand_adjustment`, `additional_fixed_charges`, `final_fare`, `is_selected_vehicle`).
    - `simulation_scenarios` (`journey_id` -> `journeys.id` `ON DELETE CASCADE`): Stores optional associated non-stale simulation runs (`traffic_condition`, `weather_condition`, `demand_multiplier`, `traffic_multiplier`, `weather_multiplier`, `baseline_duration_minutes`, `simulated_duration_minutes`, `additional_delay_minutes`, `delay_percentage`, `recommendations_json`, `created_at`).
    - `scenario_fare_results` (`scenario_id` -> `simulation_scenarios.id` `ON DELETE CASCADE`): Stores simulated provider fare breakdowns separately from baseline `fare_results`.
- **Manual Save Journey Workflow (`ridecompare/services/history_service.py`, `index.html`, `app.js`):**
  - Explicit **Save Journey** button saves only after a valid comparison completes (never auto-saved on page load or recalculation).
  - Backend recomputes baseline fares and recommendations authoritatively via `FareService` and `RecommendationService`, attaches an associated simulation scenario only when non-stale (`is_stale` is not `true`), and blocks accidental duplicate submissions (`HTTP 409`) via one-time `submission_token` and a 60-second `comparison_fingerprint` check.
- **REST API Endpoints (`ridecompare/api/routes.py`):**
  - `POST /api/history` – Validates and persists a comparison (+ optional non-stale simulation scenario) in one transaction.
  - `GET /api/history` – Lists saved journeys with optional `?q=`, `?vehicle=`, `?limit=`, `?offset=` filters.
  - `GET /api/history/<journey_id>` – Returns full saved comparison details, all fare breakdowns, recommendations, route snapshot, and linked simulation scenarios.
  - `GET /api/analytics` – Computes aggregate statistics strictly from stored SQLite records.
- **Journey History & Chart.js Analytics (`history.html`, `analytics.html`, `ridecompare/services/analytics_service.py`):**
  - **History (`/history`):** Displays saved records from SQLite with text search, vehicle filter, empty state, and click-to-inspect detail drawer.
  - **Analytics (`/analytics`):** Uses Chart.js (`provider-averages-chart`, `vehicle-distribution-chart`, `journey-trends-chart`) plus KPI cards computed strictly from baseline records (`is_selected_vehicle = 1`), with provider-wise average estimated fares calculated and grouped **separately for Bike, Auto, and Cab** (never combined across vehicle categories). Simulated scenarios are summarized separately (`scenario_summary`) and are **never** counted as real journeys or mixed into baseline provider averages. Potential savings are computed only across saved journeys with `>= 2` comparable provider estimates for the selected vehicle (`max(final_fare) - min(final_fare)`). No fake/demo records are generated when the database is empty.

### Implemented in Milestone 9 (Research Lab, Reproducible Experiments & CSV Export)
- **Schema Migration V2 (`ridecompare/db/database.py`):**
  - `research_experiments`: Stores experiment configuration, type (`baseline` vs `simulated`), status (`draft`, `completed`), selected vehicles/providers, scenario assumptions snapshot, `fare_model_version`, `app_version`, recommendations JSON, and immutable `journey_snapshots_json` so experiments remain reproducible even if an original `journeys` record is later deleted.
  - `research_experiment_results` (`experiment_id` -> `research_experiments.id` `ON DELETE CASCADE`, `journey_id` -> `journeys.id` `ON DELETE SET NULL`, `linked_scenario_id` -> `simulation_scenarios.id` `ON DELETE SET NULL`): Stores normalized fare component breakdowns, distance, baseline duration, simulated duration (when simulated), `is_cheapest_in_group`, and `recommendation_score`.
- **Reproducible Experiment Engine (`ridecompare/services/research_service.py`):**
  - Reuses `FareService`, `SimulationService`, `RecommendationService`, and `FeasibilityService` directly from saved SQLite journey snapshots without calling Google Places or Google Routes APIs.
  - Keeps **baseline** and **simulated** experiments strictly separated across storage, analysis, and visualization, displaying explicit sample sizes (`n`) and scientific disclaimers.
  - Executes inside atomic SQLite transactions so mid-run failures roll back cleanly without partial result records.
- **Excel-Safe CSV Export (`GET /api/research/experiments/<id>/export`, `GET /api/research/export`):**
  - Uses Python's `csv` module with UTF-8 BOM (`\ufeff`) encoding, numeric formatting, and spreadsheet formula-injection neutralization (`=`, `+`, `-`, `@`, tab, CR prefixed with `'`) while excluding all API keys and secrets.
  - Exports separate **Summary** (`type=summary`) and **Detailed Results** (`type=results`) CSV files for individual or filtered experiments.
- **Research Lab Page & API (`/research`, `/api/research/*`):**
  - Provides **Research Overview**, **Experiment Configuration**, **Experiment Execution**, **Experiment History**, **Experimental Results & Chart.js Analysis**, and **CSV Export** sections.

### Implemented in Milestone 10 (Offline Exhibition Demo Mode & Deployment Configuration)
- **Offline Exhibition Demo Mode (`ridecompare/demo_data.py`, `ridecompare/services/demo_service.py`):**
  - Explicit user-activated Demo Mode (`DEMO_MODE_AVAILABLE`, `DEMO_MODE_DEFAULT=false`) with zero automatic or silent fallback when live APIs fail. If Google Places or Routes fails, the dashboard displays the actual error plus an explicit **Switch to Offline Demo Mode** option.
  - Five curated deterministic Indian corridors (`Delhi CP → Noida Sector 18`, `Delhi → Agra`, `Delhi → Jaipur`, `Mumbai → Pune`, `Lucknow → Kanpur`) including primary + alternative routes. `Delhi CP → Noida Sector 18` (`18.4 km`) demonstrates all three eligible categories (`Bike`, `Auto`, `Cab`) under existing `FeasibilityService` bounds while long corridors enforce `Cab`-only intercity rules without bypassing feasibility validation.
  - Reuses `FareService`, `RecommendationService`, `SimulationService`, `FeasibilityService`, and `format_duration`, and includes a local SVG schematic route viewer so Demo Mode requires zero external map APIs.
  - **Strict Backend Data Isolation:** Demo payloads are tagged `is_demo: true` / `data_source: "demo_sample"`, `Save Journey` is disabled in the UI, and `POST /api/history` rejects any demo payload with `HTTP 400`, preventing demo runs from entering SQLite History, Analytics, Research Lab, or CSV exports.
- **External CDN & Offline Readiness Audit:**
  - **Fonts (`styles.css`):** System UI font stack (`Inter`, `Segoe UI`, `system-ui`, `sans-serif`) — zero external font CDN calls.
  - **Charts (`analytics.html`, `research.html`):** Vendored locally at `ridecompare/static/vendor/chart.umd.min.js` (zero external `cdn.jsdelivr.net` dependency; Analytics and Research Lab charts render fully offline).
  - **Maps (`index.html`, `app.js`):** Offline Demo Mode renders routes via the local SVG schematic route viewer (`#offline-route-map`) with zero external map calls. Live interactive street map rendering (`Google Maps JavaScript API`, `Leaflet`, `Places API New`, `Routes API`) still requires internet connectivity and configured API credentials.
- **Production Deployment Configuration (`ridecompare/config.py`, `app.py`, `.env.example`, `requirements.txt`):**
  - `ProductionConfig` and `FLASK_ENV=production` force `DEBUG=False`, default `DEMO_MODE_AVAILABLE=false` and `DEMO_MODE_DEFAULT=false`, load `SECRET_KEY` from `.env`/environment, and expose safe readiness diagnostics (`environment`, `debug`, `config_valid`, `active_mode`) on `GET /api/health` and `GET /api/config` without leaking secrets.
  - Added `waitress==3.0.2` to `requirements.txt` for Windows production WSGI serving.

### Remaining Milestones
*(All 10 milestones of the RideCompare 10-milestone roadmap are implemented.)*

---

## Production Deployment Startup (Windows PowerShell / Linux)

1. Configure production `.env` (never commit `.env` or SQLite `.db` files):
   ```dotenv
   FLASK_ENV=production
   FLASK_DEBUG=0
   SECRET_KEY=<replace-with-long-random-secret>
   HOST=127.0.0.1
   PORT=5000
   DEMO_MODE_AVAILABLE=false
   DEMO_MODE_DEFAULT=false
   ```
   *(For offline exhibition booths only, set `DEMO_MODE_AVAILABLE=true`; leave `DEMO_MODE_DEFAULT=false` unless booting directly into demo mode.)*

2. Install pinned dependencies (including `waitress`):
   ```powershell
   pip install -r requirements.txt
   ```

3. Start with **Waitress** WSGI server on Windows (with `DEBUG=False` forced automatically by `FLASK_ENV=production`):
   ```powershell
   waitress-serve --host=127.0.0.1 --port=5000 app:app
   ```
   Verify readiness via `GET http://127.0.0.1:5000/api/health`.

---

## Project Structure

```text
.
├── app.py                          # Application entrypoint
├── requirements.txt                # Python dependencies
├── .env.example                    # Environment variable template
├── ridecompare/
│   ├── __init__.py                 # Flask application factory & error handlers
│   ├── config.py                   # Environment-backed configuration
│   ├── api/
│   │   └── routes.py               # REST API endpoints (/api/health, /api/config)
│   ├── web/
│   │   └── routes.py               # Frontend HTML routes
│   ├── services/                   # Location & routing services (Milestone 2)
│   ├── engines/                    # Fare, recommendation & simulation engines (Milestones 4-7)
│   ├── db/                         # SQLite database layer (Milestone 8)
│   ├── templates/                  # Jinja2 HTML templates
│   └── static/                     # CSS & JavaScript assets
└── tests/
    └── test_milestone1.py          # Automated tests for Milestone 1
```

---

## How to Run Locally (Windows PowerShell)

1. **Create a `.env` file** (optional for Milestone 1, defaults work out of the box):
   ```powershell
   Copy-Item .env.example .env
   ```

2. **(Optional) Create and activate a virtual environment & install dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
   *(If `Flask`, `python-dotenv`, and `requests` are already installed in your Python 3.12 environment, you can run directly with `python app.py`.)*

3. **Run the automated tests:**
   ```powershell
   python -m unittest discover -s tests -v
   ```

4. **Start the Flask server:**
   ```powershell
   python app.py
   ```
   Then open `http://127.0.0.1:5000` in your browser.
