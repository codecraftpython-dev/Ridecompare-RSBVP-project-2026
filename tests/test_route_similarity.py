"""Automated tests for route geometry similarity, diagnostics, and frontend route switching."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import MagicMock, patch

from ridecompare import create_app
from ridecompare.config import Config, GoogleMapsTestingConfig
from ridecompare.services.route_similarity import (
    compare_routes,
    deduplicate_routes,
    sample_route_points,
)


def _mock_response(status_code: int = 200, json_data=None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    return resp


def _make_route(
    coords_lat_lon: list[list[float]],
    distance_km: float = 10.0,
    duration_minutes: float = 20.0,
    summary: str = "Route",
) -> dict:
    return {
        "distance_km": distance_km,
        "duration_minutes": duration_minutes,
        "geometry": {
            "type": "LineString",
            "coordinates": [[lon, lat] for lat, lon in coords_lat_lon],
        },
        "route_coordinates": coords_lat_lon,
        "summary": summary,
    }


class RouteSimilarityUnitTestCase(unittest.TestCase):
    """Unit tests for the 7 route similarity scenarios and diagnostic logging."""

    def test_1_identical_routes_with_different_sampling_densities(self) -> None:
        sparse_route = _make_route(
            [
                [28.6000, 77.2000],
                [28.6500, 77.2000],
                [28.7000, 77.2000],
            ],
            distance_km=11.12,
            duration_minutes=20.0,
            summary="Sparse Route",
        )
        dense_route = _make_route(
            [[28.6000 + i * 0.0025, 77.2000] for i in range(41)],
            distance_km=11.12,
            duration_minutes=20.5,
            summary="Dense Route",
        )

        result = compare_routes(sparse_route, dense_route)
        self.assertTrue(result.is_similar)
        self.assertGreaterEqual(result.a_to_b_overlap, 0.99)
        self.assertGreaterEqual(result.b_to_a_overlap, 0.99)
        self.assertGreater(result.sample_count_a, 0)
        self.assertGreater(result.sample_count_b, 0)
        self.assertEqual(deduplicate_routes(sparse_route, [dense_route]), [])

    def test_2_routes_with_small_geometric_deviations(self) -> None:
        # ~14.6 m parallel carriageway offset within 40 m tolerance -> filtered
        primary = _make_route(
            [[28.6000, 77.2000], [28.6500, 77.2000], [28.7000, 77.2000]],
            distance_km=11.12,
            duration_minutes=20.0,
            summary="Main Carriageway",
        )
        small_offset = _make_route(
            [[28.6000, 77.20015], [28.6500, 77.20015], [28.7000, 77.20015]],
            distance_km=11.13,
            duration_minutes=21.0,
            summary="Service Lane",
        )

        result = compare_routes(primary, small_offset, tolerance_meters=40.0)
        self.assertTrue(result.is_similar)
        self.assertGreaterEqual(result.overlap_ratio, 0.90)
        self.assertEqual(deduplicate_routes(primary, [small_offset]), [])

        # ~120 m parallel street (outside 40 m tolerance) -> retained
        parallel_street = _make_route(
            [
                [28.6300, 77.2100],
                [28.6305, 77.2112],
                [28.6395, 77.2112],
                [28.6400, 77.2100],
            ],
            distance_km=1.35,
            duration_minutes=6.0,
            summary="Parallel Street",
        )
        short_primary = _make_route(
            [[28.6300, 77.2100], [28.6350, 77.2100], [28.6400, 77.2100]],
            distance_km=1.15,
            duration_minutes=5.0,
            summary="Primary Street",
        )
        self.assertFalse(compare_routes(short_primary, parallel_street).is_similar)

    def test_3_completely_different_routes_preserved(self) -> None:
        primary = _make_route(
            [[28.6000, 77.2000], [28.6500, 77.2000], [28.7000, 77.2000]],
            distance_km=12.0,
            duration_minutes=25.0,
            summary="NH 44",
        )
        other = _make_route(
            [[28.6000, 77.2000], [28.6500, 77.2500], [28.7000, 77.2000]],
            distance_km=15.2,
            duration_minutes=30.0,
            summary="Outer Ring Rd",
        )

        result = compare_routes(primary, other)
        self.assertFalse(result.is_similar)
        self.assertLess(result.overlap_ratio, 0.50)
        self.assertEqual(len(deduplicate_routes(primary, [other])), 1)

    def test_4_same_distance_different_geometry_preserved(self) -> None:
        # Both routes are 231.7 km, but follow completely separate corridors
        yamuna_expy = _make_route(
            [[28.7041, 77.1025], [27.9500, 77.7000], [27.1767, 78.0081]],
            distance_km=231.7,
            duration_minutes=271.0,
            summary="Yamuna Expy",
        )
        nh44 = _make_route(
            [[28.7041, 77.1025], [27.9500, 77.2500], [27.1767, 78.0081]],
            distance_km=231.7,
            duration_minutes=293.0,
            summary="NH 44",
        )

        result = compare_routes(yamuna_expy, nh44)
        self.assertFalse(result.is_similar)
        self.assertLess(result.overlap_ratio, 0.30)
        kept = deduplicate_routes(yamuna_expy, [nh44])
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["summary"], "NH 44")

    def test_5_different_distances_but_nearly_identical_geometry_filtered(self) -> None:
        # Route B has a tiny localized loop making distance 12.1 km vs 11.1 km,
        # while 93%+ of both geometries overlap within 40 m -> filtered.
        primary = _make_route(
            [[28.6000, 77.2000], [28.6950, 77.2000], [28.7000, 77.2000]],
            distance_km=11.1,
            duration_minutes=20.0,
            summary="Direct Corridor",
        )
        tiny_loop = _make_route(
            [
                [28.6000, 77.2001],
                [28.6940, 77.2001],
                [28.6955, 77.2020],
                [28.6970, 77.2001],
                [28.7000, 77.2001],
            ],
            distance_km=12.1,
            duration_minutes=22.0,
            summary="Ramp Loop",
        )

        result = compare_routes(primary, tiny_loop)
        self.assertTrue(result.is_similar)
        self.assertGreaterEqual(result.a_to_b_overlap, 0.90)
        self.assertGreaterEqual(result.b_to_a_overlap, 0.90)
        self.assertEqual(deduplicate_routes(primary, [tiny_loop]), [])

    def test_6_routes_sharing_only_part_of_journey_preserved(self) -> None:
        # Share 75% of the corridor, diverge meaningfully over 25% (e.g., Yamuna Expy vs Noida-GN Expy)
        primary = _make_route(
            [[28.6000, 77.2000], [28.6400, 77.2000], [28.7600, 77.2000]],
            distance_km=17.8,
            duration_minutes=25.0,
            summary="Yamuna Expy",
        )
        partial_alt = _make_route(
            [
                [28.6000, 77.2000],
                [28.6200, 77.2300],
                [28.6400, 77.2000],
                [28.7600, 77.2000],
            ],
            distance_km=19.2,
            duration_minutes=28.0,
            summary="Noida-Greater Noida Expy",
        )

        result = compare_routes(primary, partial_alt)
        self.assertFalse(result.is_similar)
        self.assertLess(result.overlap_ratio, 0.90)
        self.assertEqual(len(deduplicate_routes(primary, [partial_alt])), 1)

    def test_7_missing_or_invalid_geometry_handled_safely(self) -> None:
        valid = _make_route([[28.60, 77.20], [28.62, 77.22]], summary="Valid")
        missing_coords = {"distance_km": 5.0, "duration_minutes": 10.0, "summary": "Missing"}
        single_point = {
            "distance_km": 0.0,
            "duration_minutes": 0.0,
            "route_coordinates": [[28.60, 77.20]],
            "summary": "Single",
        }
        nan_point = {
            "distance_km": 5.0,
            "duration_minutes": 10.0,
            "route_coordinates": [[28.60, 77.20], [float("nan"), 77.22]],
            "summary": "NaN",
        }
        zero_length = [[28.60, 77.20], [28.60, 77.20]]

        self.assertEqual(sample_route_points([]), [])
        self.assertEqual(len(sample_route_points(zero_length)), 1)

        for bad in (missing_coords, single_point, nan_point):
            res = compare_routes(valid, bad)
            self.assertFalse(res.is_similar)
            self.assertEqual(res.reason, "missing_or_invalid_geometry")

        self.assertEqual(len(deduplicate_routes(valid, [missing_coords, single_point])), 2)

    def test_diagnostic_logging_records_metrics_and_decisions(self) -> None:
        primary = _make_route(
            [[28.6000, 77.2000], [28.6500, 77.2000], [28.7000, 77.2000]],
            distance_km=11.1,
            duration_minutes=20.0,
            summary="Primary Hwy",
        )
        dup = _make_route(
            [[28.6000, 77.2001], [28.6500, 77.2001], [28.7000, 77.2001]],
            distance_km=11.1,
            duration_minutes=20.5,
            summary="Duplicate Ramp",
        )
        distinct = _make_route(
            [[28.6000, 77.2000], [28.6500, 77.2400], [28.7000, 77.2000]],
            distance_km=13.5,
            duration_minutes=24.0,
            summary="Distinct Bypass",
        )

        with self.assertLogs("ridecompare.routing.similarity", level="INFO") as cm:
            kept = deduplicate_routes(primary, [dup, distinct])

        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["summary"], "Distinct Bypass")
        joined_logs = "\n".join(cm.output)
        self.assertIn("Primary Hwy", joined_logs)
        self.assertIn("Duplicate Ramp", joined_logs)
        self.assertIn("Distinct Bypass", joined_logs)
        self.assertIn("overlap_a_to_b=", joined_logs)
        self.assertIn("overlap_b_to_a=", joined_logs)
        self.assertIn("decision=REMOVE", joined_logs)
        self.assertIn("decision=RETAIN", joined_logs)


class GoogleRoutesDeduplicationIntegrationTestCase(unittest.TestCase):
    """Verify RoutingService, /api/routes filtering, and frontend route switching."""

    def setUp(self) -> None:
        self.app = create_app(GoogleMapsTestingConfig)
        self.client = self.app.test_client()

    def test_api_routes_returns_only_filtered_routes_without_exposing_diagnostics(self) -> None:
        payload = {
            "routes": [
                {
                    "distanceMeters": 231700,
                    "duration": "16260s",
                    "description": "Yamuna Expy",
                    "routeLabels": ["DEFAULT_ROUTE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [[77.2000, 28.6000], [77.2000, 29.5000], [77.2000, 30.4000]],
                        }
                    },
                },
                {
                    "distanceMeters": 231600,
                    "duration": "16500s",
                    "description": "Yamuna Expy Frontage",
                    "routeLabels": ["DEFAULT_ROUTE_ALTERNATE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [[77.20015, 28.6000], [77.20015, 29.5000], [77.20015, 30.4000]],
                        }
                    },
                },
                {
                    "distanceMeters": 231700,
                    "duration": "17580s",
                    "description": "NH 44",
                    "routeLabels": ["DEFAULT_ROUTE_ALTERNATE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [[77.2000, 28.6000], [77.5500, 29.5000], [77.2000, 30.4000]],
                        }
                    },
                },
            ]
        }

        body = {
            "pickup": {"latitude": 28.6000, "longitude": 77.2000},
            "destination": {"latitude": 30.4000, "longitude": 77.2000},
        }

        with patch.object(
            self.app.extensions["routing_service"]._session,
            "post",
            return_value=_mock_response(200, payload),
        ):
            with self.assertLogs("ridecompare.routing.similarity", level="INFO"):
                resp = self.client.post("/api/routes", json=body)

        self.assertEqual(resp.status_code, 200)
        raw_text = resp.get_data(as_text=True)
        self.assertNotIn("overlap_a_to_b", raw_text)
        self.assertNotIn("decision=REMOVE", raw_text)

        route = resp.get_json()["route"]
        self.assertEqual(route["distance_km"], 231.7)
        self.assertEqual(route["duration_minutes"], 271.0)
        self.assertEqual(route["summary"], "Yamuna Expy")
        self.assertEqual(len(route["alternatives"]), 1)
        self.assertEqual(route["alternatives"][0]["summary"], "NH 44")
        self.assertEqual(route["alternatives"][0]["distance_km"], 231.7)
        self.assertEqual(route["alternatives"][0]["duration_minutes"], 293.0)

    def test_configurable_similarity_threshold_respected_by_routing_service(self) -> None:
        class CustomThresholdConfig(GoogleMapsTestingConfig):
            ROUTE_SIMILARITY_THRESHOLD = 0.80

        app = create_app(CustomThresholdConfig)
        rs = app.extensions["routing_service"]
        self.assertEqual(rs.similarity_threshold, 0.80)

        # Two routes with 85% overlap: kept at 0.90, removed at 0.80
        payload = {
            "routes": [
                {
                    "distanceMeters": 100000,
                    "duration": "6000s",
                    "description": "Main Hwy",
                    "routeLabels": ["DEFAULT_ROUTE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [[77.20, 28.00], [77.20, 28.15], [77.20, 29.00]],
                        }
                    },
                },
                {
                    "distanceMeters": 102000,
                    "duration": "6180s",
                    "description": "Feeder Link",
                    "routeLabels": ["DEFAULT_ROUTE_ALTERNATE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [[77.20, 28.00], [77.24, 28.07], [77.20, 28.15], [77.20, 29.00]],
                        }
                    },
                },
            ]
        }
        with patch.object(rs._session, "post", return_value=_mock_response(200, payload)):
            result = rs.get_route(28.0, 77.2, 29.0, 77.2)
        self.assertEqual(result["alternative_routes"], [])

    def test_frontend_app_js_route_switching_updates_styling_map_metrics_and_summary(self) -> None:
        if not shutil.which("node"):
            self.skipTest("Node.js not available for JS execution verification")

        app_js_path = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"
        api_response = {
            "status": "success",
            "provider": "google",
            "route": {
                "distance_km": 231.7,
                "duration_minutes": 271.0,
                "summary": "Yamuna Expy",
                "route_labels": ["DEFAULT_ROUTE"],
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[77.20, 28.60], [77.20, 29.50], [77.20, 30.40]],
                },
                "route_coordinates": [[28.60, 77.20], [29.50, 77.20], [30.40, 77.20]],
                "alternatives": [
                    {
                        "distance_km": 231.7,
                        "duration_minutes": 293.0,
                        "summary": "NH 44",
                        "route_labels": ["DEFAULT_ROUTE_ALTERNATE"],
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[77.20, 28.60], [77.55, 29.50], [77.20, 30.40]],
                        },
                        "route_coordinates": [[28.60, 77.20], [29.50, 77.55], [30.40, 77.20]],
                    }
                ],
            },
        }

        harness = f"""
