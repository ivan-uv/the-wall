"""Course difficulty normalization — converts any major marathon time to a Berlin Equivalent."""

from dataclasses import dataclass
from ..scrapers.base import Race


@dataclass
class CourseProfile:
    """Physical characteristics of a marathon course."""
    elevation_gain_m: float
    elevation_loss_m: float
    difficulty_label: str
    # Non-linear multiplier: observed_time * multiplier = berlin_equivalent
    # Values derived from aggregate finish time distributions relative to Berlin.
    # A multiplier < 1.0 means the course is harder (times are slower),
    # so dividing by it normalizes up to what they'd run on a flat course.
    berlin_multiplier: float


# Course multipliers are empirical estimates based on:
# - Elevation profile analysis (refs 26, 27 in spec)
# - Historical median finish time ratios vs Berlin
# - Expert coaching literature
#
# These are starting values — they should be refined with actual
# Mega Dataset distributions once enough data is collected.
COURSE_PROFILES = {
    Race.BERLIN: CourseProfile(
        elevation_gain_m=73,
        elevation_loss_m=79,
        difficulty_label="Fastest",
        berlin_multiplier=1.0,  # Reference course
    ),
    Race.CHICAGO: CourseProfile(
        elevation_gain_m=74,
        elevation_loss_m=73,
        difficulty_label="Very Fast",
        berlin_multiplier=0.995,  # Nearly identical to Berlin
    ),
    Race.TOKYO: CourseProfile(
        elevation_gain_m=60,
        elevation_loss_m=98,
        difficulty_label="Fast",
        berlin_multiplier=0.985,  # Technical turns cause minor slowdown
    ),
    Race.LONDON: CourseProfile(
        elevation_gain_m=127,
        elevation_loss_m=161,
        difficulty_label="Moderate",
        berlin_multiplier=0.975,
    ),
    Race.BOSTON: CourseProfile(
        elevation_gain_m=248,
        elevation_loss_m=388,
        difficulty_label="Hard",
        # Net downhill but Newton Hills exact a heavy toll;
        # eccentric loading from descents adds fatigue
        berlin_multiplier=0.955,
    ),
    Race.NYC: CourseProfile(
        elevation_gain_m=246,
        elevation_loss_m=251,
        difficulty_label="Hardest",
        # Five bridges + rolling hills + pacing breaks
        berlin_multiplier=0.945,
    ),
    Race.SYDNEY: CourseProfile(
        elevation_gain_m=317,
        elevation_loss_m=400,
        difficulty_label="Elite/Hard",
        berlin_multiplier=0.940,
    ),
}


def berlin_equivalent(finish_time_sec: float, race: Race) -> float:
    """Convert a finish time from any major to a Berlin Equivalent.

    The Berlin Equivalent represents what time a runner would theoretically
    achieve on the flat, fast Berlin course under optimal conditions.

    Args:
        finish_time_sec: Net finish time in seconds.
        race: Which major the time was recorded at.

    Returns:
        Berlin Equivalent time in seconds.
    """
    profile = COURSE_PROFILES[race]
    return finish_time_sec * profile.berlin_multiplier


def format_time(seconds: float) -> str:
    """Format seconds as H:MM:SS."""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"
