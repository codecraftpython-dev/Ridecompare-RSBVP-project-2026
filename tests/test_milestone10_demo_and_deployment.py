"""Milestone 10 tests: Offline Exhibition Demo Mode, Isolation Guardrails, Offline Assets & Production Readiness."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ridecompare import create_app
from ridecompare.config import Config, ProductionConfig, TestingConfig, validate_runtime_config
from ridecompare.services.fare_service import FareService
from ridecompare.services.recommendation_service import RecommendationService
from ridecompare.services.routing_service import RouteProviderError


def _make_temp_config(base_cls, db_path: str, **attrs):
    namespace = {"DATABASE_PATH": db_path, **attrs}
    return type("TempM10Config", (base_cls,), namespace)


class Milestone10DemoAndDeploymentTestCase(unittest.TestCase):
    """Verify Offline Exhibition Demo Mode, backend data isolation, and production hardening."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "m10_test.db")
        cfg = _make_temp_config(
            TestingConfig,
            self.db_path,
            SECRET_KEY="m10-testing-secret-must-never-leak",
            GOOGLE_MAPS_SERVER_KEY="FAKE_M10_SERVER_KEY_DO_NOT_LEAK",
            GOOGLE_MAPS_BROWSER_KEY="FAKE_M10_BROWSER_KEY_DO_NOT_LEAK",
        )
        self.app = create_app(cfg)
        self.client = self.app.test_client()
        self.fare_service = FareService()
        self.rec_service = RecommendationService(fare_service=self.fare_service)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_1_demo_mode_defaults_and_production_disabled_when_configured(self) -> None:
        health = self.client.get("/api/health").get_json()
        self.assertEqual(health["current_milestone"], 10)
        self.assertEqual(health["version"], Config.APP_VERSION)
        self.assertTrue(health["milestones"]["offline_demo_and_deployment"])
        self.assertTrue(health["demo_mode_available"])
        self.assertFalse(health["demo_mode_default_active"])
        self.assertEqual(health["active_mode"], "live")

        # Hardened ProductionConfig: debug disabled, demo mode disabled by default, zero secret leakage
        prod_db = str(Path(self.tmpdir.name) / "m10_prod.db")
        prod_cfg = _make_temp_config(
            ProductionConfig,
            prod_db,
            SECRET_KEY="prod-super-strong-random-key-value",
            DEBUG=False,
            DEMO_MODE_AVAILABLE=False,
            DEMO_MODE_DEFAULT_ACTIVE=False,
            GOOGLE_MAPS_SERVER_KEY="PROD_SECRET_GOOGLE_SERVER_KEY",
            GOOGLE_MAPS_BROWSER_KEY="PROD_PUBLIC_BROWSER_KEY",
        )
        prod_app = create_app(prod_cfg)
        prod_client = prod_app.test_client()
        self.assertFalse(prod_app.debug)

        prod_health = prod_client.get("/api/health").get_json()
        self.assertEqual(prod_health["environment"], "production")
        self.assertFalse(prod_health["debug"])
        self.assertFalse(prod_health["demo_mode_available"])
        self.assertTrue(prod_health["config_valid"])

        prod_cfg_resp = prod_client.get("/api/config").get_json()
        raw_text = json.dumps(prod_cfg_resp) + json.dumps(prod_health)
        self.assertNotIn("prod-super-strong-random-key-value", raw_text)
        self.assertNotIn("PROD_SECRET_GOOGLE_SERVER_KEY", raw_text)

        # Demo endpoints return 403 when DEMO_MODE_AVAILABLE is False
        self.assertEqual(prod_client.get("/api/demo/journeys").status_code, 403)
        self.assertEqual(
            prod_client.post("/api/demo/routes", json={"demo_id": "delhi-agra"}).status_code,
            403,
        )

        # Missing custom secret in production triggers a safe validation warning (without printing secret)
        weak_prod = validate_runtime_config(
            {
                "FLASK_ENV": "production",
                "DEBUG": False,
                "SECRET_KEY": "change-this-secret-key-in-production",
                "DATABASE_PATH": prod_db,
            }
        )
        self.assertGreaterEqual(len(weak_prod["warnings"]), 1)

    def test_2_all_five_curated_demo_corridors_work_without_google_calls(self) -> None:
        with patch.object(
            self.app.extensions["routing_service"],
            "get_route",
            side_effect=AssertionError("Live RoutingService must NOT be called in Demo Mode"),
        ), patch.object(
            self.app.extensions["location_service"],
            "autocomplete",
            side_effect=AssertionError("Live LocationService must NOT be called in Demo Mode"),
        ):
            list_resp = self.client.get("/api/demo/journeys")
            self.assertEqual(list_resp.status_code, 200)
            payload = list_resp.get_json()
            self.assertTrue(payload["is_demo"])
            self.assertEqual(payload["data_source"], "demo_sample")
            ids = {j["demo_id"] for j in payload["journeys"]}
            self.assertEqual(
                ids,
                {"delhi-noida", "delhi-agra", "delhi-jaipur", "mumbai-pune", "lucknow-kanpur"},
            )

            for demo_id in ids:
                rt_resp = self.client.post("/api/demo/routes", json={"demo_id": demo_id})
                self.assertEqual(rt_resp.status_code, 200)
                rt = rt_resp.get_json()
                self.assertTrue(rt["is_demo"])
                self.assertEqual(rt["data_source"], "demo_sample")
                self.assertEqual(rt["provider"], "demo_sample")
                self.assertIn("not live Google Maps", rt["disclaimer"])
                self.assertGreaterEqual(len(rt["route"]["route_coordinates"]), 3)
                self.assertGreaterEqual(len(rt["route"]["alternatives"]), 1)

    def test_3_demo_corridors_reuse_fare_recommendation_and_feasibility_services(self) -> None:
        # Short Delhi-Noida corridor allows Bike, Auto, AND Cab under existing FeasibilityService rules
        for vehicle_id in ("bike", "auto", "cab"):
            cmp_resp = self.client.post(
                "/api/demo/compare",
                json={"demo_id": "delhi-noida", "vehicle": vehicle_id, "demand_multiplier": 1.2},
            )
            self.assertEqual(cmp_resp.status_code, 200, msg=f"Vehicle {vehicle_id} should be eligible on delhi-noida")
            body = cmp_resp.get_json()
            self.assertTrue(body["is_demo"])
            self.assertEqual(body["data_source"], "demo_sample")

            # Exact match with FareService
            primary = body["route"]
            expected_uber = self.fare_service.calculate_fare(
                "uber", vehicle_id, primary["distance_km"], primary["duration_minutes"], 1.2
            )
            actual_uber = next(
                item
                for item in body["fare_comparison"]["by_vehicle"][vehicle_id]
                if item["provider"] == "uber"
            )
            self.assertAlmostEqual(actual_uber["estimated_fare"], expected_uber["estimated_fare"], places=2)

            # Exact match with RecommendationService
            rec_routes = [
                {
                    "route_index": 0,
                    "route_name": primary["summary"],
                    "distance_km": primary["distance_km"],
                    "duration_minutes": primary["duration_minutes"],
                },
                *[
                    {
                        "route_index": idx,
                        "route_name": alt["summary"],
                        "distance_km": alt["distance_km"],
                        "duration_minutes": alt["duration_minutes"],
                    }
                    for idx, alt in enumerate(primary["alternatives"], start=1)
                ],
            ]
            expected_rec = self.rec_service.recommend(rec_routes, vehicle_id, 1.2)
            self.assertEqual(
                body["recommendations"]["best_overall"]["provider"],
                expected_rec["best_overall"]["provider"],
            )

        # Delhi-Agra MUST still reject Bike & Auto (FeasibilityService not bypassed!) and accept Cab
        self.assertEqual(
            self.client.post("/api/demo/compare", json={"demo_id": "delhi-agra", "vehicle": "bike"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/demo/compare", json={"demo_id": "delhi-agra", "vehicle": "auto"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/demo/compare", json={"demo_id": "delhi-agra", "vehicle": "cab"}).status_code,
            200,
        )

    def test_4_invalid_demo_journeys_rejected(self) -> None:
        self.assertEqual(self.client.post("/api/demo/routes", json={"demo_id": "delhi-tokyo"}).status_code, 404)
        self.assertEqual(self.client.post("/api/demo/routes", json={"demo_id": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/demo/routes", json={}).status_code, 400)
        self.assertEqual(
            self.client.post("/api/demo/compare", json={"demo_id": "delhi-noida", "vehicle": "jetpack"}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/demo/compare", json={"demo_id": "delhi-noida", "vehicle": "cab", "route_index": 9}
            ).status_code,
            400,
        )

    def test_5_demo_data_isolated_from_history_analytics_and_research(self) -> None:
        demo_rt = self.client.post("/api/demo/routes", json={"demo_id": "delhi-noida"}).get_json()
        base_save_payload = {
            "submission_token": "tok-demo-isolation",
            "pickup": demo_rt["pickup"],
            "destination": demo_rt["destination"],
            "routes": [
                {
                    "route_index": 0,
                    "route_name": demo_rt["route"]["summary"],
                    "distance_km": demo_rt["route"]["distance_km"],
                    "duration_minutes": demo_rt["route"]["duration_minutes"],
                }
            ],
            "selected_route_index": 0,
            "vehicle": "cab",
            "demand_multiplier": 1.0,
        }

        # Every variant with demo markers must be blocked by POST /api/history
        blocked_variants = [
            {**base_save_payload, "is_demo": True},
            {**base_save_payload, "data_source": "demo_sample"},
            {**base_save_payload, "demo_id": "delhi-noida"},
            {
                **base_save_payload,
                "routes": [{**base_save_payload["routes"][0], "is_demo": True}],
            },
        ]
        for bad in blocked_variants:
            r = self.client.post("/api/history", json=bad)
            self.assertEqual(r.status_code, 400, msg=f"Demo journey must be rejected by /api/history: {bad}")
            self.assertIn("demo mode", r.get_json()["message"].lower())

        # SQLite History, Analytics, and Research must remain completely empty (0 rows)
        self.assertEqual(self.client.get("/api/history").get_json()["total"], 0)
        self.assertFalse(self.client.get("/api/analytics").get_json()["has_data"])
        self.assertFalse(self.client.get("/api/research/analysis").get_json()["has_data"])

    def test_6_live_google_failure_does_not_return_fake_live_routes(self) -> None:
        with patch.object(
            self.app.extensions["routing_service"],
            "get_route",
            side_effect=RouteProviderError("Google Routes unavailable offline."),
        ):
            resp = self.client.post(
                "/api/routes",
                json={
                    "pickup": {"latitude": 28.6315, "longitude": 77.2167, "country_code": "IN"},
                    "destination": {"latitude": 27.1751, "longitude": 78.0421, "country_code": "IN"},
                },
            )
            self.assertEqual(resp.status_code, 502)
            body = resp.get_json()
            self.assertEqual(body["status"], "error")
            self.assertNotIn("route", body)
            self.assertIn("unavailable", body["message"].lower())

    def test_7_offline_assets_and_templates_eliminate_chartjs_cdn_and_render_demo_ui(self) -> None:
        import waitress  # noqa: F401 - confirm Windows WSGI server package is installed

        root = Path(__file__).resolve().parent.parent
        vendor_chart = root / "ridecompare" / "static" / "vendor" / "chart.umd.min.js"
        self.assertTrue(vendor_chart.exists(), "Local vendored Chart.js asset must exist for offline usage")

        for route_path, expected_bytes, forbidden_bytes in (
            ("/", b"demo-mode-switcher", b"INVALID_NEVER_APPEAR"),
            ("/analytics", b"static/vendor/chart.umd.min.js", b"cdn.jsdelivr.net"),
            ("/research", b"static/vendor/chart.umd.min.js", b"cdn.jsdelivr.net"),
        ):
            res = self.client.get(route_path)
            try:
                self.assertEqual(res.status_code, 200)
                self.assertIn(expected_bytes, res.data)
                self.assertNotIn(forbidden_bytes, res.data)
                self.assertNotIn(b"FAKE_M10_SERVER_KEY_DO_NOT_LEAK", res.data)
            finally:
                res.close()

    def test_8_frontend_demo_mode_switch_offline_svg_map_and_save_lock_in_node(self) -> None:
        app_js = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"
        syntax = subprocess.run(["node", "--check", str(app_js)], capture_output=True, text=True, check=False)
        self.assertEqual(syntax.returncode, 0, msg=syntax.stderr)

        harness = f"""
const fs = require('fs');
const vm = require('vm');
const appCode = fs.readFileSync({json.dumps(str(app_js))}, 'utf8');

function makeElement(id, extra = {{}}) {{
  const listeners = {{}};
  return {{
    id: id || '',
    value: extra.value !== undefined ? extra.value : '',
    textContent: '',
    hidden: extra.hidden !== undefined ? extra.hidden : false,
    disabled: extra.disabled !== undefined ? extra.disabled : false,
    checked: extra.checked !== undefined ? extra.checked : false,
    className: '',
    href: '',
    children: [],
    classList: {{
      _set: new Set(),
      toggle(c, force) {{ if (force === undefined) {{ this._set.has(c) ? this._set.delete(c) : this._set.add(c); }} else if (force) {{ this._set.add(c); }} else {{ this._set.delete(c); }} }},
      add(c) {{ this._set.add(c); }},
      remove(c) {{ this._set.delete(c); }},
      contains(c) {{ return this._set.has(c); }},
    }},
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    appendChild(child) {{ this.children.push(child); return child; }},
    addEventListener(evt, fn) {{ listeners[evt] = listeners[evt] || []; listeners[evt].push(fn); }},
    dispatchEvent(evt) {{
      const list = listeners[evt.type] || [];
      for (const fn of list) fn(evt);
    }},
    querySelectorAll() {{ return extra.querySelectorAll ? extra.querySelectorAll() : []; }},
    querySelector() {{ return extra.querySelector ? extra.querySelector() : null; }},
    get innerHTML() {{ return ''; }},
    set innerHTML(val) {{ if (val === '') this.children = []; }},
  }};
}}

const elements = {{
  'compare-form': makeElement('compare-form', {{
    querySelector: () => ({{ value: 'cab' }}),
    querySelectorAll: () => [],
  }}),
  'pickup-input': makeElement('pickup-input'),
  'pickup-suggestions': makeElement('pickup-suggestions', {{ hidden: true }}),
  'pickup-spinner': makeElement('pickup-spinner', {{ hidden: true }}),
  'pickup-status': makeElement('pickup-status'),
  'destination-input': makeElement('destination-input'),
  'destination-suggestions': makeElement('destination-suggestions', {{ hidden: true }}),
  'destination-spinner': makeElement('destination-spinner', {{ hidden: true }}),
  'destination-status': makeElement('destination-status'),
  'demand-multiplier-range': makeElement('demand-multiplier-range', {{ value: '1.0' }}),
  'demand-multiplier-input': makeElement('demand-multiplier-input', {{ value: '1.0' }}),
  'demand-multiplier-badge': makeElement('demand-multiplier-badge'),
  'form-feedback': makeElement('form-feedback', {{ hidden: true }}),
  'route-distance-value': makeElement('route-distance-value'),
  'route-duration-value': makeElement('route-duration-value'),
  'route-alternatives-bar': makeElement('route-alternatives-bar', {{ hidden: true }}),
  'route-alternatives-list': makeElement('route-alternatives-list'),
  'offline-route-map': makeElement('offline-route-map', {{ hidden: true }}),
  'demo-mode-global-banner': makeElement('demo-mode-global-banner', {{ hidden: true }}),
  'trip-planner-subtitle': makeElement('trip-planner-subtitle'),
  'trip-mode-badge': makeElement('trip-mode-badge'),
  'route-map-subtitle': makeElement('route-map-subtitle'),
  'mode-live-btn': makeElement('mode-live-btn'),
  'mode-demo-btn': makeElement('mode-demo-btn'),
  'live-location-group': makeElement('live-location-group'),
  'demo-corridor-panel': makeElement('demo-corridor-panel', {{ hidden: true }}),
  'demo-journey-select': makeElement('demo-journey-select'),
  'demo-journey-hint': makeElement('demo-journey-hint'),
  'demo-fallback-offer': makeElement('demo-fallback-offer', {{ hidden: true }}),
  'demo-fallback-offer-text': makeElement('demo-fallback-offer-text'),
  'demo-fallback-switch-btn': makeElement('demo-fallback-switch-btn'),
  'save-journey-btn': makeElement('save-journey-btn', {{ disabled: true }}),
  'save-journey-label': makeElement('save-journey-label'),
  'save-journey-feedback': makeElement('save-journey-feedback', {{ hidden: true }}),
  'fare-results-subtitle': makeElement('fare-results-subtitle'),
  'provider-cards-grid': makeElement('provider-cards-grid'),
  'all-combinations-section': makeElement('all-combinations-section', {{ hidden: true }}),
  'all-combinations-tbody': makeElement('all-combinations-tbody'),
}};

let historyPostCount = 0;
let liveRoutesCalled = 0;

const sandbox = {{
  console, setTimeout, clearTimeout, URLSearchParams, AbortController,
  window: {{
    RIDECOMPARE_MAP_CONFIG: {{ provider: 'google', demoModeAvailable: true, demoModeDefaultActive: false }},
  }},
  document: {{
    getElementById: (id) => elements[id] || null,
    createElement: (tag) => makeElement(tag),
    createElementNS: (ns, tag) => makeElement(tag),
    querySelectorAll: () => [],
    addEventListener() {{}},
  }},
  fetch: async (url, opts) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 10 }}) }};
    if (url.startsWith('/api/locations/autocomplete')) {{
      return {{ ok: false, status: 503, json: async () => ({{ status: 'error', error_type: 'quota_error', message: 'Offline / quota unavailable' }}) }};
    }}
    if (url === '/api/routes') {{
      liveRoutesCalled += 1;
      return {{ ok: false, status: 502, json: async () => ({{ status: 'error', message: 'Live routing offline' }}) }};
    }}
    if (url === '/api/demo/journeys') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success', is_demo: true,
          journeys: [{{ demo_id: 'delhi-noida', title: 'Delhi CP → Noida Sector 18', category: 'Short NCR', distance_km: 18.4, duration_minutes: 34.0, vehicle_feasibility: {{ eligible_vehicles: ['bike', 'auto', 'cab'] }} }}],
        }}),
      }};
    }}
    if (url === '/api/demo/routes') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success', is_demo: true, data_source: 'demo_sample',
          pickup: {{ name: 'CP', display_name: 'CP (Demo)', latitude: 28.6315, longitude: 77.2167, country_code: 'IN' }},
          destination: {{ name: 'Noida', display_name: 'Noida (Demo)', latitude: 28.5708, longitude: 77.3260, country_code: 'IN' }},
          route: {{ distance_km: 18.4, duration_minutes: 34.0, summary: 'DND Flyway', route_coordinates: [[28.6315, 77.2167], [28.5708, 77.3260]], alternatives: [] }},
        }}),
      }};
    }}
    if (url === '/api/compare') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{ status: 'success', currency: 'INR', journey: {{ distance_km: 18.4, duration_minutes: 34.0, demand_multiplier: 1.0 }}, results: [], by_vehicle: {{ cab: [] }} }}),
      }};
    }}
    if (url === '/api/recommend') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{ status: 'success', cheapest: {{ provider_name: 'Rapido', vehicle_name: 'Cab', route_name: 'DND Flyway', distance_km: 18.4, duration_minutes: 34.0, estimated_fare: 280 }}, fastest: {{ route_name: 'DND Flyway', vehicle_name: 'Cab', distance_km: 18.4, duration_minutes: 34.0, provider_models: [] }}, best_overall: {{ provider_name: 'Rapido', vehicle_name: 'Cab', route_name: 'DND Flyway', distance_km: 18.4, duration_minutes: 34.0, estimated_fare: 280, scores: {{ weighted_score: 0.0, normalized_price: 0.0, normalized_duration: 0.0 }} }} }}),
      }};
    }}
    if (url === '/api/history') {{
      historyPostCount += 1;
      return {{ ok: true, status: 201, json: async () => ({{ status: 'success' }}) }};
    }}
    throw new Error('Unexpected fetch: ' + url);
  }},
}};
sandbox.globalThis = sandbox;
vm.runInNewContext(appCode, sandbox);

(async () => {{
  // 1. Live failure must NOT auto-switch to demo mode; instead it shows explicit opt-in banner
  elements['pickup-input'].value = 'Connaught';
  elements['pickup-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  if (elements['demo-fallback-offer'].hidden !== false) throw new Error('Expected demo offer banner after live failure');
  if (elements['demo-mode-global-banner'].hidden !== true) throw new Error('Must NEVER silently auto-enable Demo Mode');

  // 2. Explicit click on Switch to Offline Demo Mode activates Demo Mode cleanly
  elements['demo-fallback-switch-btn'].dispatchEvent({{ type: 'click' }});
  await new Promise(r => setTimeout(r, 40));
  if (elements['demo-mode-global-banner'].hidden !== false) throw new Error('Expected Demo Mode global banner visible');
  if (elements['demo-corridor-panel'].hidden !== false) throw new Error('Expected Demo corridor panel visible');
  elements['demo-journey-select'].value = 'delhi-noida';

  // 3. Submit Compare in Demo Mode -> renders offline SVG map and keeps Save Journey locked
  elements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 60));
  if (liveRoutesCalled !== 0) throw new Error('Live /api/routes must not be called in Demo Mode');
  if (elements['offline-route-map'].hidden !== false) throw new Error('Expected offline SVG route map visible');
  if (!elements['save-journey-btn'].disabled || elements['save-journey-label'].textContent !== 'Demo Mode (Not Saved)') {{
    throw new Error('Save Journey must stay disabled in Demo Mode');
  }}
  elements['save-journey-btn'].dispatchEvent({{ type: 'click' }});
  await new Promise(r => setTimeout(r, 20));
  if (historyPostCount !== 0) throw new Error('Demo Mode must never POST to /api/history');

  console.log('MILESTONE10_UI_OK');
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(["node", "-"], input=harness, capture_output=True, text=True, timeout=15, check=False)
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        self.assertIn("MILESTONE10_UI_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
