"""Abstract base scraper and shared types for World Marathon Majors data acquisition."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional

import polars as pl
from playwright.async_api import async_playwright, BrowserContext


class Race(Enum):
    BERLIN = "berlin"
    BOSTON = "boston"
    CHICAGO = "chicago"
    LONDON = "london"
    NYC = "nyc"
    TOKYO = "tokyo"
    SYDNEY = "sydney"


# Which races have reliable split data for Wall Index computation
SPLIT_DATA_QUALITY = {
    Race.BERLIN: "full",       # Full 5K splits via JSON API
    Race.BOSTON: "full",        # Checkpoint splits at 5K intervals
    Race.CHICAGO: "full",      # 5K/10K/Half/30K/40K checkpoints
    Race.LONDON: "half_only",  # Half split typically available
    Race.NYC: "half_only",     # Varies by year; half split common
    Race.TOKYO: "none",        # Limited split data in public results
    Race.SYDNEY: "none",       # Insufficient historical data
}


# Unified schema that all scrapers must produce
UNIFIED_SCHEMA = {
    "race": pl.Utf8,
    "year": pl.Int32,
    "bib": pl.Utf8,
    "name": pl.Utf8,            # May be hashed for privacy (Berlin)
    "gender": pl.Utf8,          # M / F / NB
    "age_group": pl.Utf8,       # e.g. "30-34"
    "country": pl.Utf8,         # ISO 3166-1 alpha-3
    "finish_time_sec": pl.Float64,  # Net finish time in seconds
    "clock_time_sec": pl.Float64,   # Gun time in seconds (nullable)
    "half_split_sec": pl.Float64,   # First half split in seconds (nullable)
    "split_5k_sec": pl.Float64,     # nullable
    "split_10k_sec": pl.Float64,    # nullable
    "split_15k_sec": pl.Float64,    # nullable
    "split_20k_sec": pl.Float64,    # nullable
    "split_25k_sec": pl.Float64,    # nullable
    "split_30k_sec": pl.Float64,    # nullable
    "split_35k_sec": pl.Float64,    # nullable
    "split_40k_sec": pl.Float64,    # nullable
    "overall_place": pl.Int32,
    "gender_place": pl.Int32,
    "age_group_place": pl.Int32,
}


@dataclass
class ScrapeConfig:
    """Configuration for a single scraping run."""
    race: Race
    year: int
    output_dir: Path = Path("data/raw")
    headless: bool = True
    rate_limit_ms: int = 500  # Delay between paginated requests


class MajorScraper(ABC):
    """Abstract base class for marathon-specific scrapers.

    Each subclass implements fetch_api_data() to handle
    the unique API/DOM structure of its results portal.
    """

    def __init__(self, config: ScrapeConfig):
        self.config = config
        self.raw_data: list[dict] = []

    @abstractmethod
    async def fetch_api_data(self) -> list[dict]:
        """Implement JSON API interception or DOM scraping per marathon.

        Returns a list of raw result dicts. Each dict should contain
        whatever fields the source provides — clean_schema() handles
        normalization to the unified schema.
        """
        ...

    @abstractmethod
    def clean_schema(self, raw: list[dict]) -> pl.DataFrame:
        """Transform raw scraped dicts into the unified schema.

        Must return a DataFrame conforming to UNIFIED_SCHEMA.
        Columns not available from this source should be set to null.
        """
        ...

    async def run(self) -> pl.DataFrame:
        """Execute the full scrape-clean pipeline."""
        self.raw_data = await self.fetch_api_data()
        df = self.clean_schema(self.raw_data)
        self._save_parquet(df)
        return df

    def _save_parquet(self, df: pl.DataFrame) -> Path:
        """Write the cleaned DataFrame to a Parquet file."""
        out_dir = self.config.output_dir / self.config.race.value
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{self.config.race.value}_{self.config.year}.parquet"
        df.write_parquet(path)
        return path

    async def _new_browser_context(self, headless: Optional[bool] = None) -> tuple:
        """Create a Playwright browser context. Caller must close it."""
        pw = await async_playwright().start()
        browser = await pw.chromium.launch(headless=headless or self.config.headless)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )
        return pw, browser, context

    @staticmethod
    def time_str_to_seconds(time_str: str) -> Optional[float]:
        """Convert 'H:MM:SS' or 'HH:MM:SS' or 'MM:SS' to total seconds."""
        if not time_str or time_str.strip() in ("", "-", "DNF", "DNS"):
            return None
        parts = time_str.strip().split(":")
        try:
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            elif len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
        except (ValueError, IndexError):
            return None
        return None
