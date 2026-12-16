"""Offline Exhibition Demo Mode service reusing RideCompare's existing business logic."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from ridecompare.demo_data import (
    DEMO_DATA_DISCLAIMER,
    DEMO_JOURNEYS,
    DEMO_JOURNEYS_BY_ID,
)
from ridecompare.services.fare_service import FareService, FareValidationError
from ridecompare.services.feasibility_service import FeasibilityError, FeasibilityService
from ridecompare.services.recommendation_service import (
    RecommendationService,
    RecommendationValidationError,
)


class DemoValidationError(ValueError):
    """Raised when a demo corridor request fails validation or feasibility rules."""


class DemoNotFoundError(LookupError):
    """Raised when a requested curated demo corridor ID does not exist."""


class DemoService:
    """Provides curated offline demo corridors without making any Google API calls."""

    def __init__(
        self,
        fare_service: FareService | None = None,
        recommendation_service: RecommendationService | None = None,
        feasibility_service: FeasibilityService | None = None,
    ) -> None:
        self.fare_service = fare_service or FareService()
        self.recommendation_service = recommendation_service or RecommendationService(
            fare_service=self.fare_service
        )
        self.feasibility_service = feasibility_service or FeasibilityService()

    def _get_entry(self, demo_id: Any) -> dict[str, Any]:
        if not isinstance(demo_id, str) or not demo_id.strip():
            raise DemoValidationError("Parameter 'demo_id' must be a non-empty string.")
        cleaned = demo_id.strip().lower()
        entry = DEMO_JOURNEYS_BY_ID.get(cleaned)
        if entry is None:
            supported = ", ".join(j["demo_id"] for j in DEMO_JOURNEYS)
            raise DemoNotFoundError(
                f"Unknown demo corridor '{demo_id}'. Supported demo corridors: {supported}."
            )
        return entry

    def list_journeys(self) -> dict[str, Any]:
        """Return curated demo corridors with primary route metrics and vehicle eligibility."""
        summaries: list[dict[str, Any]] = []
        for entry in DEMO_JOURNEYS:
            primary = entry["routes"][0]
            feasibility = self.feasibility_service.evaluate_all_vehicles(
                primary["distance_km"], primary["duration_minutes"]
            )
            summaries.append(
                {
                    "demo_id": entry["demo_id"],
                    "title": entry["title"],
                    "category": entry["category"],
                    "description": entry["description"],
                    "pickup": deepcopy(entry["pickup"]),
                    "destination": deepcopy(entry["destination"]),
                    "distance_km": primary["distance_km"],
                    "duration_minutes": primary["duration_minutes"],
                    "primary_summary": primary["summary"],
                    "routes_count": len(entry["routes"]),
                    "vehicle_feasibility": feasibility,
                    "is_demo": True,
                    "data_source": "demo_sample",
                }
            )
        return {
            "count": len(summaries),
            "journeys": summaries,
            "is_demo": True,
            "data_source": "demo_sample",
            "disclaimer": DEMO_DATA_DISCLAIMER,
        }

    def get_demo_route(self, demo_id: Any) -> dict[str, Any]:
        """Return route geometry, alternatives, and metadata for one curated demo corridor."""
        entry = self._get_entry(demo_id)
        pickup = deepcopy(entry["pickup"])
        destination = deepcopy(entry["destination"])

        try:
            self.feasibility_service.validate_geography(
                pickup, destination, require_coordinates=True
            )
        except FeasibilityError as exc:
            raise DemoValidationError(str(exc)) from exc

        routes = entry["routes"]
        primary = deepcopy(routes[0])
        alternatives = [deepcopy(alt) for alt in routes[1:]]
        vehicle_feasibility = self.feasibility_service.evaluate_all_vehicles(
            primary["distance_km"], primary["duration_minutes"]
        )

        return {
            "provider": "demo_sample",
            "is_demo": True,
            "data_source": "demo_sample",
            "demo_id": entry["demo_id"],
            "title": entry["title"],
            "pickup": pickup,
            "destination": destination,
            "disclaimer": DEMO_DATA_DISCLAIMER,
            "route": {
                "distance_km": primary["distance_km"],
                "duration_minutes": primary["duration_minutes"],
                "geometry": primary["geometry"],
                "route_coordinates": primary["route_coordinates"],
                "summary": primary["summary"],
                "route_labels": primary.get("route_labels", []),
                "alternatives": alternatives,
                "vehicle_feasibility": vehicle_feasibility,
                "is_demo": True,
                "data_source": "demo_sample",
            },
        }

    def compare_demo_journey(
        self,
        demo_id: Any,
        vehicle: Any,
        demand_multiplier: Any = None,
        route_index: int = 0,
    ) -> dict[str, Any]:
        """Calculate fares and recommendations for a curated demo corridor without external APIs."""
        route_bundle = self.get_demo_route(demo_id)
        route_payload = route_bundle["route"]
        all_routes = [
            {
                "route_index": 0,
                "route_name": route_payload.get("summary") or "Primary Route",
                "distance_km": route_payload["distance_km"],
                "duration_minutes": route_payload["duration_minutes"],
            }
        ]
        for idx, alt in enumerate(route_payload.get("alternatives", []), start=1):
            all_routes.append(
                {
                    "route_index": idx,
                    "route_name": alt.get("summary") or f"Alternative {idx}",
                    "distance_km": alt["distance_km"],
                    "duration_minutes": alt["duration_minutes"],
                }
            )

        if isinstance(route_index, bool) or not isinstance(route_index, int) or route_index < 0 or route_index >= len(all_routes):
            raise DemoValidationError(f"Invalid demo route_index: {route_index}.")

        active_route = all_routes[route_index]
        try:
            validated_vehicle = self.fare_service.validate_vehicle(vehicle)
            validated_demand = self.fare_service.validate_demand_multiplier(demand_multiplier)
            self.feasibility_service.require_vehicle_eligible(
                validated_vehicle,
                active_route["distance_km"],
                active_route["duration_minutes"],
            )
            eligible_routes, excluded_routes = self.feasibility_service.evaluate_route_candidates(
                all_routes, validated_vehicle
            )
            comparison = self.fare_service.calculate_all_combinations(
                distance_km=active_route["distance_km"],
                duration_minutes=active_route["duration_minutes"],
                demand_multiplier=validated_demand,
                selected_vehicle=validated_vehicle,
            )
            recommendations = self.recommendation_service.recommend(
                routes=eligible_routes,
                vehicle=validated_vehicle,
                demand_multiplier=validated_demand,
            )
        except FeasibilityError as exc:
            raise DemoValidationError(str(exc)) from exc
        except (FareValidationError, RecommendationValidationError) as exc:
            raise DemoValidationError(str(exc)) from exc

        feasibility_summary = self.feasibility_service.evaluate_all_vehicles(
            active_route["distance_km"], active_route["duration_minutes"]
        )
        eligible_set = set(feasibility_summary["eligible_vehicles"])
        eligible_results = [r for r in comparison["results"] if r["vehicle"] in eligible_set]
        filtered_by_vehicle = {
            v: (items if v in eligible_set else [])
            for v, items in comparison["by_vehicle"].items()
        }

        return {
            "is_demo": True,
            "data_source": "demo_sample",
            "demo_id": route_bundle["demo_id"],
            "title": route_bundle["title"],
            "disclaimer": DEMO_DATA_DISCLAIMER,
            "pickup": route_bundle["pickup"],
            "destination": route_bundle["destination"],
            "route": route_payload,
            "selected_route_index": route_index,
            "fare_comparison": {
                "currency": comparison["currency"],
                "currency_symbol": comparison["currency_symbol"],
                "disclaimer": comparison["disclaimer"],
                "is_estimate": True,
                "is_demo": True,
                "data_source": "demo_sample",
                "selected_vehicle": comparison["selected_vehicle"],
                "vehicle_feasibility": feasibility_summary,
                "journey": {
                    "distance_km": comparison["distance_km"],
                    "duration_minutes": comparison["duration_minutes"],
                    "demand_multiplier": comparison["demand_multiplier"],
                },
                "combinations_count": len(eligible_results),
                "results": eligible_results,
                "by_vehicle": filtered_by_vehicle,
                "by_provider": comparison["by_provider"],
            },
            "recommendations": {
                **recommendations,
                "is_demo": True,
                "data_source": "demo_sample",
                **({"excluded_ineligible_routes": excluded_routes} if excluded_routes else {}),
            },
        }
