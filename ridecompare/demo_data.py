"""Curated deterministic Indian corridor dataset for Milestone 10 Offline Exhibition Demo Mode.

IMPORTANT DISCLAIMER:
All routes, coordinates, distances, and baseline travel times here are static,
curated exhibition sample trajectories representing major Indian travel corridors.
They are used ONLY when the user explicitly activates Offline Demo Mode and must
never be represented as live Google Routes API responses or saved into live Journey
History / Research Lab datasets.
"""

from __future__ import annotations

from typing import Any

DEMO_DATA_DISCLAIMER = (
    "Offline Demo Mode uses static curated sample corridors and mathematical model "
    "estimates for demonstration only — not live Google Maps navigation, real-time "
    "traffic, or commercial Uber, Ola, or Rapido quotes."
)


def _route_payload(
    *,
    summary: str,
    distance_km: float,
    duration_minutes: float,
    coords_lat_lon: list[list[float]],
    route_labels: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "summary": summary,
        "distance_km": round(float(distance_km), 2),
        "duration_minutes": round(float(duration_minutes), 1),
        "route_labels": route_labels or [],
        "route_coordinates": [[round(lat, 5), round(lon, 5)] for lat, lon in coords_lat_lon],
        "geometry": {
            "type": "LineString",
            "coordinates": [[round(lon, 5), round(lat, 5)] for lat, lon in coords_lat_lon],
        },
    }


