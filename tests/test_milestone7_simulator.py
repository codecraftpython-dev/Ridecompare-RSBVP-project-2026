"""Milestone 7 tests: Dynamic Transportation Scenario Simulator service, API, and frontend."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import MagicMock, patch

from ridecompare import create_app
from ridecompare.config import GoogleMapsTestingConfig
from ridecompare.services.fare_service import FareService
from ridecompare.services.recommendation_service import RecommendationService
from ridecompare.services.simulation_service import (
    SimulationService,
    SimulationValidationError,
)


def _mock_response(status_code: int = 200, json_data=None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    return resp


class SimulationServiceUnitTestCase(unittest.TestCase):
    """Unit tests covering Milestone 7 simulation math, validation, fares, and rankings."""

    def setUp(self) -> None:
        self.fare_service = FareService()
        self.rec_service = RecommendationService(fare_service=self.fare_service)
        self.service = SimulationService(
            fare_service=self.fare_service,
            recommendation_service=self.rec_service,
        )
        self.sample_routes = [
            {
                "route_index": 0,
                "route_name": "Connaught Cir",
                "distance_km": 10.0,
                "duration_minutes": 20.0,
                "geometry": {"type": "LineString", "coordinates": [[77.20, 28.60], [77.25, 28.65]]},
                "route_coordinates": [[28.60, 77.20], [28.65, 77.25]],
            },
            {
                "route_index": 1,
                "route_name": "Outer Ring Rd",
                "distance_km": 12.0,
                "duration_minutes": 18.0,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[77.20, 28.60], [77.28, 28.62], [77.25, 28.65]],
                },
                "route_coordinates": [[28.60, 77.20], [28.62, 77.28], [28.65, 77.25]],
            },
        ]

    def test_1_normal_traffic_and_clear_weather_produce_baseline_duration(self) -> None:
        res = self.service.simulate(
            routes=self.sample_routes,
            vehicle="cab",
            traffic="normal",
            weather="clear",
            demand_multiplier=1.0,
        )
        self.assertTrue(res["scenario"]["is_baseline"])
        self.assertEqual(res["simulated_journey"]["active_route"]["duration_minutes"], 20.0)
        self.assertEqual(res["additional_delay_minutes"], 0.0)
        self.assertEqual(res["delay_percentage"], 0.0)

    def test_2_moderate_traffic_increases_simulated_duration(self) -> None:
        res = self.service.simulate(
            routes=self.sample_routes,
            vehicle="cab",
            traffic="moderate",
            weather="clear",
            demand_multiplier=1.0,
        )
        self.assertEqual(res["multipliers"]["traffic_multiplier"], 1.2)
        self.assertEqual(res["simulated_journey"]["active_route"]["duration_minutes"], 24.0)
        self.assertEqual(res["additional_delay_minutes"], 4.0)
        self.assertEqual(res["delay_percentage"], 20.0)

    def test_3_heavy_traffic_increases_simulated_duration(self) -> None:
        res = self.service.simulate(
            routes=self.sample_routes,
            vehicle="cab",
            traffic="heavy",
            weather="clear",
            demand_multiplier=1.0,
        )
        self.assertEqual(res["multipliers"]["traffic_multiplier"], 1.5)
        self.assertEqual(res["simulated_journey"]["active_route"]["duration_minutes"], 30.0)
        self.assertEqual(res["additional_delay_minutes"], 10.0)
        self.assertEqual(res["delay_percentage"], 50.0)

    def test_4_rainy_weather_increases_simulated_duration(self) -> None:
        res = self.service.simulate(
            routes=self.sample_routes,
            vehicle="cab",
            traffic="normal",
            weather="rainy",
            demand_multiplier=1.0,
        )
        self.assertEqual(res["multipliers"]["weather_multiplier"], 1.15)
        self.assertEqual(res["simulated_journey"]["active_route"]["duration_minutes"], 23.0)
        self.assertEqual(res["additional_delay_minutes"], 3.0)
        self.assertEqual(res["delay_percentage"], 15.0)

    def test_5_combined_traffic_and_rainy_weather_multipliers(self) -> None:
        # 20.0 * 1.50 * 1.15 = 34.5 min (+14.5 min, +72.5%)
        res = self.service.simulate(
            routes=self.sample_routes,
            vehicle="cab",
            traffic="heavy",
            weather="rainy",
            demand_multiplier=1.0,
        )
        self.assertAlmostEqual(res["multipliers"]["combined_duration_multiplier"], 1.725, places=4)
        self.assertEqual(res["simulated_journey"]["active_route"]["duration_minutes"], 34.5)
        self.assertEqual(res["additional_delay_minutes"], 14.5)
        self.assertEqual(res["delay_percentage"], 72.5)

    def test_6_7_original_distance_and_geometry_remain_unchanged(self) -> None:
        res = self.service.simulate(
            routes=self.sample_routes,
            vehicle="auto",
            traffic="heavy",
            weather="rainy",
            demand_multiplier=1.5,
        )
        for idx, sim_route in enumerate(res["simulated_journey"]["routes"]):
            self.assertEqual(sim_route["distance_km"], self.sample_routes[idx]["distance_km"])
            self.assertEqual(sim_route["geometry"], self.sample_routes[idx]["geometry"])
            self.assertEqual(
                sim_route["route_coordinates"], self.sample_routes[idx]["route_coordinates"]
            )

    def test_8_9_additional_delay_and_delay_percentage_calculations(self) -> None:
        res = self.service.simulate(
            routes=self.sample_routes,
            vehicle="bike",
            traffic="moderate",
            weather="rainy",
            demand_multiplier=1.0,
        )
        # Route 0: 20.0 * 1.20 * 1.15 = 27.6 -> +7.6 min, +38.0%
        r0 = res["simulated_journey"]["routes"][0]
        self.assertEqual(r0["duration_minutes"], 27.6)
        self.assertEqual(r0["additional_delay_minutes"], 7.6)
        self.assertEqual(r0["delay_percentage"], 38.0)

        # Route 1: 18.0 * 1.20 * 1.15 = 24.84 -> 24.8 -> +6.8 min, +37.8%
        r1 = res["simulated_journey"]["routes"][1]
        self.assertEqual(r1["duration_minutes"], 24.8)
        self.assertEqual(r1["additional_delay_minutes"], 6.8)
        self.assertEqual(r1["delay_percentage"], 37.8)

    def test_10_zero_baseline_duration_handled_safely(self) -> None:
        zero_dur_routes = [{"route_index": 0, "route_name": "Zero", "distance_km": 2.0, "duration_minutes": 0.0}]
        res = self.service.simulate(
            routes=zero_dur_routes,
            vehicle="bike",
            traffic="heavy",
            weather="rainy",
            demand_multiplier=1.0,
        )
        self.assertEqual(res["simulated_journey"]["active_route"]["duration_minutes"], 0.0)
        self.assertEqual(res["additional_delay_minutes"], 0.0)
        self.assertEqual(res["delay_percentage"], 0.0)

    def test_11_12_13_14_invalid_inputs_rejected(self) -> None:
        for bad_traffic in ("gridlock", "", 123):
            with self.subTest(traffic=bad_traffic):
                with self.assertRaises(SimulationValidationError):
                    self.service.simulate(self.sample_routes, "bike", traffic=bad_traffic)

        for bad_weather in ("snow", "", 99):
            with self.subTest(weather=bad_weather):
                with self.assertRaises(SimulationValidationError):
                    self.service.simulate(self.sample_routes, "bike", weather=bad_weather)

        for bad_vehicle in ("truck", "", None):
            with self.subTest(vehicle=bad_vehicle):
                with self.assertRaises(SimulationValidationError):
                    self.service.simulate(self.sample_routes, bad_vehicle)

        for bad_demand in (0.8, 2.5, "high", True):
            with self.subTest(demand=bad_demand):
                with self.assertRaises(SimulationValidationError):
                    self.service.simulate(self.sample_routes, "bike", demand_multiplier=bad_demand)

    def test_15_16_17_18_19_20_fares_demand_once_all_routes_and_recommendations(self) -> None:
        # Route 0: 10 km, 20 min baseline
        # Heavy + Rainy -> simulated duration = 34.5 min
        # Cab Uber: Base=50, 10*12=120, 34.5*2=69 -> Raw=239.00
        # With demand=1.2 -> 239.00 * 1.2 = 286.80 (applied exactly once!)
        res = self.service.simulate(
            routes=self.sample_routes,
            vehicle="cab",
            traffic="heavy",
            weather="rainy",
            demand_multiplier=1.2,
        )

        # 20. Baseline results remain unchanged (Normal/Clear/1.0x)
        base_uber_r0 = next(
            x
            for x in res["baseline_fare_results"]["active_route"]
            if x["provider"] == "uber"
        )
        # Baseline Uber Cab: 50 + 120 + 40 = 210.00
        self.assertEqual(base_uber_r0["estimated_fare"], 210.0)
        self.assertEqual(base_uber_r0["breakdown"]["demand_multiplier"], 1.0)
        self.assertEqual(res["baseline_recommendations"]["fastest"]["duration_minutes"], 18.0)

        # 15 & 16. Simulated fare uses 34.5 min and applies 1.2x exactly once
        sim_uber_r0 = next(
            x
            for x in res["simulated_fare_results"]["active_route"]
            if x["provider"] == "uber"
        )
        self.assertEqual(sim_uber_r0["duration_minutes"], 34.5)
        self.assertEqual(sim_uber_r0["breakdown"]["time_charge"], 69.0)
        self.assertEqual(sim_uber_r0["breakdown"]["fare_before_demand"], 239.0)
        self.assertEqual(sim_uber_r0["breakdown"]["demand_multiplier"], 1.2)
        self.assertEqual(sim_uber_r0["estimated_fare"], 286.8)

        # 17 & 18. All 3 providers across all routes, plus 9 combinations per route
        self.assertEqual(len(res["simulated_fare_results"]["for_selected_vehicle"]), 6)
        self.assertEqual(len(res["simulated_fare_results"]["all_combinations_by_route"]), 2)
        for route_bundle in res["simulated_fare_results"]["all_combinations_by_route"]:
            self.assertEqual(route_bundle["combinations_count"], 9)
            self.assertEqual(len(route_bundle["results"]), 9)

        # 19. Recommendations evaluate simulated durations (Route 1: 18.0 * 1.725 = 31.1 min)
        sim_rec = res["simulated_recommendations"]
        self.assertEqual(sim_rec["fastest"]["route_index"], 1)
        self.assertEqual(sim_rec["fastest"]["duration_minutes"], 31.1)
        self.assertEqual(sim_rec["cheapest"]["estimated_fare"], 260.52)  # Rapido Cab R0: (40+115+34.5*1.8=217.1)*1.2=260.52
        self.assertIn("scores", sim_rec["best_overall"])


class SimulationApiAndFrontendTestCase(unittest.TestCase):
    """API tests for POST /api/simulate, milestone tracking, and frontend JS behavior."""

    def setUp(self) -> None:
        self.app = create_app(GoogleMapsTestingConfig)
        self.client = self.app.test_client()

    def test_21_api_simulate_response_validation_and_milestone_tracking(self) -> None:
        health = self.client.get("/api/health").get_json()
        self.assertEqual(health["current_milestone"], 7)
        self.assertEqual(health["version"], "0.7.0-m7")
        self.assertTrue(health["milestones"]["dynamic_simulator"])

        resp = self.client.post(
            "/api/simulate",
            json={
                "routes": [
                    {"route_index": 0, "route_name": "Connaught Cir", "distance_km": 10.0, "duration_minutes": 20.0},
                    {"route_index": 1, "route_name": "Outer Ring Rd", "distance_km": 12.0, "duration_minutes": 18.0},
                ],
                "vehicle": "cab",
                "traffic": "heavy",
                "weather": "rainy",
                "demand_multiplier": 1.2,
                "selected_route_index": 0,
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "success")
        for key in (
            "simulation_config",
            "scenario",
            "multipliers",
            "additional_delay",
            "delay_percentage",
            "baseline_journey",
            "simulated_journey",
            "baseline_fare_results",
            "simulated_fare_results",
            "baseline_recommendations",
            "simulated_recommendations",
            "comparison_summary",
            "disclaimer",
            "simulation_disclaimer",
        ):
            self.assertIn(key, data)

        raw_text = resp.get_data(as_text=True)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_SERVER_KEY, raw_text)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_BROWSER_KEY, raw_text)

        # Validation error cases -> 400
        for bad_payload in (
            {},
            {"routes": [], "vehicle": "cab"},
            {"routes": [{"distance_km": -1, "duration_minutes": 10}], "vehicle": "cab"},
            {"routes": [{"distance_km": 5, "duration_minutes": 10}], "vehicle": "invalid"},
            {"routes": [{"distance_km": 5, "duration_minutes": 10}], "vehicle": "cab", "traffic": "tornado"},
            {"routes": [{"distance_km": 5, "duration_minutes": 10}], "vehicle": "cab", "weather": "fog"},
            {"routes": [{"distance_km": 5, "duration_minutes": 10}], "vehicle": "cab", "demand_multiplier": 2.5},
            {"routes": [{"distance_km": 5, "duration_minutes": 10}], "vehicle": "cab", "selected_route_index": 99},
        ):
            bad_resp = self.client.post("/api/simulate", json=bad_payload)
            self.assertEqual(bad_resp.status_code, 400)
            self.assertEqual(bad_resp.get_json()["status"], "error")

    def test_22_23_frontend_simulator_rendering_stale_state_and_reset_to_baseline(self) -> None:
        if not shutil.which("node"):
            self.skipTest("Node.js not available for JS execution verification")

        fare_svc = FareService()
        rec_svc = RecommendationService(fare_service=fare_svc)
        sim_svc = SimulationService(fare_service=fare_svc, recommendation_service=rec_svc)
        routes_data = [
            {"route_index": 0, "route_name": "Connaught Cir", "distance_km": 10.0, "duration_minutes": 20.0},
        ]
        sim_heavy = {
            "status": "success",
            **sim_svc.simulate(routes_data, "cab", "heavy", "rainy", 1.5),
        }
        sim_baseline = {
            "status": "success",
            **sim_svc.simulate(routes_data, "cab", "normal", "clear", 1.0),
        }
        cmp_payload = {"status": "success", **fare_svc.calculate_all_combinations(10.0, 20.0, 1.0, "cab")}
        rec_payload = {"status": "success", **rec_svc.recommend(routes_data, "cab", 1.0)}

        app_js_path = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"
        harness = f"""
