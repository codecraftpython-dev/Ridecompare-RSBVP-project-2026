"""SQLite persistence service for saving and retrieving RideCompare journeys."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import sqlite3
from typing import Any

from ridecompare.db.database import DatabaseManager
from ridecompare.pricing_config import ESTIMATION_DISCLAIMER, PROVIDER_METADATA
from ridecompare.services.fare_service import FareService, FareValidationError
from ridecompare.services.feasibility_service import FeasibilityError, FeasibilityService
from ridecompare.services.geo_validation import CoordinateValidationError, validate_coordinates
from ridecompare.services.recommendation_service import (
    RecommendationService,
    RecommendationValidationError,
)
from ridecompare.services.simulation_service import (
    SimulationService,
    SimulationValidationError,
)

FARE_MODEL_VERSION = "m4-illustrative-v1"
_DUPLICATE_WINDOW_SECONDS = 60


class HistoryValidationError(ValueError):
    """Raised when a journey history request payload fails validation."""


class HistoryNotFoundError(LookupError):
    """Raised when a requested journey ID does not exist in SQLite."""


class DuplicateJourneyError(RuntimeError):
    """Raised when an identical or already-submitted journey comparison is detected."""


class HistoryService:
    """Validates, stores, and queries completed ride comparisons and scenarios."""

    def __init__(
        self,
        db_manager: DatabaseManager,
        fare_service: FareService | None = None,
        recommendation_service: RecommendationService | None = None,
        simulation_service: SimulationService | None = None,
        feasibility_service: FeasibilityService | None = None,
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

    @staticmethod
    def _validate_place(place: Any, label: str) -> tuple[str, float, float]:
        if not isinstance(place, dict):
            raise HistoryValidationError(f"Parameter '{label}' must be an object with a 'name'.")
        name = str(place.get("name") or place.get("display_name") or "").strip()
        if not name:
            raise HistoryValidationError(f"Missing {label} location name.")
        if len(name) > 300:
            raise HistoryValidationError(f"{label.title()} location name exceeds 300 characters.")

        lat_raw = place.get("latitude")
        lon_raw = place.get("longitude")
        try:
            lat, lon = validate_coordinates(lat_raw, lon_raw, label=label)
        except CoordinateValidationError as exc:
            raise HistoryValidationError(str(exc)) from exc
        return name, round(lat, 6), round(lon, 6)

    @staticmethod
    def _validate_submission_token(token: Any) -> str | None:
        if token is None:
            return None
        if not isinstance(token, str):
            raise HistoryValidationError("Parameter 'submission_token' must be a string.")
        cleaned = token.strip()
        if not cleaned:
            return None
        if len(cleaned) < 4 or len(cleaned) > 128:
            raise HistoryValidationError("Parameter 'submission_token' must be 4–128 characters.")
        return cleaned

    @staticmethod
    def _build_fingerprint(
        pickup_name: str,
        destination_name: str,
        routes: list[dict[str, Any]],
        selected_route_index: int,
        vehicle: str,
        demand_multiplier: float,
        sim_spec: tuple[str, str, float] | None,
    ) -> str:
        canonical = {
            "pickup": pickup_name.lower(),
            "destination": destination_name.lower(),
            "routes": [
                {
                    "idx": r["route_index"],
                    "name": r["route_name"],
                    "km": r["distance_km"],
                    "min": r["duration_minutes"],
                }
                for r in routes
            ],
            "selected_route_index": selected_route_index,
            "vehicle": vehicle,
            "demand_multiplier": demand_multiplier,
            "simulation": sim_spec,
        }
        encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _reject_if_demo_payload(payload: dict[str, Any]) -> None:
        """Strictly block Offline Demo Mode data from entering SQLite Journey History or Research datasets."""
        def _has_demo_marker(obj: Any) -> bool:
            if not isinstance(obj, dict):
                return False
            if obj.get("is_demo") is True:
                return True
            if str(obj.get("data_source") or "").strip().lower() == "demo_sample":
                return True
            if str(obj.get("provider") or "").strip().lower() == "demo_sample":
                return True
            if obj.get("demo_id"):
                return True
            return False

        if _has_demo_marker(payload):
            raise HistoryValidationError(
                "Offline Demo Mode journeys are illustrative exhibition samples and cannot be saved to Journey History."
            )
        for nested_key in ("pickup", "destination", "route", "simulation"):
            if _has_demo_marker(payload.get(nested_key)):
                raise HistoryValidationError(
                    "Offline Demo Mode journeys are illustrative exhibition samples and cannot be saved to Journey History."
                )
        raw_routes = payload.get("routes")
        if isinstance(raw_routes, list) and any(_has_demo_marker(r) for r in raw_routes):
            raise HistoryValidationError(
                "Offline Demo Mode journeys are illustrative exhibition samples and cannot be saved to Journey History."
            )

    def save_journey(self, payload: Any) -> dict[str, Any]:
        """Validate a completed comparison (+ optional non-stale simulation) and persist atomically."""
        if not isinstance(payload, dict):
            raise HistoryValidationError("Request body must be a valid JSON object.")

        self._reject_if_demo_payload(payload)

        pickup_name, p_lat, p_lon = self._validate_place(payload.get("pickup"), "pickup")
        dest_name, d_lat, d_lon = self._validate_place(payload.get("destination"), "destination")
        submission_token = self._validate_submission_token(payload.get("submission_token"))

        pickup_geo = dict(payload.get("pickup"))
        pickup_geo["latitude"] = p_lat
        pickup_geo["longitude"] = p_lon
        dest_geo = dict(payload.get("destination"))
        dest_geo["latitude"] = d_lat
        dest_geo["longitude"] = d_lon
        try:
            self.feasibility_service.validate_geography(
                pickup_geo, dest_geo, require_coordinates=True
            )
        except FeasibilityError as exc:
            raise HistoryValidationError(str(exc)) from exc

        vehicle_raw = payload.get("vehicle")
        if vehicle_raw is None and "vehicle_category" in payload:
            vehicle_raw = payload.get("vehicle_category")

        try:
            validated_vehicle = self.fare_service.validate_vehicle(vehicle_raw)
            validated_demand = self.fare_service.validate_demand_multiplier(
                payload.get("demand_multiplier")
            )
        except FareValidationError as exc:
            raise HistoryValidationError(str(exc)) from exc

        routes_raw = payload.get("routes")
        try:
            validated_routes = self.simulation_service._validate_routes(routes_raw)
        except SimulationValidationError as exc:
            raise HistoryValidationError(str(exc)) from exc

        selected_route_index = payload.get("selected_route_index")
        route_by_idx = {r["route_index"]: r for r in validated_routes}
        if selected_route_index is None:
            selected_route_index = validated_routes[0]["route_index"]
        elif isinstance(selected_route_index, bool) or not isinstance(selected_route_index, int):
            raise HistoryValidationError("Parameter 'selected_route_index' must be an integer.")
        elif selected_route_index not in route_by_idx:
            raise HistoryValidationError(
                f"Selected route_index {selected_route_index} is not present in routes."
            )

        active_route = route_by_idx[selected_route_index]

        try:
            self.feasibility_service.require_vehicle_eligible(
                validated_vehicle,
                active_route["_distance_dec"],
                active_route["_duration_dec"],
            )
            eligible_rec_routes, _ = self.feasibility_service.evaluate_route_candidates(
                [
                    {
                        "route_index": r["route_index"],
                        "route_name": r["route_name"],
                        "distance_km": r["_distance_dec"],
                        "duration_minutes": r["_duration_dec"],
                    }
                    for r in validated_routes
                ],
                validated_vehicle,
            )
        except FeasibilityError as exc:
            raise HistoryValidationError(str(exc)) from exc

        eligibility_summary = self.feasibility_service.evaluate_all_vehicles(
            active_route["_distance_dec"],
            active_route["_duration_dec"],
        )
        eligible_vehicles_set = set(eligibility_summary["eligible_vehicles"])

        # Recompute authoritative baseline fare breakdown and recommendations server-side
        baseline_compare = self.fare_service.calculate_all_combinations(
            distance_km=active_route["_distance_dec"],
            duration_minutes=active_route["_duration_dec"],
            demand_multiplier=validated_demand,
            selected_vehicle=validated_vehicle,
        )
        try:
            baseline_recs = self.recommendation_service.recommend(
                routes=eligible_rec_routes,
                vehicle=validated_vehicle,
                demand_multiplier=validated_demand,
            )
        except RecommendationValidationError as exc:
            raise HistoryValidationError(str(exc)) from exc

        # Optional associated simulation scenario (must be valid and non-stale)
        raw_sim = payload.get("simulation")
        sim_result: dict[str, Any] | None = None
        sim_spec: tuple[str, str, float] | None = None
        if raw_sim is not None:
            if not isinstance(raw_sim, dict):
                raise HistoryValidationError("Parameter 'simulation' must be a JSON object.")
            if raw_sim.get("is_stale") is True:
                raise HistoryValidationError(
                    "Cannot save stale simulation results. Re-run simulation before saving."
                )
            sim_traffic = raw_sim.get("traffic") or raw_sim.get("traffic_condition")
            sim_weather = raw_sim.get("weather") or raw_sim.get("weather_condition")
            sim_demand = (
                raw_sim.get("demand_multiplier")
                if "demand_multiplier" in raw_sim
                else validated_demand
            )
            try:
                sim_result = self.simulation_service.simulate(
                    routes=eligible_rec_routes,
                    vehicle=validated_vehicle,
                    traffic=sim_traffic,
                    weather=sim_weather,
                    demand_multiplier=sim_demand,
                    selected_route_index=selected_route_index,
                )
            except SimulationValidationError as exc:
                raise HistoryValidationError(f"Invalid simulation payload: {exc}") from exc

            sim_spec = (
                sim_result["scenario"]["traffic"],
                sim_result["scenario"]["weather"],
                sim_result["scenario"]["demand_multiplier"],
            )

        demand_float = float(validated_demand)
        fingerprint = self._build_fingerprint(
            pickup_name,
            dest_name,
            validated_routes,
            selected_route_index,
            validated_vehicle,
            demand_float,
            sim_spec,
        )

        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        dup_cutoff_iso = (now_dt - timedelta(seconds=_DUPLICATE_WINDOW_SECONDS)).isoformat()

        routes_snapshot = [
            {
                "route_index": r["route_index"],
                "route_label": r["route_label"],
                "route_name": r["route_name"],
                "distance_km": r["distance_km"],
                "duration_minutes": r["duration_minutes"],
            }
            for r in validated_routes
        ]

        try:
            with self.db.transaction() as conn:
                if submission_token is not None:
                    existing_token = conn.execute(
                        "SELECT id FROM journeys WHERE submission_token = ?",
                        (submission_token,),
                    ).fetchone()
                    if existing_token is not None:
                        raise DuplicateJourneyError(
                            f"This comparison was already saved (Journey #{existing_token['id']})."
                        )

                existing_recent = conn.execute(
                    """
                    SELECT id FROM journeys
                    WHERE comparison_fingerprint = ? AND created_at >= ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (fingerprint, dup_cutoff_iso),
                ).fetchone()
                if existing_recent is not None:
                    raise DuplicateJourneyError(
                        f"Duplicate journey submission blocked (already saved as Journey #{existing_recent['id']})."
                    )

                cur = conn.execute(
                    """
                    INSERT INTO journeys (
                        submission_token, comparison_fingerprint,
                        pickup_name, destination_name,
                        pickup_lat, pickup_lon, destination_lat, destination_lon,
                        selected_route_index, route_name, routes_evaluated,
                        distance_km, baseline_duration_minutes,
                        selected_vehicle, demand_multiplier, fare_model_version,
                        cheapest_summary_json, fastest_summary_json, best_overall_summary_json,
                        routes_snapshot_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        submission_token,
                        fingerprint,
                        pickup_name,
                        dest_name,
                        p_lat,
                        p_lon,
                        d_lat,
                        d_lon,
                        selected_route_index,
                        active_route["route_name"],
                        len(validated_routes),
                        active_route["distance_km"],
                        active_route["duration_minutes"],
                        validated_vehicle,
                        demand_float,
                        FARE_MODEL_VERSION,
                        json.dumps(baseline_recs["cheapest"]),
                        json.dumps(baseline_recs["fastest"]),
                        json.dumps(baseline_recs["best_overall"]),
                        json.dumps(routes_snapshot),
                        now_iso,
                    ),
                )
                journey_id = int(cur.lastrowid)

                for item in baseline_compare["results"]:
                    if item["vehicle"] not in eligible_vehicles_set:
                        continue
                    b = item["breakdown"]
                    conn.execute(
                        """
                        INSERT INTO fare_results (
                            journey_id, provider, provider_model_label, vehicle,
                            is_selected_vehicle, estimated_fare, base_fare,
                            distance_charge, time_charge, minimum_fare,
                            minimum_fare_applied, minimum_fare_adjustment,
                            demand_multiplier, demand_adjustment,
                            additional_fixed_charges, final_fare
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            journey_id,
                            item["provider"],
                            item["provider_model_label"],
                            item["vehicle"],
                            1 if item["vehicle"] == validated_vehicle else 0,
                            item["estimated_fare"],
                            b["base_fare"],
                            b["distance_charge"],
                            b["time_charge"],
                            b["minimum_fare"],
                            1 if b["minimum_fare_applied"] else 0,
                            b["minimum_fare_adjustment"],
                            b["demand_multiplier"],
                            b["demand_adjustment"],
                            b["additional_fixed_charges"],
                            b["final_fare"],
                        ),
                    )

                if sim_result is not None:
                    sc = sim_result["scenario"]
                    mult = sim_result["multipliers"]
                    summary = sim_result["comparison_summary"]
                    sim_rec_snapshot = {
                        "cheapest": sim_result["simulated_recommendations"]["cheapest"],
                        "fastest": sim_result["simulated_recommendations"]["fastest"],
                        "best_overall": sim_result["simulated_recommendations"]["best_overall"],
                    }
                    sc_cur = conn.execute(
                        """
                        INSERT INTO simulation_scenarios (
                            journey_id, traffic_condition, weather_condition,
                            traffic_multiplier, weather_multiplier, demand_multiplier,
                            baseline_duration_minutes, simulated_duration_minutes,
                            additional_delay_minutes, delay_percentage,
                            impact_summary, simulated_recommendations_json, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            journey_id,
                            sc["traffic"],
                            sc["weather"],
                            mult["traffic_multiplier"],
                            mult["weather_multiplier"],
                            mult["demand_multiplier"],
                            summary["baseline_duration_minutes"],
                            summary["simulated_duration_minutes"],
                            summary["additional_delay_minutes"],
                            summary["delay_percentage"],
                            summary["impact_summary"],
                            json.dumps(sim_rec_snapshot),
                            now_iso,
                        ),
                    )
                    scenario_id = int(sc_cur.lastrowid)

                    for sim_item in sim_result["simulated_fare_results"]["active_route"]:
                        sb = sim_item["breakdown"]
                        conn.execute(
                            """
                            INSERT INTO scenario_fare_results (
                                scenario_id, provider, provider_model_label, vehicle,
                                estimated_fare, base_fare, distance_charge, time_charge,
                                minimum_fare_adjustment, demand_multiplier,
                                demand_adjustment, additional_fixed_charges,
                                final_fare, breakdown_json
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                scenario_id,
                                sim_item["provider"],
                                sim_item["provider_model_label"],
                                sim_item["vehicle"],
                                sim_item["estimated_fare"],
                                sb["base_fare"],
                                sb["distance_charge"],
                                sb["time_charge"],
                                sb["minimum_fare_adjustment"],
                                sb["demand_multiplier"],
                                sb["demand_adjustment"],
                                sb["additional_fixed_charges"],
                                sb["final_fare"],
                                json.dumps(sb),
                            ),
                        )
        except sqlite3.IntegrityError as exc:
            raise DuplicateJourneyError("This journey comparison has already been saved.") from exc

        return self.get_journey(journey_id)

    @staticmethod
    def _escape_like(term: str) -> str:
        return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

    def list_journeys(
        self,
        query: str | None = None,
        vehicle: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Return paginated saved journeys with baseline fares and recommendations."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1 or limit > 200:
            raise HistoryValidationError("Parameter 'limit' must be an integer between 1 and 200.")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise HistoryValidationError("Parameter 'offset' must be a non-negative integer.")

        where_clauses: list[str] = []
        params: list[Any] = []

        cleaned_vehicle: str | None = None
        if vehicle is not None and str(vehicle).strip() != "":
            try:
                cleaned_vehicle = self.fare_service.validate_vehicle(vehicle)
            except FareValidationError as exc:
                raise HistoryValidationError(str(exc)) from exc
            where_clauses.append("j.selected_vehicle = ?")
            params.append(cleaned_vehicle)

        cleaned_query = (query or "").strip()
        if cleaned_query:
            escaped = f"%{self._escape_like(cleaned_query)}%"
            where_clauses.append(
                "(j.pickup_name LIKE ? ESCAPE '\\' OR j.destination_name LIKE ? ESCAPE '\\' "
                "OR j.route_name LIKE ? ESCAPE '\\')"
            )
            params.extend([escaped, escaped, escaped])

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        with self.db.connection() as conn:
            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM journeys j {where_sql}",
                params,
            ).fetchone()
            total_count = int(total_row["cnt"]) if total_row else 0

            rows = conn.execute(
                f"""
                SELECT j.*,
                       (SELECT COUNT(*) FROM simulation_scenarios s WHERE s.journey_id = j.id) AS scenario_count
                FROM journeys j
                {where_sql}
                ORDER BY j.created_at DESC, j.id DESC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

            journey_ids = [int(r["id"]) for r in rows]
            fares_by_journey: dict[int, list[dict[str, Any]]] = {jid: [] for jid in journey_ids}
            if journey_ids:
                placeholders = ",".join("?" for _ in journey_ids)
                fare_rows = conn.execute(
                    f"""
                    SELECT * FROM fare_results
                    WHERE journey_id IN ({placeholders}) AND is_selected_vehicle = 1
                    ORDER BY id ASC
                    """,
                    journey_ids,
                ).fetchall()
                for fr in fare_rows:
                    fares_by_journey[int(fr["journey_id"])].append(
                        {
                            "provider": fr["provider"],
                            "provider_name": PROVIDER_METADATA.get(
                                fr["provider"], (fr["provider"].title(), "")
                            )[0],
                            "provider_model_label": fr["provider_model_label"],
                            "vehicle": fr["vehicle"],
                            "estimated_fare": fr["estimated_fare"],
                            "final_fare": fr["final_fare"],
                        }
                    )

        journeys: list[dict[str, Any]] = []
        for r in rows:
            jid = int(r["id"])
            scenario_count = int(r["scenario_count"])
            journeys.append(
                {
                    "id": jid,
                    "pickup_name": r["pickup_name"],
                    "destination_name": r["destination_name"],
                    "route_name": r["route_name"],
                    "selected_route_index": r["selected_route_index"],
                    "routes_evaluated": r["routes_evaluated"],
                    "distance_km": r["distance_km"],
                    "baseline_duration_minutes": r["baseline_duration_minutes"],
                    "selected_vehicle": r["selected_vehicle"],
                    "demand_multiplier": r["demand_multiplier"],
                    "fare_model_version": r["fare_model_version"],
                    "created_at": r["created_at"],
                    "provider_fares": fares_by_journey.get(jid, []),
                    "cheapest": json.loads(r["cheapest_summary_json"]),
                    "fastest": json.loads(r["fastest_summary_json"]),
                    "best_overall": json.loads(r["best_overall_summary_json"]),
                    "has_simulation": scenario_count > 0,
                    "scenario_count": scenario_count,
                    "is_estimate": True,
                }
            )

        return {
            "total": total_count,
            "count": len(journeys),
            "limit": limit,
            "offset": offset,
            "journeys": journeys,
            "disclaimer": ESTIMATION_DISCLAIMER,
        }

    def get_journey(self, journey_id: Any) -> dict[str, Any]:
        """Return full stored comparison details and associated scenarios for one journey."""
        if isinstance(journey_id, bool) or not isinstance(journey_id, int) or journey_id < 1:
            raise HistoryValidationError("Journey ID must be a positive integer.")

        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM journeys WHERE id = ?", (journey_id,)).fetchone()
            if row is None:
                raise HistoryNotFoundError(f"Journey #{journey_id} was not found.")

            fare_rows = conn.execute(
                "SELECT * FROM fare_results WHERE journey_id = ? ORDER BY id ASC",
                (journey_id,),
            ).fetchall()

            scenario_rows = conn.execute(
                "SELECT * FROM simulation_scenarios WHERE journey_id = ? ORDER BY id ASC",
                (journey_id,),
            ).fetchall()

            scenario_ids = [int(s["id"]) for s in scenario_rows]
            scenario_fares_map: dict[int, list[dict[str, Any]]] = {sid: [] for sid in scenario_ids}
            if scenario_ids:
                placeholders = ",".join("?" for _ in scenario_ids)
                sf_rows = conn.execute(
                    f"SELECT * FROM scenario_fare_results WHERE scenario_id IN ({placeholders}) ORDER BY id ASC",
                    scenario_ids,
                ).fetchall()
                for sf in sf_rows:
                    scenario_fares_map[int(sf["scenario_id"])].append(
                        {
                            "provider": sf["provider"],
                            "provider_name": PROVIDER_METADATA.get(
                                sf["provider"], (sf["provider"].title(), "")
                            )[0],
                            "provider_model_label": sf["provider_model_label"],
                            "vehicle": sf["vehicle"],
                            "estimated_fare": sf["estimated_fare"],
                            "base_fare": sf["base_fare"],
                            "distance_charge": sf["distance_charge"],
                            "time_charge": sf["time_charge"],
                            "minimum_fare_adjustment": sf["minimum_fare_adjustment"],
                            "demand_multiplier": sf["demand_multiplier"],
                            "demand_adjustment": sf["demand_adjustment"],
                            "additional_fixed_charges": sf["additional_fixed_charges"],
                            "final_fare": sf["final_fare"],
                            "breakdown": json.loads(sf["breakdown_json"]),
                        }
                    )

        fare_results: list[dict[str, Any]] = []
        selected_vehicle_fares: list[dict[str, Any]] = []
        for fr in fare_rows:
            entry = {
                "id": fr["id"],
                "provider": fr["provider"],
                "provider_name": PROVIDER_METADATA.get(
                    fr["provider"], (fr["provider"].title(), "")
                )[0],
                "provider_model_label": fr["provider_model_label"],
                "vehicle": fr["vehicle"],
                "is_selected_vehicle": bool(fr["is_selected_vehicle"]),
                "estimated_fare": fr["estimated_fare"],
                "base_fare": fr["base_fare"],
                "distance_charge": fr["distance_charge"],
                "time_charge": fr["time_charge"],
                "minimum_fare": fr["minimum_fare"],
                "minimum_fare_applied": bool(fr["minimum_fare_applied"]),
                "minimum_fare_adjustment": fr["minimum_fare_adjustment"],
                "demand_multiplier": fr["demand_multiplier"],
                "demand_adjustment": fr["demand_adjustment"],
                "additional_fixed_charges": fr["additional_fixed_charges"],
                "final_fare": fr["final_fare"],
            }
            fare_results.append(entry)
            if entry["is_selected_vehicle"]:
                selected_vehicle_fares.append(entry)

        scenarios: list[dict[str, Any]] = []
        for s in scenario_rows:
            sid = int(s["id"])
            scenarios.append(
                {
                    "id": sid,
                    "traffic_condition": s["traffic_condition"],
                    "weather_condition": s["weather_condition"],
                    "traffic_multiplier": s["traffic_multiplier"],
                    "weather_multiplier": s["weather_multiplier"],
                    "demand_multiplier": s["demand_multiplier"],
                    "baseline_duration_minutes": s["baseline_duration_minutes"],
                    "simulated_duration_minutes": s["simulated_duration_minutes"],
                    "additional_delay_minutes": s["additional_delay_minutes"],
                    "delay_percentage": s["delay_percentage"],
                    "impact_summary": s["impact_summary"],
                    "simulated_recommendations": json.loads(s["simulated_recommendations_json"]),
                    "simulated_fares": scenario_fares_map.get(sid, []),
                    "created_at": s["created_at"],
                }
            )

        return {
            "id": int(row["id"]),
            "pickup_name": row["pickup_name"],
            "destination_name": row["destination_name"],
            "pickup_lat": row["pickup_lat"],
            "pickup_lon": row["pickup_lon"],
            "destination_lat": row["destination_lat"],
            "destination_lon": row["destination_lon"],
            "selected_route_index": row["selected_route_index"],
            "route_name": row["route_name"],
            "routes_evaluated": row["routes_evaluated"],
            "distance_km": row["distance_km"],
            "baseline_duration_minutes": row["baseline_duration_minutes"],
            "selected_vehicle": row["selected_vehicle"],
            "demand_multiplier": row["demand_multiplier"],
            "fare_model_version": row["fare_model_version"],
            "created_at": row["created_at"],
            "routes_snapshot": json.loads(row["routes_snapshot_json"]),
            "recommendations": {
                "cheapest": json.loads(row["cheapest_summary_json"]),
                "fastest": json.loads(row["fastest_summary_json"]),
                "best_overall": json.loads(row["best_overall_summary_json"]),
            },
            "selected_vehicle_fares": selected_vehicle_fares,
            "fare_results": fare_results,
            "scenarios": scenarios,
            "is_estimate": True,
            "disclaimer": ESTIMATION_DISCLAIMER,
        }
