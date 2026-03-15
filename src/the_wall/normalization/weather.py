"""Weather-based performance penalty coefficients.

Research basis:
- Optimal marathon conditions: 2-13C (35-55F), WBGT ~9C
- Above 18C: humidity becomes critical, up to 8% slowdown
- Refs 30, 31, 32 in project spec
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class RaceWeather:
    """Weather conditions during a specific race."""
    temp_celsius: float
    humidity_pct: float  # 0-100
    wind_speed_kmh: float = 0.0
    rain: bool = False


def weather_penalty(weather: RaceWeather) -> float:
    """Calculate a multiplicative penalty factor for weather conditions.

    Returns a value >= 1.0 representing the fraction by which
    finish times are expected to increase due to weather.
    A return of 1.0 means optimal conditions (no penalty).

    The penalty is applied as: adjusted_time = finish_time * penalty

    To compute Berlin Equivalent with weather:
        be = finish_time * course_multiplier / weather_penalty

    This "removes" the weather handicap, showing what the runner
    could have done in ideal conditions.
    """
    temp = weather.temp_celsius
    humidity = weather.humidity_pct

    # Optimal zone: 2-13C — no penalty
    if 2.0 <= temp <= 13.0 and humidity <= 60:
        return 1.0

    penalty = 1.0

    # Cold penalty (minor — mostly affects muscles/breathing)
    if temp < 2.0:
        penalty += 0.005 * (2.0 - temp)  # ~0.5% per degree below 2C

    # Heat penalty (major — exponential above 18C)
    if temp > 13.0:
        excess = temp - 13.0
        # Gradual ramp from 13-18C, steeper above 18C
        if temp <= 18.0:
            penalty += 0.003 * excess  # ~0.3% per degree in transition zone
        else:
            # Base penalty for 13-18C range
            penalty += 0.003 * 5.0
            # Steeper penalty above 18C
            severe_excess = temp - 18.0
            penalty += 0.008 * severe_excess  # ~0.8% per degree

    # Humidity amplifier (only significant above 13C)
    if temp > 13.0 and humidity > 60:
        humidity_factor = (humidity - 60) / 100  # 0 to 0.4
        penalty += humidity_factor * 0.03  # Up to ~1.2% additional

    # Wind penalty (headwind approximation)
    if weather.wind_speed_kmh > 15:
        penalty += 0.002 * (weather.wind_speed_kmh - 15)

    # Cap at 8% — research max for non-extreme conditions
    return min(penalty, 1.08)


# Historical weather data for notable race-year combinations.
# This will be expanded as we build the Mega Dataset.
HISTORICAL_WEATHER: dict[tuple[str, int], RaceWeather] = {
    # Chicago 2007 — the catastrophic heat year
    ("chicago", 2007): RaceWeather(temp_celsius=31.0, humidity_pct=83),
    # Berlin 2023 — near-optimal
    ("berlin", 2023): RaceWeather(temp_celsius=12.0, humidity_pct=55),
    # Boston 2018 — cold rain and headwind
    ("boston", 2018): RaceWeather(temp_celsius=5.0, humidity_pct=90, wind_speed_kmh=35, rain=True),
    # NYC 2024 — mild fall day
    ("nyc", 2024): RaceWeather(temp_celsius=14.0, humidity_pct=50),
}
