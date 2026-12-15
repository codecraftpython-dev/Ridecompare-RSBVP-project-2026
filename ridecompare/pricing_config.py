"""Centralized illustrative mathematical pricing configuration for RideCompare.

IMPORTANT DISCLAIMER:
All coefficients defined here are illustrative mathematical model assumptions
expressed in INR for academic/exhibition modelling. They are NOT official
provider tariffs or live commercial quotations from Uber, Ola, or Rapido.

Calibration Guidance:
To calibrate these coefficients later using legitimate public information and
collected research data:
1. Gather publicly published municipal fare notifications (e.g., state transport
   authority auto/taxi meter slabs) and transparent public rate cards.
2. Record distance (km), travel duration (minutes), and observed baseline fares
   across controlled trips in RideCompare's Research Lab (Milestone 9).
3. Fit or adjust `base_fare`, `per_km_rate`, `per_minute_rate`, `minimum_fare`,
   and `additional_fixed_charges` per `(provider_id, vehicle_id)` entry below
   using least-squares or median residual analysis while keeping model
   assumptions clearly documented.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

CURRENCY_CODE = "INR"
CURRENCY_SYMBOL = "₹"

MIN_DEMAND_MULTIPLIER = Decimal("1.0")
MAX_DEMAND_MULTIPLIER = Decimal("2.0")
DEFAULT_DEMAND_MULTIPLIER = Decimal("1.0")

# Centralized multi-factor recommendation weights (lower weighted score is better).
# Configured weights: Price (50%), Travel Time (30%), Convenience/Availability (20%).
# While verified live provider availability data is unavailable, availability ('C')
# is excluded and active weights are renormalized over (0.50 + 0.30 = 0.80):
#   Price active weight = 0.50 / 0.80 = 0.625 (62.5%)
#   Travel time active weight = 0.30 / 0.80 = 0.375 (37.5%)
RECOMMENDATION_WEIGHTS: dict[str, Decimal] = {
    "price": Decimal("0.50"),
    "duration": Decimal("0.30"),
    "availability": Decimal("0.20"),
}

ESTIMATION_DISCLAIMER = (
    "All fares are mathematical estimates based on configurable model assumptions. "
    "Actual provider fares may differ."
)


@dataclass(frozen=True)
class FareTariffProfile:
    """Immutable mathematical pricing parameters for one provider-vehicle model."""

    provider_id: str
    provider_name: str
    provider_model_label: str
    vehicle_id: str
    vehicle_name: str
    base_fare: Decimal
    per_km_rate: Decimal
    per_minute_rate: Decimal
    minimum_fare: Decimal
    additional_fixed_charges: Decimal = Decimal("0.00")


PROVIDER_ORDER: tuple[str, ...] = ("uber", "ola", "rapido")
VEHICLE_ORDER: tuple[str, ...] = ("bike", "auto", "cab")

PROVIDER_METADATA: dict[str, tuple[str, str]] = {
    "uber": ("Uber", "Uber-inspired Pricing Model"),
    "ola": ("Ola", "Ola-inspired Pricing Model"),
    "rapido": ("Rapido", "Rapido-inspired Pricing Model"),
}

VEHICLE_METADATA: dict[str, str] = {
    "bike": "Bike",
    "auto": "Auto",
    "cab": "Cab",
}

# Initial illustrative mathematical coefficients (INR)
_RAW_TARIFF_TABLE: dict[tuple[str, str], tuple[str, str, str, str, str]] = {
    # (provider, vehicle): (base, per_km, per_min, minimum, additional_fixed)
    ("uber", "bike"): ("15.00", "5.00", "1.00", "25.00", "0.00"),
    ("uber", "auto"): ("25.00", "9.00", "1.50", "35.00", "0.00"),
    ("uber", "cab"): ("50.00", "12.00", "2.00", "75.00", "0.00"),
    ("ola", "bike"): ("12.00", "5.50", "0.90", "25.00", "0.00"),
    ("ola", "auto"): ("20.00", "9.50", "1.40", "35.00", "0.00"),
    ("ola", "cab"): ("45.00", "12.50", "1.80", "75.00", "0.00"),
    ("rapido", "bike"): ("10.00", "5.00", "0.80", "20.00", "0.00"),
    ("rapido", "auto"): ("18.00", "9.00", "1.30", "30.00", "0.00"),
    ("rapido", "cab"): ("40.00", "11.50", "1.80", "70.00", "0.00"),
}

PRICING_MODELS: dict[tuple[str, str], FareTariffProfile] = {
    (provider_id, vehicle_id): FareTariffProfile(
        provider_id=provider_id,
        provider_name=PROVIDER_METADATA[provider_id][0],
        provider_model_label=PROVIDER_METADATA[provider_id][1],
        vehicle_id=vehicle_id,
        vehicle_name=VEHICLE_METADATA[vehicle_id],
        base_fare=Decimal(base),
        per_km_rate=Decimal(per_km),
        per_minute_rate=Decimal(per_min),
        minimum_fare=Decimal(minimum),
        additional_fixed_charges=Decimal(fixed),
    )
    for (provider_id, vehicle_id), (base, per_km, per_min, minimum, fixed) in _RAW_TARIFF_TABLE.items()
}
