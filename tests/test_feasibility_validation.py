"""Tests for Geographic and Vehicle Feasibility Validation across services, APIs, SQLite, and UI."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from ridecompare import create_app
from ridecompare.config import GoogleMapsTestingConfig, TestingConfig
from ridecompare.feasibility_config import (
    MSG_INTERNATIONAL_UNSUPPORTED,
    MSG_NO_ROAD_ROUTE,
    MSG_VEHICLE_INELIGIBLE_PREFIX,
)
from ridecompare.services.feasibility_service import FeasibilityError, FeasibilityService


def _mock_response(status_code: int = 200, json_data=None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    return resp


def _temp_google_config(db_path: str):
    class TempGoogleSqliteConfig(GoogleMapsTestingConfig):
        DATABASE_PATH = db_path

    return TempGoogleSqliteConfig


def _google_route_payload(distance_m: int, duration_s: int, summary: str, coords: list[list[float]]):
    return {
        "routes": [
            {
                "distanceMeters": distance_m,
                "duration": f"{duration_s}s",
                "description": summary,
                "routeLabels": ["DEFAULT_ROUTE"],
                "polyline": {
                    "geoJsonLinestring": {
                        "type": "LineString",
                        "coordinates": coords,
                    }
                },
            }
        ]
    }


DELHI_PICKUP = {
    "name": "Connaught Place, New Delhi, India",
    "display_name": "Connaught Place, New Delhi, India",
    "latitude": 28.6315,
    "longitude": 77.2167,
    "country_code": "IN",
    "country": "India",
}
AGRA_DEST = {
    "name": "Taj Mahal, Agra, Uttar Pradesh, India",
    "display_name": "Taj Mahal, Agra, Uttar Pradesh, India",
    "latitude": 27.1751,
    "longitude": 78.0421,
    "country_code": "IN",
    "country": "India",
}
MUMBAI_DEST = {
    "name": "Gateway of India, Mumbai, Maharashtra, India",
    "display_name": "Gateway of India, Mumbai, Maharashtra, India",
    "latitude": 18.9220,
    "longitude": 72.8347,
    "country_code": "IN",
    "country": "India",
}
LUCKNOW_DEST = {
    "name": "Hazratganj, Lucknow, Uttar Pradesh, India",
    "display_name": "Hazratganj, Lucknow, Uttar Pradesh, India",
    "latitude": 26.8467,
    "longitude": 80.9462,
    "country_code": "IN",
    "country": "India",
}
PATNA_DEST = {
    "name": "Gandhi Maidan, Patna, Bihar, India",
    "display_name": "Gandhi Maidan, Patna, Bihar, India",
    "latitude": 25.5941,
    "longitude": 85.1376,
    "country_code": "IN",
    "country": "India",
}
BANGKOK_DEST = {
    "name": "Siam Paragon, Bangkok, Thailand",
    "display_name": "Siam Paragon, Bangkok, Thailand",
    "latitude": 13.7466,
    "longitude": 100.5347,
    "country_code": "TH",
    "country": "Thailand",
}
PORT_BLAIR_DEST = {
    "name": "Port Blair, Andaman and Nicobar Islands, India",
    "display_name": "Port Blair, Andaman and Nicobar Islands, India",
    "latitude": 11.6234,
    "longitude": 92.7265,
    "country_code": "IN",
    "country": "India",
}


class FeasibilityUnitTestCase(unittest.TestCase):
    """Unit tests covering vehicle boundaries and geographic validation rules."""

    def setUp(self) -> None:
        self.service = FeasibilityService()

    def test_exact_vehicle_distance_and_duration_boundaries(self) -> None:
        # Bike: 50.0 km / 180.0 min allowed; >50.0 km or >180.0 min rejected
        self.assertTrue(self.service.evaluate_vehicle("bike", 50.0, 180.0)["eligible"])
        self.assertFalse(self.service.evaluate_vehicle("bike", 50.01, 120.0)["eligible"])
        self.assertFalse(self.service.evaluate_vehicle("bike", 40.0, 180.1)["eligible"])

        # Auto: 75.0 km / 240.0 min allowed; >75.0 km or >240.0 min rejected
        self.assertTrue(self.service.evaluate_vehicle("auto", 75.0, 240.0)["eligible"])
        self.assertFalse(self.service.evaluate_vehicle("auto", 75.01, 150.0)["eligible"])
        self.assertFalse(self.service.evaluate_vehicle("auto", 60.0, 240.1)["eligible"])

        # Cab: evaluated independently; supports domestic long-distance road corridors without arbitrary cutoff
        for dist_km, dur_min in ((500.0, 600.0), (555.0, 510.0), (1060.0, 960.0), (1415.0, 1380.0)):
            cab_eval = self.service.evaluate_vehicle("cab", dist_km, dur_min)
            self.assertTrue(cab_eval["eligible"])
            self.assertFalse(cab_eval["availability_verified"])
            self.assertIsNone(cab_eval["max_distance_km"])
            self.assertIsNone(cab_eval["max_duration_minutes"])

    def test_international_detection_from_metadata_and_raw_coordinates(self) -> None:
        # Domestic pair succeeds
        geo_ok = self.service.validate_geography(DELHI_PICKUP, AGRA_DEST, require_coordinates=True)
        self.assertTrue(geo_ok["is_domestic"])
        self.assertEqual(geo_ok["pickup_country_code"], "IN")
        self.assertEqual(geo_ok["destination_country_code"], "IN")

        # Explicit country codes mismatch (Delhi -> Bangkok)
        with self.assertRaises(FeasibilityError) as ctx_meta:
            self.service.validate_geography(DELHI_PICKUP, BANGKOK_DEST, require_coordinates=True)
        self.assertEqual(ctx_meta.exception.code, "international_journey")
        self.assertIn(MSG_INTERNATIONAL_UNSUPPORTED, str(ctx_meta.exception))

        # Raw coordinate bypass attempt without country metadata (Delhi -> Bangkok)
        raw_delhi = {"latitude": 28.6315, "longitude": 77.2167}
        raw_bangkok = {"latitude": 13.7466, "longitude": 100.5347}
        with self.assertRaises(FeasibilityError) as ctx_raw:
            self.service.validate_geography(raw_delhi, raw_bangkok, require_coordinates=True)
        self.assertEqual(ctx_raw.exception.code, "international_journey")

        # Neighboring-country text suffix detection (India -> Nepal)
        with self.assertRaises(FeasibilityError):
            self.service.validate_geography(
                {"latitude": 28.63, "longitude": 77.21, "display_name": "New Delhi, India"},
                {"latitude": 27.71, "longitude": 85.32, "display_name": "Kathmandu, Nepal"},
                require_coordinates=True,
            )


class FeasibilityApiAndPersistenceTestCase(unittest.TestCase):
    """End-to-end API, geocoding, routing, persistence, and UI verification."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "feasibility_test.db")
        self.app = create_app(_temp_google_config(self.db_path))
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_location_service_extracts_country_from_google_and_nominatim(self) -> None:
        # Google Place Details with addressComponents
        det_payload = {
            "id": "ChIJ_BKK_1234",
            "displayName": {"text": "Siam Paragon"},
            "formattedAddress": "991 Rama I Rd, Bangkok 10330, Thailand",
            "location": {"latitude": 13.7466, "longitude": 100.5347},
            "addressComponents": [
                {"longText": "Thailand", "shortText": "TH", "types": ["country", "political"]}
            ],
        }
        loc_service = self.app.extensions["location_service"]
        with patch.object(loc_service._session, "get", return_value=_mock_response(200, det_payload)):
            det_resp = self.client.get("/api/locations/details?place_id=ChIJ_BKK_1234")
        self.assertEqual(det_resp.status_code, 200)
        place = det_resp.get_json()["place"]
        self.assertEqual(place["country_code"], "TH")
        self.assertEqual(place["country"], "Thailand")

        # Nominatim search with address.country_code
        nom_app = create_app(TestingConfig)
        nom_client = nom_app.test_client()
        nom_payload = [
            {
                "display_name": "Agra, Uttar Pradesh, India",
                "lat": "27.1751",
                "lon": "78.0421",
                "address": {"country_code": "in", "country": "India"},
            }
        ]
        with patch.object(
            nom_app.extensions["location_service"]._session,
            "get",
            return_value=_mock_response(200, nom_payload),
        ):
            nom_resp = nom_client.get("/api/locations/search?q=Agra")
        self.assertEqual(nom_resp.status_code, 200)
        self.assertEqual(nom_resp.get_json()["results"][0]["country_code"], "IN")

    def test_delhi_to_agra_cab_eligible_but_bike_and_auto_rejected(self) -> None:
        # ~231.7 km, 250 min via Yamuna Expy
        agra_route_payload = _google_route_payload(
            231700,
            15000,
            "Yamuna Expy",
            [[77.2167, 28.6315], [77.6500, 27.9000], [78.0421, 27.1751]],
        )
        routing_sess = self.app.extensions["routing_service"]._session
        with patch.object(routing_sess, "post", return_value=_mock_response(200, agra_route_payload)):
            route_resp = self.client.post(
                "/api/routes",
                json={"pickup": DELHI_PICKUP, "destination": AGRA_DEST},
            )
        self.assertEqual(route_resp.status_code, 200)
        route_json = route_resp.get_json()["route"]
        self.assertEqual(route_json["distance_km"], 231.7)
        self.assertFalse(route_json["vehicle_feasibility"]["by_vehicle"]["bike"]["eligible"])
        self.assertFalse(route_json["vehicle_feasibility"]["by_vehicle"]["auto"]["eligible"])
        self.assertTrue(route_json["vehicle_feasibility"]["by_vehicle"]["cab"]["eligible"])

        # Compare with Cab succeeds and returns ONLY Cab (3) combinations — never Bike/Auto fares
        cmp_cab = self.client.post(
            "/api/compare",
            json={
                "pickup": DELHI_PICKUP,
                "destination": AGRA_DEST,
                "distance_km": 231.7,
                "duration_minutes": 250.0,
                "vehicle": "cab",
                "demand_multiplier": 1.0,
            },
        )
        self.assertEqual(cmp_cab.status_code, 200)
        cmp_data = cmp_cab.get_json()
        self.assertEqual(cmp_data["combinations_count"], 3)
        self.assertTrue(all(r["vehicle"] == "cab" for r in cmp_data["results"]))
        self.assertEqual(cmp_data["by_vehicle"]["bike"], [])
        self.assertEqual(cmp_data["by_vehicle"]["auto"], [])

        # Saving Delhi -> Agra Cab stores ONLY the 3 eligible Cab baseline rows
        save_cab = self.client.post(
            "/api/history",
            json={
                "submission_token": "tok-agra-cab",
                "pickup": DELHI_PICKUP,
                "destination": AGRA_DEST,
                "routes": [{"route_index": 0, "route_name": "Yamuna Expy", "distance_km": 231.7, "duration_minutes": 250.0}],
                "selected_route_index": 0,
                "vehicle": "cab",
                "demand_multiplier": 1.0,
            },
        )
        self.assertEqual(save_cab.status_code, 201)
        self.assertEqual(len(save_cab.get_json()["journey"]["fare_results"]), 3)

        # Direct API calls for Bike or Auto on Delhi -> Agra MUST be rejected
        for bad_vehicle in ("bike", "auto"):
            for endpoint, body in (
                (
                    "/api/compare",
                    {
                        "pickup": DELHI_PICKUP,
                        "destination": AGRA_DEST,
                        "distance_km": 231.7,
                        "duration_minutes": 250.0,
                        "vehicle": bad_vehicle,
                    },
                ),
                (
                    "/api/recommend",
                    {
                        "pickup": DELHI_PICKUP,
                        "destination": AGRA_DEST,
                        "routes": [{"route_index": 0, "distance_km": 231.7, "duration_minutes": 250.0}],
                        "vehicle": bad_vehicle,
                    },
                ),
                (
                    "/api/simulate",
                    {
                        "pickup": DELHI_PICKUP,
                        "destination": AGRA_DEST,
                        "routes": [{"route_index": 0, "distance_km": 231.7, "duration_minutes": 250.0}],
                        "vehicle": bad_vehicle,
                        "traffic": "moderate",
                        "weather": "clear",
                    },
                ),
                (
                    "/api/history",
                    {
                        "submission_token": f"tok-agra-{bad_vehicle}",
                        "pickup": DELHI_PICKUP,
                        "destination": AGRA_DEST,
                        "routes": [{"route_index": 0, "distance_km": 231.7, "duration_minutes": 250.0}],
                        "selected_route_index": 0,
                        "vehicle": bad_vehicle,
                    },
                ),
            ):
                resp = self.client.post(endpoint, json=body)
                self.assertEqual(resp.status_code, 400, msg=f"{endpoint} ({bad_vehicle}) must return 400")
                self.assertIn(MSG_VEHICLE_INELIGIBLE_PREFIX, resp.get_json()["message"])

    def test_delhi_to_lucknow_patna_and_mumbai_supported_for_cab_only(self) -> None:
        long_domestic_cases = [
            (
                "lucknow",
                LUCKNOW_DEST,
                555000,
                30600,
                555.0,
                510.0,
                "Agra - Lucknow Expy",
                [[77.2167, 28.6315], [78.0421, 27.1751], [80.9462, 26.8467]],
            ),
            (
                "patna",
                PATNA_DEST,
                1060000,
                57600,
                1060.0,
                960.0,
                "Purvanchal Expy",
                [[77.2167, 28.6315], [80.9462, 26.8467], [85.1376, 25.5941]],
            ),
            (
                "mumbai",
                MUMBAI_DEST,
                1415000,
                82800,
                1415.0,
                1380.0,
                "NH 48",
                [[77.2167, 28.6315], [75.8577, 22.7196], [72.8347, 18.9220]],
            ),
        ]
        routing_sess = self.app.extensions["routing_service"]._session

        for idx, (slug, dest, dist_m, dur_s, dist_km, dur_min, summary, coords) in enumerate(
            long_domestic_cases, start=1
        ):
            with self.subTest(destination=slug):
                payload = _google_route_payload(dist_m, dur_s, summary, coords)
                with patch.object(routing_sess, "post", return_value=_mock_response(200, payload)):
                    route_resp = self.client.post(
                        "/api/routes",
                        json={"pickup": DELHI_PICKUP, "destination": dest},
                    )
                self.assertEqual(route_resp.status_code, 200)
                feas = route_resp.get_json()["route"]["vehicle_feasibility"]
                self.assertTrue(feas["any_eligible"])
                self.assertEqual(feas["eligible_vehicles"], ["cab"])
                self.assertTrue(feas["by_vehicle"]["cab"]["eligible"])
                self.assertFalse(feas["by_vehicle"]["bike"]["eligible"])
                self.assertFalse(feas["by_vehicle"]["auto"]["eligible"])

                # Cab comparison, recommendation, simulation, and saving MUST succeed
                cmp_resp = self.client.post(
                    "/api/compare",
                    json={
                        "pickup": DELHI_PICKUP,
                        "destination": dest,
                        "distance_km": dist_km,
                        "duration_minutes": dur_min,
                        "vehicle": "cab",
                    },
                )
                self.assertEqual(cmp_resp.status_code, 200)
                cmp_json = cmp_resp.get_json()
                self.assertEqual(cmp_json["combinations_count"], 3)
                self.assertTrue(all(r["vehicle"] == "cab" for r in cmp_json["results"]))
                self.assertEqual(cmp_json["by_vehicle"]["bike"], [])
                self.assertEqual(cmp_json["by_vehicle"]["auto"], [])

                rec_resp = self.client.post(
                    "/api/recommend",
                    json={
                        "pickup": DELHI_PICKUP,
                        "destination": dest,
                        "routes": [{"route_index": 0, "route_name": summary, "distance_km": dist_km, "duration_minutes": dur_min}],
                        "vehicle": "cab",
                    },
                )
                self.assertEqual(rec_resp.status_code, 200)
                self.assertEqual(rec_resp.get_json()["cheapest"]["vehicle"], "cab")

                sim_resp = self.client.post(
                    "/api/simulate",
                    json={
                        "pickup": DELHI_PICKUP,
                        "destination": dest,
                        "routes": [{"route_index": 0, "route_name": summary, "distance_km": dist_km, "duration_minutes": dur_min}],
                        "vehicle": "cab",
                        "traffic": "moderate",
                        "weather": "clear",
                    },
                )
                self.assertEqual(sim_resp.status_code, 200)

                save_resp = self.client.post(
                    "/api/history",
                    json={
                        "submission_token": f"tok-{slug}-cab-{idx}",
                        "pickup": DELHI_PICKUP,
                        "destination": dest,
                        "routes": [{"route_index": 0, "route_name": summary, "distance_km": dist_km, "duration_minutes": dur_min}],
                        "selected_route_index": 0,
                        "vehicle": "cab",
                    },
                )
                self.assertEqual(save_resp.status_code, 201)
                self.assertEqual(len(save_resp.get_json()["journey"]["fare_results"]), 3)

                # Bike and Auto must still be rejected cleanly & blocked from saving
                for ineligible_vehicle in ("bike", "auto"):
                    self.assertEqual(
                        self.client.post(
                            "/api/compare",
                            json={
                                "pickup": DELHI_PICKUP,
                                "destination": dest,
                                "distance_km": dist_km,
                                "duration_minutes": dur_min,
                                "vehicle": ineligible_vehicle,
                            },
                        ).status_code,
                        400,
                    )
                    self.assertEqual(
                        self.client.post(
                            "/api/history",
                            json={
                                "submission_token": f"tok-{slug}-{ineligible_vehicle}",
                                "pickup": DELHI_PICKUP,
                                "destination": dest,
                                "routes": [{"route_index": 0, "route_name": summary, "distance_km": dist_km, "duration_minutes": dur_min}],
                                "selected_route_index": 0,
                                "vehicle": ineligible_vehicle,
                            },
                        ).status_code,
                        400,
                    )

        self.assertEqual(self.client.get("/api/history").get_json()["total"], 3)

    def test_delhi_to_bangkok_rejected_before_routing_compare_recommend_simulate_and_save(self) -> None:
        routing_sess = self.app.extensions["routing_service"]._session
        with patch.object(routing_sess, "post") as mock_routes_post:
            # 1. With full geocoding metadata
            route_resp = self.client.post(
                "/api/routes",
                json={"pickup": DELHI_PICKUP, "destination": BANGKOK_DEST},
            )
            self.assertEqual(route_resp.status_code, 400)
            self.assertIn(MSG_INTERNATIONAL_UNSUPPORTED, route_resp.get_json()["message"])

            # 2. Bypass attempt using raw coordinates only (no country fields)
            raw_resp = self.client.post(
                "/api/routes",
                json={
                    "pickup": {"latitude": 28.6315, "longitude": 77.2167},
                    "destination": {"latitude": 13.7466, "longitude": 100.5347},
                },
            )
            self.assertEqual(raw_resp.status_code, 400)
            self.assertIn(MSG_INTERNATIONAL_UNSUPPORTED, raw_resp.get_json()["message"])

            # Upstream Google Routes API must NEVER even be called for international requests
            self.assertEqual(mock_routes_post.call_count, 0)

        # Bypass attempts on /compare, /recommend, /simulate, /history must all return 400
        self.assertEqual(
            self.client.post(
                "/api/compare",
                json={"pickup": DELHI_PICKUP, "destination": BANGKOK_DEST, "distance_km": 10.0, "duration_minutes": 20.0, "vehicle": "cab"},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/recommend",
                json={"pickup": DELHI_PICKUP, "destination": BANGKOK_DEST, "routes": [{"route_index": 0, "distance_km": 10.0, "duration_minutes": 20.0}], "vehicle": "cab"},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/simulate",
                json={"pickup": DELHI_PICKUP, "destination": BANGKOK_DEST, "routes": [{"route_index": 0, "distance_km": 10.0, "duration_minutes": 20.0}], "vehicle": "cab", "traffic": "normal", "weather": "clear"},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/history",
                json={"submission_token": "tok-bkk-1", "pickup": DELHI_PICKUP, "destination": BANGKOK_DEST, "routes": [{"route_index": 0, "distance_km": 10.0, "duration_minutes": 20.0}], "selected_route_index": 0, "vehicle": "cab"},
            ).status_code,
            400,
        )
        self.assertEqual(self.client.get("/api/history").get_json()["total"], 0)

    def test_same_country_no_road_connection_rejected_without_fares(self) -> None:
        # Delhi -> Port Blair (both IN, separated by sea -> routing returns empty routes list)
        routing_sess = self.app.extensions["routing_service"]._session
        with patch.object(routing_sess, "post", return_value=_mock_response(200, {"routes": []})):
            r_resp = self.client.post(
                "/api/routes",
                json={"pickup": DELHI_PICKUP, "destination": PORT_BLAIR_DEST},
            )
            self.assertEqual(r_resp.status_code, 404)
            self.assertEqual(r_resp.get_json()["message"], MSG_NO_ROAD_ROUTE)

            c_resp = self.client.post(
                "/api/compare",
                json={"pickup": DELHI_PICKUP, "destination": PORT_BLAIR_DEST, "vehicle": "cab"},
            )
            self.assertEqual(c_resp.status_code, 404)
            self.assertNotIn("results", c_resp.get_json())

            rec_resp = self.client.post(
                "/api/recommend",
                json={"pickup": DELHI_PICKUP, "destination": PORT_BLAIR_DEST, "vehicle": "cab"},
            )
            self.assertEqual(rec_resp.status_code, 404)

    def test_invalid_or_missing_coordinates_rejected_everywhere(self) -> None:
        # /api/routes invalid/missing
        for bad_geo in (
            {"pickup": {"latitude": 28.6}, "destination": AGRA_DEST},
            {"pickup": {"latitude": 99.0, "longitude": 77.2}, "destination": AGRA_DEST},
            {"pickup": DELHI_PICKUP, "destination": {"latitude": "bad", "longitude": 78.0}},
        ):
            self.assertEqual(self.client.post("/api/routes", json=bad_geo).status_code, 400)

        # /api/compare with partial pickup object
        self.assertEqual(
            self.client.post(
                "/api/compare",
                json={"pickup": {"latitude": 28.6}, "destination": AGRA_DEST, "distance_km": 10, "duration_minutes": 20, "vehicle": "cab"},
            ).status_code,
            400,
        )

        # /api/history requires valid coordinates
        self.assertEqual(
            self.client.post(
                "/api/history",
                json={
                    "submission_token": "tok-missing-coords",
                    "pickup": {"name": "Connaught Place"},
                    "destination": {"name": "India Gate"},
                    "routes": [{"route_index": 0, "distance_km": 5.0, "duration_minutes": 12.0}],
                    "selected_route_index": 0,
                    "vehicle": "cab",
                },
            ).status_code,
            400,
        )

    def test_direct_api_bypass_without_coordinates_still_blocked_by_vehicle_rules(self) -> None:
        # Attacker omits pickup/destination to avoid country check, passes 200 km with Bike/Auto -> blocked
        for ineligible in ("bike", "auto"):
            self.assertEqual(
                self.client.post(
                    "/api/compare",
                    json={"distance_km": 200.0, "duration_minutes": 210.0, "vehicle": ineligible},
                ).status_code,
                400,
            )
        # 1400 km without explicit vehicle returns ONLY Cab combinations (never Bike or Auto fares)
        long_resp = self.client.post(
            "/api/compare",
            json={"distance_km": 1400.0, "duration_minutes": 1300.0},
        )
        self.assertEqual(long_resp.status_code, 200)
        long_data = long_resp.get_json()
        self.assertEqual(long_data["combinations_count"], 3)
        self.assertTrue(all(r["vehicle"] == "cab" for r in long_data["results"]))
        self.assertEqual(long_data["by_vehicle"]["bike"], [])
        self.assertEqual(long_data["by_vehicle"]["auto"], [])

    def test_frontend_ui_hides_fares_and_blocks_save_for_rejected_routes_and_vehicles(self) -> None:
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
  'pickup-status','destination-status','form-feedback','compare-submit-btn','compare-submit-label',
  'demand-multiplier-range','demand-multiplier-input','fare-feedback','fare-results-subtitle',
  'provider-cards-grid','all-combinations-section','all-combinations-tbody','combinations-meta',
  'rec-cheapest-card','rec-cheapest-badge','rec-cheapest-title','rec-cheapest-meta','rec-cheapest-reason',
  'rec-fastest-card','rec-fastest-badge','rec-fastest-title','rec-fastest-meta','rec-fastest-reason',
  'rec-best-card','rec-best-badge','rec-best-title','rec-best-meta','rec-best-reason',
  'save-journey-btn','save-journey-label','save-journey-feedback','map-empty-overlay',
  'map-loading-overlay','map-error-overlay','map-error-text','route-map'
].forEach(id => {{ elements[id] = makeElement(id); }});
elements['demand-multiplier-range'].value = '1.0';
elements['demand-multiplier-input'].value = '1.0';
elements['save-journey-btn'].disabled = true;

