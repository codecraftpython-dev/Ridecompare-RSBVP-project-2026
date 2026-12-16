"""Application configuration module for RideCompare."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


_INSECURE_DEFAULT_SECRETS = {
    "dev-only-insecure-key-change-me",
    "change-this-secret-key-in-production",
}
_INSECURE_DEFAULT_SECRET = "dev-only-insecure-key-change-me"


def validate_runtime_config(cfg: Any) -> dict[str, object]:
    """Validate Flask/Config settings without exposing secrets or API keys."""
    def _get(key: str, default: object = None) -> object:
        if isinstance(cfg, dict):
            return cfg.get(key, default)
        return getattr(cfg, key, default)

    env_name = str(_get("FLASK_ENV", "development") or "development").strip().lower()
    debug_enabled = bool(_get("DEBUG", False))
    secret = str(_get("SECRET_KEY", "") or "").strip()
    has_custom_secret = bool(secret and secret not in _INSECURE_DEFAULT_SECRETS)
    has_db = bool(_get("DATABASE_PATH", ""))
    has_server_key = bool(_get("GOOGLE_MAPS_SERVER_KEY", ""))
    has_browser_key = bool(_get("GOOGLE_MAPS_BROWSER_KEY", ""))
    has_gemini_key = bool(str(_get("GEMINI_API_KEY", "") or "").strip())
    demo_available = bool(_get("DEMO_MODE_AVAILABLE", False))
    demo_default = bool(_get("DEMO_MODE_DEFAULT_ACTIVE", False))

    warnings: list[str] = []
    if env_name == "production":
        if not has_custom_secret:
            warnings.append("SECRET_KEY is using a placeholder/default value in production.")
        if debug_enabled:
            warnings.append("DEBUG mode must be disabled in production.")
    if demo_default and not demo_available:
        warnings.append("DEMO_MODE_DEFAULT is enabled while DEMO_MODE_AVAILABLE is disabled.")

    return {
        "environment": env_name,
        "debug_enabled": debug_enabled,
        "has_custom_secret_key": has_custom_secret,
        "database_configured": has_db,
        "google_server_key_configured": has_server_key,
        "google_browser_key_configured": has_browser_key,
        "gemini_ai_configured": has_gemini_key,
        "demo_mode_available": demo_available,
        "demo_mode_default_active": demo_default,
        "warnings": warnings,
    }


class Config:
    """Base configuration loaded from environment variables."""

    APP_NAME = "RideCompare"
    APP_SUBTITLE = "Smart Ride Fare Comparator"
    APP_VERSION = "1.0.0-m10"
    CURRENT_MILESTONE = 10

    FLASK_ENV = os.getenv("FLASK_ENV", "development").strip().lower() or "development"
    SECRET_KEY = os.getenv("SECRET_KEY", _INSECURE_DEFAULT_SECRET)
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "5000"))
    # Never allow Flask debug mode when FLASK_ENV=production
    DEBUG = False if FLASK_ENV == "production" else _env_bool("FLASK_DEBUG", True)

    # Milestone 10: Offline Exhibition Demo Mode (explicit user opt-in by default; off by default in production)
    DEMO_MODE_AVAILABLE = _env_bool("DEMO_MODE_AVAILABLE", FLASK_ENV != "production")
    DEMO_MODE_DEFAULT_ACTIVE = _env_bool("DEMO_MODE_DEFAULT", False)

    DATABASE_PATH = str(BASE_DIR / os.getenv("DATABASE_PATH", "instance/data/ridecompare.db"))

    # Google Maps Platform credentials (SERVER_KEY must stay strictly server-side)
    GOOGLE_MAPS_SERVER_KEY = os.getenv("GOOGLE_MAPS_SERVER_KEY", "").strip()
    GOOGLE_MAPS_BROWSER_KEY = os.getenv("GOOGLE_MAPS_BROWSER_KEY", "").strip()
    GOOGLE_PLACES_BASE_URL = os.getenv("GOOGLE_PLACES_BASE_URL", "https://places.googleapis.com")
    GOOGLE_ROUTES_BASE_URL = os.getenv("GOOGLE_ROUTES_BASE_URL", "https://routes.googleapis.com")

    # Online Gemini AI Assistant & Ride Insights (strictly server-side)
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    GEMINI_API_BASE_URL = os.getenv(
        "GEMINI_API_BASE_URL", "https://generativelanguage.googleapis.com"
    ).strip()
    GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "12"))

    # External service settings (kept server-side only)
    GEOCODING_PROVIDER = os.getenv("GEOCODING_PROVIDER", "google" if GOOGLE_MAPS_SERVER_KEY else "nominatim")
    GEOCODING_BASE_URL = os.getenv("GEOCODING_BASE_URL", "https://nominatim.openstreetmap.org")
    GEOCODING_USER_AGENT = os.getenv("GEOCODING_USER_AGENT", "RideCompare-RSBVP/1.0")
    GEOCODING_TIMEOUT_SECONDS = float(os.getenv("GEOCODING_TIMEOUT_SECONDS", "8"))
    GEOCODING_CACHE_TTL_SECONDS = int(os.getenv("GEOCODING_CACHE_TTL_SECONDS", "900"))
    GEOCODING_MAX_RESULTS = int(os.getenv("GEOCODING_MAX_RESULTS", "6"))

    ROUTING_PROVIDER = os.getenv("ROUTING_PROVIDER", "google" if GOOGLE_MAPS_SERVER_KEY else "osrm")
    ROUTING_BASE_URL = os.getenv("ROUTING_BASE_URL", "https://router.project-osrm.org")
    ROUTING_TIMEOUT_SECONDS = float(os.getenv("ROUTING_TIMEOUT_SECONDS", "10"))
    ROUTING_CACHE_TTL_SECONDS = int(os.getenv("ROUTING_CACHE_TTL_SECONDS", "180"))
    OPENROUTESERVICE_API_KEY = os.getenv("OPENROUTESERVICE_API_KEY", "")

    # Route geometry similarity / deduplication settings:
    # 40 m tolerance matches typical parallel lanes/ramps while separating distinct streets;
    # 0.90 requires >= 90% overlap in both directions so partially shared corridors remain distinct.
    ROUTE_SIMILARITY_TOLERANCE_METERS = float(os.getenv("ROUTE_SIMILARITY_TOLERANCE_METERS", "40.0"))
    ROUTE_SIMILARITY_THRESHOLD = float(os.getenv("ROUTE_SIMILARITY_THRESHOLD", "0.90"))
    ROUTE_SIMILARITY_SAMPLE_COUNT = int(os.getenv("ROUTE_SIMILARITY_SAMPLE_COUNT", "0"))  # 0 = adaptive

    MAP_PROVIDER = os.getenv("MAP_PROVIDER", "google" if GOOGLE_MAPS_BROWSER_KEY else "leaflet")

    SUPPORTED_PROVIDERS = [
        {"id": "uber", "name": "Uber", "model_label": "Uber-inspired Pricing Model"},
        {"id": "ola", "name": "Ola", "model_label": "Ola-inspired Pricing Model"},
        {"id": "rapido", "name": "Rapido", "model_label": "Rapido-inspired Pricing Model"},
    ]

    SUPPORTED_VEHICLES = [
        {"id": "bike", "name": "Bike", "description": "Two-wheeler commuter ride"},
        {"id": "auto", "name": "Auto", "description": "Three-wheeler auto-rickshaw"},
        {"id": "cab", "name": "Cab", "description": "Four-wheeler hatchback/sedan"},
    ]

    MILESTONE_STATUS = {
        "project_setup": True,
        "location_and_routing": True,
        "interactive_map": True,
        "google_maps_platform": bool(GOOGLE_MAPS_SERVER_KEY and GOOGLE_MAPS_BROWSER_KEY),
        "fare_engine": True,
        "provider_comparison": True,
        "recommendation_engine": True,
        "dynamic_simulator": True,
        "sqlite_history_analytics": True,
        "research_csv_export": True,
        "offline_demo_and_deployment": True,
    }

    @classmethod
    def get_config_validation(cls) -> dict[str, object]:
        """Return safe non-sensitive configuration readiness flags (never exposes keys/secrets)."""
        return validate_runtime_config(cls)


class ProductionConfig(Config):
    """Hardened production configuration for WSGI deployment (Waitress / Gunicorn)."""

    FLASK_ENV = "production"
    DEBUG = False
    TESTING = False
    DEMO_MODE_DEFAULT_ACTIVE = False
    DEMO_MODE_AVAILABLE = _env_bool("DEMO_MODE_AVAILABLE", False)


class TestingConfig(Config):
    """Configuration used during automated test runs."""

    FLASK_ENV = "testing"
    TESTING = True
    DEBUG = False
    DATABASE_PATH = ":memory:"
    DEMO_MODE_AVAILABLE = True
    DEMO_MODE_DEFAULT_ACTIVE = False
    GOOGLE_MAPS_SERVER_KEY = ""
    GOOGLE_MAPS_BROWSER_KEY = ""
    GEMINI_API_KEY = ""
    GEOCODING_PROVIDER = "nominatim"
    ROUTING_PROVIDER = "osrm"
    MAP_PROVIDER = "leaflet"


class GoogleMapsTestingConfig(Config):
    """Configuration used during Google Maps Platform mocked test runs."""

    FLASK_ENV = "testing"
    TESTING = True
    DEBUG = False
    DATABASE_PATH = ":memory:"
    DEMO_MODE_AVAILABLE = True
    DEMO_MODE_DEFAULT_ACTIVE = False
    GOOGLE_MAPS_SERVER_KEY = "test-google-server-key-not-real"
    GOOGLE_MAPS_BROWSER_KEY = "test-google-browser-key-not-real"
    GEMINI_API_KEY = ""
    GEOCODING_PROVIDER = "google"
    ROUTING_PROVIDER = "google"
    MAP_PROVIDER = "google"
    MILESTONE_STATUS = {
        **Config.MILESTONE_STATUS,
        "google_maps_platform": True,
    }
