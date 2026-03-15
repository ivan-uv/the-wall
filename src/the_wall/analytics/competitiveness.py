"""The Competitiveness Engine — predict marathon times and percentile rankings.

Prediction approaches:
1. Extended Riegel Model: individual-specific exponent from two race results
2. Multi-variable adjustment: course + weather + age-group correction
3. Percentile ranking against historical Mega Dataset distributions
"""

import math
from dataclasses import dataclass
from typing import Optional

import polars as pl
import duckdb

from ..scrapers.base import Race
from ..normalization.course import berlin_equivalent, COURSE_PROFILES, format_time
from ..normalization.weather import weather_penalty, RaceWeather


@dataclass
class RaceResult:
    """A runner's result from a single race."""
    distance_km: float
    time_sec: float


@dataclass
class Prediction:
    """Predicted performance at a specific major."""
    race: Race
    predicted_time_sec: float
    predicted_time_fmt: str
    berlin_equivalent_sec: float
    berlin_equivalent_fmt: str
    method: str  # "riegel_standard", "riegel_extended", "multi_variable"


@dataclass
class CompetitivenessReport:
    """Full report comparing a runner across all majors."""
    predictions: list[Prediction]
    runner_profile: str  # "speed_dominant", "endurance_dominant", "balanced"
    riegel_exponent: float


def riegel_predict(
    known: RaceResult,
    target_distance_km: float,
    exponent: float = 1.06,
) -> float:
    """Standard Riegel formula: T2 = T1 * (D2/D1)^exponent.

    Args:
        known: A recent race result.
        target_distance_km: Target race distance (42.195 for marathon).
        exponent: Pace decay exponent (default 1.06, too optimistic for
                  recreational runners — see extended_riegel_exponent).

    Returns:
        Predicted time in seconds.
    """
    return known.time_sec * (target_distance_km / known.distance_km) ** exponent


def extended_riegel_exponent(race_a: RaceResult, race_b: RaceResult) -> float:
    """Calculate a runner-specific Riegel exponent from two race results.

    Uses: exponent = log(T2/T1) / log(D2/D1)

    This reveals whether a runner is:
    - Speed-dominant (exponent < 1.06): fast-twitch, fades at distance
    - Endurance-dominant (exponent > 1.06): holds pace well over distance
    - Balanced (~1.06)

    Args:
        race_a: Shorter race result (e.g., 5K).
        race_b: Longer race result (e.g., half marathon).

    Returns:
        Individual-specific exponent.
    """
    if race_a.distance_km >= race_b.distance_km:
        race_a, race_b = race_b, race_a

    return math.log(race_b.time_sec / race_a.time_sec) / math.log(
        race_b.distance_km / race_a.distance_km
    )


def classify_runner(exponent: float) -> str:
    """Classify a runner's profile based on their Riegel exponent.

    Higher exponent = steeper pace decay over distance = speed-dominant
    (fast-twitch, strong at short races, fades at marathon distance).
    Lower exponent = pace holds well = endurance-dominant
    (slow-twitch, durable, ideal marathon profile).
    """
    if exponent < 1.04:
        return "endurance_dominant"
    elif exponent > 1.08:
        return "speed_dominant"
    return "balanced"


MARATHON_KM = 42.195


def predict_all_majors(
    known: RaceResult,
    exponent: float = 1.06,
    weather_conditions: Optional[dict[Race, RaceWeather]] = None,
) -> list[Prediction]:
    """Predict finish times for all seven majors.

    Args:
        known: A recent race result at any distance.
        exponent: Riegel exponent (use extended_riegel_exponent for precision).
        weather_conditions: Optional per-race weather for adjustment.

    Returns:
        List of Predictions, one per major, sorted fastest to slowest.
    """
    base_time = riegel_predict(known, MARATHON_KM, exponent)
    predictions = []

    for race in Race:
        profile = COURSE_PROFILES[race]
        # Course adjustment: divide by multiplier to get course-specific time
        # (multiplier < 1 means harder course, so dividing makes time larger)
        course_adjusted = base_time / profile.berlin_multiplier

        # Weather adjustment
        if weather_conditions and race in weather_conditions:
            wp = weather_penalty(weather_conditions[race])
            course_adjusted *= wp

        be = berlin_equivalent(course_adjusted, race)

        method = "riegel_extended" if exponent != 1.06 else "riegel_standard"

        predictions.append(Prediction(
            race=race,
            predicted_time_sec=round(course_adjusted, 1),
            predicted_time_fmt=format_time(course_adjusted),
            berlin_equivalent_sec=round(be, 1),
            berlin_equivalent_fmt=format_time(be),
            method=method,
        ))

    predictions.sort(key=lambda p: p.predicted_time_sec)
    return predictions


def generate_report(
    race_a: RaceResult,
    race_b: Optional[RaceResult] = None,
    weather_conditions: Optional[dict[Race, RaceWeather]] = None,
) -> CompetitivenessReport:
    """Generate a full Competitiveness Report.

    Args:
        race_a: A recent race result.
        race_b: Optional second race result for extended Riegel.
        weather_conditions: Optional per-race weather data.

    Returns:
        CompetitivenessReport with predictions for all majors.
    """
    if race_b:
        exponent = extended_riegel_exponent(race_a, race_b)
    else:
        # Default to a more conservative exponent for recreational runners
        exponent = 1.08

    profile = classify_runner(exponent)
    predictions = predict_all_majors(
        race_a, exponent, weather_conditions
    )

    return CompetitivenessReport(
        predictions=predictions,
        runner_profile=profile,
        riegel_exponent=round(exponent, 4),
    )
