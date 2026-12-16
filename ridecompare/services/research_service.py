"""Reproducible research experiment execution, analysis, and CSV export service."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import io
import json
import sqlite3
from typing import Any

from ridecompare.config import Config
from ridecompare.db.database import DatabaseManager
from ridecompare.pricing_config import (
    CURRENCY_CODE,
    CURRENCY_SYMBOL,
    DEFAULT_DEMAND_MULTIPLIER,
    ESTIMATION_DISCLAIMER,
    PROVIDER_METADATA,
    PROVIDER_ORDER,
    RECOMMENDATION_WEIGHTS,
    VEHICLE_METADATA,
    VEHICLE_ORDER,
)
from ridecompare.services.fare_service import FareService, FareValidationError
from ridecompare.services.feasibility_service import FeasibilityError, FeasibilityService
from ridecompare.services.history_service import FARE_MODEL_VERSION
from ridecompare.services.recommendation_service import (
    RecommendationService,
    RecommendationValidationError,
)
from ridecompare.services.simulation_service import (
    SimulationService,
    SimulationValidationError,
)
from ridecompare.simulation_config import (
    DEFAULT_TRAFFIC_CONDITION,
    DEFAULT_WEATHER_CONDITION,
    SIMULATION_DISCLAIMER,
    TRAFFIC_ORDER,
    WEATHER_ORDER,
)

EXPERIMENT_TYPES: tuple[str, ...] = ("baseline", "simulated")
_DUPLICATE_WINDOW_SECONDS = 60
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

SUMMARY_CSV_HEADERS: tuple[str, ...] = (
    "Experiment ID",
    "Experiment Name",
    "Experiment Date",
    "Experiment Type",
    "Status",
    "Number of Journeys",
    "Selected Vehicles",
    "Selected Provider Models",
    "Traffic Condition",
    "Weather Condition",
    "Demand Multiplier",
    "Model Version",
)

RESULTS_CSV_HEADERS: tuple[str, ...] = (
    "Experiment ID",
    "Journey ID",
    "Pickup",
    "Destination",
    "Vehicle Category",
    "Provider Model",
    "Distance (km)",
    "Baseline Duration (min)",
    "Simulated Duration (min)",
    "Traffic Condition",
    "Weather Condition",
    "Demand Multiplier",
    "Base Fare (INR)",
    "Distance Charge (INR)",
    "Time Charge (INR)",
    "Minimum Fare Adjustment (INR)",
    "Demand Adjustment (INR)",
    "Fixed Charges (INR)",
    "Final Estimated Fare (INR)",
    "Model Version",
)


class ResearchValidationError(ValueError):
    """Raised when research experiment inputs fail validation."""


class ResearchNotFoundError(LookupError):
    """Raised when a requested research experiment does not exist."""


class DuplicateExperimentError(RuntimeError):
    """Raised when an identical experiment creation request is submitted repeatedly."""


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula-injection payloads on text cells."""
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip()
    if text[0] in _CSV_FORMULA_PREFIXES or (stripped and stripped[0] in ("=", "+", "-", "@")):
        return "'" + text
    return text


def _safe_float(value: Any, decimals: int = 2) -> str:
    if value is None:
        return ""
    return f"{float(value):.{decimals}f}"