let currentVehicle = 'bike';
elements['compare-form'].querySelector = (sel) => sel.includes(':checked') ? {{ value: currentVehicle }} : null;
elements['compare-form'].querySelectorAll = () => [];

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
    crypto: {{ randomUUID: () => 'tok-feasibility-ui' }},
  }},
  fetch: async (url, opts) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 8 }}) }};
    if (url.startsWith('/api/locations/autocomplete')) {{
      const isPick = url.includes('Delhi');
      const isBkk = url.includes('Bangkok');
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          results: [isPick
            ? {{ display_name: 'Delhi, India', latitude: 28.63, longitude: 77.21, country_code: 'IN', country: 'India' }}
            : (isBkk
              ? {{ display_name: 'Bangkok, Thailand', latitude: 13.75, longitude: 100.53, country_code: 'TH', country: 'Thailand' }}
              : {{ display_name: 'Agra, India', latitude: 27.17, longitude: 78.04, country_code: 'IN', country: 'India' }})],
        }}),
      }};
    }}
    if (url === '/api/routes') {{
      const body = JSON.parse(opts.body);
      if (body.destination.country_code === 'TH') {{
        return {{ ok: false, status: 400, json: async () => ({{ status: 'error', message: '{MSG_INTERNATIONAL_UNSUPPORTED}' }}) }};
      }}
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          route: {{ distance_km: 231.7, duration_minutes: 250.0, summary: 'Yamuna Expy', geometry: {{ type: 'LineString', coordinates: [[77.21, 28.63], [78.04, 27.17]] }}, route_coordinates: [[28.63, 77.21], [27.17, 78.04]], alternatives: [] }},
        }}),
      }};
    }}
    if (url === '/api/compare') {{
      return {{ ok: false, status: 400, json: async () => ({{ status: 'error', message: '{MSG_VEHICLE_INELIGIBLE_PREFIX} Bike is ineligible.' }}) }};
    }}
    if (url === '/api/recommend') {{
      return {{ ok: false, status: 400, json: async () => ({{ status: 'error', message: '{MSG_VEHICLE_INELIGIBLE_PREFIX} Bike is ineligible.' }}) }};
    }}
    throw new Error('Unexpected fetch: ' + url);
  }},
}};
sandbox.window.document = sandbox.document;
vm.runInNewContext(fs.readFileSync({json.dumps(str(app_js_path))}, 'utf8'), sandbox);

