# RideCompare – Smart Ride Fare Comparator

**KVS / RSBVP Science Exhibition Software & Mathematical Modelling Project**

RideCompare is a full-stack mobility modelling application built with Python 3.12, Flask, SQLite, Leaflet.js, and Chart.js. It compares estimated fares across Uber-inspired, Ola-inspired, and Rapido-inspired pricing models for Bike, Auto, and Cab categories using geographical road routes and transparent mathematical equations.

> **Data Policy Notice:** All provider fares shown by RideCompare are model-based estimates calculated from configurable pricing parameters. RideCompare does not scrape private mobile applications or claim simulated prices are real-time commercial quotations.

---

## Current Progress: Milestone 3 Implemented (Google Maps Platform Integration)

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
- **Server-side Road Routing (`ridecompare/services/routing_service.py`):**
  - Integrates **Google Routes API** (`directions/v2:computeRoutes` with `computeAlternativeRoutes: true` and `GEO_JSON_LINESTRING`) converting metres to kilometres and duration seconds to minutes, validating GeoJSON `LineString` geometry, and returning primary and alternative routes without straight-line fallbacks. Also retains configurable OSRM fallback.
  - `POST /api/routes` validating JSON coordinates and returning route distance, duration, summary, geometry, and clickable alternatives.
- **Trip Planner & Google Maps JavaScript API (`index.html`, `app.js`, `styles.css`):**
  - Debounced autocomplete dropdowns with keyboard navigation, place coordinate resolution, swap-and-recalculate support, loading/error states, **Google Maps JavaScript API** dynamic library rendering (`google.maps.importLibrary`) with Leaflet fallback, auto-fitted bounds, and interactive alternative route selection via both route chips and clickable map polylines.
- **Automated Tests (`tests/test_milestone1.py`, `tests/test_milestone2.py`, `tests/test_milestone3_google_maps.py`):**
  - Mocked HTTP unit/integration tests covering safe config exposure, Places API (New) text search/autocomplete/details, Google Routes API alternatives, coordinate bounds, timeouts, and upstream error handling.

### Public API Usage Limitations
- Public Nominatim and OSRM demo servers enforce strict rate limits and are suitable for academic/exhibition demonstration, not high-volume production traffic. Set `GEOCODING_BASE_URL` and `ROUTING_BASE_URL` in `.env` to point to self-hosted or commercial instances when scaling.

### Remaining Milestones
- **Milestone 3:** Extended map controls & route inspection refinements.
- **Milestone 4:** Configurable mathematical fare engine and breakdown responses.
- **Milestone 5:** Live provider comparison cards on `/`.
- **Milestone 6:** Multi-factor intelligent recommendation engine (`Cheapest`, `Fastest`, `Best Overall`).
- **Milestone 7:** Interactive Dynamic Pricing Simulator (traffic, demand, weather).
- **Milestone 8:** SQLite persistence (`journeys`, `fare_results`, `scenarios`, `research_tests`), Journey History search/filtering, and Chart.js Analytics Dashboard.
- **Milestone 9:** Research & Experimental Module with CSV dataset export.
- **Milestone 10:** Offline Exhibition Demo Mode, full test verification, and deployment configuration.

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
