"""Shared geographical coordinate validation helpers."""

from __future__ import annotations

import math
from typing import Any


class CoordinateValidationError(ValueError):
    """Raised when latitude/longitude coordinates are missing or out of valid WGS84 bounds."""


def validate_coordinates(latitude: Any, longitude: Any, label: str = "location") -> tuple[float, float]:
    """Validate and coerce latitude/longitude values into finite WGS84 floats."""
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        raise CoordinateValidationError(f"Invalid {label} coordinates: boolean values are not allowed.")
    if latitude is None or longitude is None:
        raise CoordinateValidationError(f"Missing latitude or longitude for {label}.")

    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError) as exc:
        raise CoordinateValidationError(f"Invalid {label} coordinates: must be numeric.") from exc

    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise CoordinateValidationError(f"Invalid {label} coordinates: must be finite numbers.")
    if not (-90.0 <= lat <= 90.0):
        raise CoordinateValidationError(f"Invalid {label} latitude {lat}: must be between -90 and 90.")
    if not (-180.0 <= lon <= 180.0):
        raise CoordinateValidationError(f"Invalid {label} longitude {lon}: must be between -180 and 180.")

    return lat, lon


def parse_coordinate_point(payload: Any, label: str) -> tuple[float, float]:
    """Extract and validate a {latitude, longitude} mapping from request data."""
    if not isinstance(payload, dict):
        raise CoordinateValidationError(f"{label} must be an object containing latitude and longitude.")
    return validate_coordinates(payload.get("latitude"), payload.get("longitude"), label=label)
