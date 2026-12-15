"""Milestone 2 tests: Server-side geocoding, coordinate validation, and road routing."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch
import requests

from ridecompare import create_app
from ridecompare.config import TestingConfig
from ridecompare.services.geo_validation import CoordinateValidationError, validate_coordinates


def _mock_response(status_code: int = 200, json_data=None, json_error: bool = False) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    if json_error:
        resp.json.side_effect = ValueError("Invalid JSON")
    else:
        resp.json.return_value = json_data
    return resp


class Milestone2TestCase(unittest.TestCase):
    """Verify Milestone 2 location search and road routing endpoints with mocked HTTP."""

    def setUp(self) -> None:
        self.app = create_app(TestingConfig)
        self.client = self.app.test_client()

    def test_valid_location_search_and_caching(self) -> None:
        nominatim_payload = [
            {
                "display_name": "Connaught Place, New Delhi, India",
                "lat": "28.631500",
                "lon": "77.216700",
                "type": "suburb",
            },
            {
                "display_name": "Invalid Entry Ignored",
                "lat": "999.0",
                "lon": "77.2",
            },
        ]

        with patch.object(
            self.app.extensions["location_service"]._session,
            "get",
            return_value=_mock_response(200, nominatim_payload),
        ) as mock_get:
            resp1 = self.client.get("/api/locations/search?q=Connaught+Place")
            resp2 = self.client.get("/api/locations/search?q=connaught+place")

        self.assertEqual(resp1.status_code, 200)
        data = resp1.get_json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["display_name"], "Connaught Place, New Delhi, India")
        self.assertAlmostEqual(data["results"][0]["latitude"], 28.6315, places=4)
        self.assertAlmostEqual(data["results"][0]["longitude"], 77.2167, places=4)
        self.assertEqual(data["results"][0]["place_type"], "suburb")

        # Second normalized request should hit cache rather than upstream provider
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(mock_get.call_count, 1)
        sent_headers = mock_get.call_args.kwargs["headers"]
        self.assertIn("User-Agent", sent_headers)
        self.assertTrue(len(sent_headers["User-Agent"]) > 3)

    def test_empty_and_short_location_query_rejected(self) -> None:
        for query in ("", "   ", "a"):
            with self.subTest(query=query):
                resp = self.client.get(f"/api/locations/search?q={query}")
                self.assertEqual(resp.status_code, 400)
                payload = resp.get_json()
                self.assertEqual(payload["status"], "error")

    def test_invalid_coordinates_rejected(self) -> None:
        invalid_cases = [
            (91.0, 77.2),
            (-91.0, 77.2),
            (28.6, 181.0),
            (28.6, -181.0),
            ("not-a-number", 77.2),
            (None, 77.2),
            (True, 77.2),
            (float("nan"), 77.2),
        ]
        for lat, lon in invalid_cases:
            with self.subTest(lat=lat, lon=lon):
                with self.assertRaises(CoordinateValidationError):
                    validate_coordinates(lat, lon)

    def test_geocoding_provider_timeout_returns_504(self) -> None:
        with patch.object(
            self.app.extensions["location_service"]._session,
            "get",
            side_effect=requests.Timeout("Timed out"),
        ):
            resp = self.client.get("/api/locations/search?q=India+Gate")

        self.assertEqual(resp.status_code, 504)
        payload = resp.get_json()
        self.assertEqual(payload["status"], "error")
        self.assertIn("timed out", payload["message"].lower())

    def test_valid_route_request_and_unit_conversions(self) -> None:
        osrm_payload = {
            "code": "Ok",
            "routes": [
                {
                    "distance": 15200.0,
                    "duration": 1920.0,
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [
                            [77.2167, 28.6315],
                            [77.1500, 28.5900],
                            [77.1000, 28.5562],
                        ],
                    },
                },
                {
                    "distance": 16850.0,
                    "duration": 2100.0,
                    "geometry": {
                        "type": "LineString",
                        "coordinates": [
                            [77.2167, 28.6315],
                            [77.1800, 28.6000],
                            [77.1000, 28.5562],
                        ],
                    },
                },
            ],
        }

        request_body = {
            "pickup": {"latitude": 28.6315, "longitude": 77.2167},
            "destination": {"latitude": 28.5562, "longitude": 77.1000},
        }

        with patch.object(
            self.app.extensions["routing_service"]._session,
            "get",
            return_value=_mock_response(200, osrm_payload),
        ):
            resp = self.client.post("/api/routes", json=request_body)

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertEqual(payload["status"], "success")
        route = payload["route"]
        self.assertEqual(route["distance_km"], 15.2)
        self.assertEqual(route["duration_minutes"], 32.0)
        self.assertEqual(route["geometry"]["type"], "LineString")
        # GeoJSON [lon, lat] converted to Leaflet [lat, lon]
        self.assertEqual(route["route_coordinates"][0], [28.6315, 77.2167])
        self.assertEqual(len(route["alternatives"]), 1)
        self.assertEqual(route["alternatives"][0]["distance_km"], 16.85)
        self.assertEqual(route["alternatives"][0]["duration_minutes"], 35.0)

    def test_invalid_route_requests_return_400(self) -> None:
        bad_payloads = [
            {},
            {"pickup": {"latitude": 28.6315, "longitude": 77.2167}},
            {
                "pickup": {"latitude": 95.0, "longitude": 77.2167},
                "destination": {"latitude": 28.5562, "longitude": 77.1000},
            },
            {
                "pickup": {"latitude": 28.6315, "longitude": 77.2167},
                "destination": {"latitude": 28.6315, "longitude": 77.2167},
            },
        ]
        for body in bad_payloads:
            with self.subTest(body=body):
                resp = self.client.post("/api/routes", json=body)
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.get_json()["status"], "error")

    def test_routing_provider_failure_and_no_route(self) -> None:
        valid_body = {
            "pickup": {"latitude": 28.6315, "longitude": 77.2167},
            "destination": {"latitude": 28.5562, "longitude": 77.1000},
        }

        with patch.object(
            self.app.extensions["routing_service"]._session,
            "get",
            return_value=_mock_response(400, {"code": "NoRoute", "message": "Impossible route"}),
        ):
            no_route_resp = self.client.post("/api/routes", json=valid_body)
        self.assertEqual(no_route_resp.status_code, 404)

        with patch.object(
            self.app.extensions["routing_service"]._session,
            "get",
            side_effect=requests.Timeout("OSRM timeout"),
        ):
            timeout_resp = self.client.post("/api/routes", json=valid_body)
        self.assertEqual(timeout_resp.status_code, 504)

        with patch.object(
            self.app.extensions["routing_service"]._session,
            "get",
            return_value=_mock_response(503, None, json_error=True),
        ):
            bad_gw_resp = self.client.post("/api/routes", json=valid_body)
        self.assertEqual(bad_gw_resp.status_code, 502)

    def test_invalid_routing_provider_payload_returns_502(self) -> None:
        valid_body = {
            "pickup": {"latitude": 28.6315, "longitude": 77.2167},
            "destination": {"latitude": 28.5562, "longitude": 77.1000},
        }
        malformed_osrm = {
            "code": "Ok",
            "routes": [
                {
                    "distance": -100,
                    "duration": 60,
                    "geometry": {"type": "Point", "coordinates": [77.2, 28.6]},
                }
            ],
        }
        with patch.object(
            self.app.extensions["routing_service"]._session,
            "get",
            return_value=_mock_response(200, malformed_osrm),
        ):
            resp = self.client.post("/api/routes", json=valid_body)

        self.assertEqual(resp.status_code, 502)
        self.assertEqual(resp.get_json()["status"], "error")


if __name__ == "__main__":
    unittest.main()
