"""Milestone 8 tests: SQLite persistence, Journey History, Analytics Dashboard, and frontend JS."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

from ridecompare import create_app
from ridecompare.config import Config, TestingConfig
from ridecompare.db.database import CURRENT_SCHEMA_VERSION


def _build_temp_config(db_path: str):
    class TempSqliteConfig(TestingConfig):
        DATABASE_PATH = db_path
        SECRET_KEY = "test-secret-only"
        GOOGLE_MAPS_SERVER_KEY = "FAKE_SERVER_KEY_NEVER_PERSIST"
        GOOGLE_MAPS_BROWSER_KEY = "FAKE_BROWSER_KEY_NEVER_PERSIST"

    return TempSqliteConfig


def _sample_save_payload(**overrides):
    payload = {
        "submission_token": "tok-initial-1",
        "pickup": {"name": "Connaught Place, New Delhi", "latitude": 28.6315, "longitude": 77.2167},
        "destination": {"name": "India Gate, New Delhi", "latitude": 28.6129, "longitude": 77.2295},
        "routes": [
            {
                "route_index": 0,
                "route_name": "Janpath Rd",
                "distance_km": 4.5,
                "duration_minutes": 12.0,
            },
            {
                "route_index": 1,
                "route_name": "Baba Kharak Singh Marg",
                "distance_km": 5.2,
                "duration_minutes": 14.0,
            },
        ],
        "selected_route_index": 0,
        "vehicle": "cab",
        "demand_multiplier": 1.0,
    }
    payload.update(overrides)
    return payload


class Milestone8DatabaseAndApiTestCase(unittest.TestCase):
    """Verify SQLite schema, foreign keys, persistence across restart, History API, and Analytics API."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "data" / "ridecompare_test.db")
        self.app = create_app(_build_temp_config(self.db_path))
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_1_database_initialization_and_schema_migrations(self) -> None:
        self.assertTrue(Path(self.db_path).exists())
        conn = sqlite3.connect(self.db_path)
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            for expected in (
                "schema_migrations",
                "journeys",
                "fare_results",
                "simulation_scenarios",
                "scenario_fare_results",
            ):
                self.assertIn(expected, tables)

            version_row = conn.execute(
                "SELECT MAX(version) FROM schema_migrations"
            ).fetchone()
            self.assertEqual(version_row[0], CURRENT_SCHEMA_VERSION)
            migs = conn.execute("SELECT version, name FROM schema_migrations ORDER BY version").fetchall()
            self.assertEqual(migs[0], (1, "m8_initial_schema"))

            with self.app.extensions["db_manager"].connection() as managed_conn:
                fk_enabled = managed_conn.execute("PRAGMA foreign_keys").fetchone()[0]
                self.assertEqual(fk_enabled, 1)
        finally:
            conn.close()

    def test_2_foreign_keys_and_cascade_delete_enforced(self) -> None:
        db_mgr = self.app.extensions["db_manager"]
        with db_mgr.connection() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO fare_results (
                        journey_id, provider, provider_model_label,
                        vehicle, is_selected_vehicle, estimated_fare,
                        base_fare, distance_charge, time_charge,
                        minimum_fare, minimum_fare_applied, minimum_fare_adjustment,
                        demand_multiplier, demand_adjustment, additional_fixed_charges,
                        final_fare
                    ) VALUES (
                        999999, 'uber', 'Uber-inspired Model',
                        'cab', 1, 100.0,
                        50.0, 30.0, 20.0,
                        75.0, 0, 0.0,
                        1.0, 0.0, 0.0,
                        100.0
                    )
                    """
                )

        save_resp = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-fk-1",
                simulation={"traffic": "heavy", "weather": "rainy", "demand_multiplier": 1.2, "is_stale": False},
            ),
        )
        self.assertEqual(save_resp.status_code, 201)
        jid = save_resp.get_json()["journey_id"]

        with db_mgr.transaction() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM fare_results WHERE journey_id = ?", (jid,)).fetchone()[0],
                9,
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM simulation_scenarios WHERE journey_id = ?", (jid,)).fetchone()[0],
                1,
            )
            conn.execute("DELETE FROM journeys WHERE id = ?", (jid,))
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM fare_results WHERE journey_id = ?", (jid,)).fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM simulation_scenarios WHERE journey_id = ?", (jid,)).fetchone()[0],
                0,
            )
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM scenario_fare_results").fetchone()[0], 0)

    def test_3_empty_database_history_and_analytics_no_fake_data(self) -> None:
        hist_resp = self.client.get("/api/history")
        self.assertEqual(hist_resp.status_code, 200)
        hist = hist_resp.get_json()
        self.assertEqual(hist["total"], 0)
        self.assertEqual(hist["journeys"], [])

        ana_resp = self.client.get("/api/analytics")
        self.assertEqual(ana_resp.status_code, 200)
        ana = ana_resp.get_json()
        self.assertFalse(ana["has_data"])
        self.assertEqual(ana["summary"]["total_journeys"], 0)
        self.assertIsNone(ana["summary"]["average_distance_km"])
        self.assertNotIn("provider_averages", ana)
        self.assertEqual(ana["provider_averages_by_vehicle"], [])
        self.assertEqual(ana["vehicle_distribution"], [])
        self.assertEqual(ana["journey_trends"], [])
        self.assertEqual(ana["scenario_summary"]["total_scenarios"], 0)

    def test_4_save_and_retrieve_journey_and_never_store_api_keys(self) -> None:
        resp = self.client.post("/api/history", json=_sample_save_payload(submission_token="tok-save-1"))
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.assertEqual(body["status"], "success")
        jid = body["journey_id"]
        journey = body["journey"]

        self.assertEqual(journey["pickup_name"], "Connaught Place, New Delhi")
        self.assertEqual(journey["selected_vehicle"], "cab")
        self.assertEqual(len(journey["fare_results"]), 9)
        self.assertEqual(len(journey["scenarios"]), 0)
        self.assertIn("cheapest", journey["recommendations"])
        self.assertIn("fastest", journey["recommendations"])
        self.assertIn("best_overall", journey["recommendations"])

        # Ensure server/browser API keys are never persisted in SQLite
        with open(self.db_path, "rb") as fh:
            raw_bytes = fh.read()
        self.assertNotIn(b"FAKE_SERVER_KEY_NEVER_PERSIST", raw_bytes)
        self.assertNotIn(b"FAKE_BROWSER_KEY_NEVER_PERSIST", raw_bytes)

        detail_resp = self.client.get(f"/api/history/{jid}")
        self.assertEqual(detail_resp.status_code, 200)
        detail = detail_resp.get_json()["journey"]
        self.assertEqual(detail["id"], jid)
        self.assertEqual(detail["route_name"], "Janpath Rd")

    def test_5_save_associated_non_stale_simulation_and_reject_stale(self) -> None:
        stale_resp = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-stale-1",
                simulation={"traffic": "heavy", "weather": "rainy", "demand_multiplier": 1.3, "is_stale": True},
            ),
        )
        self.assertEqual(stale_resp.status_code, 400)
        self.assertIn("stale", stale_resp.get_json()["message"].lower())

        ok_resp = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-sim-1",
                simulation={"traffic": "heavy", "weather": "rainy", "demand_multiplier": 1.4, "is_stale": False},
            ),
        )
        self.assertEqual(ok_resp.status_code, 201)
        journey = ok_resp.get_json()["journey"]
        self.assertEqual(len(journey["scenarios"]), 1)
        scen = journey["scenarios"][0]
        self.assertEqual(scen["traffic_condition"], "heavy")
        self.assertEqual(scen["weather_condition"], "rainy")
        self.assertAlmostEqual(scen["simulated_duration_minutes"], 20.7, places=2)
        self.assertEqual(len(scen["simulated_fares"]), 3)

    def test_6_prevent_duplicate_submissions(self) -> None:
        first = self.client.post("/api/history", json=_sample_save_payload(submission_token="tok-dup-1"))
        self.assertEqual(first.status_code, 201)

        # Same submission_token -> 409
        dup_token = self.client.post("/api/history", json=_sample_save_payload(submission_token="tok-dup-1"))
        self.assertEqual(dup_token.status_code, 409)

        # Different submission_token but identical comparison within duplicate window -> 409
        dup_fp = self.client.post("/api/history", json=_sample_save_payload(submission_token="tok-dup-2"))
        self.assertEqual(dup_fp.status_code, 409)

    def test_7_invalid_and_incomplete_payloads_return_400_and_missing_returns_404(self) -> None:
        cases = [
            {},  # empty
            _sample_save_payload(pickup={"name": ""}),  # empty pickup
            _sample_save_payload(routes=[]),  # empty routes
            _sample_save_payload(selected_route_index=99),  # invalid index
            _sample_save_payload(vehicle="helicopter"),  # invalid vehicle
            _sample_save_payload(demand_multiplier=2.5),  # invalid demand
        ]
        for bad_payload in cases:
            resp = self.client.post("/api/history", json=bad_payload)
            self.assertEqual(resp.status_code, 400, msg=f"Expected 400 for {bad_payload}")

        self.assertEqual(self.client.get("/api/history/abc").status_code, 400)
        self.assertEqual(self.client.get("/api/history/0").status_code, 400)
        self.assertEqual(self.client.get("/api/history/99999").status_code, 404)

    def test_8_history_filtering_and_analytics_baseline_vs_simulated_separation(self) -> None:
        # Journey 1: cab, 4.5 km, 12.0 min, 1.0x demand + HEAVY+RAINY 1.8x scenario
        # Cab fares for 4.5km, 12min, 1.0x:
        #   uber: 50 + 54 + 24 = 128.00
        #   ola:  45 + 56.25 + 21.6 = 122.85
        #   rapido: 40 + 51.75 + 21.6 = 113.35
        # Comparable savings = 128.00 - 113.35 = 14.65
        r1 = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-ana-1",
                vehicle="cab",
                simulation={"traffic": "heavy", "weather": "rainy", "demand_multiplier": 1.8, "is_stale": False},
            ),
        )
        self.assertEqual(r1.status_code, 201)

        # Journey 2: bike, 10.0 km, 20.0 min, 1.0x demand (baseline only)
        # Bike fares for 10km, 20min, 1.0x:
        #   uber: 15 + 50 + 20 = 85.00
        #   ola:  12 + 55 + 18 = 85.00
        #   rapido: 10 + 50 + 16 = 76.00
        # Comparable savings = 85.00 - 76.00 = 9.00
        r2 = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-ana-2",
                pickup={"name": "Noida Sector 18", "latitude": 28.5708, "longitude": 77.3261},
                destination={"name": "Akshardham Temple", "latitude": 28.6127, "longitude": 77.2773},
                routes=[{"route_index": 0, "route_name": "DND Flyway", "distance_km": 10.0, "duration_minutes": 20.0}],
                selected_route_index=0,
                vehicle="bike",
                demand_multiplier=1.0,
            ),
        )
        self.assertEqual(r2.status_code, 201)

        # Filter tests on /api/history
        bike_list = self.client.get("/api/history?vehicle=bike").get_json()
        self.assertEqual(bike_list["total"], 1)
        self.assertEqual(bike_list["journeys"][0]["selected_vehicle"], "bike")

        search_list = self.client.get("/api/history?q=Akshardham").get_json()
        self.assertEqual(search_list["total"], 1)

        # Analytics check: MUST NOT count scenario as a 3rd journey or mix 1.8x simulated fares into baseline averages!
        ana = self.client.get("/api/analytics").get_json()
        self.assertTrue(ana["has_data"])
        summary = ana["summary"]
        self.assertEqual(summary["total_journeys"], 2)
        self.assertAlmostEqual(summary["average_distance_km"], 7.25, places=2)
        self.assertAlmostEqual(summary["average_baseline_duration_minutes"], 16.0, places=2)
        self.assertEqual(summary["comparable_journeys_count"], 2)
        self.assertAlmostEqual(summary["total_potential_savings_inr"], 23.65, places=2)
        self.assertAlmostEqual(summary["average_potential_savings_inr"], round(23.65 / 2, 2), places=2)

        # Bike, Auto, and Cab must NEVER be combined into a single flat provider_averages list
        self.assertNotIn("provider_averages", ana)
        by_vehicle = {entry["vehicle"]: entry for entry in ana["provider_averages_by_vehicle"]}
        self.assertEqual(set(by_vehicle.keys()), {"bike", "auto", "cab"})

        # Bike baseline averages (only Journey 2)
        self.assertTrue(by_vehicle["bike"]["has_data"])
        self.assertEqual(by_vehicle["bike"]["journey_count"], 1)
        bike_providers = {p["provider"]: p["average_fare"] for p in by_vehicle["bike"]["providers"]}
        self.assertAlmostEqual(bike_providers["uber"], 85.00, places=2)
        self.assertAlmostEqual(bike_providers["ola"], 85.00, places=2)
        self.assertAlmostEqual(bike_providers["rapido"], 76.00, places=2)

        # Auto has no saved journeys -> handled gracefully with zero fabrication
        self.assertFalse(by_vehicle["auto"]["has_data"])
        self.assertEqual(by_vehicle["auto"]["journey_count"], 0)
        self.assertEqual(by_vehicle["auto"]["providers"], [])

        # Cab baseline averages (only Journey 1 baseline; 1.8x simulation excluded!)
        self.assertTrue(by_vehicle["cab"]["has_data"])
        self.assertEqual(by_vehicle["cab"]["journey_count"], 1)
        cab_providers = {p["provider"]: p["average_fare"] for p in by_vehicle["cab"]["providers"]}
        self.assertAlmostEqual(cab_providers["uber"], 128.00, places=2)
        self.assertAlmostEqual(cab_providers["ola"], 122.85, places=2)
        self.assertAlmostEqual(cab_providers["rapido"], 113.35, places=2)

        # Scenario summary reports the 1 scenario separately
        self.assertEqual(ana["scenario_summary"]["total_scenarios"], 1)
        self.assertAlmostEqual(ana["scenario_summary"]["average_additional_delay_minutes"], 8.7, places=2)

    def test_13_revised_analytics_multi_journey_per_category_and_single_vs_multi_date_trends(self) -> None:
        # Save two Auto journeys on different baseline routes and check category-specific averages + trend dates
        a1 = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-auto-1",
                vehicle="auto",
                routes=[{"route_index": 0, "route_name": "Route A", "distance_km": 4.0, "duration_minutes": 10.0}],
                selected_route_index=0,
                demand_multiplier=1.0,
            ),
        )
        self.assertEqual(a1.status_code, 201)

        a2 = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-auto-2",
                pickup={"name": "Karol Bagh", "latitude": 28.6519, "longitude": 77.1905},
                destination={"name": "Rajiv Chowk", "latitude": 28.6328, "longitude": 77.2197},
                vehicle="auto",
                routes=[{"route_index": 0, "route_name": "Route B", "distance_km": 6.0, "duration_minutes": 20.0}],
                selected_route_index=0,
                demand_multiplier=1.0,
            ),
        )
        self.assertEqual(a2.status_code, 201)

        # Save one Cab journey; Cab averages must stay separate from Auto
        c1 = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-cab-sep-1",
                pickup={"name": "Noida", "latitude": 28.5355, "longitude": 77.3910},
                destination={"name": "Saket", "latitude": 28.5246, "longitude": 77.2066},
                vehicle="cab",
                routes=[{"route_index": 0, "route_name": "Route C", "distance_km": 10.0, "duration_minutes": 25.0}],
                selected_route_index=0,
                demand_multiplier=1.0,
            ),
        )
        self.assertEqual(c1.status_code, 201)

        # Same-day saves produce a 1-element trend list cleanly
        ana_single = self.client.get("/api/analytics").get_json()
        self.assertEqual(len(ana_single["journey_trends"]), 1)
        self.assertEqual(ana_single["journey_trends"][0]["journey_count"], 3)

        by_vehicle = {entry["vehicle"]: entry for entry in ana_single["provider_averages_by_vehicle"]}
        self.assertFalse(by_vehicle["bike"]["has_data"])
        self.assertEqual(by_vehicle["auto"]["journey_count"], 2)
        auto_providers = {p["provider"]: p["average_fare"] for p in by_vehicle["auto"]["providers"]}
        # Auto J1 (4km,10m): Uber=25+36+15=76, Ola=20+38+14=72, Rapido=18+36+13=67
        # Auto J2 (6km,20m): Uber=25+54+30=109, Ola=20+57+28=105, Rapido=18+54+26=98
        self.assertAlmostEqual(auto_providers["uber"], round((76.0 + 109.0) / 2, 2), places=2)
        self.assertAlmostEqual(auto_providers["ola"], round((72.0 + 105.0) / 2, 2), places=2)
        self.assertAlmostEqual(auto_providers["rapido"], round((67.0 + 98.0) / 2, 2), places=2)

        # Cab J1 (10km,25m): Uber=50+120+50=220, Ola=45+125+45=215, Rapido=40+115+45=200
        cab_providers = {p["provider"]: p["average_fare"] for p in by_vehicle["cab"]["providers"]}
        self.assertAlmostEqual(cab_providers["uber"], 220.00, places=2)
        self.assertAlmostEqual(cab_providers["ola"], 215.00, places=2)
        self.assertAlmostEqual(cab_providers["rapido"], 200.00, places=2)

        # Backdate one record in SQLite to verify multi-date trend ordering without altering fares
        db_mgr = self.app.extensions["db_manager"]
        with db_mgr.transaction() as conn:
            conn.execute(
                "UPDATE journeys SET created_at = '2026-12-10T09:00:00+00:00' WHERE submission_token = 'tok-auto-1'"
            )
        ana_multi = self.client.get("/api/analytics").get_json()
        self.assertEqual(len(ana_multi["journey_trends"]), 2)
        self.assertEqual(ana_multi["journey_trends"][0]["date"], "2026-12-10")
        self.assertEqual(ana_multi["journey_trends"][0]["journey_count"], 1)
        self.assertEqual(ana_multi["journey_trends"][1]["journey_count"], 2)

    def test_9_persistence_across_application_restart(self) -> None:
        resp = self.client.post(
            "/api/history",
            json=_sample_save_payload(
                submission_token="tok-restart-1",
                simulation={"traffic": "moderate", "weather": "clear", "demand_multiplier": 1.1, "is_stale": False},
            ),
        )
        self.assertEqual(resp.status_code, 201)
        jid = resp.get_json()["journey_id"]

        # Simulate full application restart with a fresh Flask app pointing at the same SQLite DB
        restarted_app = create_app(_build_temp_config(self.db_path))
        restarted_client = restarted_app.test_client()

        hist = restarted_client.get("/api/history").get_json()
        self.assertEqual(hist["total"], 1)
        self.assertEqual(hist["journeys"][0]["id"], jid)

        detail = restarted_client.get(f"/api/history/{jid}").get_json()
        self.assertEqual(len(detail["journey"]["scenarios"]), 1)

        ana = restarted_client.get("/api/analytics").get_json()
        self.assertTrue(ana["has_data"])
        self.assertEqual(ana["summary"]["total_journeys"], 1)

    def test_10_pages_render_and_milestone_metadata_updated(self) -> None:
        health = self.client.get("/api/health").get_json()
        self.assertEqual(health["current_milestone"], Config.CURRENT_MILESTONE)
        self.assertEqual(health["version"], Config.APP_VERSION)
        self.assertTrue(health["milestones"]["sqlite_history_analytics"])

        for route_path, marker in (
            ("/", b"save-journey-btn"),
            ("/history", b"history-list"),
            ("/analytics", b"provider-averages-chart"),
        ):
            res = self.client.get(route_path)
            try:
                self.assertEqual(res.status_code, 200)
                self.assertIn(marker, res.data)
                self.assertNotIn(b"FAKE_SERVER_KEY_NEVER_PERSIST", res.data)
            finally:
                res.close()


class Milestone8FrontendJsTestCase(unittest.TestCase):
    """Verify Milestone 8 Save Journey, History, and Analytics JS behavior in Node VM."""

    def test_11_javascript_syntax_check(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node, "Node.js is required for JS syntax verification")
        app_js = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"
        proc = subprocess.run(
            ["node", "--check", str(app_js)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_12_frontend_save_history_and_analytics_flows(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node)
        app_js_path = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"

        harness = f"""
