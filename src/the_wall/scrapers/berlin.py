"""Berlin Marathon scraper — the Gold Standard.

Berlin's results portal exposes a JSON API backend that can be reached
via static URLs without authentication. This makes it the easiest and
most reliable source for high-fidelity data including netTime, clockTime,
ageClass, and full 5K split data.

Modern versions must account for SHA1 hashing of runner names for privacy.
"""

import asyncio
import json
from typing import Optional

import polars as pl
from playwright.async_api import async_playwright

from .base import MajorScraper, ScrapeConfig, Race, UNIFIED_SCHEMA


class BerlinScraper(MajorScraper):
    """Scraper for Berlin Marathon results via JSON API interception."""

    # Berlin results are typically served from bmw-berlin-marathon.r.mikatiming.com
    # or similar timing provider domains. The exact URL pattern varies by year.
    BASE_URL_TEMPLATE = (
        "https://berlin.r.mikatiming.com/season/{year}/"
        "?page={page}&event=MAL&lang=EN&num_results=100"
    )

    # Alternative: some years use a different results provider
    ALT_URL_TEMPLATE = (
        "https://www.bmw-berlin-marathon.com/en/impressions/results-and-டignore/"
        "search/?page={page}&event_main_group=marathon"
    )

    def __init__(self, config: ScrapeConfig):
        if config.race != Race.BERLIN:
            raise ValueError("BerlinScraper only handles Race.BERLIN")
        super().__init__(config)
        self._intercepted_responses: list[dict] = []

    async def fetch_api_data(self) -> list[dict]:
        """Intercept JSON API responses from the Berlin results portal.

        Strategy: Navigate to the results page and intercept XHR/fetch
        responses that contain runner data in JSON format. Iterate
        through pages until no more results are returned.
        """
        pw, browser, context = await self._new_browser_context()

        try:
            page = await context.new_page()

            # Set up response interception to capture JSON data
            async def handle_response(response):
                if response.status == 200:
                    content_type = response.headers.get("content-type", "")
                    if "json" in content_type or "javascript" in content_type:
                        try:
                            body = await response.json()
                            if self._looks_like_results(body):
                                self._intercepted_responses.append(body)
                        except Exception:
                            pass

            page.on("response", handle_response)

            # Navigate to results and paginate
            page_num = 1
            consecutive_empty = 0

            while consecutive_empty < 3:
                url = self.BASE_URL_TEMPLATE.format(
                    year=self.config.year, page=page_num
                )
                try:
                    await page.goto(url, wait_until="networkidle", timeout=30000)
                except Exception:
                    consecutive_empty += 1
                    page_num += 1
                    continue

                # Wait for any dynamic content to load
                await page.wait_for_timeout(self.config.rate_limit_ms)

                # Check if we got new data from interception
                before_count = len(self.raw_data)

                # Also try direct DOM extraction as fallback
                dom_results = await self._extract_from_dom(page)
                if dom_results:
                    self.raw_data.extend(dom_results)

                if len(self.raw_data) == before_count and not self._intercepted_responses:
                    consecutive_empty += 1
                else:
                    consecutive_empty = 0

                page_num += 1

            # Merge intercepted JSON data
            for response_data in self._intercepted_responses:
                parsed = self._parse_api_response(response_data)
                self.raw_data.extend(parsed)

        finally:
            await browser.close()
            await pw.stop()

        # Deduplicate by bib number
        seen_bibs = set()
        unique = []
        for row in self.raw_data:
            bib = row.get("bib", "")
            if bib and bib not in seen_bibs:
                seen_bibs.add(bib)
                unique.append(row)
        self.raw_data = unique

        return self.raw_data

    def _looks_like_results(self, data) -> bool:
        """Heuristic: does this JSON response contain marathon results?"""
        if isinstance(data, dict):
            # Common patterns in timing provider APIs
            keys = set(data.keys())
            result_keys = {"results", "data", "athletes", "runners", "list"}
            if keys & result_keys:
                return True
            # Check for netTime or similar fields
            if any(k in keys for k in ("netTime", "net_time", "finishTime")):
                return True
        elif isinstance(data, list) and len(data) > 0:
            if isinstance(data[0], dict):
                first_keys = set(data[0].keys())
                if any(k in first_keys for k in ("netTime", "net_time", "bib", "place")):
                    return True
        return False

    def _parse_api_response(self, data) -> list[dict]:
        """Extract runner records from a JSON API response."""
        records = []

        # Handle various response formats
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            # Try common container keys
            for key in ("results", "data", "athletes", "runners", "list"):
                if key in data and isinstance(data[key], list):
                    items = data[key]
                    break
            else:
                return records
        else:
            return records

        for item in items:
            if not isinstance(item, dict):
                continue
            record = {
                "bib": str(item.get("bib", item.get("startnumber", ""))),
                "name": item.get("name", item.get("athlete", "")),
                "gender": self._normalize_gender(item.get("sex", item.get("gender", ""))),
                "age_group": item.get("ageClass", item.get("age_group", "")),
                "country": item.get("nationality", item.get("country", "")),
                "finish_time": item.get("netTime", item.get("net_time", item.get("finish", ""))),
                "clock_time": item.get("clockTime", item.get("clock_time", item.get("gun_time", ""))),
                "half_split": item.get("half", item.get("split_half", item.get("21km", ""))),
                "split_5k": item.get("5km", item.get("split_5k", "")),
                "split_10k": item.get("10km", item.get("split_10k", "")),
                "split_15k": item.get("15km", item.get("split_15k", "")),
                "split_20k": item.get("20km", item.get("split_20k", "")),
                "split_25k": item.get("25km", item.get("split_25k", "")),
                "split_30k": item.get("30km", item.get("split_30k", "")),
                "split_35k": item.get("35km", item.get("split_35k", "")),
                "split_40k": item.get("40km", item.get("split_40k", "")),
                "overall_place": item.get("place", item.get("overall_place", None)),
                "gender_place": item.get("placeSex", item.get("gender_place", None)),
                "age_group_place": item.get("placeAgeClass", item.get("age_group_place", None)),
            }
            records.append(record)

        return records

    async def _extract_from_dom(self, page) -> list[dict]:
        """Fallback: extract results directly from the DOM if API interception fails."""
        records = []
        try:
            rows = await page.query_selector_all("tr.list-group-item, tr.result-row, li.list-group-item")
            for row in rows:
                text = await row.inner_text()
                # This is a basic fallback — real implementation would
                # parse the specific DOM structure of Berlin's results page
                cells = [c.strip() for c in text.split("\n") if c.strip()]
                if len(cells) >= 4:
                    records.append({
                        "bib": cells[0] if cells[0].isdigit() else "",
                        "name": cells[1] if len(cells) > 1 else "",
                        "finish_time": cells[-1] if ":" in cells[-1] else "",
                    })
        except Exception:
            pass
        return records

    def clean_schema(self, raw: list[dict]) -> pl.DataFrame:
        """Transform raw Berlin data into the unified schema."""
        rows = []
        for r in raw:
            rows.append({
                "race": "berlin",
                "year": self.config.year,
                "bib": r.get("bib", ""),
                "name": r.get("name", ""),
                "gender": r.get("gender", ""),
                "age_group": r.get("age_group", ""),
                "country": r.get("country", ""),
                "finish_time_sec": self.time_str_to_seconds(r.get("finish_time", "")),
                "clock_time_sec": self.time_str_to_seconds(r.get("clock_time", "")),
                "half_split_sec": self.time_str_to_seconds(r.get("half_split", "")),
                "split_5k_sec": self.time_str_to_seconds(r.get("split_5k", "")),
                "split_10k_sec": self.time_str_to_seconds(r.get("split_10k", "")),
                "split_15k_sec": self.time_str_to_seconds(r.get("split_15k", "")),
                "split_20k_sec": self.time_str_to_seconds(r.get("split_20k", "")),
                "split_25k_sec": self.time_str_to_seconds(r.get("split_25k", "")),
                "split_30k_sec": self.time_str_to_seconds(r.get("split_30k", "")),
                "split_35k_sec": self.time_str_to_seconds(r.get("split_35k", "")),
                "split_40k_sec": self.time_str_to_seconds(r.get("split_40k", "")),
                "overall_place": self._safe_int(r.get("overall_place")),
                "gender_place": self._safe_int(r.get("gender_place")),
                "age_group_place": self._safe_int(r.get("age_group_place")),
            })

        return pl.DataFrame(rows, schema=UNIFIED_SCHEMA)

    @staticmethod
    def _normalize_gender(raw: str) -> str:
        raw = raw.strip().upper()
        if raw in ("M", "MALE", "MEN", "H"):
            return "M"
        if raw in ("F", "W", "FEMALE", "WOMEN"):
            return "F"
        return raw

    @staticmethod
    def _safe_int(val) -> Optional[int]:
        if val is None:
            return None
        try:
            return int(val)
        except (ValueError, TypeError):
            return None
