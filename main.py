"""The Wall — CLI entry point for marathon analytics.

Usage examples:
    # Predict times for all majors from a half marathon result
    uv run python main.py predict --half-time 1:35:00

    # Predict with two races for personalized exponent
    uv run python main.py predict --5k-time 20:30 --half-time 1:35:00

    # Scrape Berlin 2024 results
    uv run python main.py scrape berlin 2024
"""

import argparse
import asyncio
import sys

from src.the_wall.analytics.competitiveness import (
    RaceResult,
    generate_report,
)
from src.the_wall.normalization.course import COURSE_PROFILES, format_time
from src.the_wall.scrapers.base import Race, MajorScraper


# Standard race distances in km
DISTANCES = {
    "5k": 5.0,
    "10k": 10.0,
    "half": 21.0975,
    "marathon": 42.195,
}


def parse_time(time_str: str) -> float:
    """Parse H:MM:SS or M:SS into seconds."""
    return MajorScraper.time_str_to_seconds(time_str)


def cmd_predict(args):
    """Generate a Competitiveness Report."""
    races = []

    if args.five_k_time:
        t = parse_time(args.five_k_time)
        if t:
            races.append(RaceResult(distance_km=DISTANCES["5k"], time_sec=t))

    if args.ten_k_time:
        t = parse_time(args.ten_k_time)
        if t:
            races.append(RaceResult(distance_km=DISTANCES["10k"], time_sec=t))

    if args.half_time:
        t = parse_time(args.half_time)
        if t:
            races.append(RaceResult(distance_km=DISTANCES["half"], time_sec=t))

    if not races:
        print("Error: Provide at least one race time (--5k-time, --10k-time, or --half-time)")
        sys.exit(1)

    race_a = races[0]
    race_b = races[1] if len(races) > 1 else None

    report = generate_report(race_a, race_b)

    print("\n" + "=" * 60)
    print("  THE WALL — Competitiveness Report")
    print("=" * 60)
    print(f"\n  Runner Profile: {report.runner_profile.replace('_', ' ').title()}")
    print(f"  Riegel Exponent: {report.riegel_exponent}")
    print()
    print(f"  {'Major':<12} {'Predicted':>10} {'Berlin Eq.':>10} {'Course':>10}")
    print(f"  {'-'*12} {'-'*10} {'-'*10} {'-'*10}")

    for p in report.predictions:
        profile = COURSE_PROFILES[p.race]
        print(
            f"  {p.race.value.upper():<12} "
            f"{p.predicted_time_fmt:>10} "
            f"{p.berlin_equivalent_fmt:>10} "
            f"{profile.difficulty_label:>10}"
        )

    print(f"\n{'=' * 60}\n")


def cmd_scrape(args):
    """Run a scraper for a specific race and year."""
    from src.the_wall.scrapers.base import ScrapeConfig

    race_map = {r.value: r for r in Race}
    race = race_map.get(args.race.lower())
    if not race:
        print(f"Unknown race: {args.race}. Options: {list(race_map.keys())}")
        sys.exit(1)

    config = ScrapeConfig(race=race, year=args.year)

    # Import the appropriate scraper
    if race == Race.BERLIN:
        from src.the_wall.scrapers.berlin import BerlinScraper
        scraper = BerlinScraper(
            config,
            fetch_splits=args.splits,
            max_pages=args.max_pages,
        )
    else:
        print(f"Scraper for {race.value} not yet implemented.")
        sys.exit(1)

    print(f"Scraping {race.value.upper()} {args.year}...")
    df = asyncio.run(scraper.run())
    print(f"Done! {len(df)} finishers scraped.")
    print(f"Saved to data/raw/{race.value}/{race.value}_{args.year}.parquet")


def main():
    parser = argparse.ArgumentParser(
        description="The Wall — World Marathon Majors Analytics"
    )
    subparsers = parser.add_subparsers(dest="command")

    # Predict command
    predict_parser = subparsers.add_parser("predict", help="Predict marathon times")
    predict_parser.add_argument("--5k-time", dest="five_k_time", help="Recent 5K time (H:MM:SS or M:SS)")
    predict_parser.add_argument("--10k-time", dest="ten_k_time", help="Recent 10K time (H:MM:SS or M:SS)")
    predict_parser.add_argument("--half-time", dest="half_time", help="Recent half marathon time (H:MM:SS)")

    # Scrape command
    scrape_parser = subparsers.add_parser("scrape", help="Scrape race results")
    scrape_parser.add_argument("race", help="Race name (berlin, boston, chicago, london, nyc, tokyo, sydney)")
    scrape_parser.add_argument("year", type=int, help="Race year")
    scrape_parser.add_argument("--splits", action="store_true", help="Fetch detail pages for full 5K split data (slow)")
    scrape_parser.add_argument("--max-pages", type=int, default=0, help="Limit pages per gender for testing (0 = all)")

    args = parser.parse_args()

    if args.command == "predict":
        cmd_predict(args)
    elif args.command == "scrape":
        cmd_scrape(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
