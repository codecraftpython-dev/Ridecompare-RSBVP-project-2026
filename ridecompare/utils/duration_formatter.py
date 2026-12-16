"""Human-readable duration formatting utility matching RideCompare frontend formatting."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

_TENTH = Decimal("0.1")
_TENTHS_PER_HOUR = 600


def _parse_non_negative_tenths(minutes: Any) -> int | None:
    """Parse finite non-negative duration minutes into rounded 0.1-minute integer tenths."""
    if isinstance(minutes, bool) or minutes is None:
        return None

    if isinstance(minutes, Decimal):
        dec = minutes
    elif isinstance(minutes, (int, float)):
        try:
            dec = Decimal(str(minutes))
        except InvalidOperation:
            return None
    elif isinstance(minutes, str):
        cleaned = minutes.strip()
        if not cleaned:
            return None
        try:
            dec = Decimal(cleaned)
        except InvalidOperation:
            return None
    else:
        return None

    if not dec.is_finite() or dec < Decimal("0"):
        return None

    quantized = dec.quantize(_TENTH, rounding=ROUND_HALF_UP)
    return int(quantized * 10)


def _format_tenths_number(tenths: int) -> str:
    """Format an integer tenths value as whole number when .0, else 1 decimal place."""
    if tenths % 10 == 0:
        return str(tenths // 10)
    return f"{tenths / 10:.1f}"


def format_duration(minutes: Any, fallback: str = "--") -> str:
    """Format non-negative duration minutes into standardized `min` / `hr` display strings.

    Rules:
    - Preserves RideCompare's existing 0.1-minute rounding (`ROUND_HALF_UP`), dropping
      trailing `.0` on whole-minute values.
    - Less than 60 minutes: `<m> min` (e.g., `0 min`, `15 min`, `34.5 min`, `59 min`).
    - 60 minutes or more: `<h> hr` or `<h> hr <m> min` (never converting hours into days,
      e.g., `60` -> `1 hr`, `85` -> `1 hr 25 min`, `1440` -> `24 hr`, `1578` -> `26 hr 18 min`).
    - Null, missing, boolean, negative, or non-finite values safely return `fallback`.
    """
    tenths = _parse_non_negative_tenths(minutes)
    if tenths is None:
        return fallback

    hours, rem_tenths = divmod(tenths, _TENTHS_PER_HOUR)
    if hours == 0:
        return f"{_format_tenths_number(rem_tenths)} min"
    if rem_tenths == 0:
        return f"{hours} hr"
    return f"{hours} hr {_format_tenths_number(rem_tenths)} min"


def format_duration_delta(minutes: Any, fallback: str = "--") -> str:
    """Format a signed duration delta (`+14.5 min`, `+0 min`, `+1 hr 25 min`)."""
    tenths = _parse_non_negative_tenths(minutes)
    if tenths is None:
        # Allow explicit signed formatting if a valid negative number is passed
        if isinstance(minutes, bool) or minutes is None:
            return fallback
        try:
            dec = Decimal(str(minutes).strip()) if isinstance(minutes, str) else Decimal(str(minutes))
        except (InvalidOperation, ValueError):
            return fallback
        if not dec.is_finite() or dec >= Decimal("0"):
            return fallback
        return f"-{format_duration(-dec, fallback=fallback)}"
    return f"+{format_duration(minutes, fallback=fallback)}"