const fs = require('fs');
const vm = require('vm');

function makeElement(id, initial) {{
  const listeners = {{}};
  const classSet = new Set();
  const el = Object.assign({{
    id,
    value: '',
    textContent: '',
    innerHTML: '',
    hidden: false,
    disabled: false,
    checked: false,
    children: [],
    dataset: {{}},
    className: '',
    classList: {{
      add(c) {{ classSet.add(c); }},
      remove(c) {{ classSet.delete(c); }},
      contains(c) {{ return classSet.has(c); }},
    }},
    setAttribute(k, v) {{ this[k] = v; }},
    appendChild(child) {{ this.children.push(child); return child; }},
    addEventListener(ev, fn) {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    dispatchEvent(evObj) {{
      const list = listeners[evObj.type] || [];
      for (const fn of list) fn(evObj);
    }},
    querySelectorAll() {{ return []; }},
    querySelector() {{ return null; }},
  }}, initial || {{}});
  return el;
}}

function runWithPage(elementsMap, fetchImpl) {{
  const chartCalls = [];
  const sandbox = {{
    console, setTimeout, clearTimeout, Math, Date, Number, Boolean, String, Array, Object, JSON, Promise,
    URLSearchParams,
    AbortController: typeof AbortController !== 'undefined' ? AbortController : function MockAbortController() {{ this.signal = {{}}; this.abort = () => {{}}; }},
    RIDECOMPARE_MAP_CONFIG: {{ provider: 'google' }},
    document: {{
      getElementById: (id) => elementsMap[id] || null,
      createElement: (tag) => makeElement(tag),
      createTextNode: (t) => ({{ textContent: t }}),
      addEventListener() {{}},
    }},
    window: {{
      addEventListener() {{}},
      RIDECOMPARE_MAP_CONFIG: {{ provider: 'google' }},
      google: {{
        maps: {{
          importLibrary: async () => ({{
            Map: class {{ fitBounds() {{}} }},
            Polyline: class {{ setMap() {{}} addListener() {{}} }},
            InfoWindow: class {{ close() {{}} setContent() {{}} open() {{}} }},
            LatLngBounds: class {{ extend() {{}} }},
            SymbolPath: {{ CIRCLE: 0 }},
            Marker: class {{ setMap() {{}} addListener() {{}} }},
          }}),
          event: {{ trigger: () => {{}} }},
        }},
      }},
      crypto: {{ randomUUID: () => 'uuid-test-' + Math.random().toString(36).slice(2, 8) }},
      Chart: function MockChart(canvas, config) {{
        this.canvas = canvas;
        this.config = config;
        this.destroy = () => {{}};
        chartCalls.push({{ id: canvas.id, type: config.type }});
      }},
    }},
    fetch: fetchImpl,
  }};
  sandbox.window.document = sandbox.document;
  vm.runInNewContext(fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8'), sandbox);
  return chartCalls;
}}

(async () => {{
  // 1. Compare + Save Journey + Stale guard
  const cmpElements = {{
    'compare-form': makeElement('compare-form', {{ querySelectorAll: () => [] }}),
    'pickup-input': makeElement('pickup-input'),
    'destination-input': makeElement('destination-input'),
    'pickup-suggestions': makeElement('pickup-suggestions'),
    'destination-suggestions': makeElement('destination-suggestions'),
    'pickup-status': makeElement('pickup-status'),
    'destination-status': makeElement('destination-status'),
    'route-map': makeElement('route-map'),
    'compare-submit-btn': makeElement('compare-submit-btn'),
    'compare-submit-label': makeElement('compare-submit-label'),
    'demand-multiplier-range': makeElement('demand-multiplier-range', {{ value: '1.0' }}),
    'demand-multiplier-input': makeElement('demand-multiplier-input', {{ value: '1.0' }}),
    'sim-traffic-select': makeElement('sim-traffic-select', {{ value: 'normal' }}),
    'sim-weather-select': makeElement('sim-weather-select', {{ value: 'clear' }}),
    'sim-run-btn': makeElement('sim-run-btn'),
    'sim-run-label': makeElement('sim-run-label'),
    'simulator-results-panel': makeElement('simulator-results-panel'),
    'sim-status-banner': makeElement('sim-status-banner', {{ hidden: true }}),
    'sim-feedback': makeElement('sim-feedback', {{ hidden: true }}),
    'save-journey-btn': makeElement('save-journey-btn', {{ disabled: true }}),
    'save-journey-label': makeElement('save-journey-label', {{ textContent: 'Save Journey' }}),
    'save-journey-feedback': makeElement('save-journey-feedback', {{ hidden: true }}),
    'health-pill': makeElement('health-pill'),
    'health-text': makeElement('health-text'),
  }};
  const savedPayloads = [];
  const cmpPayload = {{
    status: 'success',
    currency: 'INR',
    journey: {{ distance_km: 4.5, duration_minutes: 12.0, demand_multiplier: 1.0 }},
    by_vehicle: {{ cab: [] }},
    results: [{{ provider: 'uber', provider_model_label: 'Uber', vehicle: 'cab', vehicle_name: 'Cab', breakdown: {{ base_fare: 50, distance_charge: 54, time_charge: 24, minimum_fare_applied: false, minimum_fare_adjustment: 0, demand_multiplier: 1, demand_adjustment: 0, additional_fixed_charges: 0, final_fare: 128 }} }}],
  }};
  const recPayload = {{
    status: 'success',
    recommendations: {{ cheapest: {{}}, fastest: {{}}, best_overall: {{}} }},
    scores: {{ active_weights: {{ price: 0.625, time: 0.375 }} }},
  }};

  runWithPage(cmpElements, async (url, opts) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 8 }}) }};
    if (url.startsWith('/api/locations/autocomplete')) {{
      const isPick = url.includes('Pick');
      return {{ ok: true, status: 200, json: async () => ({{ status: 'success', results: [{{ display_name: isPick ? 'CP' : 'IG', latitude: isPick ? 28.63 : 28.61, longitude: isPick ? 77.21 : 77.22 }}] }}) }};
    }}
    if (url === '/api/routes') {{
      return {{ ok: true, status: 200, json: async () => ({{ status: 'success', route: {{ distance_km: 4.5, duration_minutes: 12.0, summary: 'Janpath', geometry: {{ type: 'LineString', coordinates: [[77.21, 28.63], [77.22, 28.61]] }}, route_coordinates: [[28.63, 77.21], [28.61, 77.22]], alternatives: [] }} }}) }};
    }}
    if (url === '/api/compare') return {{ ok: true, status: 200, json: async () => cmpPayload }};
    if (url === '/api/recommend') return {{ ok: true, status: 200, json: async () => recPayload }};
    if (url === '/api/history' && opts && opts.method === 'POST') {{
      savedPayloads.push(JSON.parse(opts.body));
      return {{ ok: true, status: 201, json: async () => ({{ status: 'success', journey_id: 1 }}) }};
    }}
    throw new Error('Unexpected fetch on compare page: ' + url);
  }});

  cmpElements['pickup-input'].value = 'Pick CP';
  cmpElements['pickup-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  cmpElements['pickup-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});
  cmpElements['destination-input'].value = 'Dest IG';
  cmpElements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  cmpElements['destination-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});
  cmpElements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 80));

  if (cmpElements['save-journey-btn'].disabled) throw new Error('Save button should be enabled after comparison');
  cmpElements['save-journey-btn'].dispatchEvent({{ type: 'click' }});
  await new Promise(r => setTimeout(r, 50));
  if (savedPayloads.length !== 1) throw new Error('Expected 1 POST /api/history call');
  if (cmpElements['save-journey-label'].textContent !== 'Saved') throw new Error('Expected Saved button label');

  // 2. History page loading + detail inspect
  const histElements = {{
    'history-list': makeElement('history-list'),
    'history-count-badge': makeElement('history-count-badge'),
    'history-loading': makeElement('history-loading'),
    'history-empty-state': makeElement('history-empty-state', {{ hidden: true }}),
    'history-detail-panel': makeElement('history-detail-panel', {{ hidden: true }}),
    'history-detail-subtitle': makeElement('history-detail-subtitle'),
    'history-detail-body': makeElement('history-detail-body'),
  }};
  runWithPage(histElements, async (url) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 8 }}) }};
    if (url === '/api/history') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success', total: 1,
          journeys: [{{
            id: 7, pickup_name: 'CP', destination_name: 'IG', route_name: 'Janpath',
            distance_km: 4.5, baseline_duration_minutes: 12.0, selected_vehicle: 'cab', vehicle_name: 'Cab',
            demand_multiplier: 1.0, created_at: '2026-12-15T10:00:00Z', scenario_count: 0,
            provider_fares: [{{ provider_name: 'Rapido', final_fare: 113.35 }}],
            cheapest: {{ provider_name: 'Rapido', estimated_fare: 113.35 }},
            fastest: {{ route_name: 'Janpath', duration_minutes: 12 }},
            best_overall: {{ provider_name: 'Rapido', estimated_fare: 113.35 }},
          }}],
        }}),
      }};
    }}
    throw new Error('Unexpected history fetch: ' + url);
  }});
  await new Promise(r => setTimeout(r, 50));
  if (histElements['history-list'].children.length !== 1) throw new Error('Expected 1 rendered history card');
  if (histElements['history-count-badge'].textContent !== '1 saved') throw new Error('Wrong history count badge');
  const firstCard = histElements['history-list'].children[0];
  const cardTop = firstCard.children[0];
  const inspectButton = cardTop.children[1].children[0];
  if (!inspectButton.className.includes('btn-outline-animated')) throw new Error('Inspect button must use RideCompare button class');
  const recSection = firstCard.children[2];
  const recSummary = recSection.children[1];
  if (recSummary.children.length !== 3) throw new Error('Expected 3 separated recommendation blocks in history card');

  // 3. Analytics page loading + Chart.js initialization grouped by vehicle + single-date trend
  const anaElements = {{
    'analytics-dashboard-panel': makeElement('analytics-dashboard-panel'),
    'analytics-loading': makeElement('analytics-loading'),
    'analytics-empty-state': makeElement('analytics-empty-state', {{ hidden: true }}),
    'analytics-charts-grid': makeElement('analytics-charts-grid', {{ hidden: true }}),
    'kpi-total-journeys': makeElement('kpi-total-journeys'),
    'kpi-avg-distance': makeElement('kpi-avg-distance'),
    'kpi-avg-savings': makeElement('kpi-avg-savings'),
    'kpi-top-vehicle': makeElement('kpi-top-vehicle'),
    'provider-averages-chart': makeElement('provider-averages-chart'),
    'provider-category-status': makeElement('provider-category-status'),
    'vehicle-distribution-chart': makeElement('vehicle-distribution-chart'),
    'journey-trends-chart': makeElement('journey-trends-chart'),
    'trends-single-date-note': makeElement('trends-single-date-note', {{ hidden: true }}),
  }};
  const chartCalls = runWithPage(anaElements, async (url) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 8 }}) }};
    if (url === '/api/analytics') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success', has_data: true,
          summary: {{ total_journeys: 2, average_distance_km: 7.25, average_baseline_duration_minutes: 16, comparable_journeys_count: 2, total_potential_savings_inr: 23.65, average_potential_savings_inr: 11.82, top_vehicle_category: 'Cab' }},
          provider_averages_by_vehicle: [
            {{ vehicle: 'bike', vehicle_name: 'Bike', journey_count: 1, has_data: true, providers: [{{ provider: 'uber', model_label: 'Uber-inspired Model', average_fare: 85.0, sample_count: 1 }}, {{ provider: 'ola', model_label: 'Ola-inspired Model', average_fare: 85.0, sample_count: 1 }}, {{ provider: 'rapido', model_label: 'Rapido-inspired Model', average_fare: 76.0, sample_count: 1 }}] }},
            {{ vehicle: 'auto', vehicle_name: 'Auto', journey_count: 0, has_data: false, providers: [] }},
            {{ vehicle: 'cab', vehicle_name: 'Cab', journey_count: 1, has_data: true, providers: [{{ provider: 'uber', model_label: 'Uber-inspired Model', average_fare: 128.0, sample_count: 1 }}, {{ provider: 'ola', model_label: 'Ola-inspired Model', average_fare: 122.85, sample_count: 1 }}, {{ provider: 'rapido', model_label: 'Rapido-inspired Model', average_fare: 113.35, sample_count: 1 }}] }},
          ],
          vehicle_distribution: [{{ vehicle: 'bike', vehicle_name: 'Bike', count: 1, percentage: 50 }}, {{ vehicle: 'auto', vehicle_name: 'Auto', count: 0, percentage: 0 }}, {{ vehicle: 'cab', vehicle_name: 'Cab', count: 1, percentage: 50 }}],
          journey_trends: [{{ date: '2026-12-15', journey_count: 2, average_distance_km: 7.25 }}],
          scenario_summary: {{ total_scenarios: 1 }},
        }}),
      }};
    }}
    throw new Error('Unexpected analytics fetch: ' + url);
  }});
  await new Promise(r => setTimeout(r, 50));
  if (anaElements['kpi-total-journeys'].textContent !== '2') throw new Error('Wrong analytics total journeys KPI');
  if (chartCalls.length !== 3) throw new Error('Expected 3 Chart.js instances, got ' + chartCalls.length);
  if (anaElements['provider-category-status'].children.length !== 3) throw new Error('Expected 3 vehicle category status pills');
  if (anaElements['trends-single-date-note'].hidden !== false) throw new Error('Expected single-date note visible when 1 trend date exists');
  if (chartCalls[2].type !== 'bar') throw new Error('Expected single-date trends chart to render clean bar+point mode');

  console.log('MILESTONE8_UI_OK');
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(
            ["node", "-"],
            input=harness,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        self.assertIn("MILESTONE8_UI_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