const fs = require('fs');
const vm = require('vm');

function makeEl(id, tagName = 'div') {{
  const listeners = {{}};
  const attrs = {{}};
  const classes = new Set();
  const children = [];
  const el = {{
    id, tagName, value: '', textContent: '', hidden: false, disabled: false, checked: false, children,
    classList: {{
      add(name) {{ classes.add(name); }},
      remove(name) {{ classes.delete(name); }},
      toggle(name, force) {{
        if (force === undefined) {{ if (classes.has(name)) classes.delete(name); else classes.add(name); }}
        else if (force) classes.add(name); else classes.delete(name);
      }},
      contains(name) {{ return classes.has(name); }},
    }},
    set className(v) {{ classes.clear(); String(v).split(/\\s+/).filter(Boolean).forEach(c => classes.add(c)); }},
    get className() {{ return [...classes].join(' '); }},
    setAttribute(k, v) {{ attrs[k] = String(v); }},
    getAttribute(k) {{ return attrs[k]; }},
    addEventListener(type, fn) {{ (listeners[type] = listeners[type] || []).push(fn); }},
    dispatchEvent(evt) {{ (listeners[evt.type] || []).forEach(fn => fn(evt)); }},
    appendChild(child) {{ children.push(child); return child; }},
    querySelectorAll(sel) {{
      if (sel === 'input[name="vehicle"]') return vehicleRadios;
      return [];
    }},
    querySelector(sel) {{
      if (sel === 'input[name="vehicle"]:checked') return vehicleRadios.find(r => r.checked) || vehicleRadios[0];
      return null;
    }},
    contains() {{ return false; }},
    scrollIntoView() {{}},
    set innerHTML(v) {{ if (v === '') children.length = 0; }},
  }};
  return el;
}}