(async () => {{
  // Case A: Delhi -> Bangkok international rejection clears UI and shows message
  elements['pickup-input'].value = 'Delhi';
  elements['pickup-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  elements['pickup-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});

  elements['destination-input'].value = 'Bangkok';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  elements['destination-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});

  elements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 60));

  if (!elements['form-feedback'].textContent.includes('International journeys are not supported')) {{
    throw new Error('Expected international error message in form-feedback');
  }}
  if (!elements['save-journey-btn'].disabled) {{
    throw new Error('Save button must remain disabled for rejected international route');
  }}

  // Case B: Delhi -> Agra with ineligible Bike keeps Save button disabled and displays eligibility feedback
  elements['destination-input'].value = 'Agra';
  elements['destination-input'].dispatchEvent({{ type: 'input' }});
  await new Promise(r => setTimeout(r, 420));
  elements['destination-suggestions'].children[0].dispatchEvent({{ type: 'mousedown', preventDefault() {{}} }});

  elements['compare-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 80));

  if (!elements['fare-feedback'].textContent.includes('This vehicle category is not eligible')) {{
    throw new Error('Expected vehicle eligibility error message in fare-feedback');
  }}
  if (!elements['save-journey-btn'].disabled) {{
    throw new Error('Save button must stay disabled when vehicle comparison is rejected');
  }}
  console.log('FEASIBILITY_UI_OK');
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(
            ["node", "-"],
            input=harness,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        self.assertIn("FEASIBILITY_UI_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
