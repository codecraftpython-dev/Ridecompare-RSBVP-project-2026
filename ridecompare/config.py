"""Application configuration module for RideCompare."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)


class Config:
    """Base configuration loaded from environment variables."""

    APP_NAME = "RideCompare"
    APP_SUBTITLE = "Smart Ride Fare Comparator"
    APP_VERSION = "0.8.0-m8"
    CURRENT_MILESTONE = 8

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-key-change-me")
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "5000"))
    DEBUG = os.getenv("FLASK_DEBUG", "1").lower() in ("1", "true", "yes")

    DATABASE_PATH = str(BASE_DIR / os.getenv("DATABASE_PATH", "instance/data/ridecompare.db"))

    # Google Maps Platform credentials (SERVER_KEY must stay strictly server-side)
    GOOGLE_MAPS_SERVER_KEY = os.getenv("GOOGLE_MAPS_SERVER_KEY", "").strip()
    GOOGLE_MAPS_BROWSER_KEY = os.getenv("GOOGLE_MAPS_BROWSER_KEY", "").strip()
    GOOGLE_PLACES_BASE_URL = os.getenv("GOOGLE_PLACES_BASE_URL", "https://places.googleapis.com")
    GOOGLE_ROUTES_BASE_URL = os.getenv("GOOGLE_ROUTES_BASE_URL", "https://routes.googleapis.com")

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
        "research_csv_export": False,
        "offline_demo_and_deployment": False,
    }


class TestingConfig(Config):
    """Configuration used during automated test runs."""

    TESTING = True
    DEBUG = False
    DATABASE_PATH = ":memory:"
    GOOGLE_MAPS_SERVER_KEY = ""
    GOOGLE_MAPS_BROWSER_KEY = ""
    GEOCODING_PROVIDER = "nominatim"
    ROUTING_PROVIDER = "osrm"
    MAP_PROVIDER = "leaflet"


class GoogleMapsTestingConfig(Config):
    """Configuration used during Google Maps Platform mocked test runs."""

    TESTING = True
    DEBUG = False
    DATABASE_PATH = ":memory:"
    GOOGLE_MAPS_SERVER_KEY = "test-google-server-key-not-real"
    GOOGLE_MAPS_BROWSER_KEY = "test-google-browser-key-not-real"
    GEOCODING_PROVIDER = "google"
    ROUTING_PROVIDER = "google"
    MAP_PROVIDER = "google"
    MILESTONE_STATUS = {
        **Config.MILESTONE_STATUS,
        "google_maps_platform": True,
    }
