"""Tests for standardized Python and JavaScript human-readable duration formatting."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import shutil
import subprocess
import unittest

from ridecompare import create_app
from ridecompare.config import GoogleMapsTestingConfig
from ridecompare.utils.duration_formatter import format_duration, format_duration_delta


class DurationFormatterUnitTestCase(unittest.TestCase):
    """Verify required display rules, rounding consistency, and Python-JS parity."""

    def test_required_standard_duration_examples(self) -> None:
        cases = [
            (0, "0 min"),
            (0.0, "0 min"),
            (1, "1 min"),
            (15, "15 min"),
            (59, "59 min"),
            (60, "1 hr"),
            (85, "1 hr 25 min"),
            (120, "2 hr"),
            (345, "5 hr 45 min"),
            (1440, "24 hr"),
            (1578, "26 hr 18 min"),
        ]
        for raw_minutes, expected in cases:
            with self.subTest(minutes=raw_minutes):
                self.assertEqual(format_duration(raw_minutes), expected)

    def test_decimal_precision_and_rollover_rounding(self) -> None:
        self.assertEqual(format_duration(20.0), "20 min")
        self.assertEqual(format_duration(34.5), "34.5 min")
        self.assertEqual(format_duration(85.5), "1 hr 25.5 min")
        self.assertEqual(format_duration(14.55), "14.6 min")
        self.assertEqual(format_duration(59.95), "1 hr")
        self.assertEqual(format_duration(Decimal("119.96")), "2 hr")
        self.assertEqual(format_duration("345"), "5 hr 45 min")

        self.assertEqual(format_duration_delta(0), "+0 min")
        self.assertEqual(format_duration_delta(14.5), "+14.5 min")
        self.assertEqual(format_duration_delta(85), "+1 hr 25 min")

    def test_invalid_null_missing_and_negative_values(self) -> None:
        invalid_cases = [None, "", "   ", "abc", -1, -0.5, True, False, float("nan"), float("inf")]
        for bad in invalid_cases:
            with self.subTest(bad=bad):
                self.assertEqual(format_duration(bad), "--")
                self.assertEqual(format_duration(bad, fallback="N/A"), "N/A")

    def test_python_and_javascript_formatters_match_exactly(self) -> None:
        node = shutil.which("node")
        self.assertIsNotNone(node, "Node.js is required to test JS duration formatting")
        app_js_path = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"

        test_inputs = [
            0, 0.0, 1, 15, 20.0, 34.5, 59, 59.95, 60, 60.5, 85, 85.5,
            120, 271.0, 345, 1440, 1578, "345", "14.55",
            None, "", "abc", -5, True, False,
        ]
        # Replace Python float NaN/Inf with string markers handled in JS
        py_results = [format_duration(v) for v in test_inputs]
        py_delta_results = [format_duration_delta(v) for v in test_inputs if not isinstance(v, (int, float)) or v >= 0]
        delta_inputs = [v for v in test_inputs if not isinstance(v, (int, float)) or v >= 0]

        harness = f"""
const fs = require('fs');
const vm = require('vm');
const sandbox = {{
  console, setTimeout, clearTimeout, Math, Date, Number, Boolean, String, Array, Object, JSON, Promise,
  URLSearchParams,
  RIDECOMPARE_MAP_CONFIG: {{ provider: 'leaflet' }},
  document: {{ getElementById: () => null, createElement: () => ({{}}), addEventListener() {{}} }},
  window: {{ addEventListener() {{}} }},
  fetch: async () => ({{ ok: true, status: 200, json: async () => ({{}}) }}),
}};
sandbox.window.document = sandbox.document;
vm.runInNewContext(fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8'), sandbox);

const fmt = sandbox.window.RideCompareFormatters;
if (!fmt || typeof fmt.formatDuration !== 'function') {{
  throw new Error('RideCompareFormatters.formatDuration not exposed');
}}
const inputs = {json.dumps(test_inputs)};
const deltaInputs = {json.dumps(delta_inputs)};
const out = {{
  durations: inputs.map(v => fmt.formatDuration(v)),
  deltas: deltaInputs.map(v => fmt.formatDurationDelta(v)),
  nanVal: fmt.formatDuration(Number.NaN),
  infVal: fmt.formatDuration(Number.POSITIVE_INFINITY),
  undefVal: fmt.formatDuration(undefined),
}};
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(
            ["node", "-"],
            input=harness,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        js_out = json.loads(proc.stdout.strip().splitlines()[-1])

        self.assertEqual(js_out["durations"], py_results)
        self.assertEqual(js_out["deltas"], py_delta_results)
        self.assertEqual(js_out["nanVal"], "--")
        self.assertEqual(js_out["infVal"], "--")
        self.assertEqual(js_out["undefVal"], "--")

    def test_api_responses_preserve_numeric_minutes_while_formatting_human_text(self) -> None:
        app = create_app(GoogleMapsTestingConfig)
        client = app.test_client()

        # Recommend API: Delhi -> Agra 231.7 km, 250 min (4 hr 10 min)
        rec_resp = client.post(
            "/api/recommend",
            json={
                "routes": [{"route_index": 0, "route_name": "Yamuna Expy", "distance_km": 231.7, "duration_minutes": 250.0}],
                "vehicle": "cab",
                "demand_multiplier": 1.0,
            },
        )
        self.assertEqual(rec_resp.status_code, 200)
        rec_json = rec_resp.get_json()
        # Raw numeric API field remains in minutes
        self.assertEqual(rec_json["fastest"]["duration_minutes"], 250.0)
        # Human-readable text explanation uses formatted hours+minutes
        self.assertIn("4 hr 10 min", rec_json["fastest"]["explanation"])

        # Simulate API: 250.0 * 1.50 * 1.00 = 375.0 min (6 hr 15 min), delay +125.0 min (+2 hr 5 min)
        sim_resp = client.post(
            "/api/simulate",
            json={
                "routes": [{"route_index": 0, "route_name": "Yamuna Expy", "distance_km": 231.7, "duration_minutes": 250.0}],
                "vehicle": "cab",
                "traffic": "heavy",
                "weather": "clear",
                "demand_multiplier": 1.0,
            },
        )
        self.assertEqual(sim_resp.status_code, 200)
        sim_json = sim_resp.get_json()
        # Raw numeric API fields preserved in minutes
        self.assertEqual(sim_json["comparison_summary"]["baseline_duration_minutes"], 250.0)
        self.assertEqual(sim_json["comparison_summary"]["simulated_duration_minutes"], 375.0)
        self.assertEqual(sim_json["additional_delay_minutes"], 125.0)
        # Human-readable impact summary uses formatted hours+minutes
        summary_text = sim_json["comparison_summary"]["impact_summary"]
        self.assertIn("4 hr 10 min", summary_text)
        self.assertIn("6 hr 15 min", summary_text)
        self.assertIn("+2 hr 5 min", summary_text)


if __name__ == "__main__":
    unittest.main()
