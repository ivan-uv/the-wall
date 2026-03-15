"""The Wall Index — second-half vs first-half split ratio analysis.

Only computed for races with reliable split data (Berlin, Boston, Chicago
with full support; London and NYC with half-split only).
"""

from dataclasses import dataclass
from typing import Optional

import polars as pl

from ..scrapers.base import Race, SPLIT_DATA_QUALITY


@dataclass
class WallAnalysis:
    """Wall Index results for a single runner."""
    wall_index: float       # second_half / first_half ratio
    category: str           # "negative_split", "even", "mild_fade", "hit_the_wall"
    first_half_sec: float
    second_half_sec: float


def compute_wall_index(
    finish_time_sec: float,
    half_split_sec: float,
) -> Optional[WallAnalysis]:
    """Compute the Wall Index for a single runner.

    Args:
        finish_time_sec: Net finish time in seconds.
        half_split_sec: Time at the halfway mark in seconds.

    Returns:
        WallAnalysis or None if data is insufficient.
    """
    if half_split_sec <= 0 or finish_time_sec <= half_split_sec:
        return None

    second_half = finish_time_sec - half_split_sec
    ratio = second_half / half_split_sec

    if ratio < 1.0:
        category = "negative_split"
    elif ratio < 1.03:
        category = "even"
    elif ratio < 1.10:
        category = "mild_fade"
    else:
        category = "hit_the_wall"

    return WallAnalysis(
        wall_index=ratio,
        category=category,
        first_half_sec=half_split_sec,
        second_half_sec=second_half,
    )


def add_wall_index_to_df(df: pl.DataFrame) -> pl.DataFrame:
    """Add wall_index and wall_category columns to a finisher DataFrame.

    Requires 'finish_time_sec' and 'half_split_sec' columns.
    Rows without valid half splits get null values.
    """
    if "half_split_sec" not in df.columns:
        return df.with_columns(
            pl.lit(None).alias("wall_index").cast(pl.Float64),
            pl.lit(None).alias("wall_category").cast(pl.Utf8),
        )

    return df.with_columns(
        (
            (pl.col("finish_time_sec") - pl.col("half_split_sec"))
            / pl.col("half_split_sec")
        )
        .alias("wall_index"),
    ).with_columns(
        pl.when(pl.col("wall_index").is_null())
        .then(pl.lit(None))
        .when(pl.col("wall_index") < 1.0)
        .then(pl.lit("negative_split"))
        .when(pl.col("wall_index") < 1.03)
        .then(pl.lit("even"))
        .when(pl.col("wall_index") < 1.10)
        .then(pl.lit("mild_fade"))
        .otherwise(pl.lit("hit_the_wall"))
        .alias("wall_category")
    )


def wall_summary(df: pl.DataFrame, race: Race) -> dict:
    """Compute aggregate Wall Index statistics for a race.

    Returns a summary dict with distribution of wall categories
    and average wall index.
    """
    split_quality = SPLIT_DATA_QUALITY.get(race, "none")
    if split_quality == "none":
        return {
            "race": race.value,
            "split_data_available": False,
            "note": "Split data not available for this race.",
        }

    df_with_wall = add_wall_index_to_df(df)
    valid = df_with_wall.filter(pl.col("wall_index").is_not_null())

    if len(valid) == 0:
        return {
            "race": race.value,
            "split_data_available": True,
            "valid_records": 0,
            "note": "No valid split data in this dataset.",
        }

    total = len(valid)
    category_counts = (
        valid.group_by("wall_category")
        .agg(pl.count().alias("count"))
        .sort("wall_category")
    )

    return {
        "race": race.value,
        "split_data_available": True,
        "valid_records": total,
        "mean_wall_index": round(valid["wall_index"].mean(), 4),
        "median_wall_index": round(valid["wall_index"].median(), 4),
        "pct_hit_the_wall": round(
            len(valid.filter(pl.col("wall_category") == "hit_the_wall")) / total * 100, 1
        ),
        "pct_negative_split": round(
            len(valid.filter(pl.col("wall_category") == "negative_split")) / total * 100, 1
        ),
        "distribution": {
            row["wall_category"]: row["count"]
            for row in category_counts.iter_rows(named=True)
        },
    }
