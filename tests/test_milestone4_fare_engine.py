"""Milestone 4 tests: Centralized pricing configuration, FareService, POST /api/compare, and UI."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import MagicMock, patch

from ridecompare import create_app
from ridecompare.config import GoogleMapsTestingConfig, TestingConfig
from ridecompare.pricing_config import PRICING_MODELS, PROVIDER_ORDER, VEHICLE_ORDER
from ridecompare.services.fare_service import FareService, FareValidationError


def _mock_response(status_code: int = 200, json_data=None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    return resp


class FareServiceUnitTestCase(unittest.TestCase):
    """Unit tests covering all 16 Milestone 4 fare calculation requirements."""

    def setUp(self) -> None:
        self.service = FareService()

    def test_1_typical_bike_journey(self) -> None:
        # Uber Bike: Base=15, Per km=5.0, Per min=1.0, Min=25
        # 10 km, 25 min, demand=1.0 -> 15 + 50 + 25 = 90.00
        res = self.service.calculate_fare("uber", "bike", 10.0, 25.0, demand_multiplier=1.0)
        self.assertEqual(res["provider"], "uber")
        self.assertEqual(res["vehicle"], "bike")
        self.assertEqual(res["currency"], "INR")
        self.assertEqual(res["breakdown"]["base_fare"], 15.0)
        self.assertEqual(res["breakdown"]["distance_charge"], 50.0)
        self.assertEqual(res["breakdown"]["time_charge"], 25.0)
        self.assertEqual(res["breakdown"]["raw_fare"], 90.0)
        self.assertFalse(res["breakdown"]["minimum_fare_applied"])
        self.assertEqual(res["breakdown"]["minimum_fare_adjustment"], 0.0)
        self.assertEqual(res["breakdown"]["demand_adjustment"], 0.0)
        self.assertEqual(res["breakdown"]["additional_fixed_charges"], 0.0)
        self.assertEqual(res["estimated_fare"], 90.0)

    def test_2_typical_auto_journey(self) -> None:
        # Ola Auto: Base=20, Per km=9.5, Per min=1.4, Min=35
        # 8 km, 20 min, demand=1.0 -> 20 + 76 + 28 = 124.00
        res = self.service.calculate_fare("ola", "auto", 8.0, 20.0, demand_multiplier=1.0)
        self.assertEqual(res["breakdown"]["base_fare"], 20.0)
        self.assertEqual(res["breakdown"]["distance_charge"], 76.0)
        self.assertEqual(res["breakdown"]["time_charge"], 28.0)
        self.assertEqual(res["estimated_fare"], 124.0)

    def test_3_typical_cab_journey(self) -> None:
        # Rapido Cab: Base=40, Per km=11.5, Per min=1.8, Min=70
        # 12 km, 30 min, demand=1.0 -> 40 + 138 + 54 = 232.00
        res = self.service.calculate_fare("rapido", "cab", 12.0, 30.0, demand_multiplier=1.0)
        self.assertEqual(res["breakdown"]["base_fare"], 40.0)
        self.assertEqual(res["breakdown"]["distance_charge"], 138.0)
        self.assertEqual(res["breakdown"]["time_charge"], 54.0)
        self.assertEqual(res["estimated_fare"], 232.0)

    def test_4_all_nine_provider_category_combinations(self) -> None:
        self.assertEqual(len(PRICING_MODELS), 9)
        all_res = self.service.calculate_all_combinations(distance_km=10.0, duration_minutes=20.0)
        self.assertEqual(all_res["combinations_count"], 9)
        self.assertEqual(len(all_res["results"]), 9)

        seen_pairs = {(item["provider"], item["vehicle"]) for item in all_res["results"]}
        expected_pairs = {(p, v) for p in PROVIDER_ORDER for v in VEHICLE_ORDER}
        self.assertEqual(seen_pairs, expected_pairs)

        expected_totals = {
            ("uber", "bike"): 85.0,    # 15 + 50 + 20
            ("uber", "auto"): 145.0,   # 25 + 90 + 30
            ("uber", "cab"): 210.0,    # 50 + 120 + 40
            ("ola", "bike"): 85.0,     # 12 + 55 + 18
            ("ola", "auto"): 143.0,    # 20 + 95 + 28
            ("ola", "cab"): 206.0,     # 45 + 125 + 36
            ("rapido", "bike"): 76.0,  # 10 + 50 + 16
            ("rapido", "auto"): 134.0, # 18 + 90 + 26
            ("rapido", "cab"): 191.0,  # 40 + 115 + 36
        }
        for item in all_res["results"]:
            key = (item["provider"], item["vehicle"])
            self.assertEqual(item["estimated_fare"], expected_totals[key])

    def test_5_minimum_fare_enforcement(self) -> None:
        # Uber Cab: Base=50, 1.0 km * 12 = 12, 5.0 min * 2 = 10 -> Raw=72 < Min=75
        res = self.service.calculate_fare("uber", "cab", 1.0, 5.0, demand_multiplier=1.0)
        b = res["breakdown"]
        self.assertEqual(b["raw_fare"], 72.0)
        self.assertTrue(b["minimum_fare_applied"])
        self.assertEqual(b["minimum_fare_adjustment"], 3.0)
        self.assertEqual(b["fare_before_demand"], 75.0)
        self.assertEqual(b["final_fare"], 75.0)

        # Minimum fare must be applied BEFORE demand multiplier
        res_surge = self.service.calculate_fare("uber", "cab", 1.0, 5.0, demand_multiplier=1.5)
        self.assertEqual(res_surge["breakdown"]["fare_before_demand"], 75.0)
        self.assertEqual(res_surge["breakdown"]["demand_adjustment"], 37.5)
        self.assertEqual(res_surge["estimated_fare"], 112.5)

    def test_6_7_8_demand_multipliers_1_0_1_5_2_0(self) -> None:
        # Uber Bike 10 km, 25 min -> Fare Before Demand = 90.00
        r1 = self.service.calculate_fare("uber", "bike", 10.0, 25.0, demand_multiplier=1.0)
        r15 = self.service.calculate_fare("uber", "bike", 10.0, 25.0, demand_multiplier=1.5)
        r2 = self.service.calculate_fare("uber", "bike", 10.0, 25.0, demand_multiplier=2.0)

        self.assertEqual(r1["estimated_fare"], 90.0)
        self.assertEqual(r1["breakdown"]["demand_adjustment"], 0.0)
        self.assertEqual(r15["estimated_fare"], 135.0)
        self.assertEqual(r15["breakdown"]["demand_adjustment"], 45.0)
        self.assertEqual(r2["estimated_fare"], 180.0)
        self.assertEqual(r2["breakdown"]["demand_adjustment"], 90.0)

    def test_9_zero_distance_handled_safely(self) -> None:
        res = self.service.calculate_fare("rapido", "bike", 0.0, 0.0, demand_multiplier=1.0)
        self.assertEqual(res["breakdown"]["distance_charge"], 0.0)
        self.assertEqual(res["breakdown"]["time_charge"], 0.0)
        self.assertEqual(res["breakdown"]["raw_fare"], 10.0)
        self.assertTrue(res["breakdown"]["minimum_fare_applied"])
        self.assertEqual(res["estimated_fare"], 20.0)

    def test_10_negative_distance_rejected(self) -> None:
        for bad_dist in (-0.1, -15, "-5"):
            with self.subTest(distance=bad_dist):
                with self.assertRaises(FareValidationError):
                    self.service.calculate_fare("uber", "bike", bad_dist, 10.0)

    def test_11_invalid_duration_rejected(self) -> None:
        for bad_dur in (-1, -0.5, "abc", None, True, float("nan"), float("inf")):
            with self.subTest(duration=bad_dur):
                with self.assertRaises(FareValidationError):
                    self.service.calculate_fare("uber", "bike", 5.0, bad_dur)

    def test_12_invalid_provider_rejected(self) -> None:
        for bad_provider in ("lyft", "", None, 123):
            with self.subTest(provider=bad_provider):
                with self.assertRaises(FareValidationError):
                    self.service.calculate_fare(bad_provider, "bike", 5.0, 10.0)

    def test_13_invalid_vehicle_category_rejected(self) -> None:
        for bad_vehicle in ("bus", "suv", "", None, 42):
            with self.subTest(vehicle=bad_vehicle):
                with self.assertRaises(FareValidationError):
                    self.service.calculate_fare("uber", bad_vehicle, 5.0, 10.0)

    def test_invalid_demand_multiplier_rejected(self) -> None:
        for bad_demand in (0.9, 2.1, -1.0, "surge", True, float("nan")):
            with self.subTest(demand=bad_demand):
                with self.assertRaises(FareValidationError):
                    self.service.calculate_fare("uber", "bike", 5.0, 10.0, demand_multiplier=bad_demand)

    def test_14_currency_rounding_with_decimal_precision(self) -> None:
        # Ola Bike: Base=12, Per km=5.5, Per min=0.9
        # 7.33 km * 5.5 = 40.315 -> 40.32 (ROUND_HALF_UP)
        # 17.55 min * 0.9 = 15.795 -> 15.80 (ROUND_HALF_UP)
        # Raw = 12.00 + 40.32 + 15.80 = 68.12
        # Demand 1.15 -> 68.12 * 1.15 = 78.338 -> 78.34
        res = self.service.calculate_fare("ola", "bike", 7.33, 17.55, demand_multiplier=1.15)
        b = res["breakdown"]
        self.assertEqual(b["distance_charge"], 40.32)
        self.assertEqual(b["time_charge"], 15.80)
        self.assertEqual(b["raw_fare"], 68.12)
        self.assertEqual(b["fare_after_demand"], 78.34)
        self.assertEqual(b["final_fare"], 78.34)

    def test_16_correct_fare_breakdown_totals_across_all_combinations(self) -> None:
        all_res = self.service.calculate_all_combinations(
            distance_km=4.87,
            duration_minutes=14.3,
            demand_multiplier=1.35,
        )
        for item in all_res["results"]:
            b = item["breakdown"]
            reconstructed = (
                Decimal(str(b["base_fare"]))
                + Decimal(str(b["distance_charge"]))
                + Decimal(str(b["time_charge"]))
                + Decimal(str(b["minimum_fare_adjustment"]))
                + Decimal(str(b["demand_adjustment"]))
                + Decimal(str(b["additional_fixed_charges"]))
            )
            self.assertEqual(reconstructed, Decimal(str(b["final_fare"])))
            self.assertGreaterEqual(b["final_fare"], 0.0)


class CompareApiIntegrationTestCase(unittest.TestCase):
    """API tests for POST /api/compare and frontend integration."""

    def setUp(self) -> None:
        self.app = create_app(GoogleMapsTestingConfig)
        self.client = self.app.test_client()

    def test_compare_api_with_direct_distance_and_duration(self) -> None:
        resp = self.client.post(
            "/api/compare",
            json={
                "distance_km": 10.0,
                "duration_minutes": 25.0,
                "vehicle": "bike",
                "demand_multiplier": 1.5,
                "route": {"summary": "Connaught Cir", "route_index": 0},
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["currency"], "INR")
        self.assertTrue(data["is_estimate"])
        self.assertIn("mathematical estimates", data["disclaimer"].lower())
        self.assertEqual(data["selected_vehicle"], "bike")
        self.assertEqual(data["combinations_count"], 9)
        self.assertEqual(len(data["results"]), 9)
        self.assertEqual(data["route"]["summary"], "Connaught Cir")
        self.assertEqual(data["journey"]["demand_multiplier"], 1.5)

        uber_bike = next(
            x for x in data["results"] if x["provider"] == "uber" and x["vehicle"] == "bike"
        )
        self.assertEqual(uber_bike["estimated_fare"], 135.0)

        raw_text = resp.get_data(as_text=True)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_SERVER_KEY, raw_text)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_BROWSER_KEY, raw_text)

    def test_compare_api_can_route_via_pickup_and_destination(self) -> None:
        routes_payload = {
            "routes": [
                {
                    "distanceMeters": 10000,
                    "duration": "1200s",
                    "description": "Ring Rd",
                    "routeLabels": ["DEFAULT_ROUTE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [[77.20, 28.60], [77.25, 28.65]],
                        }
                    },
                }
            ]
        }
        with patch.object(
            self.app.extensions["routing_service"]._session,
            "post",
            return_value=_mock_response(200, routes_payload),
        ):
            resp = self.client.post(
                "/api/compare",
                json={
                    "pickup": {"latitude": 28.60, "longitude": 77.20},
                    "destination": {"latitude": 28.65, "longitude": 77.25},
                    "demand_multiplier": 1.0,
                },
            )

        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["journey"]["distance_km"], 10.0)
        self.assertEqual(data["journey"]["duration_minutes"], 20.0)
        self.assertEqual(data["route"]["summary"], "Ring Rd")
        self.assertEqual(len(data["results"]), 9)

    def test_15_compare_api_validation_errors(self) -> None:
        bad_payloads = [
            "not-json",
            {},
            {"distance_km": -5, "duration_minutes": 10},
            {"distance_km": 5, "duration_minutes": -1},
            {"distance_km": 5, "duration_minutes": 10, "demand_multiplier": 2.5},
            {"distance_km": 5, "duration_minutes": 10, "demand_multiplier": 0.5},
            {"distance_km": 5, "duration_minutes": 10, "vehicle": "helicopter"},
            {"pickup": {"latitude": 99, "longitude": 77}, "destination": {"latitude": 28.6, "longitude": 77.2}},
        ]
        for body in bad_payloads:
            with self.subTest(body=body):
                if isinstance(body, str):
                    resp = self.client.post("/api/compare", data=body, content_type="application/json")
                else:
                    resp = self.client.post("/api/compare", json=body)
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.get_json()["status"], "error")

    def test_home_page_renders_milestone4_controls_and_disclaimer(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("demand-multiplier-input", html)
        self.assertIn("all-combinations-section", html)
        self.assertIn(
            "All fares are mathematical estimates based on configurable model assumptions. Actual provider fares may differ.",
            html,
        )

    def test_frontend_app_js_renders_backend_fares_and_switches_vehicle_and_demand(self) -> None:
        if not shutil.which("node"):
            self.skipTest("Node.js not available for JS execution verification")

        service = FareService()
        compare_10km_1x = {"status": "success", **service.calculate_all_combinations(10.0, 25.0, 1.0, "bike")}
        compare_10km_15x = {"status": "success", **service.calculate_all_combinations(10.0, 25.0, 1.5, "auto")}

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
    id,
    tagName,
    value: '',
    textContent: '',
    hidden: false,
    disabled: false,
    checked: false,
    children,
    classList: {{
      add(name) {{ classes.add(name); }},
      remove(name) {{ classes.delete(name); }},
      toggle(name, force) {{
        if (force === undefined) {{
          if (classes.has(name)) classes.delete(name); else classes.add(name);
        }} else if (force) classes.add(name); else classes.delete(name);
      }},
      contains(name) {{ return classes.has(name); }},
    }},
    set className(v) {{
      classes.clear();
      String(v).split(/\\s+/).filter(Boolean).forEach(c => classes.add(c));
    }},
    get className() {{ return [...classes].join(' '); }},
    setAttribute(k, v) {{ attrs[k] = String(v); }},
    getAttribute(k) {{ return attrs[k]; }},
    addEventListener(type, fn) {{ (listeners[type] = listeners[type] || []).push(fn); }},
    dispatchEvent(evt) {{ (listeners[evt.type] || []).forEach(fn => fn(evt)); }},
    appendChild(child) {{ children.push(child); return child; }},
    querySelectorAll(sel) {{
      if (sel === 'input[name="vehicle"]') return vehicleRadios;
      if (sel === '[data-provider-card]') return Object.values(providerCards);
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

const vehicleRadios = ['bike', 'auto', 'cab'].map((v, i) => {{
  const r = makeEl('veh-' + v, 'input');
  r.value = v;
  r.checked = i === 0;
  return r;
}});

const providerCards = {{}};
['uber', 'ola', 'rapido'].forEach(p => {{
  const card = makeEl('card-' + p, 'article');
  const badge = makeEl('badge-' + p, 'span');
  const amount = makeEl('amt-' + p, 'span');
  const caption = makeEl('cap-' + p, 'span');
  const breakdown = makeEl('brk-' + p, 'div');
  const skeleton = makeEl('sk-' + p, 'div');
  card.querySelector = (sel) => ({{
    '[data-vehicle-badge]': badge,
    '[data-fare-amount]': amount,
    '[data-fare-caption]': caption,
    '[data-fare-breakdown]': breakdown,
    '[data-fare-skeleton]': skeleton,
  }})[sel] || null;
  card._parts = {{ badge, amount, caption, breakdown, skeleton }};
  providerCards[p] = card;
}});

const elements = {{}};
[
  'app-sidebar','sidebar-backdrop','sidebar-open-btn','sidebar-close-btn',
  'health-check-btn','health-dot','health-label','compare-form',
  'pickup-input','destination-input','pickup-suggestions','destination-suggestions',
  'pickup-spinner','destination-spinner','pickup-status','destination-status',
  'swap-locations-btn','compare-submit-btn','compare-submit-label','form-feedback',
  'demand-multiplier-range','demand-multiplier-input','demand-multiplier-badge',
  'route-distance-value','route-duration-value','route-alternatives-bar',
  'route-alternatives-list','fare-feedback','fare-results-subtitle','provider-cards-grid',
  'all-combinations-section','all-combinations-tbody','combinations-meta',
  'map-empty-overlay','map-loading-overlay','map-error-overlay','map-error-text','route-map'
].forEach(id => {{ elements[id] = makeEl(id); }});
elements['demand-multiplier-range'].value = '1.0';
elements['demand-multiplier-input'].value = '1.0';
elements['provider-cards-grid'].querySelector = (sel) => {{
  const m = sel.match(/\\[data-provider-card="([^"]+)"\\]/);
  return m ? providerCards[m[1]] : null;
}};

const compareCalls = [];
const payload1x = {json.dumps(compare_10km_1x)};
const payload15x = {json.dumps(compare_10km_15x)};

const sandbox = {{
  console,
  setTimeout,
  clearTimeout,
  AbortController,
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
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 4 }}) }};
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
            distance_km: 10.0,
            duration_minutes: 25.0,
            geometry: {{ type: 'LineString', coordinates: [[77.2, 28.6], [77.2, 28.7]] }},
            route_coordinates: [[28.6, 77.2], [28.7, 77.2]],
            alternatives: [],
          }},
        }}),
      }};
    }}
    if (url === '/api/compare') {{
      const body = JSON.parse(opts.body);
      compareCalls.push(body);
      return {{
        ok: true, status: 200,
        json: async () => (body.demand_multiplier >= 1.5 ? payload15x : payload1x),
      }};
    }}
    if (url === '/api/recommend') {{
      return {{ ok: true, status: 200, json: async () => ({{ status: 'success', rankings: [] }}) }};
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
  await new Promise(r => setTimeout(r, 60));

  if (compareCalls.length !== 1) throw new Error('Expected 1 compare call');
  if (providerCards.uber._parts.amount.textContent !== '₹90.00') throw new Error('Expected Uber Bike ₹90.00');
  if (providerCards.uber._parts.skeleton.hidden !== true) throw new Error('Expected skeleton hidden after fare render');
  if (elements['all-combinations-tbody'].children.length !== 9) throw new Error('Expected 9 rows in table');

  // Switch vehicle to Auto and demand to 1.5x
  vehicleRadios[0].checked = false;
  vehicleRadios[1].checked = true;
  elements['demand-multiplier-range'].value = '1.5';
  elements['demand-multiplier-range'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 60));

  if (compareCalls.length !== 2) throw new Error('Expected 2nd compare call on demand change');
  if (providerCards.uber._parts.badge.textContent !== 'Auto') throw new Error('Badge did not update to Auto');
  if (providerCards.uber._parts.amount.textContent !== '₹228.75') throw new Error('Expected Uber Auto 1.5x ₹228.75, got ' + providerCards.uber._parts.amount.textContent);
  console.log('MILESTONE4_UI_OK');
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
        self.assertIn("MILESTONE4_UI_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
