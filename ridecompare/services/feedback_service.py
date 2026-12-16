"""Validation, sanitization, and SQLite persistence for user feedback submissions."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

from ridecompare.db.database import DatabaseManager

ALLOWED_FEEDBACK_CATEGORIES: tuple[str, ...] = ("general", "suggestion", "bug", "praise")
FEEDBACK_CATEGORY_LABELS: dict[str, str] = {
    "general": "General",
    "suggestion": "Suggestion",
    "bug": "Bug",
    "praise": "Praise",
}

_EMAIL_RE = re.compile(r"^[^\s@<>()\[\]\\,;:\"]+@[^\s@<>()\[\]\\,;:\"]+\.[A-Za-z]{2,63}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class FeedbackValidationError(ValueError):
    """Raised when a submitted feedback payload fails validation."""


class FeedbackService:
    """Validates, sanitizes, and persists user feedback into SQLite."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager

    @staticmethod
    def _strip_control_chars(value: str, *, allow_newlines: bool) -> str:
        cleaned = _CONTROL_CHARS_RE.sub("", value)
        if not allow_newlines:
            return " ".join(cleaned.split())
        normalized = cleaned.replace("\r\n", "\n").replace("\r", "\n")
        return "\n".join(line.rstrip() for line in normalized.split("\n")).strip()

    @classmethod
    def validate_payload(cls, payload: Any) -> dict[str, str]:
        """Validate and sanitize Name, Email, Category, and Feedback message."""
        if not isinstance(payload, dict):
            raise FeedbackValidationError("Feedback submission must be a JSON object.")

        raw_name = payload.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise FeedbackValidationError("Please enter your name.")
        name = cls._strip_control_chars(raw_name, allow_newlines=False)
        if len(name) < 2:
            raise FeedbackValidationError("Name must be at least 2 characters.")
        if len(name) > 100:
            raise FeedbackValidationError("Name cannot exceed 100 characters.")

        raw_email = payload.get("email")
        if not isinstance(raw_email, str) or not raw_email.strip():
            raise FeedbackValidationError("Please enter your email address.")
        if "\r" in raw_email or "\n" in raw_email:
            raise FeedbackValidationError("Email address contains invalid characters.")
        email = cls._strip_control_chars(raw_email, allow_newlines=False).lower()
        if len(email) > 254 or not _EMAIL_RE.match(email):
            raise FeedbackValidationError("Please enter a valid email address.")

        raw_category = payload.get("category")
        if raw_category is None or not isinstance(raw_category, str) or not raw_category.strip():
            raise FeedbackValidationError("Please select a feedback category.")
        category = cls._strip_control_chars(raw_category, allow_newlines=False).lower()
        if category not in ALLOWED_FEEDBACK_CATEGORIES:
            raise FeedbackValidationError(
                "Category must be one of: General, Suggestion, Bug, or Praise."
            )

        raw_message = payload.get("message")
        if raw_message is None and "feedback" in payload:
            raw_message = payload.get("feedback")
        if not isinstance(raw_message, str) or not raw_message.strip():
            raise FeedbackValidationError("Please enter your feedback message.")
        message = cls._strip_control_chars(raw_message, allow_newlines=True)
        if len(message) < 5:
            raise FeedbackValidationError("Feedback message must be at least 5 characters.")
        if len(message) > 2000:
            raise FeedbackValidationError("Feedback message cannot exceed 2000 characters.")

        return {
            "name": name,
            "email": email,
            "category": category,
            "message": message,
        }

    def submit_feedback(self, payload: Any) -> dict[str, Any]:
        """Validate, sanitize, and save a feedback submission into SQLite."""
        cleaned = self.validate_payload(payload)
        created_at = datetime.now(timezone.utc).isoformat()

        with self.db.transaction() as conn:
            cursor = conn.execute(
                """
                INSERT INTO feedback_submissions (name, email, category, message, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    cleaned["name"],
                    cleaned["email"],
                    cleaned["category"],
                    cleaned["message"],
                    created_at,
                ),
            )
            feedback_id = int(cursor.lastrowid)

        return {
            "id": feedback_id,
            "name": cleaned["name"],
            "email": cleaned["email"],
            "category": cleaned["category"],
            "category_label": FEEDBACK_CATEGORY_LABELS[cleaned["category"]],
            "message": cleaned["message"],
            "created_at": created_at,
        }

    def list_recent_feedback(self, limit: int = 50) -> list[dict[str, Any]]:
        """Retrieve recent feedback submissions ordered newest-first."""
        safe_limit = max(1, min(int(limit), 200))
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, name, email, category, message, created_at
                FROM feedback_submissions
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        return [
            {
                "id": int(row["id"]),
                "name": row["name"],
                "email": row["email"],
                "category": row["category"],
                "category_label": FEEDBACK_CATEGORY_LABELS.get(row["category"], row["category"].title()),
                "message": row["message"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