const vehicleRadios = ['bike', 'auto', 'cab'].map((v) => {{
  const r = makeEl('veh-' + v, 'input');
  r.value = v;
  r.checked = v === 'cab';
  return r;
}});

const elements = {{}};
[
  'app-sidebar','sidebar-backdrop','sidebar-open-btn','sidebar-close-btn',
  'health-check-btn','health-dot','health-label','compare-form',
  'pickup-input','destination-input','pickup-suggestions','destination-suggestions',
  'pickup-spinner','destination-spinner','pickup-status','destination-status',
  'swap-locations-btn','compare-submit-btn','compare-submit-label','form-feedback',
  'demand-multiplier-range','demand-multiplier-input','demand-multiplier-badge',
  'sim-traffic-select','sim-weather-select','sim-demand-readout','sim-status-banner',
  'sim-run-btn','sim-run-label','sim-reset-btn',
  'simulator-results-panel','sim-results-subtitle','sim-results-badge','sim-feedback',
  'sim-results-body','sim-baseline-duration','sim-simulated-duration',
  'sim-duration-multipliers-meta','sim-additional-delay','sim-delay-percent',
  'sim-impact-summary','sim-fare-comparison-tbody',
  'sim-rec-cheapest-base','sim-rec-cheapest-sim','sim-rec-fastest-base','sim-rec-fastest-sim',
  'sim-rec-best-base','sim-rec-best-sim',
  'route-distance-value','route-duration-value','route-alternatives-bar',
  'route-alternatives-list','fare-feedback','fare-results-subtitle','provider-cards-grid',
  'all-combinations-section','all-combinations-tbody','combinations-meta',
  'rec-cheapest-card','rec-cheapest-badge','rec-cheapest-title','rec-cheapest-meta','rec-cheapest-reason',
  'rec-fastest-card','rec-fastest-badge','rec-fastest-title','rec-fastest-meta','rec-fastest-reason',
  'rec-best-card','rec-best-badge','rec-best-title','rec-best-meta','rec-best-reason',
  'map-empty-overlay','map-loading-overlay','map-error-overlay','map-error-text','route-map'
].forEach(id => {{ elements[id] = makeEl(id); }});
elements['demand-multiplier-range'].value = '1.0';
elements['demand-multiplier-input'].value = '1.0';
elements['sim-traffic-select'].value = 'normal';
elements['sim-weather-select'].value = 'clear';
elements['provider-cards-grid'].querySelector = () => null;

