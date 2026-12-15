"""REST API routes for RideCompare."""

from __future__ import annotations

from datetime import datetime, timezone
from flask import Blueprint, current_app, jsonify, request

from ridecompare.services.fare_service import FareValidationError
from ridecompare.services.geo_validation import CoordinateValidationError, parse_coordinate_point
from ridecompare.services.history_service import (
    DuplicateJourneyError,
    HistoryNotFoundError,
    HistoryValidationError,
)
from ridecompare.services.recommendation_service import RecommendationValidationError
from ridecompare.services.simulation_service import SimulationValidationError
from ridecompare.services.location_service import (
    LocationProviderError,
    LocationTimeoutError,
    LocationValidationError,
)
from ridecompare.services.routing_service import (
    RouteNotFoundError,
    RouteProviderError,
    RouteTimeoutError,
    RouteValidationError,
)

api_bp = Blueprint("api", __name__)


def _api_error(error_type: str, message: str, status_code: int):
    """Build a consistent JSON error payload for API endpoints."""
    return (
        jsonify(
            {
                "status": "error",
                "error": error_type,
                "message": message,
            }
        ),
        status_code,
    )


@api_bp.get("/health")
def health_check():
    """Return service health and current milestone readiness."""
    return (
        jsonify(
            {
                "status": "ok",
                "service": current_app.config["APP_NAME"],
                "subtitle": current_app.config["APP_SUBTITLE"],
                "version": current_app.config["APP_VERSION"],
                "current_milestone": current_app.config["CURRENT_MILESTONE"],
                "milestones": current_app.config["MILESTONE_STATUS"],
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        ),
        200,
    )


@api_bp.get("/config")
def public_config():
    """Return non-sensitive public configuration for the frontend."""
    has_browser_key = bool(current_app.config.get("GOOGLE_MAPS_BROWSER_KEY"))
    has_server_key = bool(current_app.config.get("GOOGLE_MAPS_SERVER_KEY"))
    map_provider = (
        current_app.config.get("MAP_PROVIDER", "leaflet")
        if (current_app.config.get("MAP_PROVIDER") != "google" or has_browser_key)
        else "leaflet"
    )
    return (
        jsonify(
            {
                "status": "ok",
                "app_name": current_app.config["APP_NAME"],
                "version": current_app.config["APP_VERSION"],
                "current_milestone": current_app.config["CURRENT_MILESTONE"],
                "providers": current_app.config["SUPPORTED_PROVIDERS"],
                "vehicles": current_app.config["SUPPORTED_VEHICLES"],
                "features": current_app.config["MILESTONE_STATUS"],
                "routing_provider": current_app.config["ROUTING_PROVIDER"],
                "geocoding_provider": current_app.config["GEOCODING_PROVIDER"],
                "map_provider": map_provider,
                "google_maps_configured": bool(has_browser_key and has_server_key),
                "simulation_options": current_app.extensions[
                    "simulation_service"
                ].get_simulation_config_metadata(),
                "data_policy_notice": (
                    "All provider fares are model-based estimates calculated from "
                    "configurable mathematical pricing parameters, not live provider quotations."
                ),
            }
        ),
        200,
    )


def _parse_location_query_params():
    query = request.args.get("q", "")
    limit_raw = request.args.get("limit")
    limit: int | None = None
    if limit_raw is not None and limit_raw != "":
        try:
            limit = int(limit_raw)
        except ValueError:
            raise LocationValidationError("Parameter 'limit' must be an integer.")
    return query, limit


@api_bp.get("/locations/search")
def search_locations():
    """Search geographical locations via the configured server-side geocoding provider."""
    try:
        query, limit = _parse_location_query_params()
    except LocationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    location_service = current_app.extensions["location_service"]
    try:
        results = location_service.search(query, limit=limit)
    except LocationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except LocationTimeoutError as exc:
        return _api_error("Gateway Timeout", str(exc), 504)
    except LocationProviderError as exc:
        return _api_error("Bad Gateway", str(exc), 502)

    return (
        jsonify(
            {
                "status": "success",
                "provider": location_service.provider,
                "query": query.strip(),
                "count": len(results),
                "results": results,
            }
        ),
        200,
    )


@api_bp.get("/locations/autocomplete")
def autocomplete_locations():
    """Return type-ahead location suggestions via Places API (New) or configured provider."""
    try:
        query, limit = _parse_location_query_params()
    except LocationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    location_service = current_app.extensions["location_service"]
    try:
        results = location_service.autocomplete(query, limit=limit)
    except LocationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except LocationTimeoutError as exc:
        return _api_error("Gateway Timeout", str(exc), 504)
    except LocationProviderError as exc:
        return _api_error("Bad Gateway", str(exc), 502)

    return (
        jsonify(
            {
                "status": "success",
                "provider": location_service.provider,
                "query": query.strip(),
                "count": len(results),
                "results": results,
            }
        ),
        200,
    )


@api_bp.get("/locations/details")
def location_details():
    """Resolve a Google Place ID to validated coordinates and formatted place details."""
    place_id = request.args.get("place_id", "")
    location_service = current_app.extensions["location_service"]
    try:
        place = location_service.get_place_details(place_id)
    except LocationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except LocationTimeoutError as exc:
        return _api_error("Gateway Timeout", str(exc), 504)
    except LocationProviderError as exc:
        return _api_error("Bad Gateway", str(exc), 502)

    return (
        jsonify(
            {
                "status": "success",
                "provider": location_service.provider,
                "place": place,
            }
        ),
        200,
    )


@api_bp.post("/routes")
def calculate_route():
    """Calculate an actual road route between pickup and destination coordinates."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    try:
        p_lat, p_lon = parse_coordinate_point(payload.get("pickup"), label="pickup")
        d_lat, d_lon = parse_coordinate_point(payload.get("destination"), label="destination")
    except CoordinateValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    routing_service = current_app.extensions["routing_service"]
    try:
        route_data = routing_service.get_route(p_lat, p_lon, d_lat, d_lon)
    except RouteValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except RouteNotFoundError as exc:
        return _api_error("Route Not Found", str(exc), 404)
    except RouteTimeoutError as exc:
        return _api_error("Gateway Timeout", str(exc), 504)
    except RouteProviderError as exc:
        return _api_error("Bad Gateway", str(exc), 502)

    route_payload = {
        "distance_km": route_data["distance_km"],
        "duration_minutes": route_data["duration_minutes"],
        "geometry": route_data["route_geometry"],
        "route_coordinates": route_data["route_coordinates"],
        "alternatives": route_data["alternative_routes"],
    }
    if route_data.get("summary"):
        route_payload["summary"] = route_data["summary"]
    if route_data.get("route_labels"):
        route_payload["route_labels"] = route_data["route_labels"]

    return (
        jsonify(
            {
                "status": "success",
                "provider": route_data["provider"],
                "route": route_payload,
            }
        ),
        200,
    )


@api_bp.post("/compare")
def compare_fares():
    """Calculate model-based fare estimates across all nine provider-vehicle combinations."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    fare_service = current_app.extensions["fare_service"]
    raw_route = payload.get("route") if isinstance(payload.get("route"), dict) else None

    selected_vehicle = payload.get("vehicle")
    if selected_vehicle is None and "vehicle_category" in payload:
        selected_vehicle = payload.get("vehicle_category")
    demand_multiplier = payload.get("demand_multiplier")

    has_direct_metrics = "distance_km" in payload or "duration_minutes" in payload
    has_route_metrics = raw_route is not None and (
        "distance_km" in raw_route or "duration_minutes" in raw_route
    )

    route_info: dict | None = None
    if has_direct_metrics or has_route_metrics:
        distance_km = payload.get("distance_km") if "distance_km" in payload else raw_route.get("distance_km")
        duration_minutes = (
            payload.get("duration_minutes")
            if "duration_minutes" in payload
            else raw_route.get("duration_minutes")
        )
        route_info = {
            "distance_km": None,
            "duration_minutes": None,
        }
        if raw_route:
            for safe_key in ("summary", "provider", "pickup_name", "destination_name", "route_index"):
                if raw_route.get(safe_key) is not None:
                    route_info[safe_key] = raw_route[safe_key]
    elif "pickup" in payload or "destination" in payload:
        try:
            p_lat, p_lon = parse_coordinate_point(payload.get("pickup"), label="pickup")
            d_lat, d_lon = parse_coordinate_point(payload.get("destination"), label="destination")
        except CoordinateValidationError as exc:
            return _api_error("Validation Error", str(exc), 400)

        routing_service = current_app.extensions["routing_service"]
        try:
            route_data = routing_service.get_route(p_lat, p_lon, d_lat, d_lon)
        except RouteValidationError as exc:
            return _api_error("Validation Error", str(exc), 400)
        except RouteNotFoundError as exc:
            return _api_error("Route Not Found", str(exc), 404)
        except RouteTimeoutError as exc:
            return _api_error("Gateway Timeout", str(exc), 504)
        except RouteProviderError as exc:
            return _api_error("Bad Gateway", str(exc), 502)

        distance_km = route_data["distance_km"]
        duration_minutes = route_data["duration_minutes"]
        route_info = {
            "provider": route_data["provider"],
            "distance_km": route_data["distance_km"],
            "duration_minutes": route_data["duration_minutes"],
            "geometry": route_data["route_geometry"],
            "route_coordinates": route_data["route_coordinates"],
            "alternatives": route_data["alternative_routes"],
        }
        if route_data.get("summary"):
            route_info["summary"] = route_data["summary"]
    else:
        return _api_error(
            "Validation Error",
            "Provide either 'distance_km' and 'duration_minutes', or 'pickup' and 'destination' coordinates.",
            400,
        )

    try:
        comparison = fare_service.calculate_all_combinations(
            distance_km=distance_km,
            duration_minutes=duration_minutes,
            demand_multiplier=demand_multiplier,
            selected_vehicle=selected_vehicle,
        )
    except FareValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    if route_info is not None and route_info.get("distance_km") is None:
        route_info["distance_km"] = comparison["distance_km"]
        route_info["duration_minutes"] = comparison["duration_minutes"]

    response_payload = {
        "status": "success",
        "currency": comparison["currency"],
        "currency_symbol": comparison["currency_symbol"],
        "disclaimer": comparison["disclaimer"],
        "is_estimate": True,
        "selected_vehicle": comparison["selected_vehicle"],
        "journey": {
            "distance_km": comparison["distance_km"],
            "duration_minutes": comparison["duration_minutes"],
            "demand_multiplier": comparison["demand_multiplier"],
        },
        "combinations_count": comparison["combinations_count"],
        "results": comparison["results"],
        "by_vehicle": comparison["by_vehicle"],
        "by_provider": comparison["by_provider"],
    }
    if route_info is not None:
        response_payload["route"] = route_info

    return jsonify(response_payload), 200


@api_bp.post("/recommend")
def recommend_rides():
    """Rank provider-route candidates for a selected vehicle using multi-factor scoring."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    vehicle = payload.get("vehicle")
    if vehicle is None and "vehicle_category" in payload:
        vehicle = payload.get("vehicle_category")
    demand_multiplier = payload.get("demand_multiplier")

    routes_input = payload.get("routes")
    if routes_input is None and ("pickup" in payload or "destination" in payload):
        try:
            p_lat, p_lon = parse_coordinate_point(payload.get("pickup"), label="pickup")
            d_lat, d_lon = parse_coordinate_point(payload.get("destination"), label="destination")
        except CoordinateValidationError as exc:
            return _api_error("Validation Error", str(exc), 400)

        routing_service = current_app.extensions["routing_service"]
        try:
            route_data = routing_service.get_route(p_lat, p_lon, d_lat, d_lon)
        except RouteValidationError as exc:
            return _api_error("Validation Error", str(exc), 400)
        except RouteNotFoundError as exc:
            return _api_error("Route Not Found", str(exc), 404)
        except RouteTimeoutError as exc:
            return _api_error("Gateway Timeout", str(exc), 504)
        except RouteProviderError as exc:
            return _api_error("Bad Gateway", str(exc), 502)

        routes_input = [
            {
                "route_index": 0,
                "route_name": route_data.get("summary") or "Primary Route",
                "distance_km": route_data["distance_km"],
                "duration_minutes": route_data["duration_minutes"],
            }
        ]
        for idx, alt in enumerate(route_data.get("alternative_routes", []), start=1):
            routes_input.append(
                {
                    "route_index": idx,
                    "route_name": alt.get("summary") or f"Alternative {idx}",
                    "distance_km": alt["distance_km"],
                    "duration_minutes": alt["duration_minutes"],
                }
            )

    recommendation_service = current_app.extensions["recommendation_service"]
    try:
        result = recommendation_service.recommend(
            routes=routes_input,
            vehicle=vehicle,
            demand_multiplier=demand_multiplier,
        )
    except RecommendationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    return jsonify({"status": "success", **result}), 200


@api_bp.post("/simulate")
def simulate_scenario():
    """Simulate traffic, weather, and demand multiplier impacts on durations, fares, and rankings."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    vehicle = payload.get("vehicle")
    if vehicle is None and "vehicle_category" in payload:
        vehicle = payload.get("vehicle_category")

    traffic = payload.get("traffic")
    if traffic is None and "traffic_condition" in payload:
        traffic = payload.get("traffic_condition")

    weather = payload.get("weather")
    if weather is None and "weather_condition" in payload:
        weather = payload.get("weather_condition")

    demand_multiplier = payload.get("demand_multiplier")
    selected_route_index = payload.get("selected_route_index")

    routes_input = payload.get("routes")
    if routes_input is None and ("pickup" in payload or "destination" in payload):
        try:
            p_lat, p_lon = parse_coordinate_point(payload.get("pickup"), label="pickup")
            d_lat, d_lon = parse_coordinate_point(payload.get("destination"), label="destination")
        except CoordinateValidationError as exc:
            return _api_error("Validation Error", str(exc), 400)

        routing_service = current_app.extensions["routing_service"]
        try:
            route_data = routing_service.get_route(p_lat, p_lon, d_lat, d_lon)
        except RouteValidationError as exc:
            return _api_error("Validation Error", str(exc), 400)
        except RouteNotFoundError as exc:
            return _api_error("Route Not Found", str(exc), 404)
        except RouteTimeoutError as exc:
            return _api_error("Gateway Timeout", str(exc), 504)
        except RouteProviderError as exc:
            return _api_error("Bad Gateway", str(exc), 502)

        routes_input = [
            {
                "route_index": 0,
                "route_name": route_data.get("summary") or "Primary Route",
                "distance_km": route_data["distance_km"],
                "duration_minutes": route_data["duration_minutes"],
            }
        ]
        for idx, alt in enumerate(route_data.get("alternative_routes", []), start=1):
            routes_input.append(
                {
                    "route_index": idx,
                    "route_name": alt.get("summary") or f"Alternative {idx}",
                    "distance_km": alt["distance_km"],
                    "duration_minutes": alt["duration_minutes"],
                }
            )

    simulation_service = current_app.extensions["simulation_service"]
    try:
        result = simulation_service.simulate(
            routes=routes_input,
            vehicle=vehicle,
            traffic=traffic,
            weather=weather,
            demand_multiplier=demand_multiplier,
            selected_route_index=selected_route_index,
        )
    except SimulationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    return jsonify({"status": "success", **result}), 200


@api_bp.post("/history")
def save_journey_history():
    """Persist a completed ride comparison and optional non-stale simulation scenario."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    history_service = current_app.extensions["history_service"]
    try:
        saved_journey = history_service.save_journey(payload)
    except DuplicateJourneyError as exc:
        return _api_error("Conflict", str(exc), 409)
    except HistoryValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    return (
        jsonify(
            {
                "status": "success",
                "message": f"Journey #{saved_journey['id']} saved successfully.",
                "journey_id": saved_journey["id"],
                "journey": saved_journey,
            }
        ),
        201,
    )


@api_bp.get("/history")
def list_journey_history():
    """Return saved journeys from SQLite with optional search and vehicle filtering."""
    query = request.args.get("q", "")
    vehicle = request.args.get("vehicle")
    limit_raw = request.args.get("limit")
    offset_raw = request.args.get("offset")

    limit = 50
    offset = 0
    if limit_raw is not None and limit_raw != "":
        try:
            limit = int(limit_raw)
        except ValueError:
            return _api_error("Validation Error", "Parameter 'limit' must be an integer.", 400)
    if offset_raw is not None and offset_raw != "":
        try:
            offset = int(offset_raw)
        except ValueError:
            return _api_error("Validation Error", "Parameter 'offset' must be an integer.", 400)

    history_service = current_app.extensions["history_service"]
    try:
        result = history_service.list_journeys(
            query=query,
            vehicle=vehicle,
            limit=limit,
            offset=offset,
        )
    except HistoryValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    return jsonify({"status": "success", **result}), 200


@api_bp.get("/history/<journey_id>")
def get_journey_history_detail(journey_id: str):
    """Return full stored details and associated scenarios for one saved journey."""
    try:
        parsed_id = int(journey_id)
    except ValueError:
        return _api_error("Validation Error", "Journey ID must be a positive integer.", 400)

    history_service = current_app.extensions["history_service"]
    try:
        journey = history_service.get_journey(parsed_id)
    except HistoryValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except HistoryNotFoundError as exc:
        return _api_error("Not Found", str(exc), 404)

    return jsonify({"status": "success", "journey": journey}), 200


@api_bp.get("/analytics")
def get_analytics_summary():
    """Return aggregated statistics strictly from saved baseline SQLite records."""
    analytics_service = current_app.extensions["analytics_service"]
    analytics_data = analytics_service.get_analytics()
    return jsonify({"status": "success", **analytics_data}), 200
