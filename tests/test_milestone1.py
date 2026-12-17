"""Milestone 1 tests: Flask server, config endpoint, error handlers, and frontend pages."""

from __future__ import annotations

import unittest

from ridecompare import create_app
from ridecompare.config import TestingConfig


class Milestone1TestCase(unittest.TestCase):
    """Verify Milestone 1 application setup and skeleton routes."""

    def setUp(self) -> None:
        self.app = create_app(TestingConfig)
        self.client = self.app.test_client()

    def test_health_endpoint(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertIsNotNone(payload)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["service"], "RideCompare")
        self.assertGreaterEqual(payload["current_milestone"], 1)
        self.assertIn("timestamp", payload)
        self.assertTrue(payload["milestones"]["project_setup"])

    def test_config_endpoint_exposes_only_safe_public_data(self) -> None:
        response = self.client.get("/api/config")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "ok")

        provider_ids = [p["id"] for p in payload["providers"]]
        vehicle_ids = [v["id"] for v in payload["vehicles"]]
        self.assertEqual(provider_ids, ["uber", "ola", "rapido"])
        self.assertEqual(vehicle_ids, ["bike", "auto", "cab"])
        self.assertIn("data_policy_notice", payload)

        raw_text = response.get_data(as_text=True)
        self.assertNotIn("SECRET_KEY", raw_text)
        self.assertNotIn("OPENROUTESERVICE_API_KEY", raw_text)

    def test_api_404_and_405_return_json(self) -> None:
        not_found_resp = self.client.get("/api/does-not-exist")
        self.assertEqual(not_found_resp.status_code, 404)
        self.assertEqual(not_found_resp.get_json()["status"], "error")

        method_resp = self.client.post("/api/health")
        self.assertEqual(method_resp.status_code, 405)
        self.assertEqual(method_resp.get_json()["status"], "error")

    def test_all_frontend_pages_render(self) -> None:
        routes_and_titles = [
            ("/", "Compare Rides"),
            ("/analytics", "Analytics Dashboard"),
            ("/history", "Journey History"),
            ("/research", "Research Lab"),
            ("/about", "About RideCompare"),
        ]
        for path, expected_text in routes_and_titles:
            with self.subTest(path=path):
                resp = self.client.get(path)
                self.assertEqual(resp.status_code, 200)
                html = resp.get_data(as_text=True)
                self.assertIn(expected_text, html)
                self.assertIn("styles.css", html)
                self.assertIn("app.js", html)

    def test_terms_page_and_local_assets_render(self) -> None:
        resp = self.client.get("/terms")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Terms &amp; Conditions", html)
        self.assertIn("Model-Based Estimates Only", html)
        self.assertIn("Offline Demo Mode Sample Data", html)
        self.assertIn("2026 RideCompare. All rights reserved.", html)

        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn("Compare Bike, Auto &amp; Cab Fares Before You Book", home_html)
        self.assertIn("/terms", home_html)
        self.assertIn("hero-mobility.webp", home_html)
        self.assertIn("mode-bike.webp", home_html)
        self.assertIn("mode-auto.webp", home_html)
        self.assertIn("mode-cab.webp", home_html)

        about_html = self.client.get("/about").get_data(as_text=True)
        self.assertIn("about-commuters.webp", about_html)

    def test_brand_svg_logos_and_favicon_render_and_serve_offline_safe(self) -> None:
        import xml.etree.ElementTree as ET

        svg_paths = (
            "/static/images/favicon.svg",
            "/static/images/ridecompare-mark.svg",
            "/static/images/ridecompare-ai-logo.svg",
        )
        for asset_path in svg_paths:
            with self.subTest(asset=asset_path):
                with self.client.get(asset_path) as res:
                    self.assertEqual(res.status_code, 200)
                    self.assertIn("svg", (res.mimetype or "").lower())
                    svg_text = res.get_data(as_text=True)
                    self.assertIn("<svg", svg_text)
                    svg_no_ns = svg_text.replace('xmlns="http://www.w3.org/2000/svg"', "")
                    self.assertNotIn("http://", svg_no_ns)
                    self.assertNotIn("https://", svg_no_ns)
                    ET.fromstring(svg_text)

        for route in ("/", "/analytics", "/history", "/research", "/about", "/feedback", "/terms"):
            with self.subTest(route=route):
                with self.client.get(route) as res:
                    html = res.get_data(as_text=True)
                    self.assertIn('rel="icon" type="image/svg+xml"', html)
                    self.assertIn("favicon.svg", html)
                    self.assertIn("ridecompare-mark.svg", html)
                    self.assertIn("ridecompare-ai-logo.svg", html)
                    for removed_id in (
                        "demand-multiplier-input",
                        "demand-multiplier-range",
                        "demand-multiplier-badge",
                        "sim-demand-readout",
                        "res-demand-input",
                        "res-demand-range",
                        "res-demand-badge",
                    ):
                        self.assertNotIn(removed_id, html)


if __name__ == "__main__":
    unittest.main()
