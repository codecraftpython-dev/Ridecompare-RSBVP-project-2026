"""Flask application factory for RideCompare."""

from __future__ import annotations

import logging
from pathlib import Path
from flask import Flask, jsonify, request

from ridecompare.config import Config


def create_app(config_class: type[Config] = Config) -> Flask:
    """Create and configure the RideCompare Flask application."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
        instance_relative_config=True,
    )
    app.config.from_object(config_class)

    # Ensure instance directory exists for SQLite and runtime artifacts
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    _configure_logging(app)

    # Initialize SQLite database and services
    from ridecompare.db.database import DatabaseManager
    from ridecompare.services.location_service import LocationService
    from ridecompare.services.feasibility_service import FeasibilityService
    from ridecompare.services.routing_service import RoutingService
    from ridecompare.services.fare_service import FareService
    from ridecompare.services.recommendation_service import RecommendationService
    from ridecompare.services.simulation_service import SimulationService
    from ridecompare.services.history_service import HistoryService
    from ridecompare.services.analytics_service import AnalyticsService
    from ridecompare.services.research_service import ResearchService
    from ridecompare.services.demo_service import DemoService
    from ridecompare.services.feedback_service import FeedbackService
    from ridecompare.services.gemini_service import GeminiService

    db_manager = DatabaseManager(app.config["DATABASE_PATH"])
    db_manager.initialize()
    app.extensions["db_manager"] = db_manager

    app.extensions["location_service"] = LocationService(
        provider=app.config["GEOCODING_PROVIDER"],
        base_url=app.config["GEOCODING_BASE_URL"],
        google_base_url=app.config["GOOGLE_PLACES_BASE_URL"],
        google_api_key=app.config["GOOGLE_MAPS_SERVER_KEY"],
        user_agent=app.config["GEOCODING_USER_AGENT"],
        timeout_seconds=app.config["GEOCODING_TIMEOUT_SECONDS"],
        cache_ttl_seconds=app.config["GEOCODING_CACHE_TTL_SECONDS"],
        max_results=app.config["GEOCODING_MAX_RESULTS"],
    )
    feasibility_service = FeasibilityService()
    app.extensions["feasibility_service"] = feasibility_service
    app.extensions["routing_service"] = RoutingService(
        provider=app.config["ROUTING_PROVIDER"],
        base_url=app.config["ROUTING_BASE_URL"],
        google_base_url=app.config["GOOGLE_ROUTES_BASE_URL"],
        google_api_key=app.config["GOOGLE_MAPS_SERVER_KEY"],
        user_agent=app.config["GEOCODING_USER_AGENT"],
        timeout_seconds=app.config["ROUTING_TIMEOUT_SECONDS"],
        cache_ttl_seconds=app.config["ROUTING_CACHE_TTL_SECONDS"],
        api_key=app.config["OPENROUTESERVICE_API_KEY"],
        similarity_tolerance_meters=app.config["ROUTE_SIMILARITY_TOLERANCE_METERS"],
        similarity_threshold=app.config["ROUTE_SIMILARITY_THRESHOLD"],
        similarity_sample_count=app.config["ROUTE_SIMILARITY_SAMPLE_COUNT"],
        feasibility_service=feasibility_service,
    )
    app.extensions["fare_service"] = FareService()
    app.extensions["recommendation_service"] = RecommendationService(
        fare_service=app.extensions["fare_service"],
    )
    app.extensions["simulation_service"] = SimulationService(
        fare_service=app.extensions["fare_service"],
        recommendation_service=app.extensions["recommendation_service"],
    )
    app.extensions["history_service"] = HistoryService(
        db_manager=db_manager,
        fare_service=app.extensions["fare_service"],
        recommendation_service=app.extensions["recommendation_service"],
        simulation_service=app.extensions["simulation_service"],
        feasibility_service=feasibility_service,
    )
    app.extensions["analytics_service"] = AnalyticsService(db_manager=db_manager)
    app.extensions["research_service"] = ResearchService(
        db_manager=db_manager,
        fare_service=app.extensions["fare_service"],
        recommendation_service=app.extensions["recommendation_service"],
        simulation_service=app.extensions["simulation_service"],
        feasibility_service=feasibility_service,
        app_version=app.config["APP_VERSION"],
    )
    app.extensions["demo_service"] = DemoService(
        fare_service=app.extensions["fare_service"],
        recommendation_service=app.extensions["recommendation_service"],
        feasibility_service=feasibility_service,
    )
    app.extensions["feedback_service"] = FeedbackService(db_manager=db_manager)
    app.extensions["gemini_service"] = GeminiService(
        api_key=app.config["GEMINI_API_KEY"],
        model=app.config["GEMINI_MODEL"],
        base_url=app.config["GEMINI_API_BASE_URL"],
        timeout_seconds=app.config["GEMINI_TIMEOUT_SECONDS"],
    )

    # Register blueprints
    from ridecompare.web.routes import web_bp
    from ridecompare.api.routes import api_bp

    app.register_blueprint(web_bp)
    app.register_blueprint(api_bp, url_prefix="/api")

    _register_error_handlers(app)

    from ridecompare.utils.duration_formatter import format_duration

    app.jinja_env.filters["format_duration"] = format_duration
    app.jinja_env.globals["format_duration"] = format_duration
    return app


def _configure_logging(app: Flask) -> None:
    """Configure RideCompare package logging so route diagnostics appear in the Flask terminal."""
    if app.testing:
        return
    pkg_logger = logging.getLogger("ridecompare")
    if pkg_logger.level == logging.NOTSET or pkg_logger.level > logging.INFO:
        pkg_logger.setLevel(logging.INFO)
    if not pkg_logger.handlers:
        handler = logging.StreamHandler()
        handler.setLevel(logging.INFO)
        handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s %(name)s: %(message)s")
        )
        pkg_logger.addHandler(handler)
        pkg_logger.propagate = False


def _register_error_handlers(app: Flask) -> None:
    """Register JSON error handlers for API routes and clean HTML fallback for web."""

    @app.errorhandler(400)
    def bad_request(error):
        if request.path.startswith("/api/"):
            return jsonify({"status": "error", "error": "Bad Request", "message": str(error)}), 400
        return jsonify({"status": "error", "error": "Bad Request"}), 400

    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "status": "error",
                        "error": "Not Found",
                        "message": f"API endpoint '{request.path}' does not exist.",
                    }
                ),
                404,
            )
        return (
            jsonify(
                {
                    "status": "error",
                    "error": "Page Not Found",
                    "message": f"Requested path '{request.path}' was not found.",
                }
            ),
            404,
        )

    @app.errorhandler(405)
    def method_not_allowed(error):
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "status": "error",
                        "error": "Method Not Allowed",
                        "message": f"Method {request.method} is not allowed for '{request.path}'.",
                    }
                ),
                405,
            )
        return jsonify({"status": "error", "error": "Method Not Allowed"}), 405

    @app.errorhandler(500)
    def internal_error(error):
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "status": "error",
                        "error": "Internal Server Error",
                        "message": "An unexpected server error occurred.",
                    }
                ),
                500,
            )
        return jsonify({"status": "error", "error": "Internal Server Error"}), 500
