"""Frontend page routes for RideCompare."""

from __future__ import annotations

from flask import Blueprint, current_app, render_template

web_bp = Blueprint("web", __name__)


def _resolve_map_provider() -> str:
    has_browser_key = bool(current_app.config.get("GOOGLE_MAPS_BROWSER_KEY"))
    configured = (current_app.config.get("MAP_PROVIDER") or "leaflet").strip().lower()
    if configured == "google" and has_browser_key:
        return "google"
    return "leaflet"


def _base_context(active_page: str, page_title: str) -> dict:
    """Build shared template context for all pages."""
    from ridecompare.demo_data import DEMO_DATA_DISCLAIMER

    return {
        "active_page": active_page,
        "page_title": page_title,
        "app_name": current_app.config["APP_NAME"],
        "app_version": current_app.config["APP_VERSION"],
        "current_milestone": current_app.config["CURRENT_MILESTONE"],
        "app_env": current_app.config.get("FLASK_ENV", "development"),
        "providers": current_app.config["SUPPORTED_PROVIDERS"],
        "vehicles": current_app.config["SUPPORTED_VEHICLES"],
        "features": current_app.config["MILESTONE_STATUS"],
        "map_provider": _resolve_map_provider(),
        "geocoding_provider": current_app.config.get("GEOCODING_PROVIDER", "nominatim"),
        "routing_provider": current_app.config.get("ROUTING_PROVIDER", "osrm"),
        "demo_mode_available": bool(current_app.config.get("DEMO_MODE_AVAILABLE", False)),
        "demo_mode_default_active": bool(
            current_app.config.get("DEMO_MODE_AVAILABLE", False)
            and current_app.config.get("DEMO_MODE_DEFAULT_ACTIVE", False)
        ),
        "demo_disclaimer": DEMO_DATA_DISCLAIMER,
        "gemini_ai_configured": bool(str(current_app.config.get("GEMINI_API_KEY") or "").strip()),
    }


@web_bp.get("/")
def home():
    """Render the Home / Compare Rides page."""
    ctx = _base_context("compare", "Compare Rides")
    browser_key = (
        current_app.config.get("GOOGLE_MAPS_BROWSER_KEY", "")
        if ctx["map_provider"] == "google"
        else ""
    )
    sim_service = current_app.extensions.get("simulation_service")
    sim_config = sim_service.get_simulation_config_metadata() if sim_service else {}
    return render_template(
        "index.html",
        **ctx,
        google_maps_browser_key=browser_key,
        simulation_config=sim_config,
    )


@web_bp.get("/analytics")
def analytics():
    """Render the Analytics Dashboard page."""
    return render_template(
        "analytics.html",
        **_base_context("analytics", "Analytics Dashboard"),
    )


@web_bp.get("/history")
def history():
    """Render the Journey History page."""
    return render_template(
        "history.html",
        **_base_context("history", "Journey History"),
    )


@web_bp.get("/research")
def research():
    """Render the Research & Experimental Module page."""
    sim_service = current_app.extensions.get("simulation_service")
    sim_config = sim_service.get_simulation_config_metadata() if sim_service else {}
    return render_template(
        "research.html",
        **_base_context("research", "Research Lab"),
        simulation_config=sim_config,
    )


@web_bp.get("/about")
def about():
    """Render the About RideCompare page."""
    return render_template(
        "about.html",
        **_base_context("about", "About RideCompare"),
    )


@web_bp.get("/terms")
def terms():
    """Render the Terms & Conditions page."""
    return render_template(
        "terms.html",
        **_base_context("terms", "Terms & Conditions"),
    )


@web_bp.get("/feedback")
def feedback():
    """Render the Feedback page."""
    return render_template(
        "feedback.html",
        **_base_context("feedback", "Feedback"),
    )
