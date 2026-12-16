"""Intelligent multi-factor ride recommendation engine for RideCompare."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from ridecompare.pricing_config import (
    CURRENCY_CODE,
    CURRENCY_SYMBOL,
    ESTIMATION_DISCLAIMER,
    PROVIDER_ORDER,
    RECOMMENDATION_WEIGHTS,
    VEHICLE_METADATA,
)
from ridecompare.services.fare_service import FareService, FareValidationError
from ridecompare.utils.duration_formatter import format_duration

_SCORE_QUANT = Decimal("0.0001")
_CURRENCY_QUANT = Decimal("0.01")


class RecommendationValidationError(ValueError):
    """Raised when recommendation inputs fail validation."""


def _q4(value: Decimal) -> Decimal:
    return value.quantize(_SCORE_QUANT, rounding=ROUND_HALF_UP)


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_CURRENCY_QUANT, rounding=ROUND_HALF_UP)


class RecommendationService:
    """Ranks provider-route candidates for a selected vehicle category."""

    def __init__(
        self,
        fare_service: FareService | None = None,
        weights: dict[str, Decimal] | None = None,
    ) -> None:
        self.fare_service = fare_service or FareService()
        self.weights = dict(weights if weights is not None else RECOMMENDATION_WEIGHTS)

    def _validate_routes(self, routes: Any) -> list[dict[str, Any]]:
        if not isinstance(routes, list) or not routes:
            raise RecommendationValidationError("Parameter 'routes' must be a non-empty list of route objects.")

        normalized_routes: list[dict[str, Any]] = []
        for idx, route in enumerate(routes):
            if not isinstance(route, dict):
                raise RecommendationValidationError(f"Route at index {idx} must be a JSON object.")

            try:
                dist_dec = self.fare_service.validate_distance_km(route.get("distance_km"))
                dur_dec = self.fare_service.validate_duration_minutes(route.get("duration_minutes"))
            except FareValidationError as exc:
                raise RecommendationValidationError(f"Invalid route at index {idx}: {exc}") from exc

            raw_index = route.get("route_index", idx)
            if isinstance(raw_index, bool) or not isinstance(raw_index, int) or raw_index < 0:
                raise RecommendationValidationError(f"Invalid route_index at index {idx}: must be a non-negative integer.")

            route_label = "Primary Route" if raw_index == 0 else f"Alternative {raw_index}"
            raw_name = str(route.get("route_name") or route.get("summary") or "").strip()
            route_name = raw_name or route_label

            normalized_routes.append(
                {
                    "route_index": raw_index,
                    "route_label": route_label,
                    "route_name": route_name,
                    "distance_km": float(_q2(dist_dec)),
                    "duration_minutes": float(dur_dec.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)),
                    "_distance_dec": dist_dec,
                    "_duration_dec": dur_dec,
                }
            )

        return normalized_routes

    @staticmethod
    def _min_max_normalize(value: Decimal, min_val: Decimal, max_val: Decimal) -> Decimal:
        span = max_val - min_val
        if span <= Decimal("0"):
            return Decimal("0.0000")
        return _q4((value - min_val) / span)

    def _build_score_weights_metadata(self) -> dict[str, Any]:
        w_price = self.weights["price"]
        w_duration = self.weights["duration"]
        w_avail = self.weights["availability"]
        active_divisor = w_price + w_duration

        return {
            "configured": {
                "price": float(w_price),
                "duration": float(w_duration),
                "availability": float(w_avail),
            },
            "active": {
                "price": float(_q4(w_price / active_divisor)),
                "duration": float(_q4(w_duration / active_divisor)),
                "availability": None,
            },
            "active_percentages": {
                "price": round(float((w_price / active_divisor) * Decimal("100")), 1),
                "duration": round(float((w_duration / active_divisor) * Decimal("100")), 1),
                "availability": None,
            },
            "availability_status": "unavailable",
            "renormalized_divisor": float(active_divisor),
            "formula": "Active Score = (0.50P + 0.30T) / 0.80",
            "note": (
                "Verified live provider availability data (C) is unavailable, so C is excluded "
                "and active weights are renormalized to 62.5% price and 37.5% travel time."
            ),
        }

    def recommend(
        self,
        routes: Any,
        vehicle: Any,
        demand_multiplier: Any = None,
    ) -> dict[str, Any]:
        """Evaluate all provider-route combinations for one vehicle and return recommendations."""
        try:
            validated_vehicle = self.fare_service.validate_vehicle(vehicle)
            validated_demand = self.fare_service.validate_demand_multiplier(demand_multiplier)
        except FareValidationError as exc:
            raise RecommendationValidationError(str(exc)) from exc

        normalized_routes = self._validate_routes(routes)

        # Evaluate every (route, provider) combination for the selected vehicle using FareService
        candidates: list[dict[str, Any]] = []
        route_providers_map: dict[int, list[dict[str, Any]]] = {}

        for route in normalized_routes:
            r_idx = route["route_index"]
            providers_on_route: list[dict[str, Any]] = []

            for p_order_idx, provider_id in enumerate(PROVIDER_ORDER):
                fare_result = self.fare_service.calculate_fare(
                    provider=provider_id,
                    vehicle=validated_vehicle,
                    distance_km=route["_distance_dec"],
                    duration_minutes=route["_duration_dec"],
                    demand_multiplier=validated_demand,
                )
                candidate = {
                    "candidate_id": f"{provider_id}:{validated_vehicle}:route-{r_idx}",
                    "provider": fare_result["provider"],
                    "provider_name": fare_result["provider_name"],
                    "provider_model_label": fare_result["provider_model_label"],
                    "vehicle": validated_vehicle,
                    "vehicle_name": fare_result["vehicle_name"],
                    "route_index": r_idx,
                    "route_label": route["route_label"],
                    "route_name": route["route_name"],
                    "distance_km": route["distance_km"],
                    "duration_minutes": route["duration_minutes"],
                    "estimated_fare": fare_result["estimated_fare"],
                    "currency": fare_result["currency"],
                    "currency_symbol": fare_result["currency_symbol"],
                    "breakdown": fare_result["breakdown"],
                    "is_estimate": True,
                    "_fare_dec": Decimal(str(fare_result["estimated_fare"])),
                    "_duration_dec": route["_duration_dec"],
                    "_provider_order": p_order_idx,
                }
                candidates.append(candidate)
                providers_on_route.append(
                    {
                        "provider": fare_result["provider"],
                        "provider_name": fare_result["provider_name"],
                        "provider_model_label": fare_result["provider_model_label"],
                        "estimated_fare": fare_result["estimated_fare"],
                    }
                )

            route_providers_map[r_idx] = providers_on_route

        score_weights = self._build_score_weights_metadata()
        w_price = self.weights["price"]
        w_duration = self.weights["duration"]
        active_divisor = w_price + w_duration

        min_fare_dec = min(c["_fare_dec"] for c in candidates)
        max_fare_dec = max(c["_fare_dec"] for c in candidates)
        min_dur_dec = min(c["_duration_dec"] for c in candidates)
        max_dur_dec = max(c["_duration_dec"] for c in candidates)

        for cand in candidates:
            p_norm = self._min_max_normalize(cand["_fare_dec"], min_fare_dec, max_fare_dec)
            t_norm = self._min_max_normalize(cand["_duration_dec"], min_dur_dec, max_dur_dec)
            weighted = _q4(((w_price * p_norm) + (w_duration * t_norm)) / active_divisor)
            cand["scores"] = {
                "normalized_price": float(p_norm),
                "normalized_duration": float(t_norm),
                "normalized_availability": None,
                "weighted_score": float(weighted),
            }
            cand["_weighted_dec"] = weighted

        ranked_internal = sorted(
            candidates,
            key=lambda c: (
                c["_weighted_dec"],
                c["_fare_dec"],
                c["_duration_dec"],
                c["route_index"],
                c["_provider_order"],
            ),
        )

        # Strip internal Decimal keys before building public response objects
        rankings: list[dict[str, Any]] = []
        for rank_num, cand in enumerate(ranked_internal, start=1):
            public_cand = {
                k: v for k, v in cand.items() if not k.startswith("_")
            }
            public_cand["rank"] = rank_num
            rankings.append(public_cand)

        cheapest = self._build_cheapest_recommendation(rankings, max_fare_dec)
        fastest = self._build_fastest_recommendation(
            normalized_routes, route_providers_map, validated_vehicle
        )
        best_overall = self._build_best_overall_recommendation(rankings, score_weights)

        return {
            "selected_vehicle": validated_vehicle,
            "vehicle_name": VEHICLE_METADATA[validated_vehicle],
            "demand_multiplier": float(_q2(validated_demand)),
            "currency": CURRENCY_CODE,
            "currency_symbol": CURRENCY_SYMBOL,
            "disclaimer": ESTIMATION_DISCLAIMER,
            "is_estimate": True,
            "routes_evaluated": len(normalized_routes),
            "candidates_count": len(rankings),
            "score_weights": score_weights,
            "cheapest": cheapest,
            "fastest": fastest,
            "best_overall": best_overall,
            "rankings": rankings,
        }

    def _build_cheapest_recommendation(
        self,
        rankings: list[dict[str, Any]],
        max_fare_dec: Decimal,
    ) -> dict[str, Any]:
        min_fare = min(c["estimated_fare"] for c in rankings)
        tied = [c for c in rankings if c["estimated_fare"] == min_fare]
        primary_pick = tied[0]
        diff_vs_max = float(_q2(max_fare_dec - Decimal(str(min_fare))))
        is_tied = len(tied) > 1

        if is_tied:
            labels = ", ".join(f"{c['provider_name']} ({c['route_name']})" for c in tied)
            explanation = (
                f"Tied lowest estimated fare of {CURRENCY_SYMBOL}{min_fare:.2f} across "
                f"{len(tied)} options ({labels}), saving {CURRENCY_SYMBOL}{diff_vs_max:.2f} "
                f"compared with the highest estimate ({CURRENCY_SYMBOL}{float(max_fare_dec):.2f})."
            )
        else:
            explanation = (
                f"Lowest estimated fare among {len(rankings)} candidates at "
                f"{CURRENCY_SYMBOL}{min_fare:.2f}, saving {CURRENCY_SYMBOL}{diff_vs_max:.2f} "
                f"compared with the highest estimate ({CURRENCY_SYMBOL}{float(max_fare_dec):.2f})."
            )

        return {
            "provider": primary_pick["provider"],
            "provider_name": primary_pick["provider_name"],
            "provider_model_label": primary_pick["provider_model_label"],
            "vehicle": primary_pick["vehicle"],
            "vehicle_name": primary_pick["vehicle_name"],
            "route_index": primary_pick["route_index"],
            "route_label": primary_pick["route_label"],
            "route_name": primary_pick["route_name"],
            "distance_km": primary_pick["distance_km"],
            "duration_minutes": primary_pick["duration_minutes"],
            "estimated_fare": primary_pick["estimated_fare"],
            "currency": CURRENCY_CODE,
            "currency_symbol": CURRENCY_SYMBOL,
            "max_fare": float(_q2(max_fare_dec)),
            "difference_from_max": diff_vs_max,
            "is_tied": is_tied,
            "tied_options": [
                {
                    "provider": c["provider"],
                    "provider_name": c["provider_name"],
                    "provider_model_label": c["provider_model_label"],
                    "vehicle": c["vehicle"],
                    "vehicle_name": c["vehicle_name"],
                    "route_index": c["route_index"],
                    "route_name": c["route_name"],
                    "distance_km": c["distance_km"],
                    "duration_minutes": c["duration_minutes"],
                    "estimated_fare": c["estimated_fare"],
                }
                for c in tied
            ],
            "explanation": explanation,
        }

    def _build_fastest_recommendation(
        self,
        normalized_routes: list[dict[str, Any]],
        route_providers_map: dict[int, list[dict[str, Any]]],
        vehicle_id: str,
    ) -> dict[str, Any]:
        min_duration = min(r["duration_minutes"] for r in normalized_routes)
        tied_routes = [r for r in normalized_routes if r["duration_minutes"] == min_duration]
        primary_route = tied_routes[0]
        is_tied = len(tied_routes) > 1
        vehicle_name = VEHICLE_METADATA[vehicle_id]

        if is_tied:
            route_list_str = ", ".join(r["route_name"] for r in tied_routes)
            explanation = (
                f"Tied lowest Google Routes API estimated duration of {format_duration(min_duration)} "
                f"across {len(tied_routes)} routes ({route_list_str}); all provider models on "
                f"a route share the same estimated travel time."
            )
        else:
            explanation = (
                f"Lowest Google Routes API estimated duration at {format_duration(primary_route['duration_minutes'])} "
                f"over {primary_route['distance_km']:.2f} km via {primary_route['route_name']}; "
                f"all {len(route_providers_map[primary_route['route_index']])} provider models share this duration."
            )

        return {
            "route_index": primary_route["route_index"],
            "route_label": primary_route["route_label"],
            "route_name": primary_route["route_name"],
            "distance_km": primary_route["distance_km"],
            "duration_minutes": primary_route["duration_minutes"],
            "vehicle": vehicle_id,
            "vehicle_name": vehicle_name,
            "provider_models": route_providers_map[primary_route["route_index"]],
            "is_tied": is_tied,
            "tied_routes": [
                {
                    "route_index": r["route_index"],
                    "route_label": r["route_label"],
                    "route_name": r["route_name"],
                    "distance_km": r["distance_km"],
                    "duration_minutes": r["duration_minutes"],
                    "provider_models": route_providers_map[r["route_index"]],
                }
                for r in tied_routes
            ],
            "explanation": explanation,
        }

    def _build_best_overall_recommendation(
        self,
        rankings: list[dict[str, Any]],
        score_weights: dict[str, Any],
    ) -> dict[str, Any]:
        best_score = rankings[0]["scores"]["weighted_score"]
        tied = [c for c in rankings if c["scores"]["weighted_score"] == best_score]
        top = tied[0]
        is_tied = len(tied) > 1

        pct_p = score_weights["active_percentages"]["price"]
        pct_t = score_weights["active_percentages"]["duration"]

        if is_tied:
            labels = ", ".join(f"{c['provider_name']} ({c['route_name']})" for c in tied)
            explanation = (
                f"Tied lowest normalized weighted score ({best_score:.4f}) across {len(tied)} options "
                f"({labels}) using active weights of {pct_p}% price and {pct_t}% travel time "
                f"(availability excluded as unverified)."
            )
        else:
            explanation = (
                f"Lowest normalized weighted score ({best_score:.4f}: P={top['scores']['normalized_price']:.2f}, "
                f"T={top['scores']['normalized_duration']:.2f}) using active weights of {pct_p}% price and "
                f"{pct_t}% travel time (availability excluded as unverified)."
            )

        return {
            "rank": 1,
            "provider": top["provider"],
            "provider_name": top["provider_name"],
            "provider_model_label": top["provider_model_label"],
            "vehicle": top["vehicle"],
            "vehicle_name": top["vehicle_name"],
            "route_index": top["route_index"],
            "route_label": top["route_label"],
            "route_name": top["route_name"],
            "distance_km": top["distance_km"],
            "duration_minutes": top["duration_minutes"],
            "estimated_fare": top["estimated_fare"],
            "currency": CURRENCY_CODE,
            "currency_symbol": CURRENCY_SYMBOL,
            "scores": top["scores"],
            "is_tied": is_tied,
            "tied_options": [
                {
                    "provider": c["provider"],
                    "provider_name": c["provider_name"],
                    "provider_model_label": c["provider_model_label"],
                    "vehicle": c["vehicle"],
                    "vehicle_name": c["vehicle_name"],
                    "route_index": c["route_index"],
                    "route_name": c["route_name"],
                    "distance_km": c["distance_km"],
                    "duration_minutes": c["duration_minutes"],
                    "estimated_fare": c["estimated_fare"],
                    "scores": c["scores"],
                }
                for c in tied
            ],
            "explanation": explanation,
        }