const simCalls = [];
const simHeavy = {json.dumps(sim_heavy)};
const simBaseline = {json.dumps(sim_baseline)};
const cmpPayload = {json.dumps(cmp_payload)};
const recPayload = {json.dumps(rec_payload)};

const sandbox = {{
  console, setTimeout, clearTimeout, AbortController,
  document: {{
    getElementById: (id) => elements[id] || null,
    createElement: (tag) => makeEl(tag, tag),
    createTextNode: (t) => ({{ textContent: t }}),
    addEventListener: () => {{}},
  }},
  window: {{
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
  }},
  fetch: async (url, opts) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 7 }}) }};
    if (url.startsWith('/api/locations/autocomplete')) {{
      return {{
        ok: true, status: 200,
        json: async () => ({{ status: 'success', results: [{{ display_name: url, latitude: url.includes('A') ? 28.6 : 28.7, longitude: 77.2 }}] }}),
      }};
    }}
    if (url === '/api/routes') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          route: {{
            distance_km: 10.0, duration_minutes: 20.0, summary: 'Connaught Cir',
            geometry: {{ type: 'LineString', coordinates: [[77.2, 28.6], [77.2, 28.7]] }},
            route_coordinates: [[28.6, 77.2], [28.7, 77.2]],
            alternatives: [],
          }},
        }}),
      }};
    }}
    if (url === '/api/compare') return {{ ok: true, status: 200, json: async () => cmpPayload }};
    if (url === '/api/recommend') return {{ ok: true, status: 200, json: async () => recPayload }};
    if (url === '/api/simulate') {{
      const body = JSON.parse(opts.body);
      simCalls.push(body);
      return {{
        ok: true, status: 200,
        json: async () => (body.traffic === 'normal' ? simBaseline : simHeavy),
      }};
    }}
    throw new Error('Unexpected fetch: ' + url);
  }},
}};
sandbox.window.document = sandbox.document;
vm.runInNewContext(fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8'), sandbox);

(async () => {{
  elements['pickup-input'].value = 'Point A';
  elements['pickup-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  elements['pickup-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});

  elements['destination-input'].value = 'Point B';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  elements['destination-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});

  elements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 70));

  // Run Heavy + Rainy + 1.5x simulation
  elements['sim-traffic-select'].value = 'heavy';
  elements['sim-weather-select'].value = 'rainy';
  elements['demand-multiplier-range'].value = '1.5';
  elements['demand-multiplier-range'].dispatchEvent({{ type: 'input' }});
  elements['sim-run-btn'].dispatchEvent({{ type: 'click' }});
  await new Promise(r => setTimeout(r, 70));

  if (simCalls.length !== 1) throw new Error('Expected 1 simulate call');
  if (elements['sim-baseline-duration'].textContent !== '20.0 min') throw new Error('Wrong baseline duration');
  if (elements['sim-simulated-duration'].textContent !== '34.5 min') throw new Error('Wrong simulated duration');
  if (elements['sim-additional-delay'].textContent !== '+14.5 min') throw new Error('Wrong delay');
  if (elements['sim-delay-percent'].textContent !== '+72.5%') throw new Error('Wrong delay %');
  if (elements['sim-fare-comparison-tbody'].children.length !== 3) throw new Error('Expected 3 provider delta rows');

  // Changing input marks results stale without hiding previous view silently
  elements['sim-traffic-select'].value = 'moderate';
  elements['sim-traffic-select'].dispatchEvent({{ type: 'change' }});
  if (!elements['simulator-results-panel'].classList.contains('sim-stale')) throw new Error('Expected stale state');
  if (elements['sim-status-banner'].hidden) throw new Error('Expected stale banner visible');

  // Reset to Baseline restores Normal/Clear/1.0x and clears stale state
  elements['sim-reset-btn'].dispatchEvent({{ type: 'click' }});
  await new Promise(r => setTimeout(r, 70));

  if (elements['sim-traffic-select'].value !== 'normal') throw new Error('Traffic not reset');
  if (elements['sim-weather-select'].value !== 'clear') throw new Error('Weather not reset');
  if (elements['demand-multiplier-input'].value !== '1.0') throw new Error('Demand not reset');
  if (elements['sim-additional-delay'].textContent !== '+0.0 min') throw new Error('Baseline reset did not clear delay');
  if (elements['simulator-results-panel'].classList.contains('sim-stale')) throw new Error('Stale state not cleared on reset');
  console.log('MILESTONE7_UI_OK');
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
        self.assertIn("MILESTONE7_UI_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
