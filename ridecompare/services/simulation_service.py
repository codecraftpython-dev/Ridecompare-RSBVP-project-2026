"""Dynamic transportation scenario simulation service for RideCompare."""

from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from ridecompare.pricing_config import ESTIMATION_DISCLAIMER, PROVIDER_ORDER
from ridecompare.services.fare_service import FareService, FareValidationError
from ridecompare.services.recommendation_service import (
    RecommendationService,
    RecommendationValidationError,
)
from ridecompare.simulation_config import (
    DEFAULT_TRAFFIC_CONDITION,
    DEFAULT_WEATHER_CONDITION,
    SIMULATION_DISCLAIMER,
    ScenarioConditionProfile,
    TRAFFIC_CONDITIONS,
    TRAFFIC_ORDER,
    WEATHER_CONDITIONS,
    WEATHER_ORDER,
)
from ridecompare.utils.duration_formatter import format_duration, format_duration_delta

_TENTH = Decimal("0.1")
_PAISA = Decimal("0.01")
_HUNDRED = Decimal("100")


class SimulationValidationError(ValueError):
    """Raised when scenario simulation inputs fail validation."""


def _q1(value: Decimal) -> Decimal:
    return value.quantize(_TENTH, rounding=ROUND_HALF_UP)


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_PAISA, rounding=ROUND_HALF_UP)


