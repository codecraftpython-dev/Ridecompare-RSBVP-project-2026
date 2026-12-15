"""Centralized illustrative traffic and weather simulation assumptions for RideCompare.

IMPORTANT DISCLAIMER:
All traffic and weather duration multipliers defined here are illustrative
mathematical simulation assumptions for scenario modelling and academic
demonstration. They are NOT measured real-time traffic feeds, meteorological
observations, or commercial provider pricing rules.

Calibration Guidance:
To calibrate these multipliers later using empirical research data:
1. Collect baseline (off-peak, clear-weather) and observed travel durations for
   identical origin-destination corridors under moderate/heavy congestion and
   rainy conditions.
2. Compute median empirical duration ratios relative to baseline free-flow
   estimates and update the `multiplier` values below while documenting the
   sample period and region.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ScenarioConditionProfile:
    """Immutable multiplier profile for a simulated traffic or weather condition."""

    condition_id: str
    label: str
    multiplier: Decimal
    description: str


TRAFFIC_ORDER: tuple[str, ...] = ("normal", "moderate", "heavy")
WEATHER_ORDER: tuple[str, ...] = ("clear", "rainy")

DEFAULT_TRAFFIC_CONDITION = "normal"
DEFAULT_WEATHER_CONDITION = "clear"

TRAFFIC_CONDITIONS: dict[str, ScenarioConditionProfile] = {
    "normal": ScenarioConditionProfile(
        condition_id="normal",
        label="Normal",
        multiplier=Decimal("1.00"),
        description="Baseline Google Routes API duration (1.00x).",
    ),
    "moderate": ScenarioConditionProfile(
        condition_id="moderate",
        label="Moderate",
        multiplier=Decimal("1.20"),
        description="Illustrative moderate congestion assumption (+20% travel time).",
    ),
    "heavy": ScenarioConditionProfile(
        condition_id="heavy",
        label="Heavy",
        multiplier=Decimal("1.50"),
        description="Illustrative peak congestion assumption (+50% travel time).",
    ),
}

WEATHER_CONDITIONS: dict[str, ScenarioConditionProfile] = {
    "clear": ScenarioConditionProfile(
        condition_id="clear",
        label="Clear",
        multiplier=Decimal("1.00"),
        description="No weather-related travel delay (1.00x).",
    ),
    "rainy": ScenarioConditionProfile(
        condition_id="rainy",
        label="Rainy",
        multiplier=Decimal("1.15"),
        description="Illustrative rainy-weather slowdown assumption (+15% travel time).",
    ),
}

SIMULATION_DISCLAIMER = (
    "Traffic and weather multipliers are illustrative simulation assumptions, not live "
    "traffic/weather measurements or commercial provider pricing rules. "
    "All fares remain mathematical estimates based on configurable model assumptions."
)