const fs = require('fs');
const vm = require('vm');

function makeEl(id) {{
  const listeners = {{}};
  const attrs = {{}};
  const classes = new Set();
  const children = [];
  const el = {{
    id,
    value: '',
    textContent: '',
    hidden: false,
    disabled: false,
    children,
    classList: {{
      add(name) {{ classes.add(name); }},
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
    querySelectorAll() {{ return []; }},
    querySelector() {{ return {{ value: 'cab' }}; }},
    contains() {{ return false; }},
    scrollIntoView() {{}},
    set innerHTML(v) {{ if (v === '') children.length = 0; }},
  }};
  return el;
}}

const elements = {{}};
[
  'app-sidebar','sidebar-backdrop','sidebar-open-btn','sidebar-close-btn',
  'health-check-btn','health-dot','health-label','compare-form',
  'pickup-input','destination-input','pickup-suggestions','destination-suggestions',
  'pickup-spinner','destination-spinner','pickup-status','destination-status',
  'swap-locations-btn','compare-submit-btn','compare-submit-label','form-feedback',
  'route-distance-value','route-duration-value','route-alternatives-bar',
  'route-alternatives-list','map-empty-overlay','map-loading-overlay',
  'map-error-overlay','map-error-text','route-map'
].forEach(id => {{ elements[id] = makeEl(id); }});

const createdPolylines = [];
class FakePolyline {{
  constructor(opts) {{ this.opts = opts; this.listeners = {{}}; createdPolylines.push(this); }}
  setMap(m) {{ this.map = m; }}
  addListener(ev, fn) {{ this.listeners[ev] = fn; }}
}}
class FakeMarker {{
  constructor(opts) {{ this.opts = opts; }}
  setMap(m) {{ this.map = m; }}
  addListener() {{}}
}}
class FakeBounds {{ extend() {{}} }}

const apiPayload = {json.dumps(api_response)};

const sandbox = {{
  console,
  setTimeout,
  clearTimeout,
  AbortController,
  document: {{
    getElementById: (id) => elements[id] || null,
    createElement: (tag) => makeEl(tag),
    createTextNode: (t) => ({{ textContent: t }}),
    addEventListener: () => {{}},
  }},
  window: {{
    RIDECOMPARE_MAP_CONFIG: {{ provider: 'google' }},
    google: {{
      maps: {{
        importLibrary: async (lib) => ({{
          Map: class {{ fitBounds() {{}} }},
          Polyline: FakePolyline,
          InfoWindow: class {{ close() {{}} setContent() {{}} open() {{}} }},
          LatLngBounds: FakeBounds,
          SymbolPath: {{ CIRCLE: 0 }},
          Marker: FakeMarker,
        }}),
        event: {{ trigger: () => {{}} }},
      }},
    }},
  }},
  fetch: async (url) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 3 }}) }};
    if (url.startsWith('/api/locations/autocomplete')) {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          results: url.includes('Delhi')
            ? [{{ display_name: 'New Delhi', latitude: 28.6, longitude: 77.2 }}]
            : [{{ display_name: 'Agra', latitude: 30.4, longitude: 77.2 }}],
        }}),
      }};
    }}
    if (url === '/api/routes') {{
      return {{ ok: true, status: 200, json: async () => apiPayload }};
    }}
    if (url === '/api/compare') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          currency: 'INR',
          journey: {{ distance_km: 231.7, duration_minutes: 271.0, demand_multiplier: 1.0 }},
          results: [],
          by_vehicle: {{}},
        }}),
      }};
    }}
    if (url === '/api/recommend') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{ status: 'success', rankings: [] }}),
      }};
    }}
    throw new Error('Unexpected fetch: ' + url);
  }},
}};
sandbox.window.document = sandbox.document;
vm.runInNewContext(fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8'), sandbox);

(async () => {{
  elements['pickup-input'].value = 'Delhi';
  elements['pickup-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  elements['pickup-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});

  elements['destination-input'].value = 'Agra';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  elements['destination-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});

  elements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 50));

  const chips = elements['route-alternatives-list'].children;
  if (chips.length !== 2) throw new Error('Expected 2 chips, got ' + chips.length);
  if (!chips[0].classList.contains('active')) throw new Error('Primary chip not active initially');
  if (elements['route-distance-value'].textContent !== '231.70 km') throw new Error('Wrong primary distance');
  if (elements['route-duration-value'].textContent !== '4 hr 31 min') throw new Error('Wrong primary duration');
  if (!elements['form-feedback'].textContent.includes('Yamuna Expy')) throw new Error('Missing primary summary');

  // Switch to retained Alternative 1 (NH 44)
  chips[1].dispatchEvent({{ type: 'click' }});
  await new Promise(r => setTimeout(r, 50));

  const updatedChips = elements['route-alternatives-list'].children;
  if (!updatedChips[1].classList.contains('active') || updatedChips[1].getAttribute('aria-pressed') !== 'true') {{
    throw new Error('Alternative chip not styled active after click');
  }}
  if (elements['route-duration-value'].textContent !== '4 hr 53 min') throw new Error('Duration did not update');
  if (!elements['form-feedback'].textContent.includes('NH 44')) throw new Error('Summary did not update');
  const activeLines = createdPolylines.slice(-2).filter(p => p.opts.strokeColor === '#059669');
  if (activeLines.length !== 1 || activeLines[0].opts.path[1].lng !== 77.55) {{
    throw new Error('Map geometry did not switch to NH 44');
  }}
  console.log('FRONTEND_OK');
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(
            ["node", "-e", harness],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        self.assertIn("FRONTEND_OK", proc.stdout)

    def test_real_google_fixture_rohini_to_agra_and_mumbai_to_pune(self) -> None:
        fixture_path = Path(__file__).resolve().parent / "fixtures" / "google_routes_real_fixture.json"
        fixtures = json.loads(fixture_path.read_text(encoding="utf-8"))

        # 1. Rohini -> Agra: Noida-Greater Noida Expy (~85% overlap) and NH 44 (~10% overlap) are distinct
        with patch.object(
            self.app.extensions["routing_service"]._session,
            "post",
            return_value=_mock_response(200, fixtures["rohini_to_agra"]),
        ):
            with self.assertLogs("ridecompare.routing.similarity", level="INFO") as rohini_logs:
                resp1 = self.client.post(
                    "/api/routes",
                    json={
                        "pickup": {"latitude": 28.7041, "longitude": 77.1025},
                        "destination": {"latitude": 27.1767, "longitude": 78.0081},
                    },
                )
        self.assertEqual(resp1.status_code, 200)
        r1 = resp1.get_json()["route"]
        self.assertEqual(r1["summary"], "Yamuna Expy")
        self.assertEqual(len(r1["alternatives"]), 2)
        self.assertTrue(any("decision=RETAIN" in line for line in rohini_logs.output))

        # 2. Mumbai -> Pune: NH 48 variant (>90% overlap) is removed; NH 65 (~78% overlap) is retained
        with patch.object(
            self.app.extensions["routing_service"]._session,
            "post",
            return_value=_mock_response(200, fixtures["mumbai_to_pune"]),
        ):
            with self.assertLogs("ridecompare.routing.similarity", level="INFO") as mumbai_logs:
                resp2 = self.client.post(
                    "/api/routes",
                    json={
                        "pickup": {"latitude": 19.0760, "longitude": 72.8777},
                        "destination": {"latitude": 18.5204, "longitude": 73.8567},
                    },
                )
        self.assertEqual(resp2.status_code, 200)
        r2 = resp2.get_json()["route"]
        self.assertEqual(len(r2["alternatives"]), 1)
        self.assertIn("NH 65", r2["alternatives"][0]["summary"])
        self.assertTrue(any("decision=REMOVE" in line for line in mumbai_logs.output))
        self.assertTrue(any("decision=RETAIN" in line for line in mumbai_logs.output))

    def test_non_testing_app_configures_package_info_logging_for_flask_terminal(self) -> None:
        class DevLikeConfig(Config):
            TESTING = False
            DEBUG = False
            DATABASE_PATH = ":memory:"

        pkg_logger = logging.getLogger("ridecompare")
        orig_level = pkg_logger.level
        orig_handlers = list(pkg_logger.handlers)
        orig_propagate = pkg_logger.propagate
        try:
            pkg_logger.handlers.clear()
            pkg_logger.setLevel(logging.NOTSET)
            create_app(DevLikeConfig)
            self.assertLessEqual(pkg_logger.getEffectiveLevel(), logging.INFO)
            self.assertGreaterEqual(len(pkg_logger.handlers), 1)
        finally:
            pkg_logger.handlers.clear()
            for h in orig_handlers:
                pkg_logger.addHandler(h)
            pkg_logger.setLevel(orig_level)
            pkg_logger.propagate = orig_propagate


if __name__ == "__main__":
    unittest.main()