class SimulationService:
    """Models traffic, weather, and demand scenarios on top of Google route baselines."""

    def __init__(
        self,
        fare_service: FareService | None = None,
        recommendation_service: RecommendationService | None = None,
        traffic_conditions: dict[str, ScenarioConditionProfile] | None = None,
        weather_conditions: dict[str, ScenarioConditionProfile] | None = None,
    ) -> None:
        self.fare_service = fare_service or FareService()
        self.recommendation_service = recommendation_service or RecommendationService(
            fare_service=self.fare_service
        )
        self._traffic_conditions = (
            traffic_conditions if traffic_conditions is not None else TRAFFIC_CONDITIONS
        )
        self._weather_conditions = (
            weather_conditions if weather_conditions is not None else WEATHER_CONDITIONS
        )

    def validate_traffic_condition(self, traffic: Any = None) -> ScenarioConditionProfile:
        """Validate traffic condition identifier and return its multiplier profile."""
        if traffic is None:
            return self._traffic_conditions[DEFAULT_TRAFFIC_CONDITION]
        if not isinstance(traffic, str) or not traffic.strip():
            raise SimulationValidationError(
                f"Invalid traffic condition. Supported values: {', '.join(TRAFFIC_ORDER)}."
            )
        key = traffic.strip().lower()
        profile = self._traffic_conditions.get(key)
        if profile is None:
            raise SimulationValidationError(
                f"Unknown traffic condition '{traffic}'. Supported values: {', '.join(TRAFFIC_ORDER)}."
            )
        return profile

    def validate_weather_condition(self, weather: Any = None) -> ScenarioConditionProfile:
        """Validate weather condition identifier and return its multiplier profile."""
        if weather is None:
            return self._weather_conditions[DEFAULT_WEATHER_CONDITION]
        if not isinstance(weather, str) or not weather.strip():
            raise SimulationValidationError(
                f"Invalid weather condition. Supported values: {', '.join(WEATHER_ORDER)}."
            )
        key = weather.strip().lower()
        profile = self._weather_conditions.get(key)
        if profile is None:
            raise SimulationValidationError(
                f"Unknown weather condition '{weather}'. Supported values: {', '.join(WEATHER_ORDER)}."
            )
        return profile

    def _validate_routes(self, routes: Any) -> list[dict[str, Any]]:
        if not isinstance(routes, list) or not routes:
            raise SimulationValidationError("Parameter 'routes' must be a non-empty list of route objects.")

        normalized_routes: list[dict[str, Any]] = []
        seen_indices: set[int] = set()

        for idx, route in enumerate(routes):
            if not isinstance(route, dict):
                raise SimulationValidationError(f"Route at index {idx} must be a JSON object.")

            try:
                dist_dec = self.fare_service.validate_distance_km(route.get("distance_km"))
                dur_dec = self.fare_service.validate_duration_minutes(route.get("duration_minutes"))
            except FareValidationError as exc:
                raise SimulationValidationError(f"Invalid route at index {idx}: {exc}") from exc

            raw_index = route.get("route_index", idx)
            if isinstance(raw_index, bool) or not isinstance(raw_index, int) or raw_index < 0:
                raise SimulationValidationError(
                    f"Invalid route_index at index {idx}: must be a non-negative integer."
                )
            if raw_index in seen_indices:
                raise SimulationValidationError(f"Duplicate route_index {raw_index} in routes.")
            seen_indices.add(raw_index)

            route_label = "Primary Route" if raw_index == 0 else f"Alternative {raw_index}"
            raw_name = str(route.get("route_name") or route.get("summary") or "").strip()
            route_name = raw_name or route_label

            entry: dict[str, Any] = {
                "route_index": raw_index,
                "route_label": route_label,
                "route_name": route_name,
                "distance_km": float(_q2(dist_dec)),
                "duration_minutes": float(_q1(dur_dec)),
                "_distance_dec": dist_dec,
                "_duration_dec": dur_dec,
            }
            if "geometry" in route:
                entry["geometry"] = deepcopy(route["geometry"])
            if "route_coordinates" in route:
                entry["route_coordinates"] = deepcopy(route["route_coordinates"])

            normalized_routes.append(entry)

        return normalized_routes

    def get_simulation_config_metadata(self) -> dict[str, Any]:
        """Return centralized traffic and weather assumptions for transparency."""
        return {
            "traffic_conditions": [
                {
                    "id": self._traffic_conditions[k].condition_id,
                    "label": self._traffic_conditions[k].label,
                    "multiplier": float(_q2(self._traffic_conditions[k].multiplier)),
                    "description": self._traffic_conditions[k].description,
                }
                for k in TRAFFIC_ORDER
                if k in self._traffic_conditions
            ],
            "weather_conditions": [
                {
                    "id": self._weather_conditions[k].condition_id,
                    "label": self._weather_conditions[k].label,
                    "multiplier": float(_q2(self._weather_conditions[k].multiplier)),
                    "description": self._weather_conditions[k].description,
                }
                for k in WEATHER_ORDER
                if k in self._weather_conditions
            ],
            "duration_formula": "Simulated Duration = Baseline Duration × Traffic Multiplier × Weather Multiplier",
            "disclaimer": SIMULATION_DISCLAIMER,
        }

    def _build_fare_bundle(
        self,
        routes: list[dict[str, Any]],
        duration_key: str,
        vehicle_id: str,
        demand_dec: Decimal,
        active_route_index: int,
    ) -> dict[str, Any]:
        selected_vehicle_entries: list[dict[str, Any]] = []
        active_route_entries: list[dict[str, Any]] = []
        all_combinations_by_route: list[dict[str, Any]] = []

        for route in routes:
            dur_val = route[duration_key]
            all_combos = self.fare_service.calculate_all_combinations(
                distance_km=route["_distance_dec"],
                duration_minutes=dur_val,
                demand_multiplier=demand_dec,
                selected_vehicle=vehicle_id,
            )
            all_combinations_by_route.append(
                {
                    "route_index": route["route_index"],
                    "route_label": route["route_label"],
                    "route_name": route["route_name"],
                    "distance_km": route["distance_km"],
                    "duration_minutes": float(_q1(dur_val)),
                    "combinations_count": all_combos["combinations_count"],
                    "results": all_combos["results"],
                }
            )

            for provider_id in PROVIDER_ORDER:
                fare_entry = self.fare_service.calculate_fare(
                    provider=provider_id,
                    vehicle=vehicle_id,
                    distance_km=route["_distance_dec"],
                    duration_minutes=dur_val,
                    demand_multiplier=demand_dec,
                )
                enriched = {
                    **fare_entry,
                    "route_index": route["route_index"],
                    "route_label": route["route_label"],
                    "route_name": route["route_name"],
                    "distance_km": route["distance_km"],
                    "duration_minutes": float(_q1(dur_val)),
                }
                selected_vehicle_entries.append(enriched)
                if route["route_index"] == active_route_index:
                    active_route_entries.append(enriched)

        return {
            "active_route": active_route_entries,
            "for_selected_vehicle": selected_vehicle_entries,
            "all_combinations_by_route": all_combinations_by_route,
        }

    @staticmethod
    def _public_route_snapshot(route: dict[str, Any], simulated: bool = False) -> dict[str, Any]:
        snap: dict[str, Any] = {
            "route_index": route["route_index"],
            "route_label": route["route_label"],
            "route_name": route["route_name"],
            "distance_km": route["distance_km"],
            "duration_minutes": (
                route["simulated_duration_minutes"] if simulated else route["duration_minutes"]
            ),
        }
        if simulated:
            snap["baseline_duration_minutes"] = route["duration_minutes"]
            snap["additional_delay_minutes"] = route["additional_delay_minutes"]
            snap["delay_percentage"] = route["delay_percentage"]
        if "geometry" in route:
            snap["geometry"] = route["geometry"]
        if "route_coordinates" in route:
            snap["route_coordinates"] = route["route_coordinates"]
        return snap

    def simulate(
        self,
        routes: Any,
        vehicle: Any,
        traffic: Any = None,
        weather: Any = None,
        demand_multiplier: Any = None,
        selected_route_index: Any = None,
    ) -> dict[str, Any]:
        """Run a baseline-vs-simulated scenario across all routes and providers."""
        try:
            validated_vehicle = self.fare_service.validate_vehicle(vehicle)
            validated_demand = self.fare_service.validate_demand_multiplier(demand_multiplier)
        except FareValidationError as exc:
            raise SimulationValidationError(str(exc)) from exc

        traffic_profile = self.validate_traffic_condition(traffic)
        weather_profile = self.validate_weather_condition(weather)
        normalized_routes = self._validate_routes(routes)

        valid_indices = {r["route_index"]: r for r in normalized_routes}
        if selected_route_index is None:
            active_idx = normalized_routes[0]["route_index"]
        elif isinstance(selected_route_index, bool) or not isinstance(selected_route_index, int):
            raise SimulationValidationError("Parameter 'selected_route_index' must be an integer.")
        elif selected_route_index not in valid_indices:
            raise SimulationValidationError(
                f"Selected route_index {selected_route_index} is not present in routes."
            )
        else:
            active_idx = selected_route_index

        combined_duration_multiplier = traffic_profile.multiplier * weather_profile.multiplier

        for route in normalized_routes:
            base_dur = route["_duration_dec"]
            sim_dur = _q1(base_dur * combined_duration_multiplier)
            add_delay = _q1(sim_dur - base_dur)
            if base_dur <= Decimal("0"):
                delay_pct = Decimal("0.0")
            else:
                delay_pct = _q1((add_delay / base_dur) * _HUNDRED)

            route["_sim_duration_dec"] = sim_dur
            route["simulated_duration_minutes"] = float(sim_dur)
            route["additional_delay_minutes"] = float(add_delay)
            route["delay_percentage"] = float(delay_pct)

        baseline_demand = Decimal("1.0")
        baseline_fares = self._build_fare_bundle(
            normalized_routes,
            duration_key="_duration_dec",
            vehicle_id=validated_vehicle,
            demand_dec=baseline_demand,
            active_route_index=active_idx,
        )
        simulated_fares = self._build_fare_bundle(
            normalized_routes,
            duration_key="_sim_duration_dec",
            vehicle_id=validated_vehicle,
            demand_dec=validated_demand,
            active_route_index=active_idx,
        )

        baseline_rec_routes = [
            {
                "route_index": r["route_index"],
                "route_name": r["route_name"],
                "distance_km": r["_distance_dec"],
                "duration_minutes": r["_duration_dec"],
            }
            for r in normalized_routes
        ]
        simulated_rec_routes = [
            {
                "route_index": r["route_index"],
                "route_name": r["route_name"],
                "distance_km": r["_distance_dec"],
                "duration_minutes": r["_sim_duration_dec"],
            }
            for r in normalized_routes
        ]

        try:
            baseline_recommendations = self.recommendation_service.recommend(
                routes=baseline_rec_routes,
                vehicle=validated_vehicle,
                demand_multiplier=baseline_demand,
            )
            simulated_recommendations = self.recommendation_service.recommend(
                routes=simulated_rec_routes,
                vehicle=validated_vehicle,
                demand_multiplier=validated_demand,
            )
        except RecommendationValidationError as exc:
            raise SimulationValidationError(str(exc)) from exc

        active_route = valid_indices[active_idx]
        baseline_active_snap = self._public_route_snapshot(active_route, simulated=False)
        simulated_active_snap = self._public_route_snapshot(active_route, simulated=True)

        fare_deltas: list[dict[str, Any]] = []
        for base_item, sim_item in zip(
            baseline_fares["active_route"], simulated_fares["active_route"]
        ):
            b_fare = Decimal(str(base_item["estimated_fare"]))
            s_fare = Decimal(str(sim_item["estimated_fare"]))
            diff = _q2(s_fare - b_fare)
            pct_change = (
                Decimal("0.0") if b_fare <= Decimal("0") else _q1((diff / b_fare) * _HUNDRED)
            )
            fare_deltas.append(
                {
                    "provider": base_item["provider"],
                    "provider_name": base_item["provider_name"],
                    "provider_model_label": base_item["provider_model_label"],
                    "vehicle": validated_vehicle,
                    "vehicle_name": base_item["vehicle_name"],
                    "baseline_fare": float(b_fare),
                    "simulated_fare": float(s_fare),
                    "fare_difference": float(diff),
                    "fare_change_percentage": float(pct_change),
                }
            )

        min_delta = min(d["fare_difference"] for d in fare_deltas)
        max_delta = max(d["fare_difference"] for d in fare_deltas)
        is_baseline = (
            traffic_profile.condition_id == DEFAULT_TRAFFIC_CONDITION
            and weather_profile.condition_id == DEFAULT_WEATHER_CONDITION
            and validated_demand == baseline_demand
        )

        if is_baseline:
            impact_summary = (
                f"Baseline conditions active (Normal traffic, Clear weather, 1.0x demand) on "
                f"{active_route['route_name']}: {format_duration(active_route['duration_minutes'])} estimated travel time."
            )
        else:
            delta_range = (
                f"₹{min_delta:.2f}"
                if min_delta == max_delta
                else f"₹{min_delta:.2f}–₹{max_delta:.2f}"
            )
            impact_summary = (
                f"{traffic_profile.label} traffic ({float(traffic_profile.multiplier):.2f}x) and "
                f"{weather_profile.label} weather ({float(weather_profile.multiplier):.2f}x) change "
                f"simulated duration on {active_route['route_name']} from "
                f"{format_duration(active_route['duration_minutes'])} to {format_duration(active_route['simulated_duration_minutes'])} "
                f"({format_duration_delta(active_route['additional_delay_minutes'])}, +{active_route['delay_percentage']:.1f}%). "
                f"With {float(_q2(validated_demand)):.1f}x demand, estimated {base_item['vehicle_name']} "
                f"fares change by +{delta_range} across providers."
            )

        return {
            "simulation_config": self.get_simulation_config_metadata(),
            "scenario": {
                "traffic": traffic_profile.condition_id,
                "traffic_label": traffic_profile.label,
                "weather": weather_profile.condition_id,
                "weather_label": weather_profile.label,
                "demand_multiplier": float(_q2(validated_demand)),
                "selected_vehicle": validated_vehicle,
                "selected_route_index": active_idx,
                "is_baseline": is_baseline,
            },
            "multipliers": {
                "traffic_multiplier": float(_q2(traffic_profile.multiplier)),
                "weather_multiplier": float(_q2(weather_profile.multiplier)),
                "combined_duration_multiplier": float(
                    combined_duration_multiplier.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                ),
                "demand_multiplier": float(_q2(validated_demand)),
            },
            "additional_delay": active_route["additional_delay_minutes"],
            "additional_delay_minutes": active_route["additional_delay_minutes"],
            "delay_percentage": active_route["delay_percentage"],
            "baseline_journey": {
                "active_route": baseline_active_snap,
                "routes": [self._public_route_snapshot(r, simulated=False) for r in normalized_routes],
            },
            "simulated_journey": {
                "active_route": simulated_active_snap,
                "routes": [self._public_route_snapshot(r, simulated=True) for r in normalized_routes],
            },
            "baseline_fare_results": baseline_fares,
            "simulated_fare_results": simulated_fares,
            "baseline_recommendations": baseline_recommendations,
            "simulated_recommendations": simulated_recommendations,
            "comparison_summary": {
                "active_route_name": active_route["route_name"],
                "baseline_duration_minutes": active_route["duration_minutes"],
                "simulated_duration_minutes": active_route["simulated_duration_minutes"],
                "additional_delay_minutes": active_route["additional_delay_minutes"],
                "delay_percentage": active_route["delay_percentage"],
                "provider_fare_deltas": fare_deltas,
                "impact_summary": impact_summary,
            },
            "disclaimer": ESTIMATION_DISCLAIMER,
            "simulation_disclaimer": SIMULATION_DISCLAIMER,
            "is_estimate": True,
        }