DEMO_JOURNEYS: tuple[dict[str, Any], ...] = (
    {
        "demo_id": "delhi-noida",
        "title": "Delhi CP → Noida Sector 18",
        "category": "Intra-City / NCR Short Corridor (Bike, Auto & Cab Eligible)",
        "description": "Short urban NCR corridor demonstrating all three eligible vehicle categories (Bike, Auto, Cab).",
        "pickup": {
            "name": "Connaught Place, New Delhi",
            "display_name": "Connaught Place, New Delhi, Delhi, India (Demo Sample)",
            "latitude": 28.6315,
            "longitude": 77.2167,
            "country_code": "IN",
            "country": "India",
        },
        "destination": {
            "name": "Sector 18, Noida",
            "display_name": "Sector 18, Noida, Uttar Pradesh, India (Demo Sample)",
            "latitude": 28.5708,
            "longitude": 77.3260,
            "country_code": "IN",
            "country": "India",
        },
        "routes": [
            _route_payload(
                summary="DND Flyway via Barapullah",
                distance_km=18.4,
                duration_minutes=34.0,
                route_labels=["DEFAULT_ROUTE"],
                coords_lat_lon=[
                    [28.6315, 77.2167],
                    [28.6129, 77.2295],
                    [28.5921, 77.2430],
                    [28.5784, 77.2695],
                    [28.5738, 77.2974],
                    [28.5708, 77.3260],
                ],
            ),
            _route_payload(
                summary="NH 9 & Vikas Marg via Akshardham",
                distance_km=20.8,
                duration_minutes=39.5,
                coords_lat_lon=[
                    [28.6315, 77.2167],
                    [28.6352, 77.2414],
                    [28.6258, 77.2748],
                    [28.6127, 77.2952],
                    [28.5912, 77.3145],
                    [28.5708, 77.3260],
                ],
            ),
        ],
    },
    {
        "demo_id": "delhi-agra",
        "title": "Delhi → Agra",
        "category": "Intercity Expressway Corridor (Cab Eligible)",
        "description": "Yamuna Expressway vs NH 19 intercity corridor demonstrating alternative route trade-offs and Cab eligibility.",
        "pickup": {
            "name": "Connaught Place, New Delhi",
            "display_name": "Connaught Place, New Delhi, Delhi, India (Demo Sample)",
            "latitude": 28.6315,
            "longitude": 77.2167,
            "country_code": "IN",
            "country": "India",
        },
        "destination": {
            "name": "Taj Mahal, Agra",
            "display_name": "Taj Mahal, Agra, Uttar Pradesh, India (Demo Sample)",
            "latitude": 27.1751,
            "longitude": 78.0421,
            "country_code": "IN",
            "country": "India",
        },
        "routes": [
            _route_payload(
                summary="Yamuna Expy",
                distance_km=224.0,
                duration_minutes=221.0,
                route_labels=["DEFAULT_ROUTE"],
                coords_lat_lon=[
                    [28.6315, 77.2167],
                    [28.5672, 77.3210],
                    [28.4595, 77.5150],
                    [28.0550, 77.6380],
                    [27.5880, 77.7720],
                    [27.2400, 77.9680],
                    [27.1751, 78.0421],
                ],
            ),
            _route_payload(
                summary="NH 19 via Faridabad & Mathura",
                distance_km=212.0,
                duration_minutes=248.0,
                coords_lat_lon=[
                    [28.6315, 77.2167],
                    [28.4089, 77.3178],
                    [28.1487, 77.3320],
                    [27.8010, 77.4520],
                    [27.4924, 77.6737],
                    [27.1751, 78.0421],
                ],
            ),
        ],
    },
    {
        "demo_id": "delhi-jaipur",
        "title": "Delhi → Jaipur",
        "category": "Long Intercity Highway Corridor (Cab Eligible)",
        "description": "Delhi–Jaipur corridor comparing NH 48 against NE 4 expressway alternatives.",
        "pickup": {
            "name": "Connaught Place, New Delhi",
            "display_name": "Connaught Place, New Delhi, Delhi, India (Demo Sample)",
            "latitude": 28.6315,
            "longitude": 77.2167,
            "country_code": "IN",
            "country": "India",
        },
        "destination": {
            "name": "Hawa Mahal, Jaipur",
            "display_name": "Hawa Mahal, Jaipur, Rajasthan, India (Demo Sample)",
            "latitude": 26.9239,
            "longitude": 75.8267,
            "country_code": "IN",
            "country": "India",
        },
        "routes": [
            _route_payload(
                summary="NH 48 via Gurugram & Behror",
                distance_km=281.4,
                duration_minutes=308.0,
                route_labels=["DEFAULT_ROUTE"],
                coords_lat_lon=[
                    [28.6315, 77.2167],
                    [28.4595, 77.0266],
                    [28.1920, 76.6191],
                    [27.8810, 76.2840],
                    [27.4280, 76.0200],
                    [26.9239, 75.8267],
                ],
            ),
            _route_payload(
                summary="NE 4 via Sohna & Dausa",
                distance_km=273.5,
                duration_minutes=286.0,
                coords_lat_lon=[
                    [28.6315, 77.2167],
                    [28.2487, 77.0658],
                    [27.6450, 76.7850],
                    [27.0950, 76.3360],
                    [26.9239, 75.8267],
                ],
            ),
        ],
    },
    {
        "demo_id": "mumbai-pune",
        "title": "Mumbai → Pune",
        "category": "Western Corridor Expressway (Cab Eligible)",
        "description": "Mumbai–Pune Expressway vs Old Mumbai–Pune Highway (NH 48) across the Western Ghats.",
        "pickup": {
            "name": "Dadar West, Mumbai",
            "display_name": "Dadar West, Mumbai, Maharashtra, India (Demo Sample)",
            "latitude": 19.0178,
            "longitude": 72.8478,
            "country_code": "IN",
            "country": "India",
        },
        "destination": {
            "name": "Shivajinagar, Pune",
            "display_name": "Shivajinagar, Pune, Maharashtra, India (Demo Sample)",
            "latitude": 18.5308,
            "longitude": 73.8475,
            "country_code": "IN",
            "country": "India",
        },
        "routes": [
            _route_payload(
                summary="Mumbai–Pune Expy",
                distance_km=148.6,
                duration_minutes=176.0,
                route_labels=["DEFAULT_ROUTE"],
                coords_lat_lon=[
                    [19.0178, 72.8478],
                    [19.0330, 73.0297],
                    [18.8180, 73.2650],
                    [18.7557, 73.4091],
                    [18.6298, 73.7997],
                    [18.5308, 73.8475],
                ],
            ),
            _route_payload(
                summary="Old Mumbai–Pune Hwy (NH 48)",
                distance_km=156.4,
                duration_minutes=214.0,
                coords_lat_lon=[
                    [19.0178, 72.8478],
                    [19.1200, 73.0150],
                    [18.8850, 73.3200],
                    [18.7510, 73.4650],
                    [18.5900, 73.7550],
                    [18.5308, 73.8475],
                ],
            ),
        ],
    },
    {
        "demo_id": "lucknow-kanpur",
        "title": "Lucknow → Kanpur",
        "category": "Regional Uttar Pradesh Corridor (Cab Eligible)",
        "description": "Lucknow–Kanpur NH 27 highway corridor vs SH 40 alternative.",
        "pickup": {
            "name": "Hazratganj, Lucknow",
            "display_name": "Hazratganj, Lucknow, Uttar Pradesh, India (Demo Sample)",
            "latitude": 26.8467,
            "longitude": 80.9462,
            "country_code": "IN",
            "country": "India",
        },
        "destination": {
            "name": "Mall Road, Kanpur",
            "display_name": "Mall Road, Kanpur, Uttar Pradesh, India (Demo Sample)",
            "latitude": 26.4499,
            "longitude": 80.3319,
            "country_code": "IN",
            "country": "India",
        },
        "routes": [
            _route_payload(
                summary="NH 27 via Unnao",
                distance_km=89.4,
                duration_minutes=112.0,
                route_labels=["DEFAULT_ROUTE"],
                coords_lat_lon=[
                    [26.8467, 80.9462],
                    [26.7420, 80.8310],
                    [26.5490, 80.4910],
                    [26.4499, 80.3319],
                ],
            ),
            _route_payload(
                summary="SH 40 Corridor via Bani",
                distance_km=96.2,
                duration_minutes=129.0,
                coords_lat_lon=[
                    [26.8467, 80.9462],
                    [26.6850, 80.7850],
                    [26.5120, 80.6100],
                    [26.4499, 80.3319],
                ],
            ),
        ],
    },
)

DEMO_JOURNEYS_BY_ID: dict[str, dict[str, Any]] = {
    j["demo_id"]: j for j in DEMO_JOURNEYS
}
