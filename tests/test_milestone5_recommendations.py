"""Milestone 5 tests: Intelligent multi-factor recommendation engine, API, and frontend."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import MagicMock, patch

from ridecompare import create_app
from ridecompare.config import GoogleMapsTestingConfig
from ridecompare.pricing_config import RECOMMENDATION_WEIGHTS
from ridecompare.services.fare_service import FareService
from ridecompare.services.recommendation_service import (
    RecommendationService,
    RecommendationValidationError,
)


def _mock_response(status_code: int = 200, json_data=None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    return resp


class RecommendationServiceUnitTestCase(unittest.TestCase):
    """Unit tests covering all Milestone 5 scoring, normalization, tie, and validation rules."""

    def setUp(self) -> None:
        self.fare_service = FareService()
        self.service = RecommendationService(fare_service=self.fare_service)

    def test_1_2_3_4_5_10_11_15_multiple_routes_providers_and_normalized_scoring(self) -> None:
        # Route 0 (Primary): 10.0 km, 25.0 min
        # Route 1 (Alt 1):   12.0 km, 20.0 min (faster, slightly longer)
        # Vehicle: cab
        # Route 0 cab fares: Uber=220, Ola=215, Rapido=200
        # Route 1 cab fares: Uber=234, Ola=231, Rapido=214
        # Min fare = 200 (Rapido Route 0), Max fare = 234 (Uber Route 1), span = 34
        # Min dur = 20.0 (Route 1), Max dur = 25.0 (Route 0), span = 5.0
        # Rapido Route 0: P=0.0, T=1.0 -> Score = 0.3750
        # Rapido Route 1: P=(214-200)/34 = 0.4118, T=0.0 -> Score = 0.625 * 0.4118 = 0.2574
        routes = [
            {"route_index": 0, "route_name": "Connaught Cir", "distance_km": 10.0, "duration_minutes": 25.0},
            {"route_index": 1, "route_name": "Outer Ring Rd", "distance_km": 12.0, "duration_minutes": 20.0},
        ]
        res = self.service.recommend(routes=routes, vehicle="cab", demand_multiplier=1.0)

        self.assertEqual(res["selected_vehicle"], "cab")
        self.assertEqual(res["routes_evaluated"], 2)
        self.assertEqual(res["candidates_count"], 6)

        # 1. Cheapest
        cheapest = res["cheapest"]
        self.assertEqual(cheapest["provider"], "rapido")
        self.assertEqual(cheapest["route_index"], 0)
        self.assertEqual(cheapest["estimated_fare"], 200.0)
        self.assertEqual(cheapest["max_fare"], 234.0)
        self.assertEqual(cheapest["difference_from_max"], 34.0)
        self.assertFalse(cheapest["is_tied"])

        # 2. Fastest
        fastest = res["fastest"]
        self.assertEqual(fastest["route_index"], 1)
        self.assertEqual(fastest["route_name"], "Outer Ring Rd")
        self.assertEqual(fastest["duration_minutes"], 20.0)
        self.assertEqual(len(fastest["provider_models"]), 3)
        self.assertFalse(fastest["is_tied"])

        # 10 & 11. Availability excluded & active weights renormalized to 62.5% / 37.5%
        weights = res["score_weights"]
        self.assertEqual(weights["configured"]["price"], float(RECOMMENDATION_WEIGHTS["price"]))
        self.assertEqual(weights["configured"]["duration"], float(RECOMMENDATION_WEIGHTS["duration"]))
        self.assertEqual(weights["configured"]["availability"], float(RECOMMENDATION_WEIGHTS["availability"]))
        self.assertEqual(weights["active"]["price"], 0.625)
        self.assertEqual(weights["active"]["duration"], 0.375)
        self.assertIsNone(weights["active"]["availability"])
        self.assertEqual(weights["availability_status"], "unavailable")

        # 3, 4, 5. Best Overall & exact normalized scores
        best = res["best_overall"]
        self.assertEqual(best["provider"], "rapido")
        self.assertEqual(best["route_index"], 1)
        self.assertAlmostEqual(best["scores"]["normalized_price"], 0.4118, places=4)
        self.assertAlmostEqual(best["scores"]["normalized_duration"], 0.0, places=4)
        self.assertIsNone(best["scores"]["normalized_availability"])
        self.assertAlmostEqual(best["scores"]["weighted_score"], 0.2574, places=4)

        rapido_r0 = next(
            c for c in res["rankings"] if c["provider"] == "rapido" and c["route_index"] == 0
        )
        self.assertAlmostEqual(rapido_r0["scores"]["normalized_price"], 0.0, places=4)
        self.assertAlmostEqual(rapido_r0["scores"]["normalized_duration"], 1.0, places=4)
        self.assertAlmostEqual(rapido_r0["scores"]["weighted_score"], 0.375, places=4)

    def test_6_equal_fares_handled_without_arbitrary_claim(self) -> None:
        # For Bike 10 km, 20 min:
        # Uber = 15 + 50 + 20 = 85.00
        # Ola  = 12 + 55 + 18 = 85.00
        # Rapido = 10 + 50 + 16 = 76.00 (single route cheapest is Rapido)
        # Use custom tied tariffs so two providers tie for lowest fare
        from ridecompare.pricing_config import PRICING_MODELS, FareTariffProfile

        tied_models = dict(PRICING_MODELS)
        tied_models[("rapido", "bike")] = FareTariffProfile(
            provider_id="rapido",
            provider_name="Rapido",
            provider_model_label="Rapido-inspired Pricing Model",
            vehicle_id="bike",
            vehicle_name="Bike",
            base_fare=Decimal("15.00"),
            per_km_rate=Decimal("5.00"),
            per_minute_rate=Decimal("1.00"),
            minimum_fare=Decimal("25.00"),
        )
        svc = RecommendationService(fare_service=FareService(pricing_models=tied_models))
        res = svc.recommend(
            routes=[{"distance_km": 10.0, "duration_minutes": 20.0, "route_name": "Main Rd"}],
            vehicle="bike",
        )
        cheapest = res["cheapest"]
        self.assertTrue(cheapest["is_tied"])
        self.assertEqual(len(cheapest["tied_options"]), 3)  # Uber, Ola, Rapido all at 85.00
        self.assertIn("Tied lowest estimated fare", cheapest["explanation"])
        self.assertEqual(cheapest["difference_from_max"], 0.0)

    def test_7_equal_durations_return_all_tied_fastest_routes(self) -> None:
        routes = [
            {"route_index": 0, "route_name": "Route A", "distance_km": 10.0, "duration_minutes": 25.0},
            {"route_index": 1, "route_name": "Route B", "distance_km": 11.5, "duration_minutes": 25.0},
            {"route_index": 2, "route_name": "Route C", "distance_km": 13.0, "duration_minutes": 32.0},
        ]
        res = self.service.recommend(routes=routes, vehicle="auto")
        fastest = res["fastest"]
        self.assertTrue(fastest["is_tied"])
        self.assertEqual(len(fastest["tied_routes"]), 2)
        self.assertEqual([r["route_name"] for r in fastest["tied_routes"]], ["Route A", "Route B"])
        self.assertIn("Tied lowest", fastest["explanation"])

    def test_8_9_equal_overall_scores_and_zero_division_protection(self) -> None:
        # All fares equal AND all durations equal (e.g. very short 0.5 km, 2 min Cab trip where min fare 75 applies or identical min fares)
        from ridecompare.pricing_config import PRICING_MODELS, FareTariffProfile

        flat_models = dict(PRICING_MODELS)
        for p_id in ("uber", "ola", "rapido"):
            flat_models[(p_id, "cab")] = FareTariffProfile(
                provider_id=p_id,
                provider_name=p_id.title(),
                provider_model_label=f"{p_id.title()}-inspired Pricing Model",
                vehicle_id="cab",
                vehicle_name="Cab",
                base_fare=Decimal("40.00"),
                per_km_rate=Decimal("10.00"),
                per_minute_rate=Decimal("1.00"),
                minimum_fare=Decimal("75.00"),
            )
        svc = RecommendationService(fare_service=FareService(pricing_models=flat_models))
        res = svc.recommend(
            routes=[{"distance_km": 1.0, "duration_minutes": 2.0, "route_name": "Short Trip"}],
            vehicle="cab",
        )
        # Max == Min for both fare and duration -> normalized scores must safely be 0.0
        best = res["best_overall"]
        self.assertTrue(best["is_tied"])
        self.assertEqual(len(best["tied_options"]), 3)
        self.assertEqual(best["scores"]["normalized_price"], 0.0)
        self.assertEqual(best["scores"]["normalized_duration"], 0.0)
        self.assertEqual(best["scores"]["weighted_score"], 0.0)

    def test_12_13_invalid_vehicle_and_invalid_route_inputs_rejected(self) -> None:
        valid_routes = [{"distance_km": 5.0, "duration_minutes": 10.0}]
        for bad_vehicle in ("bus", "", None, 123):
            with self.subTest(vehicle=bad_vehicle):
                with self.assertRaises(RecommendationValidationError):
                    self.service.recommend(routes=valid_routes, vehicle=bad_vehicle)

        bad_routes_cases = [
            None,
            [],
            "not-a-list",
            [{"distance_km": -1.0, "duration_minutes": 10.0}],
            [{"distance_km": 5.0, "duration_minutes": "bad"}],
            [{"distance_km": 5.0, "duration_minutes": 10.0, "route_index": -1}],
            ["not-a-dict"],
        ]
        for bad_routes in bad_routes_cases:
            with self.subTest(routes=bad_routes):
                with self.assertRaises(RecommendationValidationError):
                    self.service.recommend(routes=bad_routes, vehicle="bike")

    def test_14_demand_multiplier_applied_consistently(self) -> None:
        routes = [{"distance_km": 10.0, "duration_minutes": 25.0, "route_name": "Main Rd"}]
        r_base = self.service.recommend(routes=routes, vehicle="bike", demand_multiplier=1.0)
        r_surge = self.service.recommend(routes=routes, vehicle="bike", demand_multiplier=1.5)

        self.assertEqual(r_base["cheapest"]["estimated_fare"], 80.0)   # Rapido Bike: 10 + 50 + 20 = 80.0
        self.assertEqual(r_surge["demand_multiplier"], 1.5)
        self.assertEqual(r_surge["cheapest"]["estimated_fare"], 120.0)  # 80 * 1.5 = 120.0


class RecommendationApiAndFrontendTestCase(unittest.TestCase):
    """API tests for POST /api/recommend and frontend UI integration."""

    def setUp(self) -> None:
        self.app = create_app(GoogleMapsTestingConfig)
        self.client = self.app.test_client()

    def test_16_recommendation_api_response_and_validation(self) -> None:
        resp = self.client.post(
            "/api/recommend",
            json={
                "routes": [
                    {"route_index": 0, "route_name": "Yamuna Expy", "distance_km": 10.0, "duration_minutes": 25.0},
                    {"route_index": 1, "route_name": "NH 44", "distance_km": 12.0, "duration_minutes": 20.0},
                ],
                "vehicle": "cab",
                "demand_multiplier": 1.2,
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["selected_vehicle"], "cab")
        self.assertEqual(data["demand_multiplier"], 1.2)
        self.assertEqual(data["candidates_count"], 6)
        self.assertIn("cheapest", data)
        self.assertIn("fastest", data)
        self.assertIn("best_overall", data)
        self.assertIn("rankings", data)
        self.assertIn("score_weights", data)
        self.assertIn("disclaimer", data)
        self.assertIn("explanation", data["cheapest"])
        self.assertIn("explanation", data["fastest"])
        self.assertIn("explanation", data["best_overall"])

        raw_text = resp.get_data(as_text=True)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_SERVER_KEY, raw_text)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_BROWSER_KEY, raw_text)

        # Validation errors
        for bad_body in (
            {},
            {"routes": [], "vehicle": "bike"},
            {"routes": [{"distance_km": 5, "duration_minutes": 10}], "vehicle": "plane"},
            {"routes": [{"distance_km": 5, "duration_minutes": 10}], "vehicle": "bike", "demand_multiplier": 2.5},
        ):
            bad_resp = self.client.post("/api/recommend", json=bad_body)
            self.assertEqual(bad_resp.status_code, 400)
            self.assertEqual(bad_resp.get_json()["status"], "error")

    def test_recommend_api_can_resolve_pickup_and_destination(self) -> None:
        routes_payload = {
            "routes": [
                {
                    "distanceMeters": 10000,
                    "duration": "1500s",
                    "description": "Primary Rd",
                    "routeLabels": ["DEFAULT_ROUTE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [[77.20, 28.60], [77.25, 28.65]],
                        }
                    },
                },
                {
                    "distanceMeters": 12000,
                    "duration": "1200s",
                    "description": "Fast Bypass",
                    "routeLabels": ["DEFAULT_ROUTE_ALTERNATE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [[77.20, 28.60], [77.30, 28.62], [77.25, 28.65]],
                        }
                    },
                },
            ]
        }
        with patch.object(
            self.app.extensions["routing_service"]._session,
            "post",
            return_value=_mock_response(200, routes_payload),
        ):
            resp = self.client.post(
                "/api/recommend",
                json={
                    "pickup": {"latitude": 28.60, "longitude": 77.20},
                    "destination": {"latitude": 28.65, "longitude": 77.25},
                    "vehicle": "cab",
                },
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["routes_evaluated"], 2)
        self.assertEqual(data["fastest"]["route_name"], "Fast Bypass")

    def test_17_frontend_renders_and_updates_recommendations_on_changes(self) -> None:
        if not shutil.which("node"):
            self.skipTest("Node.js not available for JS execution verification")

        fare_svc = FareService()
        rec_svc = RecommendationService(fare_service=fare_svc)
        routes_data = [
            {"route_index": 0, "route_name": "Connaught Cir", "distance_km": 10.0, "duration_minutes": 25.0},
            {"route_index": 1, "route_name": "Outer Ring Rd", "distance_km": 12.0, "duration_minutes": 20.0},
        ]
        rec_cab_1x = {"status": "success", **rec_svc.recommend(routes_data, "cab", 1.0)}
        rec_bike_15x = {"status": "success", **rec_svc.recommend(routes_data, "bike", 1.5)}
        cmp_payload = {"status": "success", **fare_svc.calculate_all_combinations(10.0, 25.0, 1.0, "cab")}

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

const vehicleRadios = ['bike', 'auto', 'cab'].map((v, i) => {{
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
elements['provider-cards-grid'].querySelector = () => null;

const recCalls = [];
const recCab1x = {json.dumps(rec_cab_1x)};
const recBike15x = {json.dumps(rec_bike_15x)};
const cmpPayload = {json.dumps(cmp_payload)};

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
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 5 }}) }};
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
            distance_km: 10.0, duration_minutes: 25.0, summary: 'Connaught Cir',
            geometry: {{ type: 'LineString', coordinates: [[77.2, 28.6], [77.2, 28.7]] }},
            route_coordinates: [[28.6, 77.2], [28.7, 77.2]],
            alternatives: [{{
              distance_km: 12.0, duration_minutes: 20.0, summary: 'Outer Ring Rd',
              geometry: {{ type: 'LineString', coordinates: [[77.2, 28.6], [77.25, 28.65], [77.2, 28.7]] }},
              route_coordinates: [[28.6, 77.2], [28.65, 77.25], [28.7, 77.2]],
            }}],
          }},
        }}),
      }};
    }}
    if (url === '/api/compare') return {{ ok: true, status: 200, json: async () => cmpPayload }};
    if (url === '/api/recommend') {{
      const body = JSON.parse(opts.body);
      recCalls.push(body);
      return {{ ok: true, status: 200, json: async () => (body.vehicle === 'bike' ? recBike15x : recCab1x) }};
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

  if (recCalls.length !== 1 || recCalls[0].routes.length !== 2) throw new Error('Expected 1 recommend call with 2 routes');
  if (!elements['rec-cheapest-title'].textContent.includes('Rapido · Cab — ₹200.00')) throw new Error('Wrong cheapest: ' + elements['rec-cheapest-title'].textContent);
  if (!elements['rec-fastest-title'].textContent.includes('Outer Ring Rd — 20.0 min')) throw new Error('Wrong fastest: ' + elements['rec-fastest-title'].textContent);
  if (!elements['rec-best-title'].textContent.includes('Rapido · Cab — ₹214.00')) throw new Error('Wrong best overall: ' + elements['rec-best-title'].textContent);
  if (!elements['rec-best-badge'].textContent.includes('0.2574')) throw new Error('Missing score badge: ' + elements['rec-best-badge'].textContent);

  // Switch vehicle to bike and demand to 1.5x -> verify recommendations re-fetch and update
  vehicleRadios[2].checked = false;
  vehicleRadios[0].checked = true;
  elements['demand-multiplier-range'].value = '1.5';
  elements['demand-multiplier-range'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 70));

  if (recCalls.length !== 2) throw new Error('Expected 2nd recommend call');
  if (!elements['rec-cheapest-title'].textContent.includes('Bike')) throw new Error('Cheapest did not update to Bike');
  console.log('MILESTONE5_UI_OK');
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
        self.assertIn("MILESTONE5_UI_OK", proc.stdout)

    def test_ui_audit_skeleton_hidden_css_and_route_scope_label(self) -> None:
        home_resp = self.client.get("/")
        self.assertEqual(home_resp.status_code, 200)
        html = home_resp.get_data(as_text=True)
        self.assertIn("recommendation-scope-note", html)
        self.assertIn("all available distinct routes", html)
        self.assertIn("currently selected route", html)
        self.assertIn("Milestone ", html)

        css_resp = self.client.get("/static/css/styles.css")
        try:
            self.assertEqual(css_resp.status_code, 200)
            css = css_resp.get_data(as_text=True)
        finally:
            css_resp.close()
        self.assertIn("[hidden]", css)
        self.assertIn(".skeleton-lines[hidden]", css)


if __name__ == "__main__":
    unittest.main()
