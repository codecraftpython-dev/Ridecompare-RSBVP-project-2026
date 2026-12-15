"""SQLite-backed analytics aggregation service for RideCompare."""

from __future__ import annotations

from typing import Any

from ridecompare.db.database import DatabaseManager
from ridecompare.pricing_config import (
    CURRENCY_CODE,
    CURRENCY_SYMBOL,
    ESTIMATION_DISCLAIMER,
    PROVIDER_METADATA,
    PROVIDER_ORDER,
    VEHICLE_METADATA,
    VEHICLE_ORDER,
)


class AnalyticsService:
    """Computes aggregated statistics strictly from stored baseline journeys and fares."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager

    def get_analytics(self) -> dict[str, Any]:
        """Aggregate metrics from SQLite without mixing baseline and simulated fares."""
        with self.db.connection() as conn:
            overview_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_journeys,
                    AVG(distance_km) AS avg_distance_km,
                    AVG(baseline_duration_minutes) AS avg_duration_minutes
                FROM journeys
                """
            ).fetchone()

            total_journeys = int(overview_row["total_journeys"]) if overview_row else 0

            scenario_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_scenarios,
                    AVG(additional_delay_minutes) AS avg_delay_minutes
                FROM simulation_scenarios
                """
            ).fetchone()
            total_scenarios = int(scenario_row["total_scenarios"]) if scenario_row else 0
            avg_delay = (
                round(float(scenario_row["avg_delay_minutes"]), 1)
                if scenario_row and scenario_row["avg_delay_minutes"] is not None
                else None
            )

            if total_journeys == 0:
                return {
                    "has_data": False,
                    "currency": CURRENCY_CODE,
                    "currency_symbol": CURRENCY_SYMBOL,
                    "is_estimate": True,
                    "disclaimer": ESTIMATION_DISCLAIMER,
                    "methodology_note": (
                        "All metrics are computed strictly from saved baseline journey records. "
                        "Provider averages are calculated separately for Bike, Auto, and Cab categories "
                        "and never combined across vehicle types. Simulated scenarios are tracked separately."
                    ),
                    "summary": {
                        "total_journeys": 0,
                        "total_scenarios": total_scenarios,
                        "average_distance_km": None,
                        "average_baseline_duration_minutes": None,
                        "average_potential_savings_inr": None,
                        "total_potential_savings_inr": 0.0,
                        "comparable_journeys_count": 0,
                        "top_vehicle_category": None,
                    },
                    "provider_averages_by_vehicle": [],
                    "vehicle_distribution": [],
                    "journey_trends": [],
                    "scenario_summary": {
                        "total_scenarios": total_scenarios,
                        "average_additional_delay_minutes": avg_delay,
                    },
                }

            # Vehicle usage distribution (computed first so we can annotate per-vehicle provider groups)
            vehicle_rows = conn.execute(
                """
                SELECT selected_vehicle, COUNT(*) AS cnt
                FROM journeys
                GROUP BY selected_vehicle
                """
            ).fetchall()
            vehicle_counts = {r["selected_vehicle"]: int(r["cnt"]) for r in vehicle_rows}

            # Baseline provider averages STRICTLY separated by vehicle category
            # (never combines Bike, Auto, and Cab fares into one mixed provider average)
            provider_vehicle_rows = conn.execute(
                """
                SELECT
                    j.selected_vehicle AS vehicle,
                    fr.provider AS provider,
                    COUNT(*) AS sample_count,
                    AVG(fr.estimated_fare) AS avg_fare,
                    MIN(fr.estimated_fare) AS min_fare,
                    MAX(fr.estimated_fare) AS max_fare
                FROM fare_results fr
                INNER JOIN journeys j ON j.id = fr.journey_id
                WHERE fr.is_selected_vehicle = 1
                  AND fr.vehicle = j.selected_vehicle
                GROUP BY j.selected_vehicle, fr.provider
                """
            ).fetchall()
            pv_map = {
                (r["vehicle"], r["provider"]): r
                for r in provider_vehicle_rows
            }

            provider_averages_by_vehicle: list[dict[str, Any]] = []
            for v_id in VEHICLE_ORDER:
                v_name = VEHICLE_METADATA[v_id]
                v_journey_count = vehicle_counts.get(v_id, 0)
                providers_for_vehicle: list[dict[str, Any]] = []
                for p_id in PROVIDER_ORDER:
                    row = pv_map.get((v_id, p_id))
                    if row is None:
                        continue
                    p_name, p_label = PROVIDER_METADATA[p_id]
                    providers_for_vehicle.append(
                        {
                            "provider": p_id,
                            "provider_name": p_name,
                            "model_label": p_label,
                            "sample_count": int(row["sample_count"]),
                            "average_fare": round(float(row["avg_fare"]), 2),
                            "min_fare": round(float(row["min_fare"]), 2),
                            "max_fare": round(float(row["max_fare"]), 2),
                        }
                    )

                has_category_data = v_journey_count > 0 and len(providers_for_vehicle) > 0
                provider_averages_by_vehicle.append(
                    {
                        "vehicle": v_id,
                        "vehicle_name": v_name,
                        "journey_count": v_journey_count,
                        "has_data": has_category_data,
                        "status_note": (
                            f"{v_journey_count} saved baseline journey"
                            f"{'s' if v_journey_count != 1 else ''}"
                            if has_category_data
                            else f"No saved {v_name} journeys yet"
                        ),
                        "providers": providers_for_vehicle,
                    }
                )

            vehicle_distribution: list[dict[str, Any]] = []
            top_vehicle_id: str | None = None
            top_vehicle_count = -1
            for v_id in VEHICLE_ORDER:
                cnt = vehicle_counts.get(v_id, 0)
                if cnt > top_vehicle_count and cnt > 0:
                    top_vehicle_count = cnt
                    top_vehicle_id = v_id
                vehicle_distribution.append(
                    {
                        "vehicle": v_id,
                        "vehicle_name": VEHICLE_METADATA[v_id],
                        "count": cnt,
                        "percentage": round((cnt / total_journeys) * 100.0, 1),
                    }
                )

            # Potential savings ONLY across comparable provider estimates (>= 2 providers per journey)
            savings_rows = conn.execute(
                """
                SELECT
                    journey_id,
                    COUNT(DISTINCT provider) AS provider_count,
                    MIN(estimated_fare) AS min_fare,
                    MAX(estimated_fare) AS max_fare
                FROM fare_results
                WHERE is_selected_vehicle = 1
                GROUP BY journey_id
                HAVING COUNT(DISTINCT provider) >= 2
                """
            ).fetchall()

            comparable_count = len(savings_rows)
            savings_values = [
                max(0.0, float(r["max_fare"]) - float(r["min_fare"]))
                for r in savings_rows
            ]
            total_savings = round(sum(savings_values), 2)
            avg_savings = (
                round(total_savings / comparable_count, 2) if comparable_count > 0 else None
            )

            # Journey trends over time (by UTC date) using baseline records only
            trend_rows = conn.execute(
                """
                SELECT
                    substr(created_at, 1, 10) AS journey_date,
                    COUNT(*) AS journey_count,
                    AVG(distance_km) AS avg_distance_km,
                    AVG(baseline_duration_minutes) AS avg_duration_minutes
                FROM journeys
                GROUP BY substr(created_at, 1, 10)
                ORDER BY journey_date ASC
                """
            ).fetchall()

            journey_trends = [
                {
                    "date": r["journey_date"],
                    "journey_count": int(r["journey_count"]),
                    "average_distance_km": round(float(r["avg_distance_km"]), 2),
                    "average_duration_minutes": round(float(r["avg_duration_minutes"]), 1),
                }
                for r in trend_rows
            ]

            return {
                "has_data": True,
                "currency": CURRENCY_CODE,
                "currency_symbol": CURRENCY_SYMBOL,
                "is_estimate": True,
                "disclaimer": ESTIMATION_DISCLAIMER,
                "methodology_note": (
                    "All metrics are computed strictly from saved baseline journey records. "
                    "Provider averages are calculated separately for Bike, Auto, and Cab categories "
                    "and never combined across vehicle types. Simulated scenarios are tracked separately."
                ),
                "summary": {
                    "total_journeys": total_journeys,
                    "total_scenarios": total_scenarios,
                    "average_distance_km": round(float(overview_row["avg_distance_km"]), 2),
                    "average_baseline_duration_minutes": round(
                        float(overview_row["avg_duration_minutes"]), 1
                    ),
                    "average_potential_savings_inr": avg_savings,
                    "total_potential_savings_inr": total_savings,
                    "comparable_journeys_count": comparable_count,
                    "top_vehicle_category": (
                        VEHICLE_METADATA[top_vehicle_id] if top_vehicle_id else None
                    ),
                    "top_vehicle_id": top_vehicle_id,
                },
                "provider_averages_by_vehicle": provider_averages_by_vehicle,
                "vehicle_distribution": vehicle_distribution,
                "journey_trends": journey_trends,
                "scenario_summary": {
                    "total_scenarios": total_scenarios,
                    "average_additional_delay_minutes": avg_delay,
                },
            }