class ResearchService:
    """Manages reproducible multi-journey fare experiments, analysis, and CSV datasets."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        fare_service: FareService | None = None,
        recommendation_service: RecommendationService | None = None,
        simulation_service: SimulationService | None = None,
        feasibility_service: FeasibilityService | None = None,
        app_version: str = Config.APP_VERSION,
    ) -> None:
        self.db = db_manager
        self.fare_service = fare_service or FareService()
        self.recommendation_service = recommendation_service or RecommendationService(
            fare_service=self.fare_service
        )
        self.simulation_service = simulation_service or SimulationService(
            fare_service=self.fare_service,
            recommendation_service=self.recommendation_service,
        )
        self.feasibility_service = feasibility_service or FeasibilityService()
        self.app_version = app_version

    @staticmethod
    def _validate_experiment_name(raw_name: Any) -> str:
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ResearchValidationError("Parameter 'experiment_name' is required and cannot be empty.")
        cleaned = " ".join(raw_name.strip().split())
        if len(cleaned) > 160:
            raise ResearchValidationError("Parameter 'experiment_name' must be at most 160 characters.")
        return cleaned

    @staticmethod
    def _validate_journey_ids(raw_ids: Any) -> list[int]:
        if not isinstance(raw_ids, list) or not raw_ids:
            raise ResearchValidationError("Select at least one saved journey ID in 'journey_ids'.")
        if len(raw_ids) > 100:
            raise ResearchValidationError("A single experiment supports at most 100 saved journeys.")
        ordered: list[int] = []
        seen: set[int] = set()
        for item in raw_ids:
            if isinstance(item, bool) or not isinstance(item, int) or item < 1:
                raise ResearchValidationError("All 'journey_ids' entries must be positive integers.")
            if item not in seen:
                seen.add(item)
                ordered.append(item)
        return ordered

    def _validate_vehicles_list(self, raw_vehicles: Any) -> list[str]:
        if not isinstance(raw_vehicles, list) or not raw_vehicles:
            raise ResearchValidationError("Select at least one vehicle category ('bike', 'auto', or 'cab').")
        selected_set: set[str] = set()
        for item in raw_vehicles:
            try:
                selected_set.add(self.fare_service.validate_vehicle(item))
            except FareValidationError as exc:
                raise ResearchValidationError(str(exc)) from exc
        return [v for v in VEHICLE_ORDER if v in selected_set]

    def _validate_providers_list(self, raw_providers: Any) -> list[str]:
        if not isinstance(raw_providers, list) or not raw_providers:
            raise ResearchValidationError("Select at least one provider model ('uber', 'ola', or 'rapido').")
        selected_set: set[str] = set()
        for item in raw_providers:
            try:
                selected_set.add(self.fare_service.validate_provider(item))
            except FareValidationError as exc:
                raise ResearchValidationError(str(exc)) from exc
        return [p for p in PROVIDER_ORDER if p in selected_set]

    @staticmethod
    def _validate_experiment_type(raw_type: Any) -> str:
        if not isinstance(raw_type, str) or not raw_type.strip():
            raise ResearchValidationError("Parameter 'experiment_type' must be 'baseline' or 'simulated'.")
        cleaned = raw_type.strip().lower()
        if cleaned not in EXPERIMENT_TYPES:
            raise ResearchValidationError("Parameter 'experiment_type' must be 'baseline' or 'simulated'.")
        return cleaned

    def _build_config_fingerprint(
        self,
        name: str,
        exp_type: str,
        journey_ids: list[int],
        vehicles: list[str],
        providers: list[str],
        traffic: str,
        weather: str,
        demand_multiplier: float,
    ) -> str:
        canonical = {
            "name": name.lower(),
            "type": exp_type,
            "journey_ids": journey_ids,
            "vehicles": vehicles,
            "providers": providers,
            "traffic": traffic,
            "weather": weather,
            "demand_multiplier": round(demand_multiplier, 2),
        }
        encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def _capture_journey_snapshots(
        self,
        conn: sqlite3.Connection,
        journey_ids: list[int],
    ) -> list[dict[str, Any]]:
        """Load saved journeys from SQLite and capture immutable input route snapshots."""
        placeholders = ",".join("?" for _ in journey_ids)
        rows = conn.execute(
            f"SELECT * FROM journeys WHERE id IN ({placeholders})",
            journey_ids,
        ).fetchall()
        row_by_id = {int(r["id"]): r for r in rows}

        missing = [jid for jid in journey_ids if jid not in row_by_id]
        if missing:
            missing_str = ", ".join(f"#{jid}" for jid in missing)
            raise ResearchValidationError(
                f"Saved journey(s) {missing_str} could not be found in SQLite. "
                "Experiments can only run against existing saved journeys."
            )

        snapshots: list[dict[str, Any]] = []
        for jid in journey_ids:
            row = row_by_id[jid]
            try:
                self.feasibility_service.validate_geography(
                    {
                        "name": row["pickup_name"],
                        "latitude": row["pickup_lat"],
                        "longitude": row["pickup_lon"],
                    },
                    {
                        "name": row["destination_name"],
                        "latitude": row["destination_lat"],
                        "longitude": row["destination_lon"],
                    },
                    require_coordinates=(
                        row["pickup_lat"] is not None and row["destination_lat"] is not None
                    ),
                )
            except FeasibilityError as exc:
                raise ResearchValidationError(
                    f"Saved journey #{jid} failed geographic feasibility check: {exc}"
                ) from exc

            try:
                raw_routes = json.loads(row["routes_snapshot_json"] or "[]")
            except json.JSONDecodeError as exc:
                raise ResearchValidationError(
                    f"Saved journey #{jid} contains malformed route snapshot data and cannot be evaluated."
                ) from exc

            if not raw_routes:
                raise ResearchValidationError(
                    f"Saved journey #{jid} is missing stored route geometry/distance data and cannot be reproduced."
                )

            try:
                validated_routes = self.simulation_service._validate_routes(raw_routes)
            except SimulationValidationError as exc:
                raise ResearchValidationError(
                    f"Saved journey #{jid} has invalid stored route data: {exc}"
                ) from exc

            selected_idx = int(row["selected_route_index"])
            route_by_idx = {r["route_index"]: r for r in validated_routes}
            if selected_idx not in route_by_idx:
                selected_idx = validated_routes[0]["route_index"]
            active_route = route_by_idx[selected_idx]

            clean_routes = [
                {
                    "route_index": r["route_index"],
                    "route_label": r["route_label"],
                    "route_name": r["route_name"],
                    "distance_km": r["distance_km"],
                    "duration_minutes": r["duration_minutes"],
                }
                for r in validated_routes
            ]

            snapshots.append(
                {
                    "journey_id": jid,
                    "pickup_name": row["pickup_name"],
                    "destination_name": row["destination_name"],
                    "pickup_lat": row["pickup_lat"],
                    "pickup_lon": row["pickup_lon"],
                    "destination_lat": row["destination_lat"],
                    "destination_lon": row["destination_lon"],
                    "selected_route_index": selected_idx,
                    "active_route": {
                        "route_index": active_route["route_index"],
                        "route_label": active_route["route_label"],
                        "route_name": active_route["route_name"],
                        "distance_km": active_route["distance_km"],
                        "duration_minutes": active_route["duration_minutes"],
                    },
                    "routes": clean_routes,
                    "saved_at": row["created_at"],
                }
            )
        return snapshots

    def _build_assumptions_snapshot(
        self,
        vehicles: list[str],
        providers: list[str],
        traffic_profile: Any,
        weather_profile: Any,
        demand_dec: Decimal,
    ) -> dict[str, Any]:
        """Capture exact model coefficients, scenario multipliers, and disclaimers."""
        tariffs: dict[str, dict[str, Any]] = {}
        for v_id in vehicles:
            for p_id in providers:
                profile = self.fare_service.get_tariff(p_id, v_id)
                tariffs[f"{p_id}:{v_id}"] = {
                    "base_fare": float(profile.base_fare),
                    "per_km_rate": float(profile.per_km_rate),
                    "per_minute_rate": float(profile.per_minute_rate),
                    "minimum_fare": float(profile.minimum_fare),
                    "additional_fixed_charges": float(profile.additional_fixed_charges),
                }

        return {
            "app_version": self.app_version,
            "fare_model_version": FARE_MODEL_VERSION,
            "currency": CURRENCY_CODE,
            "traffic_condition": traffic_profile.condition_id,
            "traffic_multiplier": float(traffic_profile.multiplier),
            "weather_condition": weather_profile.condition_id,
            "weather_multiplier": float(weather_profile.multiplier),
            "demand_multiplier": float(demand_dec),
            "pricing_coefficients": tariffs,
            "recommendation_weights": {
                k: float(v) for k, v in RECOMMENDATION_WEIGHTS.items()
            },
            "estimation_disclaimer": ESTIMATION_DISCLAIMER,
            "simulation_disclaimer": SIMULATION_DISCLAIMER,
            "data_integrity_note": (
                "Provider fares are mathematical estimates generated from stored saved-journey route metrics. "
                "Traffic/weather impacts are illustrative simulation assumptions, not live measurements or provider quotes."
            ),
        }

    def create_experiment(self, payload: Any) -> dict[str, Any]:
        """Validate configuration, snapshot selected journeys, and create an experiment."""
        if not isinstance(payload, dict):
            raise ResearchValidationError("Request body must be a valid JSON object.")

        name = self._validate_experiment_name(payload.get("experiment_name"))
        journey_ids = self._validate_journey_ids(payload.get("journey_ids"))
        vehicles = self._validate_vehicles_list(payload.get("vehicles"))
        providers = self._validate_providers_list(payload.get("providers"))
        exp_type = self._validate_experiment_type(payload.get("experiment_type") or "baseline")

        raw_traffic = payload.get("traffic") if "traffic" in payload else payload.get("traffic_condition")
        raw_weather = payload.get("weather") if "weather" in payload else payload.get("weather_condition")
        raw_demand = payload.get("demand_multiplier")

        try:
            traffic_profile = self.simulation_service.validate_traffic_condition(raw_traffic)
            weather_profile = self.simulation_service.validate_weather_condition(raw_weather)
            demand_dec = self.fare_service.validate_demand_multiplier(raw_demand)
        except (SimulationValidationError, FareValidationError) as exc:
            raise ResearchValidationError(str(exc)) from exc

        if exp_type == "baseline":
            if (
                traffic_profile.condition_id != DEFAULT_TRAFFIC_CONDITION
                or weather_profile.condition_id != DEFAULT_WEATHER_CONDITION
                or demand_dec != DEFAULT_DEMAND_MULTIPLIER
            ):
                raise ResearchValidationError(
                    "Baseline experiments require Normal traffic, Clear weather, and 1.0x demand multiplier. "
                    "Choose experiment_type='simulated' to apply traffic, weather, or demand multipliers."
                )

        demand_float = float(demand_dec)
        fingerprint = self._build_config_fingerprint(
            name=name,
            exp_type=exp_type,
            journey_ids=journey_ids,
            vehicles=vehicles,
            providers=providers,
            traffic=traffic_profile.condition_id,
            weather=weather_profile.condition_id,
            demand_multiplier=demand_float,
        )

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        dup_cutoff_iso = (now_dt - timedelta(seconds=_DUPLICATE_WINDOW_SECONDS)).isoformat()

        assumptions = self._build_assumptions_snapshot(
            vehicles=vehicles,
            providers=providers,
            traffic_profile=traffic_profile,
            weather_profile=weather_profile,
            demand_dec=demand_dec,
        )
        assumptions["config_fingerprint"] = fingerprint

        with self.db.transaction() as conn:
            # Check recent identical configuration submission to block accidental double-submits
            recent_rows = conn.execute(
                """
                SELECT id, assumptions_json FROM research_experiments
                WHERE experiment_name = ? AND experiment_type = ? AND created_at >= ?
                ORDER BY id DESC LIMIT 10
                """,
                (name, exp_type, dup_cutoff_iso),
            ).fetchall()
            for r in recent_rows:
                try:
                    prev_fp = json.loads(r["assumptions_json"] or "{}").get("config_fingerprint")
                except json.JSONDecodeError:
                    prev_fp = None
                if prev_fp == fingerprint:
                    raise DuplicateExperimentError(
                        f"Identical experiment '{name}' was already created (Experiment #{r['id']})."
                    )

            snapshots = self._capture_journey_snapshots(conn, journey_ids)

            cur = conn.execute(
                """
                INSERT INTO research_experiments (
                    experiment_name, experiment_type, status,
                    selected_journey_ids_json, journey_snapshots_json,
                    selected_vehicles_json, selected_providers_json,
                    traffic_condition, weather_condition,
                    traffic_multiplier, weather_multiplier, demand_multiplier,
                    app_version, fare_model_version, assumptions_json,
                    run_count, created_at
                ) VALUES (?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    name,
                    exp_type,
                    json.dumps(journey_ids),
                    json.dumps(snapshots),
                    json.dumps(vehicles),
                    json.dumps(providers),
                    traffic_profile.condition_id,
                    weather_profile.condition_id,
                    float(traffic_profile.multiplier),
                    float(weather_profile.multiplier),
                    demand_float,
                    self.app_version,
                    FARE_MODEL_VERSION,
                    json.dumps(assumptions),
                    now_iso,
                ),
            )
            experiment_id = int(cur.lastrowid)

        return self.get_experiment(experiment_id)

    def execute_experiment(self, experiment_id: Any) -> dict[str, Any]:
        """Reproducibly execute an experiment inside an atomic transaction using existing services."""
        if isinstance(experiment_id, bool) or not isinstance(experiment_id, int) or experiment_id < 1:
            raise ResearchValidationError("Experiment ID must be a positive integer.")

        with self.db.connection() as conn:
            exp_row = conn.execute(
                "SELECT * FROM research_experiments WHERE id = ?",
                (experiment_id,),
            ).fetchone()
            if exp_row is None:
                raise ResearchNotFoundError(f"Experiment #{experiment_id} was not found.")

        exp_type = exp_row["experiment_type"]
        snapshots: list[dict[str, Any]] = json.loads(exp_row["journey_snapshots_json"])
        vehicles: list[str] = json.loads(exp_row["selected_vehicles_json"])
        providers: list[str] = json.loads(exp_row["selected_providers_json"])
        traffic = exp_row["traffic_condition"]
        weather = exp_row["weather_condition"]
        demand = Decimal(str(exp_row["demand_multiplier"]))
        if exp_type == "baseline" and (
            traffic != DEFAULT_TRAFFIC_CONDITION
            or weather != DEFAULT_WEATHER_CONDITION
            or demand != DEFAULT_DEMAND_MULTIPLIER
        ):
            raise ResearchValidationError(
                f"Experiment #{experiment_id} violates baseline conditions (expected normal/clear/1.0x)."
            )
        model_version = exp_row["fare_model_version"]
        source_ids = [int(s["journey_id"]) for s in snapshots]

        now_iso = datetime.now(timezone.utc).isoformat()
        computed_rows: list[dict[str, Any]] = []
        recommendations_by_group: list[dict[str, Any]] = []
        ineligible_combinations: list[dict[str, Any]] = []

        for snap in snapshots:
            src_jid = int(snap["journey_id"])
            active_idx = int(snap["selected_route_index"])
            active_route = snap["active_route"]
            routes_list = snap["routes"]

            for vehicle_id in vehicles:
                try:
                    self.feasibility_service.require_vehicle_eligible(
                        vehicle_id,
                        active_route["distance_km"],
                        active_route["duration_minutes"],
                    )
                    eligible_routes, _ = self.feasibility_service.evaluate_route_candidates(
                        routes_list, vehicle_id
                    )
                except FeasibilityError as exc:
                    ineligible_combinations.append(
                        {
                            "journey_id": src_jid,
                            "pickup_name": snap["pickup_name"],
                            "destination_name": snap["destination_name"],
                            "vehicle": vehicle_id,
                            "vehicle_name": VEHICLE_METADATA.get(vehicle_id, vehicle_id.title()),
                            "reason": str(exc),
                        }
                    )
                    continue

                if exp_type == "baseline":
                    try:
                        rec_bundle = self.recommendation_service.recommend(
                            routes=eligible_routes,
                            vehicle=vehicle_id,
                            demand_multiplier=demand,
                        )
                    except RecommendationValidationError as exc:
                        raise ResearchValidationError(str(exc)) from exc

                    fare_items: list[dict[str, Any]] = []
                    for p_id in providers:
                        fare_res = self.fare_service.calculate_fare(
                            provider=p_id,
                            vehicle=vehicle_id,
                            distance_km=active_route["distance_km"],
                            duration_minutes=active_route["duration_minutes"],
                            demand_multiplier=demand,
                        )
                        fare_items.append(fare_res)

                    sim_duration_val = None
                    score_by_provider = {
                        c["provider"]: c["scores"]["weighted_score"]
                        for c in rec_bundle["rankings"]
                        if c["route_index"] == active_idx
                    }
                    group_rec = {
                        "journey_id": src_jid,
                        "vehicle": vehicle_id,
                        "vehicle_name": VEHICLE_METADATA[vehicle_id],
                        "cheapest": rec_bundle["cheapest"],
                        "fastest": rec_bundle["fastest"],
                        "best_overall": rec_bundle["best_overall"],
                    }
                else:
                    try:
                        sim_bundle = self.simulation_service.simulate(
                            routes=eligible_routes,
                            vehicle=vehicle_id,
                            traffic=traffic,
                            weather=weather,
                            demand_multiplier=demand,
                            selected_route_index=active_idx,
                        )
                    except SimulationValidationError as exc:
                        raise ResearchValidationError(str(exc)) from exc

                    sim_by_provider = {
                        item["provider"]: item
                        for item in sim_bundle["simulated_fare_results"]["active_route"]
                    }
                    fare_items = [sim_by_provider[p_id] for p_id in providers if p_id in sim_by_provider]
                    sim_duration_val = sim_bundle["comparison_summary"]["simulated_duration_minutes"]
                    sim_recs = sim_bundle["simulated_recommendations"]
                    score_by_provider = {
                        c["provider"]: c["scores"]["weighted_score"]
                        for c in sim_recs["rankings"]
                        if c["route_index"] == active_idx
                    }
                    group_rec = {
                        "journey_id": src_jid,
                        "vehicle": vehicle_id,
                        "vehicle_name": VEHICLE_METADATA[vehicle_id],
                        "cheapest": sim_recs["cheapest"],
                        "fastest": sim_recs["fastest"],
                        "best_overall": sim_recs["best_overall"],
                    }

                recommendations_by_group.append(group_rec)

                min_fare_group = min(item["estimated_fare"] for item in fare_items)
                for item in fare_items:
                    b = item["breakdown"]
                    computed_rows.append(
                        {
                            "experiment_id": experiment_id,
                            "source_journey_id": src_jid,
                            "pickup_name": snap["pickup_name"],
                            "destination_name": snap["destination_name"],
                            "route_index": active_idx,
                            "route_name": active_route["route_name"],
                            "experiment_type": exp_type,
                            "vehicle": vehicle_id,
                            "provider": item["provider"],
                            "provider_model_label": item["provider_model_label"],
                            "distance_km": active_route["distance_km"],
                            "baseline_duration_minutes": active_route["duration_minutes"],
                            "simulated_duration_minutes": sim_duration_val,
                            "traffic_condition": traffic,
                            "weather_condition": weather,
                            "demand_multiplier": float(demand),
                            "base_fare": b["base_fare"],
                            "distance_charge": b["distance_charge"],
                            "time_charge": b["time_charge"],
                            "minimum_fare": b["minimum_fare"],
                            "minimum_fare_applied": 1 if b["minimum_fare_applied"] else 0,
                            "minimum_fare_adjustment": b["minimum_fare_adjustment"],
                            "demand_adjustment": b["demand_adjustment"],
                            "additional_fixed_charges": b["additional_fixed_charges"],
                            "final_fare": b["final_fare"],
                            "breakdown_json": json.dumps(b),
                            "is_cheapest_in_group": 1 if item["estimated_fare"] == min_fare_group else 0,
                            "recommendation_score": score_by_provider.get(item["provider"]),
                            "model_version": model_version,
                            "created_at": now_iso,
                        }
                    )

        if not computed_rows:
            reason = (
                ineligible_combinations[0]["reason"]
                if ineligible_combinations
                else "No valid vehicle-journey combinations were eligible for this experiment."
            )
            raise ResearchValidationError(
                f"Experiment #{experiment_id} could not execute any eligible combinations: {reason}"
            )

        execution_summary = {
            "rows_generated": len(computed_rows),
            "journeys_requested": len(snapshots),
            "eligible_groups": len(recommendations_by_group),
            "ineligible_combinations": ineligible_combinations,
            "is_estimate": True,
            "disclaimer": ESTIMATION_DISCLAIMER,
        }

        with self.db.transaction() as conn:
            # Resolve live FK journey IDs (NULL if original journey was deleted; snapshot preserves reproducibility)
            placeholders = ",".join("?" for _ in source_ids)
            existing_journeys = {
                int(r["id"])
                for r in conn.execute(
                    f"SELECT id FROM journeys WHERE id IN ({placeholders})",
                    source_ids,
                ).fetchall()
            }

            # Reuse existing matching simulation_scenarios IDs where present
            scenario_map: dict[int, int] = {}
            if exp_type == "simulated" and existing_journeys:
                scen_rows = conn.execute(
                    f"""
                    SELECT id, journey_id
                    FROM simulation_scenarios
                    WHERE journey_id IN ({placeholders})
                      AND traffic_condition = ?
                      AND weather_condition = ?
                      AND ABS(demand_multiplier - ?) < 0.001
                    ORDER BY id DESC
                    """,
                    [*source_ids, traffic, weather, float(demand)],
                ).fetchall()
                for sr in scen_rows:
                    jid_key = int(sr["journey_id"])
                    if jid_key not in scenario_map:
                        scenario_map[jid_key] = int(sr["id"])

            conn.execute(
                "DELETE FROM research_experiment_results WHERE experiment_id = ?",
                (experiment_id,),
            )

            for row in computed_rows:
                src_jid = row["source_journey_id"]
                fk_jid = src_jid if src_jid in existing_journeys else None
                linked_sid = scenario_map.get(src_jid) if fk_jid is not None else None
                conn.execute(
                    """
                    INSERT INTO research_experiment_results (
                        experiment_id, journey_id, source_journey_id, linked_scenario_id,
                        pickup_name, destination_name, route_index, route_name,
                        experiment_type, vehicle, provider, provider_model_label,
                        distance_km, baseline_duration_minutes, simulated_duration_minutes,
                        traffic_condition, weather_condition, demand_multiplier,
                        base_fare, distance_charge, time_charge, minimum_fare,
                        minimum_fare_applied, minimum_fare_adjustment,
                        demand_adjustment, additional_fixed_charges, final_fare,
                        breakdown_json, is_cheapest_in_group, recommendation_score,
                        model_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row["experiment_id"],
                        fk_jid,
                        src_jid,
                        linked_sid,
                        row["pickup_name"],
                        row["destination_name"],
                        row["route_index"],
                        row["route_name"],
                        row["experiment_type"],
                        row["vehicle"],
                        row["provider"],
                        row["provider_model_label"],
                        row["distance_km"],
                        row["baseline_duration_minutes"],
                        row["simulated_duration_minutes"],
                        row["traffic_condition"],
                        row["weather_condition"],
                        row["demand_multiplier"],
                        row["base_fare"],
                        row["distance_charge"],
                        row["time_charge"],
                        row["minimum_fare"],
                        row["minimum_fare_applied"],
                        row["minimum_fare_adjustment"],
                        row["demand_adjustment"],
                        row["additional_fixed_charges"],
                        row["final_fare"],
                        row["breakdown_json"],
                        row["is_cheapest_in_group"],
                        row["recommendation_score"],
                        row["model_version"],
                        row["created_at"],
                    ),
                )

            conn.execute(
                """
                UPDATE research_experiments
                SET status = 'completed',
                    recommendations_json = ?,
                    execution_summary_json = ?,
                    last_run_error = NULL,
                    run_count = run_count + 1,
                    executed_at = ?
                WHERE id = ?
                """,
                (
                    json.dumps(recommendations_by_group),
                    json.dumps(execution_summary),
                    now_iso,
                    experiment_id,
                ),
            )

        return self.get_experiment(experiment_id)

    def _serialize_experiment_summary(self, row: sqlite3.Row, result_count: int = 0) -> dict[str, Any]:
        journey_ids = json.loads(row["selected_journey_ids_json"])
        vehicles = json.loads(row["selected_vehicles_json"])
        providers = json.loads(row["selected_providers_json"])
        summary_meta = (
            json.loads(row["execution_summary_json"]) if row["execution_summary_json"] else None
        )
        return {
            "id": int(row["id"]),
            "experiment_name": row["experiment_name"],
            "experiment_type": row["experiment_type"],
            "status": row["status"],
            "journey_ids": journey_ids,
            "journeys_count": len(journey_ids),
            "vehicles": vehicles,
            "vehicle_names": [VEHICLE_METADATA.get(v, v.title()) for v in vehicles],
            "providers": providers,
            "provider_names": [
                PROVIDER_METADATA.get(p, (p.title(), ""))[0] for p in providers
            ],
            "traffic_condition": row["traffic_condition"],
            "weather_condition": row["weather_condition"],
            "traffic_multiplier": row["traffic_multiplier"],
            "weather_multiplier": row["weather_multiplier"],
            "demand_multiplier": row["demand_multiplier"],
            "app_version": row["app_version"],
            "fare_model_version": row["fare_model_version"],
            "run_count": int(row["run_count"]),
            "result_count": result_count,
            "execution_summary": summary_meta,
            "last_run_error": row["last_run_error"],
            "created_at": row["created_at"],
            "executed_at": row["executed_at"],
            "is_estimate": True,
        }

    def list_experiments(self, experiment_type: str | None = None, limit: int = 50) -> dict[str, Any]:
        """List saved research experiments ordered newest-first."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 200:
            raise ResearchValidationError("Parameter 'limit' must be an integer between 1 and 200.")

        where_sql = ""
        params: list[Any] = []
        if experiment_type is not None and str(experiment_type).strip() != "":
            cleaned = self._validate_experiment_type(experiment_type)
            where_sql = "WHERE e.experiment_type = ?"
            params.append(cleaned)

        with self.db.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT e.*,
                       (SELECT COUNT(*) FROM research_experiment_results r WHERE r.experiment_id = e.id) AS result_count
                FROM research_experiments e
                {where_sql}
                ORDER BY e.created_at DESC, e.id DESC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()

        experiments = [
            self._serialize_experiment_summary(r, result_count=int(r["result_count"]))
            for r in rows
        ]
        return {
            "total": len(experiments),
            "experiments": experiments,
            "disclaimer": ESTIMATION_DISCLAIMER,
        }

    def get_experiment(self, experiment_id: Any) -> dict[str, Any]:
        """Return full experiment configuration, snapshot metadata, results, and recommendations."""
        if isinstance(experiment_id, bool) or not isinstance(experiment_id, int) or experiment_id < 1:
            raise ResearchValidationError("Experiment ID must be a positive integer.")

        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM research_experiments WHERE id = ?",
                (experiment_id,),
            ).fetchone()
            if row is None:
                raise ResearchNotFoundError(f"Experiment #{experiment_id} was not found.")

            res_rows = conn.execute(
                """
                SELECT * FROM research_experiment_results
                WHERE experiment_id = ?
                ORDER BY source_journey_id ASC, vehicle ASC, id ASC
                """,
                (experiment_id,),
            ).fetchall()

        results = [
            {
                "id": int(r["id"]),
                "experiment_id": int(r["experiment_id"]),
                "journey_id": r["journey_id"],
                "source_journey_id": int(r["source_journey_id"]),
                "linked_scenario_id": r["linked_scenario_id"],
                "pickup_name": r["pickup_name"],
                "destination_name": r["destination_name"],
                "route_index": int(r["route_index"]),
                "route_name": r["route_name"],
                "experiment_type": r["experiment_type"],
                "vehicle": r["vehicle"],
                "vehicle_name": VEHICLE_METADATA.get(r["vehicle"], r["vehicle"].title()),
                "provider": r["provider"],
                "provider_name": PROVIDER_METADATA.get(r["provider"], (r["provider"].title(), ""))[0],
                "provider_model_label": r["provider_model_label"],
                "distance_km": r["distance_km"],
                "baseline_duration_minutes": r["baseline_duration_minutes"],
                "simulated_duration_minutes": r["simulated_duration_minutes"],
                "traffic_condition": r["traffic_condition"],
                "weather_condition": r["weather_condition"],
                "demand_multiplier": r["demand_multiplier"],
                "base_fare": r["base_fare"],
                "distance_charge": r["distance_charge"],
                "time_charge": r["time_charge"],
                "minimum_fare": r["minimum_fare"],
                "minimum_fare_applied": bool(r["minimum_fare_applied"]),
                "minimum_fare_adjustment": r["minimum_fare_adjustment"],
                "demand_adjustment": r["demand_adjustment"],
                "additional_fixed_charges": r["additional_fixed_charges"],
                "final_fare": r["final_fare"],
                "breakdown": json.loads(r["breakdown_json"]),
                "is_cheapest_in_group": bool(r["is_cheapest_in_group"]),
                "recommendation_score": r["recommendation_score"],
                "model_version": r["model_version"],
                "created_at": r["created_at"],
                "is_estimate": True,
            }
            for r in res_rows
        ]

        detail = self._serialize_experiment_summary(row, result_count=len(results))
        detail["journey_snapshots"] = json.loads(row["journey_snapshots_json"])
        detail["assumptions"] = json.loads(row["assumptions_json"])
        detail["recommendations"] = (
            json.loads(row["recommendations_json"]) if row["recommendations_json"] else []
        )
        detail["results"] = results
        detail["disclaimer"] = ESTIMATION_DISCLAIMER
        return detail

    def delete_experiment(self, experiment_id: Any) -> dict[str, Any]:
        """Safely delete an experiment and cascade-remove its result rows."""
        if isinstance(experiment_id, bool) or not isinstance(experiment_id, int) or experiment_id < 1:
            raise ResearchValidationError("Experiment ID must be a positive integer.")

        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT id, experiment_name FROM research_experiments WHERE id = ?",
                (experiment_id,),
            ).fetchone()
            if existing is None:
                raise ResearchNotFoundError(f"Experiment #{experiment_id} was not found.")
            conn.execute("DELETE FROM research_experiments WHERE id = ?", (experiment_id,))

        return {
            "deleted_experiment_id": int(existing["id"]),
            "experiment_name": existing["experiment_name"],
        }

    def _aggregate_mode_analysis(
        self,
        conn: sqlite3.Connection,
        exp_type: str,
    ) -> dict[str, Any]:
        """Aggregate comparable statistics strictly for one experiment_type ('baseline' or 'simulated')."""
        base_rows = conn.execute(
            """
            SELECT r.*
            FROM research_experiment_results r
            INNER JOIN research_experiments e ON e.id = r.experiment_id
            WHERE e.status = 'completed' AND r.experiment_type = ?
            ORDER BY r.experiment_id ASC, r.source_journey_id ASC, r.vehicle ASC, r.id ASC
            """,
            (exp_type,),
        ).fetchall()

        if not base_rows:
            empty_payload: dict[str, Any] = {
                "has_data": False,
                "sample_count": 0,
                "experiment_count": 0,
                "by_vehicle": [],
                "cheapest_model_by_vehicle": [],
                "potential_savings": {
                    "comparable_groups_count": 0,
                    "average_savings_inr": None,
                    "max_savings_inr": None,
                    "by_vehicle": [],
                },
            }
            if exp_type == "baseline":
                empty_payload["average_baseline_duration_minutes"] = None
            else:
                empty_payload["duration_impact"] = {
                    "route_observations": 0,
                    "average_baseline_duration_minutes": None,
                    "average_simulated_duration_minutes": None,
                    "average_additional_delay_minutes": None,
                    "average_delay_percentage": None,
                }
                empty_payload["by_traffic_condition"] = []
                empty_payload["by_weather_condition"] = []
                empty_payload["by_demand_multiplier"] = []
            return empty_payload

        exp_ids = {int(r["experiment_id"]) for r in base_rows}

        # Deduplicate route-level duration metrics per (experiment_id, source_journey_id)
        unique_route_obs: dict[tuple[int, int], sqlite3.Row] = {}
        for r in base_rows:
            key = (int(r["experiment_id"]), int(r["source_journey_id"]))
            if key not in unique_route_obs:
                unique_route_obs[key] = r

        # Per-vehicle & per-provider comparable fare aggregations
        by_vehicle: list[dict[str, Any]] = []
        for v_id in VEHICLE_ORDER:
            v_rows = [r for r in base_rows if r["vehicle"] == v_id]
            if not v_rows:
                by_vehicle.append(
                    {
                        "vehicle": v_id,
                        "vehicle_name": VEHICLE_METADATA[v_id],
                        "has_data": False,
                        "sample_count": 0,
                        "providers": [],
                    }
                )
                continue
            prov_stats: list[dict[str, Any]] = []
            for p_id in PROVIDER_ORDER:
                p_rows = [r for r in v_rows if r["provider"] == p_id]
                if not p_rows:
                    continue
                fares = [float(r["final_fare"]) for r in p_rows]
                prov_stats.append(
                    {
                        "provider": p_id,
                        "provider_name": PROVIDER_METADATA[p_id][0],
                        "model_label": PROVIDER_METADATA[p_id][1],
                        "sample_count": len(fares),
                        "average_fare": round(sum(fares) / len(fares), 2),
                        "min_fare": round(min(fares), 2),
                        "max_fare": round(max(fares), 2),
                    }
                )
            by_vehicle.append(
                {
                    "vehicle": v_id,
                    "vehicle_name": VEHICLE_METADATA[v_id],
                    "has_data": bool(prov_stats),
                    "sample_count": len(v_rows),
                    "providers": prov_stats,
                }
            )

        # Comparable (experiment_id, source_journey_id, vehicle) groups with >= 2 providers
        groups: dict[tuple[int, int, str], list[sqlite3.Row]] = {}
        for r in base_rows:
            g_key = (int(r["experiment_id"]), int(r["source_journey_id"]), r["vehicle"])
            groups.setdefault(g_key, []).append(r)

        savings_all: list[float] = []
        savings_by_vehicle: dict[str, list[float]] = {v: [] for v in VEHICLE_ORDER}
        cheapest_wins_by_vehicle: dict[str, dict[str, int]] = {
            v: {p: 0 for p in PROVIDER_ORDER} for v in VEHICLE_ORDER
        }
        comparable_counts_by_vehicle: dict[str, int] = {v: 0 for v in VEHICLE_ORDER}

        for (_, _, v_id), g_rows in groups.items():
            distinct_providers = {r["provider"] for r in g_rows}
            if len(distinct_providers) < 2:
                continue
            fares = [float(r["final_fare"]) for r in g_rows]
            min_f = min(fares)
            max_f = max(fares)
            spread = max(0.0, round(max_f - min_f, 2))
            savings_all.append(spread)
            savings_by_vehicle[v_id].append(spread)
            comparable_counts_by_vehicle[v_id] += 1
            for r in g_rows:
                if float(r["final_fare"]) == min_f and r["provider"] in cheapest_wins_by_vehicle[v_id]:
                    cheapest_wins_by_vehicle[v_id][r["provider"]] += 1

        cheapest_by_vehicle = []
        savings_vehicle_summary = []
        for v_id in VEHICLE_ORDER:
            comp_cnt = comparable_counts_by_vehicle[v_id]
            wins = cheapest_wins_by_vehicle[v_id]
            best_win_count = max(wins.values()) if wins else 0
            winners = [p for p, c in wins.items() if c == best_win_count and c > 0]
            cheapest_by_vehicle.append(
                {
                    "vehicle": v_id,
                    "vehicle_name": VEHICLE_METADATA[v_id],
                    "comparable_groups_count": comp_cnt,
                    "top_providers": [PROVIDER_METADATA[p][0] for p in winners],
                    "provider_win_counts": {
                        PROVIDER_METADATA[p][0]: wins[p] for p in PROVIDER_ORDER if wins[p] > 0
                    },
                }
            )
            v_sav = savings_by_vehicle[v_id]
            savings_vehicle_summary.append(
                {
                    "vehicle": v_id,
                    "vehicle_name": VEHICLE_METADATA[v_id],
                    "comparable_groups_count": len(v_sav),
                    "average_savings_inr": round(sum(v_sav) / len(v_sav), 2) if v_sav else None,
                    "max_savings_inr": round(max(v_sav), 2) if v_sav else None,
                }
            )

        analysis: dict[str, Any] = {
            "has_data": True,
            "sample_count": len(base_rows),
            "experiment_count": len(exp_ids),
            "route_observations": len(unique_route_obs),
            "by_vehicle": by_vehicle,
            "cheapest_model_by_vehicle": cheapest_by_vehicle,
            "potential_savings": {
                "comparable_groups_count": len(savings_all),
                "average_savings_inr": (
                    round(sum(savings_all) / len(savings_all), 2) if savings_all else None
                ),
                "max_savings_inr": round(max(savings_all), 2) if savings_all else None,
                "by_vehicle": savings_vehicle_summary,
            },
        }

        if exp_type == "baseline":
            durs = [float(r["baseline_duration_minutes"]) for r in unique_route_obs.values()]
            analysis["average_baseline_duration_minutes"] = round(sum(durs) / len(durs), 1)
            return analysis

        # Simulated-only metrics
        sim_route_obs = list(unique_route_obs.values())
        base_durs = [float(r["baseline_duration_minutes"]) for r in sim_route_obs]
        sim_durs = [
            float(r["simulated_duration_minutes"])
            for r in sim_route_obs
            if r["simulated_duration_minutes"] is not None
        ]
        delays = [
            max(0.0, float(r["simulated_duration_minutes"]) - float(r["baseline_duration_minutes"]))
            for r in sim_route_obs
            if r["simulated_duration_minutes"] is not None
        ]
        delay_pcts = [
            (
                ((float(r["simulated_duration_minutes"]) - float(r["baseline_duration_minutes"]))
                 / float(r["baseline_duration_minutes"])) * 100.0
            )
            for r in sim_route_obs
            if r["simulated_duration_minutes"] is not None and float(r["baseline_duration_minutes"]) > 0
        ]
        analysis["duration_impact"] = {
            "route_observations": len(sim_route_obs),
            "average_baseline_duration_minutes": round(sum(base_durs) / len(base_durs), 1),
            "average_simulated_duration_minutes": (
                round(sum(sim_durs) / len(sim_durs), 1) if sim_durs else None
            ),
            "average_additional_delay_minutes": (
                round(sum(delays) / len(delays), 1) if delays else None
            ),
            "average_delay_percentage": (
                round(sum(delay_pcts) / len(delay_pcts), 1) if delay_pcts else 0.0
            ),
        }

        def _condition_breakdown(keys_order: list[str] | tuple[str, ...], field: str, label_fn) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            for key_val in keys_order:
                cond_rows = [r for r in base_rows if str(r[field]) == str(key_val)]
                if not cond_rows:
                    out.append(
                        {
                            "condition": key_val,
                            "label": label_fn(key_val),
                            "has_data": False,
                            "sample_count": 0,
                            "route_observations": 0,
                            "by_vehicle": [],
                        }
                    )
                    continue
                route_map = {
                    (int(r["experiment_id"]), int(r["source_journey_id"])): r for r in cond_rows
                }
                c_base = [float(r["baseline_duration_minutes"]) for r in route_map.values()]
                c_sim = [
                    float(r["simulated_duration_minutes"])
                    for r in route_map.values()
                    if r["simulated_duration_minutes"] is not None
                ]
                c_delay = [
                    max(0.0, float(r["simulated_duration_minutes"]) - float(r["baseline_duration_minutes"]))
                    for r in route_map.values()
                    if r["simulated_duration_minutes"] is not None
                ]
                veh_list = []
                for v_id in VEHICLE_ORDER:
                    vr = [r for r in cond_rows if r["vehicle"] == v_id]
                    if not vr:
                        continue
                    v_fares = [float(r["final_fare"]) for r in vr]
                    veh_list.append(
                        {
                            "vehicle": v_id,
                            "vehicle_name": VEHICLE_METADATA[v_id],
                            "sample_count": len(v_fares),
                            "average_fare": round(sum(v_fares) / len(v_fares), 2),
                        }
                    )
                out.append(
                    {
                        "condition": key_val,
                        "label": label_fn(key_val),
                        "has_data": True,
                        "sample_count": len(cond_rows),
                        "route_observations": len(route_map),
                        "average_baseline_duration_minutes": round(sum(c_base) / len(c_base), 1),
                        "average_simulated_duration_minutes": (
                            round(sum(c_sim) / len(c_sim), 1) if c_sim else None
                        ),
                        "average_additional_delay_minutes": (
                            round(sum(c_delay) / len(c_delay), 1) if c_delay else None
                        ),
                        "by_vehicle": veh_list,
                    }
                )
            return out

        analysis["by_traffic_condition"] = _condition_breakdown(
            TRAFFIC_ORDER, "traffic_condition", lambda x: str(x).title()
        )
        analysis["by_weather_condition"] = _condition_breakdown(
            WEATHER_ORDER, "weather_condition", lambda x: str(x).title()
        )

        distinct_demands = sorted({round(float(r["demand_multiplier"]), 2) for r in base_rows})
        demand_groups: list[dict[str, Any]] = []
        for dm in distinct_demands:
            dm_rows = [r for r in base_rows if round(float(r["demand_multiplier"]), 2) == dm]
            veh_list = []
            for v_id in VEHICLE_ORDER:
                vr = [r for r in dm_rows if r["vehicle"] == v_id]
                if not vr:
                    continue
                v_fares = [float(r["final_fare"]) for r in vr]
                veh_list.append(
                    {
                        "vehicle": v_id,
                        "vehicle_name": VEHICLE_METADATA[v_id],
                        "sample_count": len(v_fares),
                        "average_fare": round(sum(v_fares) / len(v_fares), 2),
                    }
                )
            demand_groups.append(
                {
                    "demand_multiplier": dm,
                    "label": f"{dm:.2f}x",
                    "sample_count": len(dm_rows),
                    "by_vehicle": veh_list,
                }
            )
        analysis["by_demand_multiplier"] = demand_groups
        return analysis

    def get_research_analysis(self) -> dict[str, Any]:
        """Compute strictly separated baseline and simulated experimental analytics."""
        with self.db.connection() as conn:
            exp_rows = conn.execute(
                "SELECT id, experiment_type, status FROM research_experiments"
            ).fetchall()
            total_exps = len(exp_rows)
            completed_exps = sum(1 for r in exp_rows if r["status"] == "completed")
            baseline_exps = sum(
                1 for r in exp_rows if r["status"] == "completed" and r["experiment_type"] == "baseline"
            )
            simulated_exps = sum(
                1 for r in exp_rows if r["status"] == "completed" and r["experiment_type"] == "simulated"
            )

            res_counts = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_rows,
                    SUM(CASE WHEN experiment_type = 'baseline' THEN 1 ELSE 0 END) AS baseline_rows,
                    SUM(CASE WHEN experiment_type = 'simulated' THEN 1 ELSE 0 END) AS simulated_rows,
                    COUNT(DISTINCT source_journey_id) AS distinct_journeys
                FROM research_experiment_results
                """
            ).fetchone()

            baseline_analysis = self._aggregate_mode_analysis(conn, "baseline")
            simulated_analysis = self._aggregate_mode_analysis(conn, "simulated")

        return {
            "has_data": bool(baseline_analysis["has_data"] or simulated_analysis["has_data"]),
            "currency": CURRENCY_CODE,
            "currency_symbol": CURRENCY_SYMBOL,
            "is_estimate": True,
            "disclaimer": ESTIMATION_DISCLAIMER,
            "simulation_disclaimer": SIMULATION_DISCLAIMER,
            "methodology_note": (
                "Baseline and simulated experimental observations are aggregated strictly separately "
                "and never pooled. Provider averages are grouped per vehicle category (Bike, Auto, Cab) "
                "with explicit sample counts (n)."
            ),
            "overview": {
                "total_experiments": total_exps,
                "completed_experiments": completed_exps,
                "baseline_experiments": baseline_exps,
                "simulated_experiments": simulated_exps,
                "total_result_rows": int(res_counts["total_rows"] or 0) if res_counts else 0,
                "baseline_result_rows": int(res_counts["baseline_rows"] or 0) if res_counts else 0,
                "simulated_result_rows": int(res_counts["simulated_rows"] or 0) if res_counts else 0,
                "distinct_journeys_tested": int(res_counts["distinct_journeys"] or 0) if res_counts else 0,
            },
            "baseline_analysis": baseline_analysis,
            "simulated_analysis": simulated_analysis,
        }

    def export_csv(
        self,
        *,
        export_kind: str = "results",
        experiment_id: int | None = None,
        experiment_type: str | None = None,
    ) -> tuple[bytes, str]:
        """Generate Excel-safe UTF-8 BOM CSV bytes and filename for summary or results."""
        kind = (export_kind or "results").strip().lower()
        if kind not in ("summary", "results"):
            raise ResearchValidationError("CSV export type must be 'summary' or 'results'.")

        cleaned_type: str | None = None
        if experiment_type is not None and str(experiment_type).strip() != "":
            cleaned_type = self._validate_experiment_type(experiment_type)

        if experiment_id is not None:
            if isinstance(experiment_id, bool) or not isinstance(experiment_id, int) or experiment_id < 1:
                raise ResearchValidationError("Experiment ID must be a positive integer.")

        with self.db.connection() as conn:
            if experiment_id is not None:
                exp_check = conn.execute(
                    "SELECT id FROM research_experiments WHERE id = ?",
                    (experiment_id,),
                ).fetchone()
                if exp_check is None:
                    raise ResearchNotFoundError(f"Experiment #{experiment_id} was not found.")

            buf = io.StringIO(newline="")
            writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL)

            if kind == "summary":
                writer.writerow(SUMMARY_CSV_HEADERS)
                where_parts: list[str] = []
                params: list[Any] = []
                if experiment_id is not None:
                    where_parts.append("id = ?")
                    params.append(experiment_id)
                if cleaned_type is not None:
                    where_parts.append("experiment_type = ?")
                    params.append(cleaned_type)
                where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
                rows = conn.execute(
                    f"SELECT * FROM research_experiments {where_sql} ORDER BY id ASC",
                    params,
                ).fetchall()
                for r in rows:
                    j_ids = json.loads(r["selected_journey_ids_json"])
                    v_list = json.loads(r["selected_vehicles_json"])
                    p_list = json.loads(r["selected_providers_json"])
                    writer.writerow(
                        [
                            int(r["id"]),
                            sanitize_csv_cell(r["experiment_name"]),
                            sanitize_csv_cell(r["created_at"]),
                            sanitize_csv_cell(r["experiment_type"]),
                            sanitize_csv_cell(r["status"]),
                            len(j_ids),
                            sanitize_csv_cell(", ".join(VEHICLE_METADATA.get(v, v) for v in v_list)),
                            sanitize_csv_cell(
                                ", ".join(PROVIDER_METADATA.get(p, (p, ""))[1] for p in p_list)
                            ),
                            sanitize_csv_cell(r["traffic_condition"]),
                            sanitize_csv_cell(r["weather_condition"]),
                            _safe_float(r["demand_multiplier"], 2),
                            sanitize_csv_cell(r["fare_model_version"]),
                        ]
                    )
                filename = (
                    f"ridecompare_experiment_{experiment_id}_summary.csv"
                    if experiment_id is not None
                    else "ridecompare_research_experiments_summary.csv"
                )
            else:
                writer.writerow(RESULTS_CSV_HEADERS)
                where_parts = []
                params = []
                if experiment_id is not None:
                    where_parts.append("r.experiment_id = ?")
                    params.append(experiment_id)
                if cleaned_type is not None:
                    where_parts.append("r.experiment_type = ?")
                    params.append(cleaned_type)
                where_sql = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
                rows = conn.execute(
                    f"""
                    SELECT r.*
                    FROM research_experiment_results r
                    INNER JOIN research_experiments e ON e.id = r.experiment_id
                    {where_sql}
                    ORDER BY r.experiment_id ASC, r.source_journey_id ASC, r.vehicle ASC, r.id ASC
                    """,
                    params,
                ).fetchall()
                for r in rows:
                    writer.writerow(
                        [
                            int(r["experiment_id"]),
                            int(r["source_journey_id"]),
                            sanitize_csv_cell(r["pickup_name"]),
                            sanitize_csv_cell(r["destination_name"]),
                            sanitize_csv_cell(VEHICLE_METADATA.get(r["vehicle"], r["vehicle"])),
                            sanitize_csv_cell(r["provider_model_label"]),
                            _safe_float(r["distance_km"], 2),
                            _safe_float(r["baseline_duration_minutes"], 1),
                            (
                                _safe_float(r["simulated_duration_minutes"], 1)
                                if r["simulated_duration_minutes"] is not None
                                else ""
                            ),
                            sanitize_csv_cell(r["traffic_condition"]),
                            sanitize_csv_cell(r["weather_condition"]),
                            _safe_float(r["demand_multiplier"], 2),
                            _safe_float(r["base_fare"], 2),
                            _safe_float(r["distance_charge"], 2),
                            _safe_float(r["time_charge"], 2),
                            _safe_float(r["minimum_fare_adjustment"], 2),
                            _safe_float(r["demand_adjustment"], 2),
                            _safe_float(r["additional_fixed_charges"], 2),
                            _safe_float(r["final_fare"], 2),
                            sanitize_csv_cell(r["model_version"]),
                        ]
                    )
                filename = (
                    f"ridecompare_experiment_{experiment_id}_results.csv"
                    if experiment_id is not None
                    else "ridecompare_research_experiment_results.csv"
                )

        # Prefix UTF-8 BOM so Microsoft Excel opens currency symbols (₹) cleanly
        csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
        return csv_bytes, filename
