"""Server-side road routing service (Google Routes API / OSRM)."""

from __future__ import annotations

import math
import re
from typing import Any
import requests

from ridecompare.feasibility_config import MSG_NO_ROAD_ROUTE
from ridecompare.services.cache import TTLCache
from ridecompare.services.feasibility_service import FeasibilityError, FeasibilityService
from ridecompare.services.geo_validation import CoordinateValidationError, validate_coordinates
from ridecompare.services.route_similarity import (
    DEFAULT_SIMILARITY_THRESHOLD,
    DEFAULT_TOLERANCE_METERS,
    deduplicate_routes,
)

_GOOGLE_DURATION_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)s$")


class RouteValidationError(ValueError):
    """Raised when route request coordinates are invalid or identical."""


class RouteNotFoundError(LookupError):
    """Raised when no drivable road route exists between the coordinates."""


class RouteTimeoutError(TimeoutError):
    """Raised when the upstream routing provider times out."""


class RouteProviderError(RuntimeError):
    """Raised when the routing provider fails or returns malformed route data."""


class RoutingService:
    """Fetches real road distances, durations, and GeoJSON geometries."""

    def __init__(
        self,
        provider: str = "osrm",
        base_url: str = "https://router.project-osrm.org",
        google_base_url: str = "https://routes.googleapis.com",
        google_api_key: str = "",
        user_agent: str = "RideCompare-RSBVP/1.0",
        timeout_seconds: float = 10.0,
        cache_ttl_seconds: int = 180,
        api_key: str = "",
        similarity_tolerance_meters: float = DEFAULT_TOLERANCE_METERS,
        similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
        similarity_sample_count: int = 0,
        session: requests.Session | None = None,
        feasibility_service: FeasibilityService | None = None,
    ) -> None:
        self.provider = (provider or "osrm").strip().lower()
        self.base_url = base_url.rstrip("/")
        self.google_base_url = google_base_url.rstrip("/")
        self.google_api_key = (google_api_key or "").strip()
        self.user_agent = (user_agent or "").strip() or "RideCompare-RSBVP/1.0"
        self.timeout_seconds = float(timeout_seconds)
        self.api_key = api_key or ""
        self.similarity_tolerance_meters = float(similarity_tolerance_meters)
        self.similarity_threshold = float(similarity_threshold)
        self.similarity_sample_count = int(similarity_sample_count)
        self._cache = TTLCache(ttl_seconds=cache_ttl_seconds, max_size=256)
        self._session = session or requests.Session()
        self.feasibility_service = feasibility_service or FeasibilityService()

    def _is_google(self) -> bool:
        return self.provider in ("google", "google_routes", "routes")

    def get_route(
        self,
        pickup_lat: Any,
        pickup_lon: Any,
        dest_lat: Any,
        dest_lon: Any,
        pickup_meta: dict[str, Any] | None = None,
        destination_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Calculate an actual road route between validated domestic pickup and destination coordinates."""
        try:
            p_lat, p_lon = validate_coordinates(pickup_lat, pickup_lon, label="pickup")
            d_lat, d_lon = validate_coordinates(dest_lat, dest_lon, label="destination")
        except CoordinateValidationError as exc:
            raise RouteValidationError(str(exc)) from exc

        if abs(p_lat - d_lat) < 1e-6 and abs(p_lon - d_lon) < 1e-6:
            raise RouteValidationError("Pickup and destination coordinates must be different.")

        p_obj = dict(pickup_meta) if isinstance(pickup_meta, dict) else {}
        p_obj["latitude"] = p_lat
        p_obj["longitude"] = p_lon
        d_obj = dict(destination_meta) if isinstance(destination_meta, dict) else {}
        d_obj["latitude"] = d_lat
        d_obj["longitude"] = d_lon

        try:
            geo_check = self.feasibility_service.validate_geography(
                p_obj, d_obj, require_coordinates=True
            )
        except FeasibilityError as exc:
            raise RouteValidationError(str(exc)) from exc

        p_country_tag = geo_check.get("pickup_country_code") or geo_check.get("pickup_country") or ""
        d_country_tag = geo_check.get("destination_country_code") or geo_check.get("destination_country") or ""
        cache_key = (
            f"{self.provider}:{p_lat:.5f},{p_lon:.5f}({p_country_tag})"
            f"->{d_lat:.5f},{d_lon:.5f}({d_country_tag})"
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        if self._is_google():
            result = self._fetch_google_route(p_lat, p_lon, d_lat, d_lon)
        elif self.provider == "osrm":
            result = self._fetch_osrm_route(p_lat, p_lon, d_lat, d_lon)
        else:
            raise RouteProviderError(f"Unsupported routing provider: '{self.provider}'.")

        result["vehicle_feasibility"] = self.feasibility_service.evaluate_all_vehicles(
            result["distance_km"], result["duration_minutes"]
        )
        self._cache.set(cache_key, result)
        return result

    def _fetch_google_route(
        self,
        p_lat: float,
        p_lon: float,
        d_lat: float,
        d_lon: float,
    ) -> dict[str, Any]:
        """Query Google Routes API computeRoutes with alternative routes and GeoJSON polylines."""
        if not self.google_api_key:
            raise RouteProviderError("Google Maps server API key is not configured.")

        url = f"{self.google_base_url}/directions/v2:computeRoutes"
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.google_api_key,
            "X-Goog-FieldMask": (
                "routes.duration,routes.distanceMeters,routes.routeLabels,"
                "routes.description,routes.polyline.geoJsonLinestring"
            ),
            "Accept": "application/json",
        }
        body = {
            "origin": {
                "location": {
                    "latLng": {
                        "latitude": p_lat,
                        "longitude": p_lon,
                    }
                }
            },
            "destination": {
                "location": {
                    "latLng": {
                        "latitude": d_lat,
                        "longitude": d_lon,
                    }
                }
            },
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "computeAlternativeRoutes": True,
            "polylineEncoding": "GEO_JSON_LINESTRING",
            "languageCode": "en",
            "units": "METRIC",
        }

        try:
            response = self._session.post(
                url,
                json=body,
                headers=headers,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout as exc:
            raise RouteTimeoutError("Road routing request timed out while contacting Google Routes.") from exc
        except requests.RequestException as exc:
            raise RouteProviderError("Routing request failed while contacting Google Routes.") from exc

        if response.status_code == 429:
            raise RouteProviderError("Google Routes rate limit reached. Please try again shortly.")

        try:
            payload = response.json()
        except ValueError as exc:
            if response.status_code >= 400:
                raise RouteProviderError(f"Google Routes returned HTTP {response.status_code}.") from exc
            raise RouteProviderError("Google Routes returned invalid JSON.") from exc

        if not isinstance(payload, dict):
            raise RouteProviderError("Unexpected Google Routes response format.")

        if response.status_code >= 400:
            err_msg = ""
            err_obj = payload.get("error")
            if isinstance(err_obj, dict):
                err_msg = str(err_obj.get("message") or "").strip()
            raise RouteProviderError(err_msg or f"Google Routes returned HTTP {response.status_code}.")

        raw_routes = payload.get("routes")
        if raw_routes is None or (isinstance(raw_routes, list) and not raw_routes):
            raise RouteNotFoundError(MSG_NO_ROAD_ROUTE)
        if not isinstance(raw_routes, list):
            raise RouteProviderError("Unexpected routes list in Google Routes response.")

        normalized_routes = [self._normalize_google_route(rt) for rt in raw_routes]

        # Ensure DEFAULT_ROUTE is primary when explicitly labeled by Google Routes API
        primary_idx = 0
        for idx, route in enumerate(normalized_routes):
            if "DEFAULT_ROUTE" in route.get("route_labels", []):
                primary_idx = idx
                break

        primary = normalized_routes[primary_idx]
        raw_alternatives = [
            route for idx, route in enumerate(normalized_routes) if idx != primary_idx
        ]
        alternatives = deduplicate_routes(
            primary,
            raw_alternatives,
            tolerance_meters=self.similarity_tolerance_meters,
            similarity_threshold=self.similarity_threshold,
            sample_count=self.similarity_sample_count or None,
        )

        return {
            "provider": self.provider,
            "distance_km": primary["distance_km"],
            "duration_minutes": primary["duration_minutes"],
            "route_geometry": primary["geometry"],
            "route_coordinates": primary["route_coordinates"],
            "summary": primary.get("summary"),
            "route_labels": primary.get("route_labels", []),
            "alternative_routes": alternatives,
        }

    def _normalize_google_route(self, raw_route: Any) -> dict[str, Any]:
        """Validate and normalize a single Google Routes API route object."""
        if not isinstance(raw_route, dict):
            raise RouteProviderError("Invalid route entry in Google Routes response.")

        distance_m = raw_route.get("distanceMeters")
        if isinstance(distance_m, bool):
            raise RouteProviderError("Invalid distanceMeters type in Google Routes response.")
        try:
            dist_val = float(distance_m)
        except (TypeError, ValueError) as exc:
            raise RouteProviderError("Missing or non-numeric distanceMeters in Google Routes response.") from exc

        if not math.isfinite(dist_val) or dist_val < 0:
            raise RouteProviderError("Google Routes returned negative or non-finite distanceMeters.")

        dur_val = self._parse_google_duration_seconds(raw_route.get("duration"))

        polyline_obj = raw_route.get("polyline")
        if not isinstance(polyline_obj, dict):
            raise RouteProviderError("Google Routes response is missing polyline data.")
        geometry = polyline_obj.get("geoJsonLinestring")
        route_coordinates = self._extract_leaflet_coordinates(geometry)

        normalized_geometry = {
            "type": "LineString",
            "coordinates": geometry["coordinates"],
        }

        entry: dict[str, Any] = {
            "distance_km": round(dist_val / 1000.0, 2),
            "duration_minutes": round(dur_val / 60.0, 1),
            "geometry": normalized_geometry,
            "route_coordinates": route_coordinates,
        }

        description = str(raw_route.get("description") or "").strip()
        if description:
            entry["summary"] = description

        raw_labels = raw_route.get("routeLabels")
        if isinstance(raw_labels, list):
            entry["route_labels"] = [str(lbl) for lbl in raw_labels if lbl]

        return entry

    @staticmethod
    def _parse_google_duration_seconds(raw_duration: Any) -> float:
        if not isinstance(raw_duration, str):
            raise RouteProviderError("Missing or invalid duration in Google Routes response.")
        match = _GOOGLE_DURATION_RE.match(raw_duration.strip())
        if not match:
            raise RouteProviderError("Google Routes duration must be in '<seconds>s' format.")
        dur_val = float(match.group(1))
        if not math.isfinite(dur_val) or dur_val < 0:
            raise RouteProviderError("Google Routes returned negative or non-finite duration.")
        return dur_val

    def _fetch_osrm_route(
        self,
        p_lat: float,
        p_lon: float,
        d_lat: float,
        d_lon: float,
    ) -> dict[str, Any]:
        """Query OSRM driving route API and normalize primary and alternative routes."""
        url = f"{self.base_url}/route/v1/driving/{p_lon},{p_lat};{d_lon},{d_lat}"
        params = {
            "overview": "full",
            "geometries": "geojson",
            "alternatives": "true",
            "steps": "false",
        }
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
        }

        try:
            response = self._session.get(
                url,
                params=params,
                headers=headers,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout as exc:
            raise RouteTimeoutError("Road routing request timed out.") from exc
        except requests.RequestException as exc:
            raise RouteProviderError(f"Routing request failed: {exc}") from exc

        if response.status_code == 429:
            raise RouteProviderError("Routing provider rate limit reached. Please try again shortly.")

        try:
            payload = response.json()
        except ValueError as exc:
            if response.status_code >= 400:
                raise RouteProviderError(f"Routing provider returned HTTP {response.status_code}.") from exc
            raise RouteProviderError("Routing provider returned invalid JSON.") from exc

        if not isinstance(payload, dict):
            raise RouteProviderError("Unexpected routing response format.")

        code = payload.get("code")
        if response.status_code >= 400 and code not in ("NoRoute", "NoSegment"):
            raise RouteProviderError(f"Routing provider returned HTTP {response.status_code}.")

        if code in ("NoRoute", "NoSegment"):
            raise RouteNotFoundError(MSG_NO_ROAD_ROUTE)
        if code != "Ok":
            message = payload.get("message") or f"Routing provider error (code: {code})."
            raise RouteProviderError(str(message))

        raw_routes = payload.get("routes")
        if not isinstance(raw_routes, list) or not raw_routes:
            raise RouteNotFoundError(MSG_NO_ROAD_ROUTE)

        primary = self._normalize_route(raw_routes[0])
        raw_alternatives = [self._normalize_route(alt) for alt in raw_routes[1:]]
        alternatives = deduplicate_routes(
            primary,
            raw_alternatives,
            tolerance_meters=self.similarity_tolerance_meters,
            similarity_threshold=self.similarity_threshold,
            sample_count=self.similarity_sample_count or None,
        )

        return {
            "provider": self.provider,
            "distance_km": primary["distance_km"],
            "duration_minutes": primary["duration_minutes"],
            "route_geometry": primary["geometry"],
            "route_coordinates": primary["route_coordinates"],
            "alternative_routes": alternatives,
        }

    def _normalize_route(self, raw_route: Any) -> dict[str, Any]:
        """Validate and convert a single OSRM route object to km, minutes, and GeoJSON."""
        if not isinstance(raw_route, dict):
            raise RouteProviderError("Invalid route entry in routing provider response.")

        distance_m = raw_route.get("distance")
        duration_s = raw_route.get("duration")
        if isinstance(distance_m, bool) or isinstance(duration_s, bool):
            raise RouteProviderError("Invalid distance or duration type in routing response.")

        try:
            dist_val = float(distance_m)
            dur_val = float(duration_s)
        except (TypeError, ValueError) as exc:
            raise RouteProviderError("Missing or non-numeric distance/duration in routing response.") from exc

        if not (math.isfinite(dist_val) and math.isfinite(dur_val)) or dist_val < 0 or dur_val < 0:
            raise RouteProviderError("Routing response contained negative or non-finite metrics.")

        geometry = raw_route.get("geometry")
        route_coordinates = self._extract_leaflet_coordinates(geometry)

        normalized_geometry = {
            "type": "LineString",
            "coordinates": geometry["coordinates"],
        }

        return {
            "distance_km": round(dist_val / 1000.0, 2),
            "duration_minutes": round(dur_val / 60.0, 1),
            "geometry": normalized_geometry,
            "route_coordinates": route_coordinates,
        }

    def _extract_leaflet_coordinates(self, geometry: Any) -> list[list[float]]:
        """Validate GeoJSON LineString geometry and convert [lon, lat] to [lat, lon] coordinate pairs."""
        if not isinstance(geometry, dict) or geometry.get("type") != "LineString":
            raise RouteProviderError("Routing response is missing valid GeoJSON LineString geometry.")

        coords = geometry.get("coordinates")
        if not isinstance(coords, list) or len(coords) < 2:
            raise RouteProviderError("Routing geometry must contain at least two coordinate pairs.")

        leaflet_coords: list[list[float]] = []
        for pair in coords:
            if not isinstance(pair, (list, tuple)) or len(pair) < 2:
                raise RouteProviderError("Invalid coordinate pair inside route geometry.")
            lat, lon = validate_coordinates(pair[1], pair[0], label="route geometry point")
            leaflet_coords.append([lat, lon])

        return leaflet_coords
