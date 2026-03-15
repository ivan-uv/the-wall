"""DuckDB warehouse for the Mega Dataset.

Provides high-speed percentile calculations across millions of rows
without requiring a server. All data lives in local Parquet files
queried through DuckDB's in-process engine.
"""

from pathlib import Path

import duckdb
import polars as pl


class MegaDataset:
    """Interface to the consolidated marathon results warehouse."""

    def __init__(self, data_dir: Path = Path("data/processed")):
        self.data_dir = data_dir
        self.con = duckdb.connect()
        self._register_parquet_files()

    def _register_parquet_files(self):
        """Register all Parquet files in the data directory as a unified view."""
        parquet_glob = str(self.data_dir / "**" / "*.parquet")
        try:
            self.con.execute(f"""
                CREATE OR REPLACE VIEW mega_results AS
                SELECT * FROM read_parquet('{parquet_glob}', union_by_name=true)
            """)
        except duckdb.IOException:
            # No parquet files yet — create empty view
            self.con.execute("""
                CREATE OR REPLACE VIEW mega_results AS
                SELECT
                    NULL::VARCHAR AS race,
                    NULL::INTEGER AS year,
                    NULL::VARCHAR AS bib,
                    NULL::VARCHAR AS name,
                    NULL::VARCHAR AS gender,
                    NULL::VARCHAR AS age_group,
                    NULL::VARCHAR AS country,
                    NULL::DOUBLE AS finish_time_sec,
                    NULL::DOUBLE AS clock_time_sec,
                    NULL::DOUBLE AS half_split_sec,
                    NULL::INTEGER AS overall_place,
                    NULL::INTEGER AS gender_place,
                    NULL::INTEGER AS age_group_place
                WHERE false
            """)

    def percentile_rank(
        self,
        finish_time_sec: float,
        race: str,
        gender: str | None = None,
        age_group: str | None = None,
    ) -> dict:
        """Calculate where a given time ranks in the historical distribution.

        Args:
            finish_time_sec: The runner's net finish time in seconds.
            race: Race identifier (e.g., "berlin", "nyc").
            gender: Optional filter (M/F).
            age_group: Optional filter (e.g., "30-34").

        Returns:
            Dict with percentile, total_finishers, and rank.
        """
        conditions = ["race = ? AND finish_time_sec IS NOT NULL"]
        params: list = [race]

        if gender:
            conditions.append("gender = ?")
            params.append(gender)
        if age_group:
            conditions.append("age_group = ?")
            params.append(age_group)

        where = " AND ".join(conditions)

        result = self.con.execute(f"""
            SELECT
                COUNT(*) AS total,
                COUNT(CASE WHEN finish_time_sec <= ? THEN 1 END) AS faster_count
            FROM mega_results
            WHERE {where}
        """, [finish_time_sec] + params).fetchone()

        if not result or result[0] == 0:
            return {
                "percentile": None,
                "total_finishers": 0,
                "rank": None,
                "note": f"No data available for {race}" + (f" ({gender})" if gender else ""),
            }

        total, faster_count = result
        # Percentile = % of runners you're faster than
        percentile = round((1 - faster_count / total) * 100, 1)

        return {
            "percentile": percentile,
            "total_finishers": total,
            "rank": faster_count + 1,
            "top_pct": round(faster_count / total * 100, 1),
        }

    def race_stats(self, race: str, year: int | None = None) -> dict:
        """Get aggregate statistics for a race (optionally filtered by year)."""
        conditions = ["race = ? AND finish_time_sec IS NOT NULL"]
        params: list = [race]

        if year:
            conditions.append("year = ?")
            params.append(year)

        where = " AND ".join(conditions)

        result = self.con.execute(f"""
            SELECT
                COUNT(*) AS total_finishers,
                AVG(finish_time_sec) AS mean_time,
                MEDIAN(finish_time_sec) AS median_time,
                MIN(finish_time_sec) AS fastest,
                MAX(finish_time_sec) AS slowest,
                PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY finish_time_sec) AS p25,
                PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY finish_time_sec) AS p75,
                COUNT(DISTINCT country) AS countries_represented
            FROM mega_results
            WHERE {where}
        """, params).fetchone()

        if not result or result[0] == 0:
            return {"race": race, "total_finishers": 0}

        return {
            "race": race,
            "year": year,
            "total_finishers": result[0],
            "mean_time_sec": round(result[1], 1) if result[1] else None,
            "median_time_sec": round(result[2], 1) if result[2] else None,
            "fastest_sec": round(result[3], 1) if result[3] else None,
            "slowest_sec": round(result[4], 1) if result[4] else None,
            "p25_sec": round(result[5], 1) if result[5] else None,
            "p75_sec": round(result[6], 1) if result[6] else None,
            "countries_represented": result[7],
        }

    def traveler_tax(self, race: str, year: int | None = None) -> dict:
        """Compute the Traveler's Tax — performance difference for international runners.

        Compares median finish times of domestic vs international finishers.
        """
        conditions = ["race = ? AND finish_time_sec IS NOT NULL AND country IS NOT NULL"]
        params: list = [race]

        if year:
            conditions.append("year = ?")
            params.append(year)

        where = " AND ".join(conditions)

        # Determine domestic country for each race
        domestic = {
            "berlin": "GER", "boston": "USA", "chicago": "USA",
            "london": "GBR", "nyc": "USA", "tokyo": "JPN", "sydney": "AUS",
        }
        home_country = domestic.get(race)
        if not home_country:
            return {"race": race, "note": "Unknown domestic country."}

        result = self.con.execute(f"""
            SELECT
                CASE WHEN country = ? THEN 'domestic' ELSE 'international' END AS runner_type,
                COUNT(*) AS count,
                MEDIAN(finish_time_sec) AS median_time
            FROM mega_results
            WHERE {where}
            GROUP BY runner_type
        """, [home_country] + params).fetchall()

        if not result:
            return {"race": race, "total_finishers": 0}

        stats = {row[0]: {"count": row[1], "median_time_sec": round(row[2], 1)} for row in result}

        tax_sec = None
        if "domestic" in stats and "international" in stats:
            tax_sec = round(
                stats["international"]["median_time_sec"] - stats["domestic"]["median_time_sec"], 1
            )

        return {
            "race": race,
            "year": year,
            "domestic": stats.get("domestic"),
            "international": stats.get("international"),
            "traveler_tax_sec": tax_sec,
        }

    def close(self):
        self.con.close()
