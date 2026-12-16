"""Tests for Google Places Autocomplete optimization, session tokens, error handling, and Compare validation."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import MagicMock, patch
import requests

from ridecompare import create_app
from ridecompare.config import GoogleMapsTestingConfig


def _mock_response(status_code: int = 200, json_data=None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    return resp


class AutocompleteBackendReliabilityTestCase(unittest.TestCase):
    """Backend tests for Google Places session tokens, rate-limit backoff, and error classification."""

    def setUp(self) -> None:
        self.app = create_app(GoogleMapsTestingConfig)
        self.app.extensions["location_service"].rate_limit_backoff_seconds = 0.0
        self.client = self.app.test_client()

    def test_session_token_forwarded_to_autocomplete_and_place_details(self) -> None:
        token = "session_abc12345"
        auto_payload = {
            "suggestions": [
                {
                    "placePrediction": {
                        "placeId": "ChIJ_CP_Session1",
                        "text": {"text": "Connaught Place, New Delhi, India"},
                        "structuredFormat": {
                            "mainText": {"text": "Connaught Place"},
                            "secondaryText": {"text": "New Delhi, India"},
                        },
                    }
                }
            ]
        }
        details_payload = {
            "id": "ChIJ_CP_Session1",
            "displayName": {"text": "Connaught Place"},
            "formattedAddress": "Connaught Place, New Delhi, Delhi 110001, India",
            "location": {"latitude": 28.6315, "longitude": 77.2167},
            "addressComponents": [
                {"longText": "India", "shortText": "IN", "types": ["country", "political"]}
            ],
        }

        loc_service = self.app.extensions["location_service"]
        with patch.object(loc_service._session, "post", return_value=_mock_response(200, auto_payload)) as mock_post:
            auto_resp = self.client.get(
                f"/api/locations/autocomplete?q=Connaught&session_token={token}"
            )
        self.assertEqual(auto_resp.status_code, 200)
        self.assertEqual(mock_post.call_args.kwargs["json"]["sessionToken"], token)

        with patch.object(loc_service._session, "get", return_value=_mock_response(200, details_payload)) as mock_get:
            det_resp = self.client.get(
                f"/api/locations/details?place_id=ChIJ_CP_Session1&session_token={token}"
            )
        self.assertEqual(det_resp.status_code, 200)
        self.assertEqual(mock_get.call_args.kwargs["params"]["sessionToken"], token)

        # Invalid session token rejected safely
        bad_tok = self.client.get("/api/locations/autocomplete?q=Delhi&session_token=../bad!")
        self.assertEqual(bad_tok.status_code, 400)

    def test_rate_limit_transient_retry_and_429_classification(self) -> None:
        loc_service = self.app.extensions["location_service"]
        success_payload = {"suggestions": []}

        # Case 1: Single transient 429 recovers on controlled retry
        with patch.object(
            loc_service._session,
            "post",
            side_effect=[_mock_response(429, {}), _mock_response(200, success_payload)],
        ) as mock_post:
            recovered = self.client.get("/api/locations/autocomplete?q=Noida+Sec")
        self.assertEqual(recovered.status_code, 200)
        self.assertEqual(mock_post.call_count, 2)

        # Case 2: Persistent 429 stops after controlled single retry and returns HTTP 429 rate_limit
        with patch.object(
            loc_service._session,
            "post",
            return_value=_mock_response(429, {"error": {"status": "RESOURCE_EXHAUSTED", "message": "Rate limit"}}),
        ) as mock_persistent:
            rate_resp = self.client.get("/api/locations/autocomplete?q=Saket+Metro")
        self.assertEqual(mock_persistent.call_count, 2)
        self.assertEqual(rate_resp.status_code, 429)
        body = rate_resp.get_json()
        self.assertEqual(body["error_type"], "rate_limit")
        self.assertIn("rate limit", body["message"].lower())

    def test_auth_billing_and_network_errors_classified_without_exposing_keys(self) -> None:
        loc_service = self.app.extensions["location_service"]

        # Case 3: Daily quota exceeded (429 AutocompletePlacesRequestPerDayPerProject) -> 503 quota_error, NO wasted retry
        daily_quota_payload = {
            "error": {
                "code": 429,
                "message": "Quota exceeded for quota metric 'AutocompletePlacesRequest' and limit 'AutocompletePlacesRequest per day' of service 'places.googleapis.com'.",
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {
                        "reason": "RATE_LIMIT_EXCEEDED",
                        "metadata": {
                            "quota_unit": "1/d/{project}",
                            "quota_limit": "AutocompletePlacesRequestPerDayPerProject",
                            "quota_limit_value": "100",
                        },
                    }
                ],
            }
        }
        with patch.object(
            loc_service._session,
            "post",
            return_value=_mock_response(429, daily_quota_payload),
        ) as mock_daily:
            quota_resp = self.client.get("/api/locations/autocomplete?q=Karol+Bagh")
        self.assertEqual(mock_daily.call_count, 1)
        self.assertEqual(quota_resp.status_code, 503)
        self.assertEqual(quota_resp.get_json()["error_type"], "quota_error")
        self.assertIn("100/day", quota_resp.get_json()["message"])

        # Auth / invalid API key error (HTTP 403 PERMISSION_DENIED)
        auth_payload = {
            "error": {
                "code": 403,
                "status": "PERMISSION_DENIED",
                "message": "API key not valid. Please pass a valid API key.",
                "details": [{"reason": "API_KEY_INVALID"}],
            }
        }
        with patch.object(loc_service._session, "post", return_value=_mock_response(403, auth_payload)):
            auth_resp = self.client.get("/api/locations/autocomplete?q=Gurgaon")
        self.assertEqual(auth_resp.status_code, 502)
        self.assertEqual(auth_resp.get_json()["error_type"], "auth_error")
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_SERVER_KEY, auth_resp.get_data(as_text=True))

        # Billing disabled error -> 503 quota_error
        billing_payload = {
            "error": {
                "code": 403,
                "status": "PERMISSION_DENIED",
                "message": "You must enable Billing on the Google Cloud Project.",
            }
        }
        with patch.object(loc_service._session, "post", return_value=_mock_response(403, billing_payload)):
            bill_resp = self.client.get("/api/locations/autocomplete?q=Faridabad")
        self.assertEqual(bill_resp.status_code, 503)
        self.assertEqual(bill_resp.get_json()["error_type"], "quota_error")

        # Network RequestException -> 502
        with patch.object(
            loc_service._session,
            "post",
            side_effect=requests.ConnectionError("Connection reset"),
        ):
            net_resp = self.client.get("/api/locations/autocomplete?q=Ghaziabad")
        self.assertEqual(net_resp.status_code, 502)


class AutocompleteFrontendReliabilityTestCase(unittest.TestCase):
    """Node VM tests verifying debounce, 3-char gate, session tokens, errors, and Compare flow."""

    def test_frontend_autocomplete_and_compare_reliability(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node, "Node.js is required for frontend JS verification")
        app_js_path = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"

        harness = f"""
