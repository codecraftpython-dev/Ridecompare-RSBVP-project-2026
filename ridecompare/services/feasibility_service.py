"""Centralized geographic and vehicle-category feasibility validation service."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import math
import re
from typing import Any

from ridecompare.feasibility_config import (
    INDIA_MAX_LAT,
    INDIA_MAX_LON,
    INDIA_MIN_LAT,
    INDIA_MIN_LON,
    MAX_UNCLASSIFIED_SPAN_KM,
    MSG_INTERNATIONAL_UNSUPPORTED,
    MSG_VEHICLE_INELIGIBLE_PREFIX,
    VEHICLE_FEASIBILITY_RULES,
)
from ridecompare.pricing_config import VEHICLE_ORDER
from ridecompare.services.geo_validation import CoordinateValidationError, validate_coordinates
from ridecompare.utils.duration_formatter import format_duration

# Common country-name aliases to ISO-3166 alpha-2 codes for address fallback parsing
_COUNTRY_NAME_TO_ISO: dict[str, str] = {
    "india": "IN",
    "bharat": "IN",
    "thailand": "TH",
    "nepal": "NP",
    "bhutan": "BT",
    "bangladesh": "BD",
    "sri lanka": "LK",
    "pakistan": "PK",
    "china": "CN",
    "myanmar": "MM",
    "burma": "MM",
    "malaysia": "MY",
    "singapore": "SG",
    "indonesia": "ID",
    "vietnam": "VN",
    "cambodia": "KH",
    "laos": "LA",
    "united arab emirates": "AE",
    "uae": "AE",
    "saudi arabia": "SA",
    "qatar": "QA",
    "oman": "OM",
    "united kingdom": "GB",
    "uk": "GB",
    "england": "GB",
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "canada": "CA",
    "australia": "AU",
    "france": "FR",
    "germany": "DE",
    "italy": "IT",
    "spain": "ES",
    "japan": "JP",
    "south korea": "KR",
    "maldives": "MV",
}

_ISO_COUNTRY_RE = re.compile(r"^[A-Za-z]{2}$")


class FeasibilityError(ValueError):
    """Raised when a journey fails geographic or vehicle-eligibility validation."""

    def __init__(self, message: str, *, code: str = "feasibility_error") -> None:
        super().__init__(message)
        self.code = code


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometres between two WGS84 points."""
    r = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def is_within_india_bounds(lat: float, lon: float) -> bool:
    """Return True if coordinates fall inside the India sovereign bounding envelope."""
    return INDIA_MIN_LAT <= lat <= INDIA_MAX_LAT and INDIA_MIN_LON <= lon <= INDIA_MAX_LON


def normalize_country_token(country_code: Any = None, country_name: Any = None) -> tuple[str | None, str | None]:
    """Normalize explicit ISO code and country name into `(ISO_CODE, DISPLAY_NAME)`."""
    code: str | None = None
    name: str | None = None

    if isinstance(country_code, str) and country_code.strip():
        cleaned = country_code.strip()
        if _ISO_COUNTRY_RE.match(cleaned):
            code = cleaned.upper()
        else:
            mapped = _COUNTRY_NAME_TO_ISO.get(cleaned.lower())
            if mapped:
                code = mapped
                name = cleaned

    if isinstance(country_name, str) and country_name.strip():
        cleaned_name = country_name.strip()
        name = name or cleaned_name
        if code is None:
            mapped = _COUNTRY_NAME_TO_ISO.get(cleaned_name.lower())
            if mapped:
                code = mapped
            elif _ISO_COUNTRY_RE.match(cleaned_name):
                code = cleaned_name.upper()

    return code, name


def extract_country_from_address_text(text: Any) -> tuple[str | None, str | None]:
    """Infer `(ISO_CODE, COUNTRY_NAME)` from trailing comma-delimited address segments."""
    if not isinstance(text, str) or not text.strip():
        return None, None
    parts = [p.strip() for p in text.split(",") if p.strip()]
    for segment in reversed(parts[-2:]):
        cleaned = re.sub(r"\b\d{4,10}\b", "", segment).strip(" -").lower()
        iso = _COUNTRY_NAME_TO_ISO.get(cleaned)
        if iso:
            return iso, segment.strip()
    return None, None


