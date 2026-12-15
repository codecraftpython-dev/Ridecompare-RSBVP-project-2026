"""Milestone 3 tests: Google Maps Platform (Places API New, Routes API, Maps JS API)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch
import requests

from ridecompare import create_app
from ridecompare.config import GoogleMapsTestingConfig


def _mock_response(status_code: int = 200, json_data=None, json_error: bool = False) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    if json_error:
        resp.json.side_effect = ValueError("Invalid JSON")
    else:
        resp.json.return_value = json_data
    return resp


class Milestone3GoogleMapsTestCase(unittest.TestCase):
    """Verify Places API (New), Routes API, and Google Maps JS API integration."""

    def setUp(self) -> None:
        self.app = create_app(GoogleMapsTestingConfig)
        self.client = self.app.test_client()

    def test_config_and_home_page_expose_browser_key_only_not_server_key(self) -> None:
        config_resp = self.client.get("/api/config")
        self.assertEqual(config_resp.status_code, 200)
        cfg = config_resp.get_json()
        self.assertEqual(cfg["map_provider"], "google")
        self.assertEqual(cfg["geocoding_provider"], "google")
        self.assertEqual(cfg["routing_provider"], "google")
        self.assertTrue(cfg["google_maps_configured"])

        config_raw = config_resp.get_data(as_text=True)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_SERVER_KEY, config_raw)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_BROWSER_KEY, config_raw)

        home_resp = self.client.get("/")
        self.assertEqual(home_resp.status_code, 200)
        html = home_resp.get_data(as_text=True)
        self.assertIn("importLibrary", html)
        self.assertIn(GoogleMapsTestingConfig.GOOGLE_MAPS_BROWSER_KEY, html)
        self.assertNotIn(GoogleMapsTestingConfig.GOOGLE_MAPS_SERVER_KEY, html)

    def test_places_text_search_and_caching(self) -> None:
        places_payload = {
            "places": [
                {
                    "id": "ChIJV9BBtzf9DDkR8cOTc-SI7s0",
                    "displayName": {"text": "Connaught Place", "languageCode": "en"},
                    "formattedAddress": "Connaught Place, New Delhi, Delhi 110001, India",
                    "location": {"latitude": 28.63042, "longitude": 77.217722},
                    "primaryType": "sublocality_level_1",
                },
                {
                    "id": "bad_coords",
                    "displayName": {"text": "Invalid Place"},
                    "location": {"latitude": 120.0, "longitude": 77.2},
                },
            ]
        }

        with patch.object(
            self.app.extensions["location_service"]._session,
            "post",
            return_value=_mock_response(200, places_payload),
        ) as mock_post:
            resp1 = self.client.get("/api/locations/search?q=Connaught+Place")
            resp2 = self.client.get("/api/locations/search?q=connaught+place")

        self.assertEqual(resp1.status_code, 200)
        data = resp1.get_json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["provider"], "google")
        self.assertEqual(data["count"], 1)
        item = data["results"][0]
        self.assertEqual(item["place_id"], "ChIJV9BBtzf9DDkR8cOTc-SI7s0")
        self.assertEqual(item["display_name"], "Connaught Place, New Delhi, Delhi 110001, India")
        self.assertAlmostEqual(item["latitude"], 28.63042, places=5)
        self.assertAlmostEqual(item["longitude"], 77.217722, places=5)
        self.assertEqual(item["place_type"], "sublocality level 1")

        # Cached second call should not hit upstream again
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(mock_post.call_count, 1)
        sent_headers = mock_post.call_args.kwargs["headers"]
        self.assertEqual(sent_headers["X-Goog-Api-Key"], GoogleMapsTestingConfig.GOOGLE_MAPS_SERVER_KEY)
        self.assertIn("places.location", sent_headers["X-Goog-FieldMask"])

    def test_places_autocomplete_and_place_details(self) -> None:
        autocomplete_payload = {
            "suggestions": [
                {
                    "placePrediction": {
                        "placeId": "ChIJ_IndiaGate_123",
                        "text": {"text": "India Gate, New Delhi, Delhi, India"},
                        "structuredFormat": {
                            "mainText": {"text": "India Gate"},
                            "secondaryText": {"text": "New Delhi, Delhi, India"},
                        },
                        "types": ["tourist_attraction", "point_of_interest"],
                    }
                }
            ]
        }
        details_payload = {
            "id": "ChIJ_IndiaGate_123",
            "displayName": {"text": "India Gate", "languageCode": "en"},
            "formattedAddress": "Kartavya Path, India Gate, New Delhi, Delhi 110001, India",
            "location": {"latitude": 28.612912, "longitude": 77.22951},
            "primaryType": "tourist_attraction",
        }

        loc_service = self.app.extensions["location_service"]
        with patch.object(
            loc_service._session,
            "post",
            return_value=_mock_response(200, autocomplete_payload),
        ):
            auto_resp = self.client.get("/api/locations/autocomplete?q=India+Ga")

        self.assertEqual(auto_resp.status_code, 200)
        auto_data = auto_resp.get_json()
        self.assertEqual(auto_data["status"], "success")
        self.assertEqual(auto_data["count"], 1)
        suggestion = auto_data["results"][0]
        self.assertEqual(suggestion["place_id"], "ChIJ_IndiaGate_123")
        self.assertEqual(suggestion["main_text"], "India Gate")
        self.assertEqual(suggestion["secondary_text"], "New Delhi, Delhi, India")
        self.assertEqual(suggestion["place_type"], "tourist attraction")

        with patch.object(
            loc_service._session,
            "get",
            return_value=_mock_response(200, details_payload),
        ) as mock_get:
            det_resp1 = self.client.get("/api/locations/details?place_id=ChIJ_IndiaGate_123")
            det_resp2 = self.client.get("/api/locations/details?place_id=ChIJ_IndiaGate_123")

        self.assertEqual(det_resp1.status_code, 200)
        det_data = det_resp1.get_json()
        self.assertEqual(det_data["status"], "success")
        self.assertAlmostEqual(det_data["place"]["latitude"], 28.612912, places=5)
        self.assertAlmostEqual(det_data["place"]["longitude"], 77.22951, places=5)
        self.assertEqual(det_resp2.status_code, 200)
        self.assertEqual(mock_get.call_count, 1)

        bad_det = self.client.get("/api/locations/details?place_id=../bad/path")
        self.assertEqual(bad_det.status_code, 400)

    def test_google_routes_api_with_alternatives_and_default_selection(self) -> None:
        routes_payload = {
            "routes": [
                {
                    "distanceMeters": 5263,
                    "duration": "1500s",
                    "description": "Janpath Rd",
                    "routeLabels": ["DEFAULT_ROUTE_ALTERNATE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [
                                [77.2167, 28.6315],
                                [77.2200, 28.6200],
                                [77.2295, 28.6129],
                            ],
                        }
                    },
                },
                {
                    "distanceMeters": 4700,
                    "duration": "1200s",
                    "description": "Connaught Cir",
                    "routeLabels": ["DEFAULT_ROUTE"],
                    "polyline": {
                        "geoJsonLinestring": {
                            "type": "LineString",
                            "coordinates": [
                                [77.2167, 28.6315],
                                [77.2240, 28.6220],
                                [77.2295, 28.6129],
                            ],
                        }
                    },
                },
            ]
        }

        body = {
            "pickup": {"latitude": 28.6315, "longitude": 77.2167},
            "destination": {"latitude": 28.6129, "longitude": 77.2295},
        }

        with patch.object(
            self.app.extensions["routing_service"]._session,
            "post",
            return_value=_mock_response(200, routes_payload),
        ) as mock_post:
            resp = self.client.post("/api/routes", json=body)

        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertEqual(payload["status"], "success")
        self.assertEqual(payload["provider"], "google")

        route = payload["route"]
        # DEFAULT_ROUTE (4700m / 1200s) must be promoted as primary
        self.assertEqual(route["distance_km"], 4.7)
        self.assertEqual(route["duration_minutes"], 20.0)
        self.assertEqual(route["summary"], "Connaught Cir")
        self.assertEqual(route["route_labels"], ["DEFAULT_ROUTE"])
        self.assertEqual(route["route_coordinates"][0], [28.6315, 77.2167])
        self.assertEqual(len(route["alternatives"]), 1)
        self.assertEqual(route["alternatives"][0]["distance_km"], 5.26)
        self.assertEqual(route["alternatives"][0]["duration_minutes"], 25.0)
        self.assertEqual(route["alternatives"][0]["summary"], "Janpath Rd")

        sent_json = mock_post.call_args.kwargs["json"]
        self.assertTrue(sent_json["computeAlternativeRoutes"])
        self.assertEqual(sent_json["polylineEncoding"], "GEO_JSON_LINESTRING")
        sent_headers = mock_post.call_args.kwargs["headers"]
        self.assertEqual(sent_headers["X-Goog-Api-Key"], GoogleMapsTestingConfig.GOOGLE_MAPS_SERVER_KEY)

    def test_google_routes_no_route_and_error_handling_never_fabricates(self) -> None:
        valid_body = {
            "pickup": {"latitude": 28.6315, "longitude": 77.2167},
            "destination": {"latitude": 28.6129, "longitude": 77.2295},
        }
        session = self.app.extensions["routing_service"]._session

        with patch.object(session, "post", return_value=_mock_response(200, {})):
            empty_resp = self.client.post("/api/routes", json=valid_body)
        self.assertEqual(empty_resp.status_code, 404)
        self.assertEqual(empty_resp.get_json()["status"], "error")

        with patch.object(session, "post", side_effect=requests.Timeout("Timeout")):
            timeout_resp = self.client.post("/api/routes", json=valid_body)
        self.assertEqual(timeout_resp.status_code, 504)

        malformed = {
            "routes": [
                {
                    "distanceMeters": 2000,
                    "duration": "not-a-duration",
                    "polyline": {"geoJsonLinestring": {"type": "LineString", "coordinates": [[77.2, 28.6], [77.21, 28.61]]}},
                }
            ]
        }
        with patch.object(session, "post", return_value=_mock_response(200, malformed)):
            bad_payload_resp = self.client.post("/api/routes", json=valid_body)
        self.assertEqual(bad_payload_resp.status_code, 502)


if __name__ == "__main__":
    unittest.main()