const fs = require('fs');
const vm = require('vm');

function makeElement(id, initial) {{
  const listeners = {{}};
  const classSet = new Set();
  const el = Object.assign({{
    id, value: '', textContent: '', _innerHTML: '', hidden: false, disabled: false, checked: false,
    children: [], dataset: {{}}, className: '',
    get innerHTML() {{ return this._innerHTML; }},
    set innerHTML(v) {{ this._innerHTML = v; if (v === '') this.children = []; }},
    classList: {{ add(c) {{ classSet.add(c); }}, remove(c) {{ classSet.delete(c); }}, contains(c) {{ return classSet.has(c); }} }},
    setAttribute(k, v) {{ this[k] = v; }},
    appendChild(c) {{ this.children.push(c); return c; }},
    addEventListener(ev, fn) {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    dispatchEvent(evObj) {{ for (const fn of (listeners[evObj.type] || [])) fn(evObj); }},
    querySelectorAll() {{ return []; }},
    querySelector() {{ return null; }},
  }}, initial || {{}});
  return el;
}}

const elements = {{}};
[
  'compare-form','pickup-input','destination-input','pickup-suggestions','destination-suggestions',
  'pickup-spinner','destination-spinner','pickup-status','destination-status','form-feedback',
  'compare-submit-btn','compare-submit-label','demand-multiplier-range','demand-multiplier-input',
  'fare-feedback','fare-results-subtitle','provider-cards-grid','all-combinations-section',
  'all-combinations-tbody','combinations-meta','rec-cheapest-card','rec-cheapest-badge',
  'rec-cheapest-title','rec-cheapest-meta','rec-cheapest-reason','rec-fastest-card',
  'rec-fastest-badge','rec-fastest-title','rec-fastest-meta','rec-fastest-reason',
  'rec-best-card','rec-best-badge','rec-best-title','rec-best-meta','rec-best-reason',
  'save-journey-btn','save-journey-label','save-journey-feedback','map-empty-overlay',
  'map-loading-overlay','map-error-overlay','map-error-text','route-map',
  'route-distance-value','route-duration-value','route-alternatives-bar','route-alternatives-list',
  'swap-locations-btn'
].forEach(id => {{ elements[id] = makeElement(id); }});
elements['demand-multiplier-range'].value = '1.0';
elements['demand-multiplier-input'].value = '1.0';
elements['compare-form'].querySelector = (sel) => sel.includes(':checked') ? {{ value: 'cab' }} : null;
elements['compare-form'].querySelectorAll = () => [];

const autoCalls = [];
const detailCalls = [];
const routeCalls = [];
const compareCalls = [];
let mode = 'normal';
let uuidCounter = 0;

const sandbox = {{
  console, setTimeout, clearTimeout, Math, Date, Number, Boolean, String, Array, Object, JSON, Promise,
  URLSearchParams,
  AbortController: typeof AbortController !== 'undefined' ? AbortController : function MockAC() {{ this.signal = {{}}; this.abort = () => {{}}; }},
  RIDECOMPARE_MAP_CONFIG: {{ provider: 'google' }},
  document: {{
    getElementById: (id) => elements[id] || null,
    createElement: (tag) => makeElement(tag),
    createTextNode: (t) => ({{ textContent: t }}),
    addEventListener() {{}},
  }},
  window: {{
    addEventListener() {{}},
    RIDECOMPARE_MAP_CONFIG: {{ provider: 'google' }},
    google: {{ maps: {{ importLibrary: async () => ({{ Map: class {{ fitBounds() {{}} }}, Polyline: class {{ setMap() {{}} addListener() {{}} }}, InfoWindow: class {{ close() {{}} setContent() {{}} open() {{}} }}, LatLngBounds: class {{ extend() {{}} }}, SymbolPath: {{ CIRCLE: 0 }}, Marker: class {{ setMap() {{}} addListener() {{}} }} }}), event: {{ trigger() {{}} }} }} }},
    crypto: {{ randomUUID: () => 'toksession00' + (++uuidCounter) }},
  }},
  fetch: async (url, opts) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 8 }}) }};
    if (url.startsWith('/api/locations/autocomplete')) {{
      const u = new URL('http://localhost' + url);
      const q = u.searchParams.get('q');
      const st = u.searchParams.get('session_token');
      autoCalls.push({{ q, st }});
      if (mode === '429' && q === 'RateDest') {{
        return {{ ok: false, status: 429, json: async () => ({{ status: 'error', error_type: 'rate_limit', message: 'Google Places autocomplete rate limit reached. Please pause briefly and try again.' }}) }};
      }}
      if (mode === 'auth' && q === 'AuthDest') {{
        return {{ ok: false, status: 502, json: async () => ({{ status: 'error', error_type: 'auth_error', message: 'Google Places authorization failed. Check API key validity.' }}) }};
      }}
      if (mode === 'network' && q === 'NetDest') {{
        throw new TypeError('Failed to fetch');
      }}
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          results: [{{
            place_id: q.includes('Agra') ? 'ChIJ_Agra_1' : 'ChIJ_Delhi_1',
            display_name: q.includes('Agra') ? 'Taj Mahal, Agra, India' : 'Connaught Place, Delhi, India',
            main_text: q.includes('Agra') ? 'Taj Mahal' : 'Connaught Place',
            secondary_text: q.includes('Agra') ? 'Agra, India' : 'Delhi, India',
          }}],
        }}),
      }};
    }}
    if (url.startsWith('/api/locations/details')) {{
      const u = new URL('http://localhost' + url);
      const pid = u.searchParams.get('place_id');
      const st = u.searchParams.get('session_token');
      detailCalls.push({{ pid, st }});
      const isAgra = pid === 'ChIJ_Agra_1';
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          place: {{
            place_id: pid,
            display_name: isAgra ? 'Taj Mahal, Agra, India' : 'Connaught Place, Delhi, India',
            latitude: isAgra ? 27.1751 : 28.6315,
            longitude: isAgra ? 78.0421 : 77.2167,
            country_code: 'IN',
            country: 'India',
          }},
        }}),
      }};
    }}
    if (url === '/api/routes') {{
      routeCalls.push(JSON.parse(opts.body));
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          route: {{ distance_km: 231.7, duration_minutes: 250.0, summary: 'Yamuna Expy', geometry: {{ type: 'LineString', coordinates: [[77.21, 28.63], [78.04, 27.17]] }}, route_coordinates: [[28.63, 77.21], [27.17, 78.04]], alternatives: [] }},
        }}),
      }};
    }}
    if (url === '/api/compare') {{
      compareCalls.push(JSON.parse(opts.body));
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success', currency: 'INR', journey: {{ distance_km: 231.7, duration_minutes: 250.0, demand_multiplier: 1.0 }},
          results: [], by_vehicle: {{ cab: [] }},
        }}),
      }};
    }}
    if (url === '/api/recommend') {{
      return {{ ok: true, status: 200, json: async () => ({{ status: 'success', cheapest: {{ route_name: 'Yamuna Expy', provider_name: 'Rapido', vehicle_name: 'Cab', distance_km: 231.7, duration_minutes: 250.0, estimated_fare: 2000 }}, fastest: {{ route_name: 'Yamuna Expy', vehicle_name: 'Cab', distance_km: 231.7, duration_minutes: 250.0, provider_models: [] }}, best_overall: {{ route_name: 'Yamuna Expy', provider_name: 'Rapido', vehicle_name: 'Cab', distance_km: 231.7, duration_minutes: 250.0, estimated_fare: 2000, scores: {{ weighted_score: 0.1, normalized_price: 0, normalized_duration: 0 }} }} }}) }};
    }}
    throw new Error('Unexpected fetch: ' + url);
  }},
}};
sandbox.window.document = sandbox.document;
vm.runInNewContext(fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8'), sandbox);

(async () => {{
  // 1. Short query (< 3 chars) triggers zero API requests
  elements['pickup-input'].value = 'De';
  elements['pickup-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 430));
  if (autoCalls.length !== 0) throw new Error('Expected 0 calls for <3 chars, got ' + autoCalls.length);

  // 2. Rapid typing collapses into ONE request
  for (const partial of ['Con', 'Conn', 'Conna', 'Connaught']) {{
    elements['pickup-input'].value = partial;
    elements['pickup-input'].dispatchEvent({{ type: 'input' }});
    await new Promise(r => setTimeout(r, 60));
  }}
  await new Promise(r => setTimeout(r, 430));
  if (autoCalls.length !== 1 || autoCalls[0].q !== 'Connaught') {{
    throw new Error('Expected exactly 1 debounced call for Connaught, got ' + JSON.stringify(autoCalls));
  }}

  // 3. Re-typing trailing whitespace reuses cached results without new API call
  elements['pickup-input'].value = 'Connaught  ';
  elements['pickup-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 430));
  if (autoCalls.length !== 1) throw new Error('Expected duplicate query suppression');

  // 4. Select pickup suggestion -> Place Details reuses SAME session_token
  elements['pickup-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 40));
  if (detailCalls.length !== 1 || detailCalls[0].st !== autoCalls[0].st) {{
    throw new Error('Place Details did not reuse search session_token');
  }}

  // 5. Type & select destination -> uses DIFFERENT session_token for its own session
  elements['destination-input'].value = 'Agra';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 430));
  if (autoCalls.length !== 2 || autoCalls[1].st === autoCalls[0].st) {{
    throw new Error('Destination should start a separate session_token');
  }}
  elements['destination-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 40));
  if (detailCalls.length !== 2 || detailCalls[1].st !== autoCalls[1].st) {{
    throw new Error('Destination Place Details did not reuse destination session_token');
  }}

  // 6. Full Compare flow succeeds when both locations were properly selected
  elements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 70));
  if (routeCalls.length !== 1 || compareCalls.length !== 1) {{
    throw new Error('Expected complete pickup -> destination -> Compare flow to run');
  }}

  // 7. Editing destination clears stale coordinates and Compare refuses arbitrary typed text
  elements['destination-input'].value = 'Manual Unselected City';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  elements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 40));
  if (routeCalls.length !== 1) throw new Error('Stale destination coords should be cleared on input edit');
  if (!elements['form-feedback'].textContent.includes('select both')) {{
    throw new Error('Expected selection validation error message');
  }}

  // 8. Rate-limit (429) on destination preserves typed text and pickup selection cleanly
  mode = '429';
  elements['destination-input'].value = 'RateDest';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 430));
  if (elements['destination-input'].value !== 'RateDest') throw new Error('Typed text cleared on 429');
  if (!elements['destination-status'].textContent.toLowerCase().includes('rate limit')) {{
    throw new Error('Expected rate-limit hint in destination-status');
  }}
  elements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 40));
  if (!elements['form-feedback'].textContent.toLowerCase().includes('rate limit')) {{
    throw new Error('Expected actionable rate-limit message on Compare submit');
  }}

  // 9. Auth and Network errors show appropriate diagnostics without crashing
  mode = 'auth';
  elements['destination-input'].value = 'AuthDest';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 430));
  if (!elements['destination-status'].textContent.toLowerCase().includes('authorization')) {{
    throw new Error('Expected auth error message in destination-status');
  }}

  mode = 'network';
  elements['destination-input'].value = 'NetDest';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 430));
  if (!elements['destination-status'].textContent.toLowerCase().includes('network error')) {{
    throw new Error('Expected network error message in destination-status');
  }}

  console.log('AUTOCOMPLETE_RELIABILITY_OK');
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(
            ["node", "-"],
            input=harness,
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        self.assertIn("AUTOCOMPLETE_RELIABILITY_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