def extract_place_country(place: Any) -> tuple[str | None, str | None]:
    """Extract normalized `(country_code, country_name)` from geocoding/request place dicts."""
    if not isinstance(place, dict):
        return None, None

    code, name = normalize_country_token(place.get("country_code"), place.get("country"))
    if code:
        return code, name

    # Google Places addressComponents support
    comps = place.get("addressComponents")
    if isinstance(comps, list):
        for comp in comps:
            if not isinstance(comp, dict):
                continue
            types = comp.get("types")
            if isinstance(types, list) and "country" in types:
                c_code, c_name = normalize_country_token(
                    comp.get("shortText"),
                    comp.get("longText"),
                )
                if c_code or c_name:
                    return c_code, c_name

    # Nominatim address object support
    addr = place.get("address")
    if isinstance(addr, dict):
        c_code, c_name = normalize_country_token(addr.get("country_code"), addr.get("country"))
        if c_code or c_name:
            return c_code, c_name

    # Address string fallback (display_name, formatted_address, secondary_text, name)
    for key in ("formatted_address", "display_name", "secondary_text", "name"):
        c_code, c_name = extract_country_from_address_text(place.get(key))
        if c_code:
            return c_code, c_name

    return code, name


class FeasibilityService:
    """Enforces geographic domain rules and vehicle-category route eligibility."""

    def __init__(self, rules=None) -> None:
        self.rules = rules if rules is not None else VEHICLE_FEASIBILITY_RULES

    def validate_geography(
        self,
        pickup: Any = None,
        destination: Any = None,
        *,
        require_coordinates: bool = False,
    ) -> dict[str, Any]:
        """Validate coordinates and reject international journeys."""
        coords_present = False
        p_coords: tuple[float, float] | None = None
        d_coords: tuple[float, float] | None = None

        if require_coordinates:
            if not isinstance(pickup, dict) or not isinstance(destination, dict):
                raise FeasibilityError(
                    "Pickup and destination locations with valid latitude and longitude are required.",
                    code="invalid_coordinates",
                )

        if isinstance(pickup, dict):
            has_lat = pickup.get("latitude") is not None
            has_lon = pickup.get("longitude") is not None
            if require_coordinates or has_lat or has_lon:
                try:
                    p_coords = validate_coordinates(
                        pickup.get("latitude"), pickup.get("longitude"), label="pickup"
                    )
                except CoordinateValidationError as exc:
                    raise FeasibilityError(str(exc), code="invalid_coordinates") from exc
        elif pickup is not None:
            raise FeasibilityError("Pickup must be a location object.", code="invalid_coordinates")

        if isinstance(destination, dict):
            has_lat = destination.get("latitude") is not None
            has_lon = destination.get("longitude") is not None
            if require_coordinates or has_lat or has_lon:
                try:
                    d_coords = validate_coordinates(
                        destination.get("latitude"), destination.get("longitude"), label="destination"
                    )
                except CoordinateValidationError as exc:
                    raise FeasibilityError(str(exc), code="invalid_coordinates") from exc
        elif destination is not None:
            raise FeasibilityError("Destination must be a location object.", code="invalid_coordinates")

        p_code, p_name = extract_place_country(pickup)
        d_code, d_name = extract_place_country(destination)

        # 1. Authoritative mismatch from explicit or parsed country codes
        if p_code and d_code and p_code != d_code:
            raise FeasibilityError(
                f"{MSG_INTERNATIONAL_UNSUPPORTED} "
                f"(Detected pickup in {p_name or p_code} and destination in {d_name or d_code}.)",
                code="international_journey",
            )

        if p_name and d_name and not (p_code and d_code):
            if p_name.strip().lower() != d_name.strip().lower():
                raise FeasibilityError(
                    f"{MSG_INTERNATIONAL_UNSUPPORTED} "
                    f"(Detected pickup in {p_name} and destination in {d_name}.)",
                    code="international_journey",
                )

        # 2. Coordinate-level fallback when raw coordinates bypass geocoding country fields
        if p_coords is not None and d_coords is not None:
            coords_present = True
            p_lat, p_lon = p_coords
            d_lat, d_lon = d_coords

            if abs(p_lat - d_lat) < 1e-6 and abs(p_lon - d_lon) < 1e-6:
                raise FeasibilityError(
                    "Pickup and destination coordinates must be different.",
                    code="identical_coordinates",
                )

            if not (p_code and d_code):
                in_india_p = p_code == "IN" if p_code else is_within_india_bounds(p_lat, p_lon)
                in_india_d = d_code == "IN" if d_code else is_within_india_bounds(d_lat, d_lon)
                if in_india_p != in_india_d:
                    raise FeasibilityError(
                        f"{MSG_INTERNATIONAL_UNSUPPORTED} "
                        "(Origin and destination lie across domestic service boundaries.)",
                        code="international_journey",
                    )

                span_km = haversine_km(p_lat, p_lon, d_lat, d_lon)
                if span_km > MAX_UNCLASSIFIED_SPAN_KM:
                    raise FeasibilityError(
                        f"{MSG_INTERNATIONAL_UNSUPPORTED} "
                        f"(Straight-line span of {span_km:.0f} km exceeds road comparison coverage.)",
                        code="international_journey",
                    )

        return {
            "is_domestic": True,
            "coordinates_validated": coords_present,
            "pickup_country_code": p_code,
            "pickup_country": p_name,
            "destination_country_code": d_code,
            "destination_country": d_name,
        }

    @staticmethod
    def _coerce_decimal(val: Any, label: str) -> Decimal:
        if isinstance(val, bool) or val is None:
            raise FeasibilityError(f"Missing or invalid {label}.")
        try:
            dec = val if isinstance(val, Decimal) else Decimal(str(val))
        except (InvalidOperation, ValueError) as exc:
            raise FeasibilityError(f"Invalid {label}: must be numeric.") from exc
        if not dec.is_finite() or dec < Decimal("0"):
            raise FeasibilityError(f"Invalid {label}: must be a non-negative finite number.")
        return dec

    def evaluate_vehicle(
        self,
        vehicle_id: Any,
        distance_km: Any,
        duration_minutes: Any,
    ) -> dict[str, Any]:
        """Evaluate eligibility of one vehicle category for a route's distance and duration."""
        if not isinstance(vehicle_id, str) or vehicle_id.strip().lower() not in self.rules:
            raise FeasibilityError(
                f"Unknown vehicle category '{vehicle_id}'. Supported categories: {', '.join(VEHICLE_ORDER)}."
            )

        v_id = vehicle_id.strip().lower()
        profile = self.rules[v_id]
        dist = self._coerce_decimal(distance_km, "distance_km")
        dur = self._coerce_decimal(duration_minutes, "duration_minutes")

        reasons: list[str] = []
        if profile.max_distance_km is not None and dist > profile.max_distance_km:
            reasons.append(
                f"route distance {float(dist):.2f} km exceeds the configured {profile.vehicle_name} "
                f"limit of {float(profile.max_distance_km):.0f} km"
            )
        if profile.max_duration_minutes is not None and dur > profile.max_duration_minutes:
            reasons.append(
                f"estimated duration {format_duration(dur)} exceeds the configured {profile.vehicle_name} "
                f"limit of {format_duration(profile.max_duration_minutes)}"
            )

        eligible = len(reasons) == 0
        if eligible:
            if profile.max_distance_km is None and profile.max_duration_minutes is None:
                status_reason = (
                    f"{profile.vehicle_name} is eligible for valid domestic road journeys under "
                    "RideCompare's intercity estimation model (live provider dispatch availability "
                    "is not verified)."
                )
            else:
                bound_parts = []
                if profile.max_distance_km is not None:
                    bound_parts.append(f"<= {float(profile.max_distance_km):.0f} km")
                if profile.max_duration_minutes is not None:
                    bound_parts.append(f"<= {format_duration(profile.max_duration_minutes)}")
                status_reason = (
                    f"{profile.vehicle_name} is eligible under configured model bounds "
                    f"({', '.join(bound_parts)}). Live operator availability is not verified."
                )
        else:
            status_reason = (
                f"{MSG_VEHICLE_INELIGIBLE_PREFIX} {profile.vehicle_name} is ineligible because "
                + " and ".join(reasons)
                + "."
            )

        return {
            "vehicle": profile.vehicle_id,
            "vehicle_name": profile.vehicle_name,
            "eligible": eligible,
            "reason": status_reason,
            "max_distance_km": (
                float(profile.max_distance_km) if profile.max_distance_km is not None else None
            ),
            "max_duration_minutes": (
                float(profile.max_duration_minutes)
                if profile.max_duration_minutes is not None
                else None
            ),
            "supports_long_distance_domestic": profile.supports_long_distance_domestic,
            "service_scope": profile.service_scope,
            "limitation_note": profile.limitation_note,
            "availability_verified": False,
        }

    def evaluate_all_vehicles(
        self,
        distance_km: Any,
        duration_minutes: Any,
    ) -> dict[str, Any]:
        """Evaluate all configured vehicle categories for a route's distance and duration."""
        by_vehicle: dict[str, dict[str, Any]] = {}
        eligible_vehicles: list[str] = []
        ineligible_vehicles: list[str] = []

        for v_id in VEHICLE_ORDER:
            status = self.evaluate_vehicle(v_id, distance_km, duration_minutes)
            by_vehicle[v_id] = status
            if status["eligible"]:
                eligible_vehicles.append(v_id)
            else:
                ineligible_vehicles.append(v_id)

        return {
            "by_vehicle": by_vehicle,
            "eligible_vehicles": eligible_vehicles,
            "ineligible_vehicles": ineligible_vehicles,
            "any_eligible": len(eligible_vehicles) > 0,
            "availability_note": (
                "Eligibility checks enforce configured distance/duration model boundaries only. "
                "Real-time Uber, Ola, and Rapido dispatch availability is not verified."
            ),
        }

    def require_vehicle_eligible(
        self,
        vehicle_id: Any,
        distance_km: Any,
        duration_minutes: Any,
    ) -> dict[str, Any]:
        """Validate that the requested vehicle is eligible, raising FeasibilityError otherwise."""
        status = self.evaluate_vehicle(vehicle_id, distance_km, duration_minutes)
        if not status["eligible"]:
            raise FeasibilityError(status["reason"], code="vehicle_ineligible")
        return status

    def evaluate_route_candidates(
        self,
        routes: list[dict[str, Any]],
        vehicle_id: Any,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Partition route candidates into eligible and ineligible lists for `vehicle_id`."""
        eligible_routes: list[dict[str, Any]] = []
        rejected_routes: list[dict[str, Any]] = []

        for route in routes:
            status = self.evaluate_vehicle(
                vehicle_id,
                route.get("distance_km"),
                route.get("duration_minutes"),
            )
            if status["eligible"]:
                eligible_routes.append(route)
            else:
                rejected_routes.append(
                    {
                        "route_index": route.get("route_index"),
                        "route_name": route.get("route_name") or route.get("summary") or "Route",
                        "distance_km": route.get("distance_km"),
                        "duration_minutes": route.get("duration_minutes"),
                        "reason": status["reason"],
                    }
                )

        if not eligible_routes:
            first_reason = (
                rejected_routes[0]["reason"]
                if rejected_routes
                else f"{MSG_VEHICLE_INELIGIBLE_PREFIX}"
            )
            raise FeasibilityError(first_reason, code="vehicle_ineligible")

        return eligible_routes, rejected_routes

    def get_public_rules(self) -> dict[str, Any]:
        """Return safe public metadata describing configured feasibility rules."""
        return {
            "domestic_country_code": "IN",
            "domestic_country_name": "India",
            "international_supported": False,
            "vehicles": {
                v_id: self.rules[v_id].to_public_dict()
                for v_id in VEHICLE_ORDER
                if v_id in self.rules
            },
        }
