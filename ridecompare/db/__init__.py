"""SQLite persistence layer package for RideCompare."""

from ridecompare.db.database import CURRENT_SCHEMA_VERSION, DatabaseManager

__all__ = ["CURRENT_SCHEMA_VERSION", "DatabaseManager"]
