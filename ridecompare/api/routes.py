"""REST API routes for RideCompare."""

from __future__ import annotations

from datetime import datetime, timezone
from flask import Blueprint, Response, current_app, jsonify, request

from ridecompare.config import validate_runtime_config
from ridecompare.services.demo_service import DemoNotFoundError, DemoValidationError
from ridecompare.services.fare_service import FareValidationError
from ridecompare.services.feasibility_service import FeasibilityError
from ridecompare.services.feedback_service import FeedbackValidationError
from ridecompare.services.gemini_service import (
    GeminiNotConfiguredError,
    GeminiProviderError,
    GeminiRateLimitError,
    GeminiTimeoutError,
    GeminiValidationError,
)
from ridecompare.services.geo_validation import CoordinateValidationError, parse_coordinate_point
from ridecompare.services.history_service import (
    DuplicateJourneyError,
    HistoryNotFoundError,
    HistoryValidationError,
)
from ridecompare.services.recommendation_service import RecommendationValidationError
from ridecompare.services.research_service import (
    DuplicateExperimentError,
    ResearchNotFoundError,
    ResearchValidationError,
)
from ridecompare.services.simulation_service import SimulationValidationError
from ridecompare.services.location_service import (
    LocationAuthError,
    LocationProviderError,
    LocationQuotaError,
    LocationRateLimitError,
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


def _api_error(error_type: str, message: str, status_code: int, *, error_code: str | None = None):
    """Build a consistent JSON error payload for API endpoints."""
    payload = {
        "status": "error",
        "error": error_type,
        "message": message,
    }
    if error_code:
        payload["error_type"] = error_code
    return (
        jsonify(payload),
        status_code,
    )


@api_bp.get("/health")
def health_check():
    """Return service health, environment readiness, and current milestone status."""
    cfg_validation = validate_runtime_config(current_app.config)
    demo_available = bool(cfg_validation["demo_mode_available"])
    demo_default = bool(demo_available and cfg_validation["demo_mode_default_active"])
    return (
        jsonify(
            {
                "status": "ok",
                "service": current_app.config["APP_NAME"],
                "subtitle": current_app.config["APP_SUBTITLE"],
                "version": current_app.config["APP_VERSION"],
                "current_milestone": current_app.config["CURRENT_MILESTONE"],
                "environment": cfg_validation["environment"],
                "debug": cfg_validation["debug_enabled"],
                "demo_mode_available": demo_available,
                "demo_mode_default_active": demo_default,
                "active_mode": "demo_default" if demo_default else "live",
                "config_valid": len(cfg_validation["warnings"]) == 0,
                "config_warnings": cfg_validation["warnings"],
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
    cfg_validation = validate_runtime_config(current_app.config)
    demo_available = bool(cfg_validation["demo_mode_available"])
    demo_default = bool(demo_available and cfg_validation["demo_mode_default_active"])
    return (
        jsonify(
            {
                "status": "ok",
                "app_name": current_app.config["APP_NAME"],
                "version": current_app.config["APP_VERSION"],
                "current_milestone": current_app.config["CURRENT_MILESTONE"],
                "environment": cfg_validation["environment"],
                "debug": cfg_validation["debug_enabled"],
                "providers": current_app.config["SUPPORTED_PROVIDERS"],
                "vehicles": current_app.config["SUPPORTED_VEHICLES"],
                "features": current_app.config["MILESTONE_STATUS"],
                "routing_provider": current_app.config["ROUTING_PROVIDER"],
                "geocoding_provider": current_app.config["GEOCODING_PROVIDER"],
                "map_provider": map_provider,
                "google_maps_configured": bool(has_browser_key and has_server_key),
                "gemini_ai_configured": bool(cfg_validation["gemini_ai_configured"]),
                "demo_mode_available": demo_available,
                "demo_mode_default_active": demo_default,
                "active_mode": "demo_default" if demo_default else "live",
                "config_validation": cfg_validation,
                "simulation_options": current_app.extensions[
                    "simulation_service"
                ].get_simulation_config_metadata(),
                "feasibility_rules": current_app.extensions[
                    "feasibility_service"
                ].get_public_rules(),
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

    session_token = request.args.get("session_token")
    location_service = current_app.extensions["location_service"]
    try:
        results = location_service.autocomplete(
            query,
            limit=limit,
            session_token=session_token,
        )
    except LocationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400, error_code="validation")
    except LocationRateLimitError as exc:
        return _api_error("Rate Limit Exceeded", str(exc), 429, error_code="rate_limit")
    except LocationQuotaError as exc:
        return _api_error("Quota Exceeded", str(exc), 503, error_code="quota_error")
    except LocationAuthError as exc:
        return _api_error("Configuration Error", str(exc), 502, error_code="auth_error")
    except LocationTimeoutError as exc:
        return _api_error("Gateway Timeout", str(exc), 504, error_code="timeout")
    except LocationProviderError as exc:
        return _api_error("Bad Gateway", str(exc), 502, error_code="provider_error")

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
    session_token = request.args.get("session_token")
    location_service = current_app.extensions["location_service"]
    try:
        place = location_service.get_place_details(place_id, session_token=session_token)
    except LocationValidationError as exc:
        return _api_error("Validation Error", str(exc), 400, error_code="validation")
    except LocationRateLimitError as exc:
        return _api_error("Rate Limit Exceeded", str(exc), 429, error_code="rate_limit")
    except LocationQuotaError as exc:
        return _api_error("Quota Exceeded", str(exc), 503, error_code="quota_error")
    except LocationAuthError as exc:
        return _api_error("Configuration Error", str(exc), 502, error_code="auth_error")
    except LocationTimeoutError as exc:
        return _api_error("Gateway Timeout", str(exc), 504, error_code="timeout")
    except LocationProviderError as exc:
        return _api_error("Bad Gateway", str(exc), 502, error_code="provider_error")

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
        route_data = routing_service.get_route(
            p_lat,
            p_lon,
            d_lat,
            d_lon,
            pickup_meta=payload.get("pickup"),
            destination_meta=payload.get("destination"),
        )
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
    if route_data.get("vehicle_feasibility") is not None:
        route_payload["vehicle_feasibility"] = route_data["vehicle_feasibility"]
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


def _validate_optional_endpoint_geography(payload: dict) -> tuple[bool, tuple | None]:
    """Validate optional pickup/destination geography if present on comparison/recommend/simulate."""
    raw_route = payload.get("route") if isinstance(payload.get("route"), dict) else None
    has_top_geo = "pickup" in payload or "destination" in payload
    has_route_geo = raw_route is not None and (
        "pickup" in raw_route
        or "destination" in raw_route
        or "pickup_country_code" in raw_route
        or "destination_country_code" in raw_route
    )
    if not (has_top_geo or has_route_geo):
        # Check plain pickup_name / destination_name strings for international country suffixes
        if raw_route and (raw_route.get("pickup_name") or raw_route.get("destination_name")):
            feasibility = current_app.extensions["feasibility_service"]
            try:
                feasibility.validate_geography(
                    {"display_name": raw_route.get("pickup_name")} if raw_route.get("pickup_name") else None,
                    {"display_name": raw_route.get("destination_name")} if raw_route.get("destination_name") else None,
                    require_coordinates=False,
                )
            except FeasibilityError as exc:
                return False, _api_error("Feasibility Error", str(exc), 400)
        return True, None

    p_obj = payload.get("pickup")
    if p_obj is None and raw_route:
        p_obj = raw_route.get("pickup") or (
            {
                "display_name": raw_route.get("pickup_name"),
                "country_code": raw_route.get("pickup_country_code"),
                "country": raw_route.get("pickup_country"),
            }
            if raw_route.get("pickup_name") or raw_route.get("pickup_country_code")
            else None
        )
    d_obj = payload.get("destination")
    if d_obj is None and raw_route:
        d_obj = raw_route.get("destination") or (
            {
                "display_name": raw_route.get("destination_name"),
                "country_code": raw_route.get("destination_country_code"),
                "country": raw_route.get("destination_country"),
            }
            if raw_route.get("destination_name") or raw_route.get("destination_country_code")
            else None
        )

    feasibility = current_app.extensions["feasibility_service"]
    try:
        feasibility.validate_geography(
            p_obj,
            d_obj,
            require_coordinates=has_top_geo,
        )
    except FeasibilityError as exc:
        return False, _api_error("Feasibility Error", str(exc), 400)
    return True, None


@api_bp.post("/compare")
def compare_fares():
    """Calculate model-based fare estimates for eligible provider-vehicle combinations."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    geo_ok, geo_err = _validate_optional_endpoint_geography(payload)
    if not geo_ok:
        return geo_err

    fare_service = current_app.extensions["fare_service"]
    feasibility_service = current_app.extensions["feasibility_service"]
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
            route_data = routing_service.get_route(
                p_lat,
                p_lon,
                d_lat,
                d_lon,
                pickup_meta=payload.get("pickup"),
                destination_meta=payload.get("destination"),
            )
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
        dist_dec = fare_service.validate_distance_km(distance_km)
        dur_dec = fare_service.validate_duration_minutes(duration_minutes)
        validated_vehicle = (
            fare_service.validate_vehicle(selected_vehicle)
            if selected_vehicle is not None
            else None
        )
        eligibility_summary = feasibility_service.evaluate_all_vehicles(dist_dec, dur_dec)
        if validated_vehicle is not None:
            feasibility_service.require_vehicle_eligible(validated_vehicle, dist_dec, dur_dec)
        elif not eligibility_summary["any_eligible"]:
            raise FeasibilityError(
                "No vehicle category is eligible for the selected journey distance/duration.",
                code="vehicle_ineligible",
            )
        comparison = fare_service.calculate_all_combinations(
            distance_km=dist_dec,
            duration_minutes=dur_dec,
            demand_multiplier=demand_multiplier,
            selected_vehicle=validated_vehicle,
        )
    except FeasibilityError as exc:
        return _api_error("Feasibility Error", str(exc), 400)
    except FareValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    eligible_set = set(eligibility_summary["eligible_vehicles"])
    eligible_results = [r for r in comparison["results"] if r["vehicle"] in eligible_set]
    filtered_by_vehicle = {
        v: (items if v in eligible_set else [])
        for v, items in comparison["by_vehicle"].items()
    }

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
        "vehicle_feasibility": eligibility_summary,
        "journey": {
            "distance_km": comparison["distance_km"],
            "duration_minutes": comparison["duration_minutes"],
            "demand_multiplier": comparison["demand_multiplier"],
        },
        "combinations_count": len(eligible_results),
        "results": eligible_results,
        "by_vehicle": filtered_by_vehicle,
        "by_provider": comparison["by_provider"],
    }
    if route_info is not None:
        response_payload["route"] = route_info

    return jsonify(response_payload), 200


@api_bp.post("/recommend")
def recommend_rides():
    """Rank eligible provider-route candidates for a selected vehicle using multi-factor scoring."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    geo_ok, geo_err = _validate_optional_endpoint_geography(payload)
    if not geo_ok:
        return geo_err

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
            route_data = routing_service.get_route(
                p_lat,
                p_lon,
                d_lat,
                d_lon,
                pickup_meta=payload.get("pickup"),
                destination_meta=payload.get("destination"),
            )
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
    feasibility_service = current_app.extensions["feasibility_service"]
    try:
        validated_vehicle = recommendation_service.fare_service.validate_vehicle(vehicle)
        validated_routes = recommendation_service._validate_routes(routes_input)
        eligible_routes, excluded_routes = feasibility_service.evaluate_route_candidates(
            [
                {
                    "route_index": r["route_index"],
                    "route_name": r["route_name"],
                    "distance_km": r["_distance_dec"],
                    "duration_minutes": r["_duration_dec"],
                }
                for r in validated_routes
            ],
            validated_vehicle,
        )
        result = recommendation_service.recommend(
            routes=eligible_routes,
            vehicle=validated_vehicle,
            demand_multiplier=demand_multiplier,
        )
    except FeasibilityError as exc:
        return _api_error("Feasibility Error", str(exc), 400)
    except (RecommendationValidationError, FareValidationError) as exc:
        return _api_error("Validation Error", str(exc), 400)

    if excluded_routes:
        result["excluded_ineligible_routes"] = excluded_routes

    return jsonify({"status": "success", **result}), 200


@api_bp.post("/simulate")
def simulate_scenario():
    """Simulate traffic, weather, and demand multiplier impacts on eligible routes and vehicles."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    geo_ok, geo_err = _validate_optional_endpoint_geography(payload)
    if not geo_ok:
        return geo_err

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
            route_data = routing_service.get_route(
                p_lat,
                p_lon,
                d_lat,
                d_lon,
                pickup_meta=payload.get("pickup"),
                destination_meta=payload.get("destination"),
            )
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
    feasibility_service = current_app.extensions["feasibility_service"]
    try:
        validated_vehicle = simulation_service.fare_service.validate_vehicle(vehicle)
        validated_routes = simulation_service._validate_routes(routes_input)
        route_by_idx = {r["route_index"]: r for r in validated_routes}
        active_idx = selected_route_index if selected_route_index is not None else validated_routes[0]["route_index"]
        if isinstance(active_idx, bool) or not isinstance(active_idx, int) or active_idx not in route_by_idx:
            raise SimulationValidationError("Selected route_index is invalid or missing from routes.")
        active_route = route_by_idx[active_idx]
        feasibility_service.require_vehicle_eligible(
            validated_vehicle,
            active_route["_distance_dec"],
            active_route["_duration_dec"],
        )
        eligible_routes, _ = feasibility_service.evaluate_route_candidates(
            [
                {
                    "route_index": r["route_index"],
                    "route_name": r["route_name"],
                    "distance_km": r["_distance_dec"],
                    "duration_minutes": r["_duration_dec"],
                }
                for r in validated_routes
            ],
            validated_vehicle,
        )
        result = simulation_service.simulate(
            routes=eligible_routes,
            vehicle=validated_vehicle,
            traffic=traffic,
            weather=weather,
            demand_multiplier=demand_multiplier,
            selected_route_index=active_idx,
        )
    except FeasibilityError as exc:
        return _api_error("Feasibility Error", str(exc), 400)
    except (SimulationValidationError, FareValidationError) as exc:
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


def _parse_experiment_id(experiment_id: str) -> int:
    try:
        parsed_id = int(experiment_id)
    except ValueError as exc:
        raise ResearchValidationError("Experiment ID must be a positive integer.") from exc
    if parsed_id < 1:
        raise ResearchValidationError("Experiment ID must be a positive integer.")
    return parsed_id


@api_bp.post("/research/experiments")
def create_research_experiment():
    """Validate and create a reproducible research experiment from saved SQLite journeys."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    research_service = current_app.extensions["research_service"]
    try:
        experiment = research_service.create_experiment(payload)
        if payload.get("execute") is True:
            experiment = research_service.execute_experiment(experiment["id"])
    except DuplicateExperimentError as exc:
        return _api_error("Conflict", str(exc), 409)
    except ResearchValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    return (
        jsonify(
            {
                "status": "success",
                "message": f"Experiment #{experiment['id']} saved successfully.",
                "experiment_id": experiment["id"],
                "experiment": experiment,
            }
        ),
        201,
    )


@api_bp.get("/research/experiments")
def list_research_experiments():
    """List created and executed research experiments from SQLite."""
    exp_type = request.args.get("type")
    limit_raw = request.args.get("limit")
    limit = 50
    if limit_raw is not None and limit_raw != "":
        try:
            limit = int(limit_raw)
        except ValueError:
            return _api_error("Validation Error", "Parameter 'limit' must be an integer.", 400)

    research_service = current_app.extensions["research_service"]
    try:
        data = research_service.list_experiments(experiment_type=exp_type, limit=limit)
    except ResearchValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    return jsonify({"status": "success", **data}), 200


@api_bp.get("/research/experiments/<experiment_id>")
def get_research_experiment_detail(experiment_id: str):
    """Return full configuration, assumptions, recommendations, and results for an experiment."""
    research_service = current_app.extensions["research_service"]
    try:
        parsed_id = _parse_experiment_id(experiment_id)
        experiment = research_service.get_experiment(parsed_id)
    except ResearchValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except ResearchNotFoundError as exc:
        return _api_error("Not Found", str(exc), 404)

    return jsonify({"status": "success", "experiment": experiment}), 200


@api_bp.post("/research/experiments/<experiment_id>/run")
def run_research_experiment(experiment_id: str):
    """Execute or reproducibly re-run an experiment using its stored journey snapshots."""
    research_service = current_app.extensions["research_service"]
    try:
        parsed_id = _parse_experiment_id(experiment_id)
        experiment = research_service.execute_experiment(parsed_id)
    except ResearchValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except ResearchNotFoundError as exc:
        return _api_error("Not Found", str(exc), 404)

    return (
        jsonify(
            {
                "status": "success",
                "message": f"Experiment #{experiment['id']} executed successfully.",
                "experiment": experiment,
            }
        ),
        200,
    )


@api_bp.delete("/research/experiments/<experiment_id>")
def delete_research_experiment(experiment_id: str):
    """Delete an experiment and cascade-remove its result records."""
    research_service = current_app.extensions["research_service"]
    try:
        parsed_id = _parse_experiment_id(experiment_id)
        deleted = research_service.delete_experiment(parsed_id)
    except ResearchValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except ResearchNotFoundError as exc:
        return _api_error("Not Found", str(exc), 404)

    return (
        jsonify(
            {
                "status": "success",
                "message": f"Experiment #{deleted['deleted_experiment_id']} deleted.",
                **deleted,
            }
        ),
        200,
    )


@api_bp.get("/research/analysis")
def get_research_analysis():
    """Return strictly separated baseline and simulated experimental analytics."""
    research_service = current_app.extensions["research_service"]
    analysis = research_service.get_research_analysis()
    return jsonify({"status": "success", **analysis}), 200


def _csv_download_response(csv_bytes: bytes, filename: str) -> Response:
    response = Response(csv_bytes, status=200, mimetype="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.headers["Cache-Control"] = "no-store"
    return response


@api_bp.get("/research/experiments/<experiment_id>/export")
def export_single_research_experiment(experiment_id: str):
    """Export CSV summary or detailed results for a single experiment."""
    export_kind = request.args.get("type", "results")
    research_service = current_app.extensions["research_service"]
    try:
        parsed_id = _parse_experiment_id(experiment_id)
        csv_bytes, filename = research_service.export_csv(
            export_kind=export_kind,
            experiment_id=parsed_id,
        )
    except ResearchValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except ResearchNotFoundError as exc:
        return _api_error("Not Found", str(exc), 404)

    return _csv_download_response(csv_bytes, filename)


@api_bp.get("/research/export")
def export_all_research_experiments():
    """Export CSV summary or detailed results across recorded experiments."""
    export_kind = request.args.get("type", "results")
    exp_type = request.args.get("experiment_type")
    research_service = current_app.extensions["research_service"]
    try:
        csv_bytes, filename = research_service.export_csv(
            export_kind=export_kind,
            experiment_id=None,
            experiment_type=exp_type,
        )
    except ResearchValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    return _csv_download_response(csv_bytes, filename)


def _require_demo_mode_enabled():
    if not current_app.config.get("DEMO_MODE_AVAILABLE", False):
        return _api_error(
            "Forbidden",
            "Offline Demo Mode is disabled by server configuration.",
            403,
            error_code="demo_disabled",
        )
    return None


@api_bp.get("/demo/journeys")
def list_demo_journeys():
    """List curated offline exhibition corridors when Demo Mode is enabled."""
    disabled_err = _require_demo_mode_enabled()
    if disabled_err is not None:
        return disabled_err

    demo_service = current_app.extensions["demo_service"]
    return jsonify({"status": "success", **demo_service.list_journeys()}), 200


@api_bp.post("/demo/routes")
def get_demo_journey_route():
    """Return curated sample route + alternatives for explicit Demo Mode (zero Google calls)."""
    disabled_err = _require_demo_mode_enabled()
    if disabled_err is not None:
        return disabled_err

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    demo_service = current_app.extensions["demo_service"]
    try:
        route_data = demo_service.get_demo_route(payload.get("demo_id"))
    except DemoValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except DemoNotFoundError as exc:
        return _api_error("Not Found", str(exc), 404)

    return jsonify({"status": "success", **route_data}), 200


@api_bp.post("/demo/compare")
def compare_demo_journey():
    """Compare fares and recommendations for a curated demo corridor via FareService/RecommendationService."""
    disabled_err = _require_demo_mode_enabled()
    if disabled_err is not None:
        return disabled_err

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    vehicle = payload.get("vehicle")
    if vehicle is None and "vehicle_category" in payload:
        vehicle = payload.get("vehicle_category")
    route_index = payload.get("route_index", 0)

    demo_service = current_app.extensions["demo_service"]
    try:
        result = demo_service.compare_demo_journey(
            demo_id=payload.get("demo_id"),
            vehicle=vehicle,
            demand_multiplier=payload.get("demand_multiplier"),
            route_index=route_index,
        )
    except DemoValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except DemoNotFoundError as exc:
        return _api_error("Not Found", str(exc), 404)

    return jsonify({"status": "success", **result}), 200


@api_bp.post("/feedback")
def submit_feedback():
    """Validate, sanitize, and store a user feedback submission in SQLite."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    feedback_service = current_app.extensions["feedback_service"]
    try:
        saved = feedback_service.submit_feedback(payload)
    except FeedbackValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)

    return (
        jsonify(
            {
                "status": "success",
                "message": "Thank you for your feedback! Your submission has been saved.",
                "feedback_id": saved["id"],
                "feedback": saved,
            }
        ),
        201,
    )


def _enforce_ai_payload_size(max_bytes: int = 32768):
    if request.content_length is not None and request.content_length > max_bytes:
        return _api_error("Payload Too Large", "AI request payload exceeds maximum allowed size.", 400)
    return None


@api_bp.get("/ai/status")
def ai_status():
    """Return non-sensitive Gemini AI availability status (never exposes keys)."""
    gemini_service = current_app.extensions["gemini_service"]
    return jsonify({"status": "success", **gemini_service.get_status()}), 200


@api_bp.post("/ai/ride-insight")
def ai_ride_insight():
    """Generate structured Gemini AI insights from a validated comparison snapshot."""
    size_err = _enforce_ai_payload_size()
    if size_err is not None:
        return size_err

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    gemini_service = current_app.extensions["gemini_service"]
    try:
        result = gemini_service.generate_ride_insight(payload)
    except GeminiValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except GeminiNotConfiguredError as exc:
        return _api_error("AI Not Configured", str(exc), 503, error_code="ai_not_configured")
    except GeminiRateLimitError as exc:
        return _api_error("Rate Limit", str(exc), 429, error_code="ai_rate_limit")
    except GeminiTimeoutError as exc:
        return _api_error("Gateway Timeout", str(exc), 504, error_code="ai_timeout")
    except GeminiProviderError as exc:
        return _api_error("AI Provider Error", str(exc), 502, error_code="ai_provider_error")

    return jsonify({"status": "success", **result}), 200


@api_bp.post("/ai/chat")
def ai_chat():
    """Answer RideCompare Q&A using Google Gemini with strict prompt-safety rules."""
    size_err = _enforce_ai_payload_size()
    if size_err is not None:
        return size_err

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _api_error("Validation Error", "Request body must be a valid JSON object.", 400)

    gemini_service = current_app.extensions["gemini_service"]
    try:
        result = gemini_service.chat(payload)
    except GeminiValidationError as exc:
        return _api_error("Validation Error", str(exc), 400)
    except GeminiNotConfiguredError as exc:
        return _api_error("AI Not Configured", str(exc), 503, error_code="ai_not_configured")
    except GeminiRateLimitError as exc:
        return _api_error("Rate Limit", str(exc), 429, error_code="ai_rate_limit")
    except GeminiTimeoutError as exc:
        return _api_error("Gateway Timeout", str(exc), 504, error_code="ai_timeout")
    except GeminiProviderError as exc:
        return _api_error("AI Provider Error", str(exc), 502, error_code="ai_provider_error")

    return jsonify({"status": "success", **result}), 200
