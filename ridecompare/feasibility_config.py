"""Centralized geographic boundary and vehicle-eligibility rules for RideCompare.

IMPORTANT:
These rules represent transparent, configurable model eligibility boundaries
for point-to-point urban and regional intercity road comparisons (NOT claims of
real-time Uber, Ola, or Rapido fleet dispatch availability).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

# Standardized user-facing rejection messages
MSG_INTERNATIONAL_UNSUPPORTED = (
    "International journeys are not supported by the current road-based comparison system."
)
MSG_NO_ROAD_ROUTE = "No valid road route could be found."
MSG_VEHICLE_INELIGIBLE_PREFIX = "This vehicle category is not eligible for the selected journey."
MSG_FEASIBILITY_UNESTABLISHED = (
    "Journey feasibility could not be established from the supplied location details."
)

# India mainland and island territory envelope used as fallback when raw coordinates
# are submitted without geocoding country metadata.
INDIA_MIN_LAT = 6.4
INDIA_MAX_LAT = 37.2
INDIA_MIN_LON = 68.0
INDIA_MAX_LON = 97.5

# Maximum straight-line distance permitted when no explicit country metadata exists
MAX_UNCLASSIFIED_SPAN_KM = 3500.0


@dataclass(frozen=True)
class VehicleFeasibilityProfile:
    """Configurable distance/duration eligibility envelope for one vehicle category."""

    vehicle_id: str
    vehicle_name: str
    max_distance_km: Decimal | None
    max_duration_minutes: Decimal | None
    supports_long_distance_domestic: bool
    service_scope: str
    limitation_note: str

    def to_public_dict(self) -> dict[str, object]:
        return {
            "vehicle": self.vehicle_id,
            "vehicle_name": self.vehicle_name,
            "max_distance_km": (
                float(self.max_distance_km) if self.max_distance_km is not None else None
            ),
            "max_duration_minutes": (
                float(self.max_duration_minutes) if self.max_duration_minutes is not None else None
            ),
            "supports_long_distance_domestic": self.supports_long_distance_domestic,
            "service_scope": self.service_scope,
            "limitation_note": self.limitation_note,
        }


VEHICLE_FEASIBILITY_RULES: dict[str, VehicleFeasibilityProfile] = {
    "bike": VehicleFeasibilityProfile(
        vehicle_id="bike",
        vehicle_name="Bike",
        max_distance_km=Decimal("50.0"),
        max_duration_minutes=Decimal("180.0"),
        supports_long_distance_domestic=False,
        service_scope="Intra-city and suburban two-wheeler trips",
        limitation_note=(
            "Model restricts two-wheeler bike rides to urban/suburban trips up to 50.0 km "
            "(3 hr). Expressways and intercity highway trips are excluded, and live operator "
            "availability is not verified."
        ),
    ),
    "auto": VehicleFeasibilityProfile(
        vehicle_id="auto",
        vehicle_name="Auto",
        max_distance_km=Decimal("75.0"),
        max_duration_minutes=Decimal("240.0"),
        supports_long_distance_domestic=False,
        service_scope="City and regional permit-zone three-wheeler trips",
        limitation_note=(
            "Model restricts three-wheeler auto rides to urban and regional permit zones up "
            "to 75.0 km (4 hr). Multi-district highway routes are excluded, and live permit "
            "or driver availability is not verified."
        ),
    ),
    "cab": VehicleFeasibilityProfile(
        vehicle_id="cab",
        vehicle_name="Cab",
        max_distance_km=None,
        max_duration_minutes=None,
        supports_long_distance_domestic=True,
        service_scope="Domestic city, regional, and long-distance intercity road corridors",
        limitation_note=(
            "Model permits Cab fare estimation on any valid domestic drivable road route "
            "(including long-distance intercity/outstation corridors such as Delhi–Lucknow, "
            "Delhi–Patna, and Delhi–Mumbai). Results remain configurable mathematical estimates "
            "and do not guarantee live Uber, Ola, or Rapido fleet availability."
        ),
    ),
}
