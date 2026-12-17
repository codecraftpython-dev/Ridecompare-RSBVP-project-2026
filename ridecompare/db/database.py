"""SQLite database connection manager and versioned schema migrations for RideCompare."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from threading import RLock
from typing import Iterator

CURRENT_SCHEMA_VERSION = 4

_SCHEMA_V1_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS journeys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        submission_token TEXT UNIQUE,
        comparison_fingerprint TEXT NOT NULL,
        pickup_name TEXT NOT NULL,
        destination_name TEXT NOT NULL,
        pickup_lat REAL,
        pickup_lon REAL,
        destination_lat REAL,
        destination_lon REAL,
        selected_route_index INTEGER NOT NULL DEFAULT 0,
        route_name TEXT NOT NULL,
        routes_evaluated INTEGER NOT NULL DEFAULT 1,
        distance_km REAL NOT NULL,
        baseline_duration_minutes REAL NOT NULL,
        selected_vehicle TEXT NOT NULL,
        fare_model_version TEXT NOT NULL,
        cheapest_summary_json TEXT NOT NULL,
        fastest_summary_json TEXT NOT NULL,
        best_overall_summary_json TEXT NOT NULL,
        routes_snapshot_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fare_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        journey_id INTEGER NOT NULL,
        provider TEXT NOT NULL,
        provider_model_label TEXT NOT NULL,
        vehicle TEXT NOT NULL,
        is_selected_vehicle INTEGER NOT NULL DEFAULT 1,
        estimated_fare REAL NOT NULL,
        base_fare REAL NOT NULL,
        distance_charge REAL NOT NULL,
        time_charge REAL NOT NULL,
        minimum_fare REAL NOT NULL,
        minimum_fare_applied INTEGER NOT NULL DEFAULT 0,
        minimum_fare_adjustment REAL NOT NULL DEFAULT 0.0,
        additional_fixed_charges REAL NOT NULL DEFAULT 0.0,
        final_fare REAL NOT NULL,
        FOREIGN KEY (journey_id) REFERENCES journeys(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS simulation_scenarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        journey_id INTEGER NOT NULL,
        traffic_condition TEXT NOT NULL,
        weather_condition TEXT NOT NULL,
        traffic_multiplier REAL NOT NULL,
        weather_multiplier REAL NOT NULL,
        baseline_duration_minutes REAL NOT NULL,
        simulated_duration_minutes REAL NOT NULL,
        additional_delay_minutes REAL NOT NULL,
        delay_percentage REAL NOT NULL,
        impact_summary TEXT NOT NULL,
        simulated_recommendations_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (journey_id) REFERENCES journeys(id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS scenario_fare_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scenario_id INTEGER NOT NULL,
        provider TEXT NOT NULL,
        provider_model_label TEXT NOT NULL,
        vehicle TEXT NOT NULL,
        estimated_fare REAL NOT NULL,
        base_fare REAL NOT NULL,
        distance_charge REAL NOT NULL,
        time_charge REAL NOT NULL,
        minimum_fare_adjustment REAL NOT NULL DEFAULT 0.0,
        additional_fixed_charges REAL NOT NULL DEFAULT 0.0,
        final_fare REAL NOT NULL,
        breakdown_json TEXT NOT NULL,
        FOREIGN KEY (scenario_id) REFERENCES simulation_scenarios(id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_journeys_created_at ON journeys(created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_journeys_vehicle ON journeys(selected_vehicle)",
    "CREATE INDEX IF NOT EXISTS idx_journeys_fingerprint ON journeys(comparison_fingerprint)",
    "CREATE INDEX IF NOT EXISTS idx_fare_results_journey_id ON fare_results(journey_id)",
    "CREATE INDEX IF NOT EXISTS idx_fare_results_provider_selected ON fare_results(provider, is_selected_vehicle)",
    "CREATE INDEX IF NOT EXISTS idx_scenarios_journey_id ON simulation_scenarios(journey_id)",
    "CREATE INDEX IF NOT EXISTS idx_scenario_fares_scenario_id ON scenario_fare_results(scenario_id)",
)

_SCHEMA_V2_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS research_experiments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        experiment_name TEXT NOT NULL,
        experiment_type TEXT NOT NULL CHECK (experiment_type IN ('baseline', 'simulated')),
        status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'completed', 'failed')),
        selected_journey_ids_json TEXT NOT NULL,
        journey_snapshots_json TEXT NOT NULL,
        selected_vehicles_json TEXT NOT NULL,
        selected_providers_json TEXT NOT NULL,
        traffic_condition TEXT NOT NULL DEFAULT 'normal',
        weather_condition TEXT NOT NULL DEFAULT 'clear',
        traffic_multiplier REAL NOT NULL DEFAULT 1.0,
        weather_multiplier REAL NOT NULL DEFAULT 1.0,
        app_version TEXT NOT NULL,
        fare_model_version TEXT NOT NULL,
        assumptions_json TEXT NOT NULL,
        recommendations_json TEXT,
        execution_summary_json TEXT,
        last_run_error TEXT,
        run_count INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        executed_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS research_experiment_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        experiment_id INTEGER NOT NULL,
        journey_id INTEGER,
        source_journey_id INTEGER NOT NULL,
        linked_scenario_id INTEGER,
        pickup_name TEXT NOT NULL,
        destination_name TEXT NOT NULL,
        route_index INTEGER NOT NULL DEFAULT 0,
        route_name TEXT NOT NULL,
        experiment_type TEXT NOT NULL CHECK (experiment_type IN ('baseline', 'simulated')),
        vehicle TEXT NOT NULL,
        provider TEXT NOT NULL,
        provider_model_label TEXT NOT NULL,
        distance_km REAL NOT NULL,
        baseline_duration_minutes REAL NOT NULL,
        simulated_duration_minutes REAL,
        traffic_condition TEXT NOT NULL,
        weather_condition TEXT NOT NULL,
        base_fare REAL NOT NULL,
        distance_charge REAL NOT NULL,
        time_charge REAL NOT NULL,
        minimum_fare REAL NOT NULL,
        minimum_fare_applied INTEGER NOT NULL DEFAULT 0,
        minimum_fare_adjustment REAL NOT NULL DEFAULT 0.0,
        additional_fixed_charges REAL NOT NULL DEFAULT 0.0,
        final_fare REAL NOT NULL,
        breakdown_json TEXT NOT NULL,
        is_cheapest_in_group INTEGER NOT NULL DEFAULT 0,
        recommendation_score REAL,
        model_version TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (experiment_id) REFERENCES research_experiments(id) ON DELETE CASCADE,
        FOREIGN KEY (journey_id) REFERENCES journeys(id) ON DELETE SET NULL,
        FOREIGN KEY (linked_scenario_id) REFERENCES simulation_scenarios(id) ON DELETE SET NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_research_exp_created_at ON research_experiments(created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_research_exp_type ON research_experiments(experiment_type)",
    "CREATE INDEX IF NOT EXISTS idx_research_res_exp_id ON research_experiment_results(experiment_id)",
    "CREATE INDEX IF NOT EXISTS idx_research_res_type_veh_prov ON research_experiment_results(experiment_type, vehicle, provider)",
    "CREATE INDEX IF NOT EXISTS idx_research_res_source_journey ON research_experiment_results(source_journey_id)",
)

_SCHEMA_V3_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS feedback_submissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL,
        category TEXT NOT NULL CHECK (category IN ('general', 'suggestion', 'bug', 'praise')),
        message TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_feedback_created_at ON feedback_submissions(created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_feedback_category ON feedback_submissions(category)",
)


class DatabaseManager:
    """Manages SQLite connections, foreign-key enforcement, and schema migrations."""

    def __init__(self, database_path: str) -> None:
        self.database_path = (database_path or ":memory:").strip()
        self._is_memory = self.database_path == ":memory:"
        self._lock = RLock()
        self._memory_conn: sqlite3.Connection | None = None

    def _create_connection(self) -> sqlite3.Connection:
        if not self._is_memory:
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            self.database_path,
            check_same_thread=False if self._is_memory else True,
            timeout=10.0,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if not self._is_memory:
            conn.execute("PRAGMA journal_mode = WAL")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a SQLite connection with foreign-key enforcement enabled."""
        if self._is_memory:
            with self._lock:
                if self._memory_conn is None:
                    self._memory_conn = self._create_connection()
                yield self._memory_conn
            return

        conn = self._create_connection()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection wrapped in an atomic commit/rollback transaction."""
        with self.connection() as conn:
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def initialize(self) -> int:
        """Create schema_migrations and apply any pending database migrations."""
        with self.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
            row = conn.execute("SELECT MAX(version) AS max_ver FROM schema_migrations").fetchone()
            current_version = int(row["max_ver"]) if row and row["max_ver"] is not None else 0

            if current_version < 1:
                for stmt in _SCHEMA_V1_STATEMENTS:
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (1, "m8_initial_schema", datetime.now(timezone.utc).isoformat()),
                )
                current_version = 1

            if current_version < 2:
                for stmt in _SCHEMA_V2_STATEMENTS:
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (2, "m9_research_experiments", datetime.now(timezone.utc).isoformat()),
                )
                current_version = 2

            if current_version < 3:
                for stmt in _SCHEMA_V3_STATEMENTS:
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (3, "feedback_submissions", datetime.now(timezone.utc).isoformat()),
                )
                current_version = 3

            if current_version < 4:
                legacy_columns: tuple[tuple[str, tuple[str, ...]], ...] = (
                    ("journeys", ("demand_multiplier",)),
                    ("fare_results", ("demand_multiplier", "demand_adjustment")),
                    ("simulation_scenarios", ("demand_multiplier",)),
                    ("scenario_fare_results", ("demand_multiplier", "demand_adjustment")),
                    ("research_experiments", ("demand_multiplier",)),
                    ("research_experiment_results", ("demand_multiplier", "demand_adjustment")),
                )
                existing_tables = {
                    r[0]
                    for r in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }
                for table_name, cols_to_drop in legacy_columns:
                    if table_name not in existing_tables:
                        continue
                    present_cols = {
                        r[1]
                        for r in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
                    }
                    for col_name in cols_to_drop:
                        if col_name in present_cols:
                            conn.execute(f"ALTER TABLE {table_name} DROP COLUMN {col_name}")

                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (4, "remove_demand_multiplier", datetime.now(timezone.utc).isoformat()),
                )
                current_version = 4

        return current_version

    def get_schema_version(self) -> int:
        """Return the highest applied schema migration version."""
        with self.connection() as conn:
            row = conn.execute("SELECT MAX(version) AS max_ver FROM schema_migrations").fetchone()
            return int(row["max_ver"]) if row and row["max_ver"] is not None else 0

    def close(self) -> None:
        """Close persistent in-memory connection if open."""
        with self._lock:
            if self._memory_conn is not None:
                self._memory_conn.close()
                self._memory_conn = None
