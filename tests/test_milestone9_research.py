"""Milestone 9 tests: Research Lab, Reproducible Experiments, Analysis, and CSV Export."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ridecompare import create_app
from ridecompare.config import TestingConfig
from ridecompare.db.database import CURRENT_SCHEMA_VERSION, DatabaseManager
from ridecompare.services.fare_service import FareService
from ridecompare.services.recommendation_service import RecommendationService
from ridecompare.services.research_service import (
    RESULTS_CSV_HEADERS,
    SUMMARY_CSV_HEADERS,
    sanitize_csv_cell,
)
from ridecompare.services.simulation_service import SimulationService


def _build_temp_config(db_path: str):
    class TempResearchConfig(TestingConfig):
        DATABASE_PATH = db_path
        SECRET_KEY = "m9-test-secret-never-export"
        GOOGLE_MAPS_SERVER_KEY = "FAKE_M9_SERVER_KEY_NEVER_EXPORT"
        GOOGLE_MAPS_BROWSER_KEY = "FAKE_M9_BROWSER_KEY_NEVER_EXPORT"

    return TempResearchConfig


def _save_sample_journey(client, *, token: str, pickup_name: str, dest_name: str, distance_km: float, duration_minutes: float, route_name: str = "Primary Corridor", vehicle: str = "cab", simulation: dict | None = None) -> int:
    payload = {
        "submission_token": token,
        "pickup": {"name": pickup_name, "latitude": 28.6315, "longitude": 77.2167},
        "destination": {"name": dest_name, "latitude": 28.5500, "longitude": 77.2500},
        "routes": [
            {
                "route_index": 0,
                "route_name": route_name,
                "distance_km": distance_km,
                "duration_minutes": duration_minutes,
            },
            {
                "route_index": 1,
                "route_name": f"{route_name} Alt",
                "distance_km": round(distance_km + 1.5, 2),
                "duration_minutes": round(duration_minutes - 1.5 if duration_minutes > 5 else duration_minutes + 1.0, 1),
            },
        ],
        "selected_route_index": 0,
        "vehicle": vehicle,
        "demand_multiplier": 1.0,
    }
    if simulation is not None:
        payload["simulation"] = simulation
    resp = client.post("/api/history", json=payload)
    assert resp.status_code == 201, resp.get_data(as_text=True)
    return int(resp.get_json()["journey_id"])


class Milestone9ResearchTestCase(unittest.TestCase):
    """Comprehensive tests for M9 database migration, reproducible experiments, analysis, and CSV export."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "data" / "research_test.db")
        self.app = create_app(_build_temp_config(self.db_path))
        self.client = self.app.test_client()
        self.fare_service = FareService()
        self.rec_service = RecommendationService(fare_service=self.fare_service)
        self.sim_service = SimulationService(
            fare_service=self.fare_service, recommendation_service=self.rec_service
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_1_schema_migration_from_v1_to_v2_preserves_existing_data(self) -> None:
        v1_db = str(Path(self.tmpdir.name) / "v1_upgrade.db")
        conn = sqlite3.connect(v1_db)
        try:
            conn.executescript(
                """
                CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL);
                CREATE TABLE journeys (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    submission_token TEXT UNIQUE,
                    comparison_fingerprint TEXT NOT NULL,
                    pickup_name TEXT NOT NULL,
                    destination_name TEXT NOT NULL,
                    pickup_lat REAL, pickup_lon REAL, destination_lat REAL, destination_lon REAL,
                    selected_route_index INTEGER NOT NULL DEFAULT 0,
                    route_name TEXT NOT NULL,
                    routes_evaluated INTEGER NOT NULL DEFAULT 1,
                    distance_km REAL NOT NULL,
                    baseline_duration_minutes REAL NOT NULL,
                    selected_vehicle TEXT NOT NULL,
                    demand_multiplier REAL NOT NULL DEFAULT 1.0,
                    fare_model_version TEXT NOT NULL,
                    cheapest_summary_json TEXT NOT NULL,
                    fastest_summary_json TEXT NOT NULL,
                    best_overall_summary_json TEXT NOT NULL,
                    routes_snapshot_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE fare_results (id INTEGER PRIMARY KEY AUTOINCREMENT, journey_id INTEGER NOT NULL);
                CREATE TABLE simulation_scenarios (id INTEGER PRIMARY KEY AUTOINCREMENT, journey_id INTEGER NOT NULL);
                CREATE TABLE scenario_fare_results (id INTEGER PRIMARY KEY AUTOINCREMENT, scenario_id INTEGER NOT NULL);
                INSERT INTO schema_migrations VALUES (1, 'm8_initial_schema', '2026-12-15T00:00:00Z');
                INSERT INTO journeys (
                    id, submission_token, comparison_fingerprint, pickup_name, destination_name,
                    pickup_lat, pickup_lon, destination_lat, destination_lon,
                    selected_route_index, route_name, routes_evaluated,
                    distance_km, baseline_duration_minutes, selected_vehicle,
                    demand_multiplier, fare_model_version,
                    cheapest_summary_json, fastest_summary_json, best_overall_summary_json,
                    routes_snapshot_json, created_at
                ) VALUES (
                    42, 'v1-legacy-tok', 'fp-v1-legacy', 'Legacy Pickup', 'Legacy Destination',
                    28.63, 77.21, 28.55, 77.25,
                    0, 'Legacy Road', 1, 7.5, 19.0, 'cab', 1.0, 'm4-illustrative-v1',
                    '{}', '{}', '{}',
                    '[{"route_index":0,"route_name":"Legacy Road","distance_km":7.5,"duration_minutes":19.0}]',
                    '2026-12-15T10:00:00Z'
                );
                INSERT INTO fare_results (journey_id) VALUES (42);
                """
            )
            conn.commit()
        finally:
            conn.close()

        mgr = DatabaseManager(v1_db)
        ver = mgr.initialize()
        self.assertEqual(ver, CURRENT_SCHEMA_VERSION)
        self.assertEqual(ver, 3)

        with mgr.connection() as c2:
            tables = {
                r[0]
                for r in c2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            for t in (
                "journeys",
                "fare_results",
                "simulation_scenarios",
                "scenario_fare_results",
                "research_experiments",
                "research_experiment_results",
                "feedback_submissions",
            ):
                self.assertIn(t, tables)

            migs_first = c2.execute(
                "SELECT version, name, applied_at FROM schema_migrations ORDER BY version"
            ).fetchall()
            self.assertEqual(
                [(r[0], r[1]) for r in migs_first],
                [
                    (1, "m8_initial_schema"),
                    (2, "m9_research_experiments"),
                    (3, "feedback_submissions"),
                ],
            )

            # Existing M8 records remain completely intact
            j_row = c2.execute("SELECT id, pickup_name, distance_km FROM journeys WHERE id = 42").fetchone()
            self.assertIsNotNone(j_row)
            self.assertEqual(j_row["pickup_name"], "Legacy Pickup")
            self.assertAlmostEqual(j_row["distance_km"], 7.5)
            self.assertEqual(c2.execute("SELECT COUNT(*) FROM fare_results WHERE journey_id = 42").fetchone()[0], 1)

        # Reinitializing must be idempotent and must not rerun or corrupt migrations
        ver_again = mgr.initialize()
        self.assertEqual(ver_again, 3)
        with mgr.connection() as c3:
            migs_second = c3.execute(
                "SELECT version, name, applied_at FROM schema_migrations ORDER BY version"
            ).fetchall()
            self.assertEqual(
                [(r[0], r[1], r[2]) for r in migs_first],
                [(r[0], r[1], r[2]) for r in migs_second],
            )
            self.assertEqual(c3.execute("SELECT COUNT(*) FROM journeys WHERE id = 42").fetchone()[0], 1)

    def test_2_experiment_creation_and_validation_and_duplicate_block(self) -> None:
        jid = _save_sample_journey(
            self.client,
            token="m9-j1",
            pickup_name="Connaught Place, New Delhi",
            dest_name="India Gate, New Delhi",
            distance_km=4.8,
            duration_minutes=14.0,
        )

        invalid_cases = [
            {},
            {"experiment_name": "", "journey_ids": [jid], "vehicles": ["cab"], "providers": ["uber"], "experiment_type": "baseline"},
            {"experiment_name": "Bad Journeys", "journey_ids": [], "vehicles": ["cab"], "providers": ["uber"], "experiment_type": "baseline"},
            {"experiment_name": "Missing Journey", "journey_ids": [9999], "vehicles": ["cab"], "providers": ["uber"], "experiment_type": "baseline"},
            {"experiment_name": "Bad Vehicle", "journey_ids": [jid], "vehicles": ["chopper"], "providers": ["uber"], "experiment_type": "baseline"},
            {"experiment_name": "Bad Provider", "journey_ids": [jid], "vehicles": ["cab"], "providers": ["lyft"], "experiment_type": "baseline"},
            {"experiment_name": "Bad Type", "journey_ids": [jid], "vehicles": ["cab"], "providers": ["uber"], "experiment_type": "real"},
            {"experiment_name": "Baseline Heavy", "journey_ids": [jid], "vehicles": ["cab"], "providers": ["uber"], "experiment_type": "baseline", "traffic": "heavy"},
            {"experiment_name": "Baseline Rainy", "journey_ids": [jid], "vehicles": ["cab"], "providers": ["uber"], "experiment_type": "baseline", "weather": "rainy"},
            {"experiment_name": "Baseline Surge Rejected", "journey_ids": [jid], "vehicles": ["cab"], "providers": ["uber"], "experiment_type": "baseline", "demand_multiplier": 1.5},
            {"experiment_name": "Bad Demand", "journey_ids": [jid], "vehicles": ["cab"], "providers": ["uber"], "experiment_type": "simulated", "demand_multiplier": 2.8},
        ]
        for bad in invalid_cases:
            r = self.client.post("/api/research/experiments", json=bad)
            self.assertEqual(r.status_code, 400, msg=f"Expected 400 for {bad}")

        # Simulated 1.5x demand is explicitly accepted
        sim_ok = self.client.post(
            "/api/research/experiments",
            json={
                "experiment_name": "Simulated 1.5x Demand Accepted",
                "journey_ids": [jid],
                "vehicles": ["cab"],
                "providers": ["uber"],
                "experiment_type": "simulated",
                "demand_multiplier": 1.5,
            },
        )
        self.assertEqual(sim_ok.status_code, 201)
        self.assertAlmostEqual(sim_ok.get_json()["experiment"]["demand_multiplier"], 1.5)

        valid_payload = {
            "experiment_name": "Baseline Delhi Corridor Study",
            "journey_ids": [jid],
            "vehicles": ["bike", "auto", "cab"],
            "providers": ["uber", "ola", "rapido"],
            "experiment_type": "baseline",
            "demand_multiplier": 1.0,
        }
        r1 = self.client.post("/api/research/experiments", json=valid_payload)
        self.assertEqual(r1.status_code, 201)
        exp = r1.get_json()["experiment"]
        self.assertEqual(exp["status"], "draft")
        self.assertEqual(exp["vehicles"], ["bike", "auto", "cab"])
        self.assertEqual(exp["providers"], ["uber", "ola", "rapido"])

        # Duplicate identical experiment within window -> 409 Conflict
        dup = self.client.post("/api/research/experiments", json=valid_payload)
        self.assertEqual(dup.status_code, 409)

    def test_3_baseline_and_simulated_execution_consistency_and_no_google_calls(self) -> None:
        j1 = _save_sample_journey(
            self.client,
            token="m9-cons-1",
            pickup_name="Connaught Place, New Delhi",
            dest_name="India Gate, New Delhi",
            distance_km=6.2,
            duration_minutes=18.0,
            route_name="Janpath Rd",
            simulation={"traffic": "heavy", "weather": "rainy", "demand_multiplier": 1.5, "is_stale": False},
        )
        j2 = _save_sample_journey(
            self.client,
            token="m9-cons-2",
            pickup_name="AIIMS Delhi",
            dest_name="Noida Sector 18",
            distance_km=16.5,
            duration_minutes=32.0,
            route_name="DND Flyway",
        )

        # Ensure LocationService and RoutingService are never called during experiment execution
        with patch.object(
            self.app.extensions["routing_service"],
            "get_route",
            side_effect=AssertionError("Routing API must NOT be called during experiments"),
        ), patch.object(
            self.app.extensions["location_service"],
            "autocomplete",
            side_effect=AssertionError("Places API must NOT be called during experiments"),
        ):
            # 1. Baseline multi-journey, multi-vehicle, multi-provider experiment
            base_resp = self.client.post(
                "/api/research/experiments",
                json={
                    "experiment_name": "Multi-Journey Baseline",
                    "journey_ids": [j1, j2],
                    "vehicles": ["bike", "cab"],
                    "providers": ["uber", "ola", "rapido"],
                    "experiment_type": "baseline",
                    "demand_multiplier": 1.0,
                    "execute": True,
                },
            )
            self.assertEqual(base_resp.status_code, 201)
            base_exp = base_resp.get_json()["experiment"]
            self.assertEqual(base_exp["status"], "completed")
            # 2 journeys x 2 vehicles x 3 providers = 12 rows
            self.assertEqual(len(base_exp["results"]), 12)
            self.assertEqual(len(base_exp["recommendations"]), 4)

            # Verify FareService & RecommendationService consistency on first group (j1, bike)
            expected_fare = self.fare_service.calculate_fare("uber", "bike", 6.2, 18.0, 1.0)
            row_j1_uber_bike = next(
                r
                for r in base_exp["results"]
                if r["source_journey_id"] == j1 and r["vehicle"] == "bike" and r["provider"] == "uber"
            )
            self.assertIsNone(row_j1_uber_bike["simulated_duration_minutes"])
            self.assertAlmostEqual(row_j1_uber_bike["final_fare"], expected_fare["estimated_fare"], places=2)
            self.assertAlmostEqual(
                row_j1_uber_bike["distance_charge"],
                expected_fare["breakdown"]["distance_charge"],
                places=2,
            )

            expected_rec = self.rec_service.recommend(
                routes=[
                    {"route_index": 0, "route_name": "Janpath Rd", "distance_km": 6.2, "duration_minutes": 18.0},
                    {"route_index": 1, "route_name": "Janpath Rd Alt", "distance_km": 7.7, "duration_minutes": 16.5},
                ],
                vehicle="bike",
                demand_multiplier=1.0,
            )
            j1_bike_rec = next(
                rc for rc in base_exp["recommendations"] if rc["journey_id"] == j1 and rc["vehicle"] == "bike"
            )
            self.assertEqual(j1_bike_rec["cheapest"]["provider"], expected_rec["cheapest"]["provider"])
            self.assertEqual(j1_bike_rec["best_overall"]["provider"], expected_rec["best_overall"]["provider"])

            # 2. Simulated experiment matching stored scenario on j1
            sim_resp = self.client.post(
                "/api/research/experiments",
                json={
                    "experiment_name": "Heavy Rainy Surge",
                    "journey_ids": [j1, j2],
                    "vehicles": ["auto", "cab"],
                    "providers": ["uber", "rapido"],
                    "experiment_type": "simulated",
                    "traffic": "heavy",
                    "weather": "rainy",
                    "demand_multiplier": 1.5,
                    "execute": True,
                },
            )
            self.assertEqual(sim_resp.status_code, 201)
            sim_exp = sim_resp.get_json()["experiment"]
            # 2 journeys x 2 vehicles x 2 providers = 8 rows
            self.assertEqual(len(sim_exp["results"]), 8)

            expected_sim = self.sim_service.simulate(
                routes=[
                    {"route_index": 0, "route_name": "Janpath Rd", "distance_km": 6.2, "duration_minutes": 18.0},
                    {"route_index": 1, "route_name": "Janpath Rd Alt", "distance_km": 7.7, "duration_minutes": 16.5},
                ],
                vehicle="cab",
                traffic="heavy",
                weather="rainy",
                demand_multiplier=1.5,
                selected_route_index=0,
            )
            sim_row_j1_cab_uber = next(
                r
                for r in sim_exp["results"]
                if r["source_journey_id"] == j1 and r["vehicle"] == "cab" and r["provider"] == "uber"
            )
            self.assertAlmostEqual(
                sim_row_j1_cab_uber["simulated_duration_minutes"],
                expected_sim["comparison_summary"]["simulated_duration_minutes"],
                places=1,
            )
            self.assertIsNotNone(sim_row_j1_cab_uber["linked_scenario_id"])
            expected_sim_uber = next(
                x
                for x in expected_sim["simulated_fare_results"]["active_route"]
                if x["provider"] == "uber"
            )
            self.assertAlmostEqual(
                sim_row_j1_cab_uber["final_fare"],
                expected_sim_uber["estimated_fare"],
                places=2,
            )

    def test_4_vehicle_feasibility_and_reproducibility_after_journey_deletion(self) -> None:
        # 224 km journey (Delhi->Agra scale): Cab eligible, Bike ineligible
        j_long = _save_sample_journey(
            self.client,
            token="m9-long-1",
            pickup_name="Connaught Place, Delhi",
            dest_name="Taj Mahal, Agra",
            distance_km=224.0,
            duration_minutes=220.0,
            route_name="Yamuna Expy",
            vehicle="cab",
        )

        # Only Bike selected on 224 km -> fails cleanly without partial result rows
        fail_create = self.client.post(
            "/api/research/experiments",
            json={
                "experiment_name": "Ineligible Bike Long",
                "journey_ids": [j_long],
                "vehicles": ["bike"],
                "providers": ["uber"],
                "experiment_type": "baseline",
                "execute": True,
            },
        )
        self.assertEqual(fail_create.status_code, 400)
        self.assertIn("ineligible", fail_create.get_json()["message"].lower())

        # Mixed Bike + Cab: Cab executes cleanly, Bike is recorded as feasibility exclusion
        mix_create = self.client.post(
            "/api/research/experiments",
            json={
                "experiment_name": "Mixed Eligibility Long Corridor",
                "journey_ids": [j_long],
                "vehicles": ["bike", "cab"],
                "providers": ["uber", "ola", "rapido"],
                "experiment_type": "baseline",
                "execute": True,
            },
        )
        self.assertEqual(mix_create.status_code, 201)
        exp_id = mix_create.get_json()["experiment_id"]
        exp_data = mix_create.get_json()["experiment"]
        self.assertEqual(len(exp_data["results"]), 3)
        self.assertTrue(all(r["vehicle"] == "cab" for r in exp_data["results"]))
        self.assertEqual(len(exp_data["execution_summary"]["ineligible_combinations"]), 1)
        self.assertEqual(exp_data["execution_summary"]["ineligible_combinations"][0]["vehicle"], "bike")

        # Delete the original journey row from SQLite and verify experiment STILL reproduces cleanly from snapshot
        with self.app.extensions["db_manager"].transaction() as conn:
            conn.execute("DELETE FROM journeys WHERE id = ?", (j_long,))

        rerun = self.client.post(f"/api/research/experiments/{exp_id}/run")
        self.assertEqual(rerun.status_code, 200)
        rerun_exp = rerun.get_json()["experiment"]
        self.assertEqual(rerun_exp["run_count"], 2)
        self.assertEqual(len(rerun_exp["results"]), 3)
        self.assertIsNone(rerun_exp["results"][0]["journey_id"])
        self.assertEqual(rerun_exp["results"][0]["source_journey_id"], j_long)

    def test_5_transaction_rollback_on_mid_execution_failure_and_delete(self) -> None:
        jid = _save_sample_journey(
            self.client,
            token="m9-rb-1",
            pickup_name="Hauz Khas, Delhi",
            dest_name="CyberHub, Gurugram",
            distance_km=14.0,
            duration_minutes=28.0,
        )
        exp_resp = self.client.post(
            "/api/research/experiments",
            json={
                "experiment_name": "Rollback Safety Check",
                "journey_ids": [jid],
                "vehicles": ["cab"],
                "providers": ["uber", "ola"],
                "experiment_type": "baseline",
            },
        )
        exp_id = exp_resp.get_json()["experiment_id"]

        db_mgr = self.app.extensions["db_manager"]
        # Create a trigger temporarily that simulates an unexpected DB error after 1 insert
        with db_mgr.transaction() as conn:
            conn.execute(
                """
                CREATE TRIGGER trg_fail_second_result
                BEFORE INSERT ON research_experiment_results
                WHEN NEW.provider = 'ola'
                BEGIN
                    SELECT RAISE(ABORT, 'Simulated mid-transaction failure');
                END;
                """
            )

        with self.assertRaises(sqlite3.IntegrityError):
            self.app.extensions["research_service"].execute_experiment(exp_id)

        # Ensure rollback left ZERO partial rows in research_experiment_results and experiment remains draft
        with db_mgr.connection() as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM research_experiment_results WHERE experiment_id = ?",
                (exp_id,),
            ).fetchone()[0]
            self.assertEqual(cnt, 0)
            exp_status = conn.execute(
                "SELECT status, run_count FROM research_experiments WHERE id = ?",
                (exp_id,),
            ).fetchone()
            self.assertEqual(exp_status["status"], "draft")
            self.assertEqual(exp_status["run_count"], 0)

        with db_mgr.transaction() as conn:
            conn.execute("DROP TRIGGER IF EXISTS trg_fail_second_result")

        # Execute cleanly first (run_count=1, 2 result rows), then fail a RE-RUN mid-transaction:
        # rollback must preserve the prior 2 valid rows and keep run_count=1!
        ok_run = self.client.post(f"/api/research/experiments/{exp_id}/run")
        self.assertEqual(ok_run.status_code, 200)
        self.assertEqual(ok_run.get_json()["experiment"]["run_count"], 1)

        with db_mgr.transaction() as conn:
            conn.execute(
                """
                CREATE TRIGGER trg_fail_second_result
                BEFORE INSERT ON research_experiment_results
                WHEN NEW.provider = 'ola'
                BEGIN
                    SELECT RAISE(ABORT, 'Simulated mid-rerun failure');
                END;
                """
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.app.extensions["research_service"].execute_experiment(exp_id)
        with db_mgr.connection() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM research_experiment_results WHERE experiment_id = ?", (exp_id,)).fetchone()[0],
                2,
            )
            self.assertEqual(
                conn.execute("SELECT run_count FROM research_experiments WHERE id = ?", (exp_id,)).fetchone()["run_count"],
                1,
            )
        with db_mgr.transaction() as conn:
            conn.execute("DROP TRIGGER IF EXISTS trg_fail_second_result")

        # Verify a valid re-run replaces rows atomically without inflating analytics sample counts
        rerun_ok = self.client.post(f"/api/research/experiments/{exp_id}/run")
        self.assertEqual(rerun_ok.status_code, 200)
        self.assertEqual(rerun_ok.get_json()["experiment"]["run_count"], 2)
        ana_after_rerun = self.client.get("/api/research/analysis").get_json()
        self.assertEqual(ana_after_rerun["overview"]["baseline_result_rows"], 2)
        self.assertEqual(ana_after_rerun["baseline_analysis"]["sample_count"], 2)
        self.assertEqual(ana_after_rerun["baseline_analysis"]["route_observations"], 1)

        # Now delete experiment -> returns 200 and subsequent GET returns 404
        del_resp = self.client.delete(f"/api/research/experiments/{exp_id}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(self.client.get(f"/api/research/experiments/{exp_id}").status_code, 404)
        self.assertEqual(self.client.post("/api/research/experiments/0/run").status_code, 400)

    def test_6_baseline_vs_simulated_analysis_strict_separation_and_empty_state(self) -> None:
        empty_ana = self.client.get("/api/research/analysis").get_json()
        self.assertFalse(empty_ana["has_data"])
        self.assertEqual(empty_ana["overview"]["total_experiments"], 0)
        self.assertFalse(empty_ana["baseline_analysis"]["has_data"])
        self.assertFalse(empty_ana["simulated_analysis"]["has_data"])

        jid = _save_sample_journey(
            self.client,
            token="m9-ana-1",
            pickup_name="Rajiv Chowk",
            dest_name="Saket",
            distance_km=12.0,
            duration_minutes=30.0,
        )

        # Run 1 baseline experiment (1.0x) and 1 simulated experiment (heavy+rainy, 1.5x)
        self.client.post(
            "/api/research/experiments",
            json={
                "experiment_name": "Baseline Analysis Exp",
                "journey_ids": [jid],
                "vehicles": ["cab"],
                "providers": ["uber", "ola", "rapido"],
                "experiment_type": "baseline",
                "demand_multiplier": 1.0,
                "execute": True,
            },
        )
        self.client.post(
            "/api/research/experiments",
            json={
                "experiment_name": "Simulated Analysis Exp",
                "journey_ids": [jid],
                "vehicles": ["cab"],
                "providers": ["uber", "ola", "rapido"],
                "experiment_type": "simulated",
                "traffic": "heavy",
                "weather": "rainy",
                "demand_multiplier": 1.5,
                "execute": True,
            },
        )

        ana = self.client.get("/api/research/analysis").get_json()
        self.assertTrue(ana["has_data"])
        self.assertEqual(ana["overview"]["baseline_experiments"], 1)
        self.assertEqual(ana["overview"]["simulated_experiments"], 1)
        self.assertEqual(ana["overview"]["baseline_result_rows"], 3)
        self.assertEqual(ana["overview"]["simulated_result_rows"], 3)

        # Baseline average duration must remain 30.0 min (NOT polluted by simulated 51.8 min!)
        self.assertAlmostEqual(
            ana["baseline_analysis"]["average_baseline_duration_minutes"], 30.0, places=1
        )
        base_cab = next(
            v for v in ana["baseline_analysis"]["by_vehicle"] if v["vehicle"] == "cab"
        )
        base_uber = next(p for p in base_cab["providers"] if p["provider"] == "uber")
        expected_base_uber = self.fare_service.calculate_fare("uber", "cab", 12.0, 30.0, 1.0)["estimated_fare"]
        self.assertAlmostEqual(base_uber["average_fare"], expected_base_uber, places=2)

        # Simulated metrics reflect 30.0 -> 51.8 min (+21.8 min, +72.7%)
        sim_imp = ana["simulated_analysis"]["duration_impact"]
        self.assertAlmostEqual(sim_imp["average_baseline_duration_minutes"], 30.0, places=1)
        self.assertAlmostEqual(sim_imp["average_simulated_duration_minutes"], 51.8, places=1)
        self.assertAlmostEqual(sim_imp["average_additional_delay_minutes"], 21.8, places=1)

    def test_7_csv_export_headers_values_bom_and_formula_injection_protection(self) -> None:
        # Inject formula-like place and experiment names to verify CSV formula neutralization
        self.assertEqual(sanitize_csv_cell("=CMD()"), "'=CMD()")
        self.assertEqual(sanitize_csv_cell("+1+1"), "'+1+1")
        self.assertEqual(sanitize_csv_cell("-2+3"), "'-2+3")
        self.assertEqual(sanitize_csv_cell("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(sanitize_csv_cell("\t=1+1"), "'\t=1+1")
        self.assertEqual(sanitize_csv_cell("   =HYPERLINK()"), "'   =HYPERLINK()")

        jid = _save_sample_journey(
            self.client,
            token="m9-csv-1",
            pickup_name="=EVIL_PICKUP()",
            dest_name="+EVIL_DEST()",
            distance_km=8.0,
            duration_minutes=20.0,
        )
        exp_resp = self.client.post(
            "/api/research/experiments",
            json={
                "experiment_name": "@SUM(1,2) Study",
                "journey_ids": [jid],
                "vehicles": ["auto"],
                "providers": ["uber", "rapido"],
                "experiment_type": "simulated",
                "traffic": "moderate",
                "weather": "clear",
                "demand_multiplier": 1.25,
                "execute": True,
            },
        )
        exp_id = exp_resp.get_json()["experiment_id"]

        # Summary CSV
        sum_resp = self.client.get(f"/api/research/experiments/{exp_id}/export?type=summary")
        self.assertEqual(sum_resp.status_code, 200)
        self.assertTrue(sum_resp.data.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"FAKE_M9_SERVER_KEY_NEVER_EXPORT", sum_resp.data)
        self.assertNotIn(b"m9-test-secret-never-export", sum_resp.data)

        sum_rows = list(csv.reader(io.StringIO(sum_resp.data.decode("utf-8-sig"))))
        self.assertEqual(tuple(sum_rows[0]), SUMMARY_CSV_HEADERS)
        self.assertEqual(sum_rows[1][1], "'@SUM(1,2) Study")
        self.assertEqual(sum_rows[1][3], "simulated")

        # Detailed Results CSV
        res_resp = self.client.get(f"/api/research/experiments/{exp_id}/export?type=results")
        self.assertEqual(res_resp.status_code, 200)
        self.assertTrue(res_resp.data.startswith(b"\xef\xbb\xbf"))
        res_rows = list(csv.reader(io.StringIO(res_resp.data.decode("utf-8-sig"))))
        self.assertEqual(tuple(res_rows[0]), RESULTS_CSV_HEADERS)
        self.assertEqual(len(res_rows), 3)  # header + 2 provider rows
        self.assertEqual(res_rows[1][2], "'=EVIL_PICKUP()")
        self.assertEqual(res_rows[1][3], "'+EVIL_DEST()")
        self.assertEqual(res_rows[1][6], "8.00")
        self.assertEqual(res_rows[1][7], "20.0")
        self.assertEqual(res_rows[1][8], "24.0")  # moderate 1.20x

        # Global export invalid parameter validation
        self.assertEqual(self.client.get("/api/research/export?type=invalid").status_code, 400)
        self.assertEqual(self.client.get("/api/research/experiments/99999/export").status_code, 404)

    def test_8_research_page_renders_and_frontend_js_ui_flow_passes(self) -> None:
        health = self.client.get("/api/health").get_json()
        self.assertGreaterEqual(health["current_milestone"], 9)
        self.assertTrue(health["milestones"]["research_csv_export"])

        page = self.client.get("/research")
        try:
            self.assertEqual(page.status_code, 200)
            self.assertIn(b"research-lab-root", page.data)
            self.assertIn(b"res-config-form", page.data)
            self.assertIn(b"res-export-panel", page.data)
            self.assertNotIn(b"FAKE_M9_SERVER_KEY_NEVER_EXPORT", page.data)
        finally:
            page.close()

        app_js = Path(__file__).resolve().parent.parent / "ridecompare" / "static" / "js" / "app.js"
        syntax = subprocess.run(["node", "--check", str(app_js)], capture_output=True, text=True, check=False)
        self.assertEqual(syntax.returncode, 0, msg=syntax.stderr)

        js_source = app_js.read_text(encoding="utf-8")
        harness = f"""
const fs = require('fs');
const vm = require('vm');
const appCode = fs.readFileSync({json.dumps(str(app_js))}, 'utf8');

function makeElement(id, extra = {{}}) {{
  const listeners = {{}};
  return {{
    id: id || '',
    value: extra.value !== undefined ? extra.value : '',
    textContent: '',
    hidden: extra.hidden !== undefined ? extra.hidden : false,
    disabled: extra.disabled !== undefined ? extra.disabled : false,
    checked: extra.checked !== undefined ? extra.checked : false,
    className: '',
    href: '',
    name: '',
    type: '',
    colSpan: 1,
    children: [],
    classList: {{ toggle() {{}}, add() {{}}, remove() {{}}, contains() {{ return false; }} }},
    setAttribute() {{}},
    getAttribute() {{ return null; }},
    appendChild(child) {{ this.children.push(child); return child; }},
    addEventListener(evt, fn) {{ listeners[evt] = listeners[evt] || []; listeners[evt].push(fn); }},
    dispatchEvent(evt) {{
      const list = listeners[evt.type] || [];
      for (const fn of list) fn(evt);
    }},
    querySelectorAll() {{ return extra.querySelectorAll ? extra.querySelectorAll() : []; }},
    querySelector() {{ return extra.querySelector ? extra.querySelector() : null; }},
    get innerHTML() {{ return ''; }},
    set innerHTML(val) {{ if (val === '') this.children = []; }},
  }};
}}

const elements = {{
  'research-lab-root': makeElement('research-lab-root'),
  'res-overview-feedback': makeElement('res-overview-feedback', {{ hidden: true }}),
  'res-kpi-experiments': makeElement('res-kpi-experiments'),
  'res-kpi-experiments-meta': makeElement('res-kpi-experiments-meta'),
  'res-kpi-observations': makeElement('res-kpi-observations'),
  'res-kpi-observations-meta': makeElement('res-kpi-observations-meta'),
  'res-kpi-journeys': makeElement('res-kpi-journeys'),
  'res-kpi-duration': makeElement('res-kpi-duration'),
  'res-kpi-duration-meta': makeElement('res-kpi-duration-meta'),
  'res-config-form': makeElement('res-config-form', {{
    querySelector: () => ({{ value: 'simulated' }}),
    querySelectorAll: () => [],
  }}),
  'res-exp-name': makeElement('res-exp-name', {{ value: 'JS Test Exp' }}),
  'res-journeys-empty': makeElement('res-journeys-empty', {{ hidden: true }}),
  'res-journeys-checklist': makeElement('res-journeys-checklist'),
  'res-vehicles-group': makeElement('res-vehicles-group', {{
    querySelectorAll: () => [{{ value: 'cab' }}],
  }}),
  'res-providers-group': makeElement('res-providers-group', {{
    querySelectorAll: () => [{{ value: 'uber' }}, {{ value: 'rapido' }}],
  }}),
  'res-traffic-select': makeElement('res-traffic-select', {{ value: 'heavy' }}),
  'res-weather-select': makeElement('res-weather-select', {{ value: 'rainy' }}),
  'res-demand-range': makeElement('res-demand-range', {{ value: '1.5' }}),
  'res-demand-input': makeElement('res-demand-input', {{ value: '1.5' }}),
  'res-demand-badge': makeElement('res-demand-badge'),
  'res-config-summary': makeElement('res-config-summary'),
  'res-config-feedback': makeElement('res-config-feedback', {{ hidden: true }}),
  'res-create-btn': makeElement('res-create-btn'),
  'res-create-run-btn': makeElement('res-create-run-btn'),
  'res-create-run-label': makeElement('res-create-run-label'),
  'res-history-type-filter': makeElement('res-history-type-filter', {{ value: '' }}),
  'res-history-count-badge': makeElement('res-history-count-badge'),
  'res-history-feedback': makeElement('res-history-feedback', {{ hidden: true }}),
  'res-history-loading': makeElement('res-history-loading'),
  'res-history-empty': makeElement('res-history-empty', {{ hidden: true }}),
  'res-experiments-list': makeElement('res-experiments-list'),
  'res-active-exp-badge': makeElement('res-active-exp-badge'),
  'res-selected-empty': makeElement('res-selected-empty'),
  'res-selected-detail': makeElement('res-selected-detail', {{ hidden: true }}),
  'res-detail-title': makeElement('res-detail-title'),
  'res-detail-meta': makeElement('res-detail-meta'),
  'res-detail-export-results-link': makeElement('res-detail-export-results-link'),
  'res-detail-export-summary-link': makeElement('res-detail-export-summary-link'),
  'res-detail-warnings': makeElement('res-detail-warnings', {{ hidden: true }}),
  'res-detail-recs': makeElement('res-detail-recs'),
  'res-detail-tbody': makeElement('res-detail-tbody'),
  'res-analysis-empty': makeElement('res-analysis-empty', {{ hidden: true }}),
  'res-analysis-grid': makeElement('res-analysis-grid', {{ hidden: true }}),
  'res-baseline-empty-note': makeElement('res-baseline-empty-note', {{ hidden: true }}),
  'res-baseline-chart': makeElement('res-baseline-chart'),
  'res-baseline-insights': makeElement('res-baseline-insights'),
  'res-simulated-empty-note': makeElement('res-simulated-empty-note', {{ hidden: true }}),
  'res-simulated-chart': makeElement('res-simulated-chart'),
  'res-simulated-insights': makeElement('res-simulated-insights'),
}};

// Toggle baseline vs simulated radio behavior
let radioType = 'simulated';
const radioListeners = [];
const mockRadio = {{ value: 'simulated', addEventListener(e, fn) {{ radioListeners.push(fn); }} }};
elements['res-config-form'].querySelector = () => ({{ value: radioType }});
elements['res-config-form'].querySelectorAll = () => [mockRadio];

const posted = [];
const chartInstances = [];
function FakeChart(canvas, cfg) {{
  this.destroy = () => {{}};
  chartInstances.push(cfg);
}}

const sandbox = {{
  console, setTimeout, clearTimeout, URLSearchParams, AbortController,
  window: {{ RIDECOMPARE_MAP_CONFIG: {{ provider: 'leaflet' }}, Chart: FakeChart }},
  document: {{
    getElementById: (id) => elements[id] || null,
    createElement: (tag) => makeElement(tag),
    querySelectorAll: () => [],
    addEventListener() {{}},
  }},
  fetch: async (url, opts) => {{
    if (url === '/api/health') return {{ ok: true, status: 200, json: async () => ({{ status: 'ok', current_milestone: 9 }}) }};
    if (url.startsWith('/api/history')) {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          journeys: [{{ id: 10, pickup_name: 'CP', destination_name: 'IG', distance_km: 5.0, baseline_duration_minutes: 15.0, selected_vehicle: 'cab', route_name: 'Janpath' }}],
        }}),
      }};
    }}
    if (url === '/api/research/experiments' && opts && opts.method === 'POST') {{
      posted.push(JSON.parse(opts.body));
      return {{
        ok: true, status: 201,
        json: async () => ({{
          status: 'success',
          experiment_id: 1,
          experiment: {{
            id: 1, experiment_name: 'JS Test Exp', experiment_type: 'simulated', status: 'completed',
            journeys_count: 1, vehicle_names: ['Cab'], providers: ['uber', 'rapido'],
            traffic_condition: 'heavy', weather_condition: 'rainy', demand_multiplier: 1.5,
            run_count: 1, fare_model_version: 'm4-illustrative-v1',
            execution_summary: {{ ineligible_combinations: [] }},
            recommendations: [{{ journey_id: 10, vehicle_name: 'Cab', cheapest: {{ provider_name: 'Rapido', estimated_fare: 200 }}, fastest: {{ route_name: 'Janpath', duration_minutes: 25.9 }}, best_overall: {{ provider_name: 'Rapido', scores: {{ weighted_score: 0.0 }} }} }}],
            results: [{{ source_journey_id: 10, pickup_name: 'CP', destination_name: 'IG', vehicle_name: 'Cab', provider_model_label: 'Uber-inspired Pricing Model', distance_km: 5.0, baseline_duration_minutes: 15.0, simulated_duration_minutes: 25.9, traffic_condition: 'heavy', weather_condition: 'rainy', demand_multiplier: 1.5, base_fare: 50, distance_charge: 60, time_charge: 51.8, demand_adjustment: 80.9, final_fare: 242.7 }}],
          }},
        }}),
      }};
    }}
    if (url.startsWith('/api/research/experiments')) {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success',
          experiments: [{{ id: 1, experiment_name: 'JS Test Exp', experiment_type: 'simulated', status: 'completed', journeys_count: 1, vehicle_names: ['Cab'], result_count: 1, traffic_condition: 'heavy', weather_condition: 'rainy', demand_multiplier: 1.5, run_count: 1 }}],
        }}),
      }};
    }}
    if (url === '/api/research/analysis') {{
      return {{
        ok: true, status: 200,
        json: async () => ({{
          status: 'success', has_data: true,
          overview: {{ total_experiments: 1, baseline_experiments: 0, simulated_experiments: 1, total_result_rows: 1, baseline_result_rows: 0, simulated_result_rows: 1, distinct_journeys_tested: 1 }},
          baseline_analysis: {{ has_data: false }},
          simulated_analysis: {{
            has_data: true, sample_count: 1, experiment_count: 1,
            duration_impact: {{ average_baseline_duration_minutes: 15.0, average_simulated_duration_minutes: 25.9, average_additional_delay_minutes: 10.9, average_delay_percentage: 72.7 }},
            by_traffic_condition: [{{ condition: 'heavy', label: 'Heavy', has_data: true, sample_count: 1, average_baseline_duration_minutes: 15.0, average_simulated_duration_minutes: 25.9 }}],
            by_demand_multiplier: [{{ demand_multiplier: 1.5, label: '1.50x', sample_count: 1 }}],
          }},
        }}),
      }};
    }}
    throw new Error('Unexpected fetch: ' + url);
  }},
}};
sandbox.globalThis = sandbox;
vm.runInNewContext(appCode, sandbox);

(async () => {{
  await new Promise(r => setTimeout(r, 40));
  if (elements['res-kpi-experiments'].textContent !== '1') throw new Error('Wrong KPI experiments count');
  if (elements['res-experiments-list'].children.length !== 1) throw new Error('Expected 1 experiment card');
  if (chartInstances.length !== 1) throw new Error('Expected simulated Chart.js instance');

  // Switching to baseline must lock traffic, weather, and demand to 1.0x
  radioType = 'baseline';
  radioListeners.forEach((fn) => fn());
  if (!elements['res-demand-input'].disabled || elements['res-demand-input'].value !== '1') {{
    throw new Error('Expected baseline mode to lock demand_multiplier at 1.0');
  }}
  radioType = 'simulated';
  radioListeners.forEach((fn) => fn());
  if (elements['res-demand-input'].disabled) throw new Error('Expected simulated mode to unlock demand');
  elements['res-demand-input'].value = '1.5';

  elements['res-config-form'].dispatchEvent({{ type: 'submit', preventDefault() {{}} }});
  await new Promise(r => setTimeout(r, 40));
  if (posted.length !== 1 || !posted[0].execute) throw new Error('Expected create+run POST payload');
  if (elements['res-detail-tbody'].children.length !== 1) throw new Error('Expected 1 detail result row');
  console.log('MILESTONE9_UI_OK');
}})().catch(err => {{ console.error(err); process.exit(1); }});
"""
        proc = subprocess.run(["node", "-"], input=harness, capture_output=True, text=True, timeout=15, check=False)
        self.assertEqual(proc.returncode, 0, msg=f"stderr={proc.stderr}\nstdout={proc.stdout}")
        self.assertIn("MILESTONE9_UI_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
