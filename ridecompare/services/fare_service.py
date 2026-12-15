"""Mathematical fare calculation engine for RideCompare."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from ridecompare.pricing_config import (
    CURRENCY_CODE,
    CURRENCY_SYMBOL,
    DEFAULT_DEMAND_MULTIPLIER,
    ESTIMATION_DISCLAIMER,
    FareTariffProfile,
    MAX_DEMAND_MULTIPLIER,
    MIN_DEMAND_MULTIPLIER,
    PRICING_MODELS,
    PROVIDER_ORDER,
    VEHICLE_ORDER,
)

_PAISA = Decimal("0.01")


class FareValidationError(ValueError):
    """Raised when fare calculation inputs fail validation."""


def _round_currency(amount: Decimal) -> Decimal:
    """Round a Decimal monetary value to two decimal places using ROUND_HALF_UP."""
    return amount.quantize(_PAISA, rounding=ROUND_HALF_UP)


def _parse_decimal(value: Any, label: str) -> Decimal:
    """Parse a finite numeric value into Decimal, rejecting booleans and invalid strings."""
    if isinstance(value, bool):
        raise FareValidationError(f"Invalid {label}: boolean values are not allowed.")
    if value is None:
        raise FareValidationError(f"Missing required parameter '{label}'.")

    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        dec = Decimal(str(value))
    elif isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise FareValidationError(f"Missing required parameter '{label}'.")
        try:
            dec = Decimal(cleaned)
        except InvalidOperation as exc:
            raise FareValidationError(f"Invalid {label}: must be a finite number.") from exc
    else:
        raise FareValidationError(f"Invalid {label}: must be a finite number.")

    if not dec.is_finite():
        raise FareValidationError(f"Invalid {label}: must be a finite number.")
    return dec


class FareService:
    """Calculates transparent, component-wise estimated fares using Decimal precision."""

    def __init__(
        self,
        pricing_models: dict[tuple[str, str], FareTariffProfile] | None = None,
    ) -> None:
        self._pricing_models = pricing_models if pricing_models is not None else PRICING_MODELS

    def validate_provider(self, provider: Any) -> str:
        """Validate and normalize provider identifier."""
        if not isinstance(provider, str) or not provider.strip():
            raise FareValidationError("Provider must be a non-empty string ('uber', 'ola', or 'rapido').")
        normalized = provider.strip().lower()
        if normalized not in PROVIDER_ORDER:
            raise FareValidationError(
                f"Unknown provider '{provider}'. Supported providers: {', '.join(PROVIDER_ORDER)}."
            )
        return normalized

    def validate_vehicle(self, vehicle: Any) -> str:
        """Validate and normalize vehicle category identifier."""
        if not isinstance(vehicle, str) or not vehicle.strip():
            raise FareValidationError("Vehicle category must be a non-empty string ('bike', 'auto', or 'cab').")
        normalized = vehicle.strip().lower()
        if normalized not in VEHICLE_ORDER:
            raise FareValidationError(
                f"Unknown vehicle category '{vehicle}'. Supported categories: {', '.join(VEHICLE_ORDER)}."
            )
        return normalized

    def validate_distance_km(self, distance_km: Any) -> Decimal:
        """Validate non-negative finite journey distance in kilometres."""
        dec = _parse_decimal(distance_km, "distance_km")
        if dec < Decimal("0"):
            raise FareValidationError("Invalid distance_km: distance cannot be negative.")
        return dec

    def validate_duration_minutes(self, duration_minutes: Any) -> Decimal:
        """Validate non-negative finite journey duration in minutes."""
        dec = _parse_decimal(duration_minutes, "duration_minutes")
        if dec < Decimal("0"):
            raise FareValidationError("Invalid duration_minutes: duration cannot be negative.")
        return dec

    def validate_demand_multiplier(self, demand_multiplier: Any = None) -> Decimal:
        """Validate optional demand multiplier within [1.0, 2.0]."""
        if demand_multiplier is None or (isinstance(demand_multiplier, str) and not demand_multiplier.strip()):
            return DEFAULT_DEMAND_MULTIPLIER
        dec = _parse_decimal(demand_multiplier, "demand_multiplier")
        if dec < MIN_DEMAND_MULTIPLIER or dec > MAX_DEMAND_MULTIPLIER:
            raise FareValidationError(
                f"Invalid demand_multiplier {dec}: must be between {MIN_DEMAND_MULTIPLIER} and {MAX_DEMAND_MULTIPLIER}."
            )
        return dec

    def get_tariff(self, provider: Any, vehicle: Any) -> FareTariffProfile:
        """Look up centralized tariff profile for a validated provider and vehicle."""
        p_id = self.validate_provider(provider)
        v_id = self.validate_vehicle(vehicle)
        profile = self._pricing_models.get((p_id, v_id))
        if profile is None:
            raise FareValidationError(f"No pricing configuration found for provider '{p_id}' and vehicle '{v_id}'.")
        return profile

    def calculate_fare(
        self,
        provider: Any,
        vehicle: Any,
        distance_km: Any,
        duration_minutes: Any,
        demand_multiplier: Any = None,
    ) -> dict[str, Any]:
        """Calculate a single provider-vehicle estimated fare with complete component breakdown."""
        tariff = self.get_tariff(provider, vehicle)
        dist = self.validate_distance_km(distance_km)
        dur = self.validate_duration_minutes(duration_minutes)
        demand = self.validate_demand_multiplier(demand_multiplier)

        return self._compute_from_validated(tariff, dist, dur, demand)

    def calculate_all_combinations(
        self,
        distance_km: Any,
        duration_minutes: Any,
        demand_multiplier: Any = None,
        selected_vehicle: Any = None,
    ) -> dict[str, Any]:
        """Calculate estimated fares across all nine provider-category combinations."""
        dist = self.validate_distance_km(distance_km)
        dur = self.validate_duration_minutes(duration_minutes)
        demand = self.validate_demand_multiplier(demand_multiplier)
        validated_vehicle = self.validate_vehicle(selected_vehicle) if selected_vehicle is not None else None

        estimates: list[dict[str, Any]] = []
        by_vehicle: dict[str, list[dict[str, Any]]] = {v: [] for v in VEHICLE_ORDER}
        by_provider: dict[str, list[dict[str, Any]]] = {p: [] for p in PROVIDER_ORDER}

        for vehicle_id in VEHICLE_ORDER:
            for provider_id in PROVIDER_ORDER:
                tariff = self.get_tariff(provider_id, vehicle_id)
                result = self._compute_from_validated(tariff, dist, dur, demand)
                estimates.append(result)
                by_vehicle[vehicle_id].append(result)
                by_provider[provider_id].append(result)

        return {
            "currency": CURRENCY_CODE,
            "currency_symbol": CURRENCY_SYMBOL,
            "disclaimer": ESTIMATION_DISCLAIMER,
            "is_estimate": True,
            "selected_vehicle": validated_vehicle,
            "distance_km": float(dist.quantize(_PAISA, rounding=ROUND_HALF_UP)),
            "duration_minutes": float(dur.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
            "demand_multiplier": float(demand.quantize(_PAISA, rounding=ROUND_HALF_UP)),
            "combinations_count": len(estimates),
            "results": estimates,
            "by_vehicle": by_vehicle,
            "by_provider": by_provider,
        }

    def _compute_from_validated(
        self,
        tariff: FareTariffProfile,
        dist: Decimal,
        dur: Decimal,
        demand: Decimal,
    ) -> dict[str, Any]:
        """Apply the transparent mathematical fare formula to validated Decimal inputs."""
        base_fare = _round_currency(tariff.base_fare)
        distance_charge = _round_currency(dist * tariff.per_km_rate)
        time_charge = _round_currency(dur * tariff.per_minute_rate)
        raw_fare = _round_currency(base_fare + distance_charge + time_charge)

        minimum_fare = _round_currency(tariff.minimum_fare)
        fare_before_demand = max(raw_fare, minimum_fare)
        minimum_fare_applied = raw_fare < minimum_fare
        minimum_fare_adjustment = _round_currency(fare_before_demand - raw_fare)

        fare_after_demand = _round_currency(fare_before_demand * demand)
        demand_adjustment = _round_currency(fare_after_demand - fare_before_demand)

        additional_fixed_charges = _round_currency(tariff.additional_fixed_charges)
        final_fare = max(Decimal("0.00"), _round_currency(fare_after_demand + additional_fixed_charges))

        return {
            "provider": tariff.provider_id,
            "provider_name": tariff.provider_name,
            "provider_model_label": tariff.provider_model_label,
            "vehicle": tariff.vehicle_id,
            "vehicle_name": tariff.vehicle_name,
            "currency": CURRENCY_CODE,
            "currency_symbol": CURRENCY_SYMBOL,
            "is_estimate": True,
            "coefficients": {
                "base_fare": float(base_fare),
                "per_km_rate": float(_round_currency(tariff.per_km_rate)),
                "per_minute_rate": float(_round_currency(tariff.per_minute_rate)),
                "minimum_fare": float(minimum_fare),
                "additional_fixed_charges": float(additional_fixed_charges),
            },
            "breakdown": {
                "base_fare": float(base_fare),
                "distance_charge": float(distance_charge),
                "time_charge": float(time_charge),
                "raw_fare": float(raw_fare),
                "minimum_fare": float(minimum_fare),
                "minimum_fare_applied": minimum_fare_applied,
                "minimum_fare_adjustment": float(minimum_fare_adjustment),
                "fare_before_demand": float(fare_before_demand),
                "demand_multiplier": float(demand.quantize(_PAISA, rounding=ROUND_HALF_UP)),
                "demand_adjustment": float(demand_adjustment),
                "fare_after_demand": float(fare_after_demand),
                "additional_fixed_charges": float(additional_fixed_charges),
                "final_fare": float(final_fare),
            },
            "estimated_fare": float(final_fare),
        }
