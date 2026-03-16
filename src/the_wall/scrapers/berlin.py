"""Berlin Marathon scraper — the Gold Standard.

Berlin results are served by mikatiming as server-rendered HTML at:
    https://berlin.r.mikatiming.com/{year}/?pid=list&event=MAL&...

Two-phase approach:
  Phase 1 (list pages): Core data — name, country, bib, age group, finish time.
      ~500 pages at 100 runners/page. Gender determined via search[sex] filter.
  Phase 2 (detail pages, optional): Full 5K splits for Wall Index.
      One request per runner (~54,000 for 2024). Enable with fetch_splits=True.
"""

import asyncio
import re
from typing import Optional
from urllib.parse import parse_qs, urlparse

import polars as pl
from playwright.async_api import async_playwright, Page

from .base import MajorScraper, ScrapeConfig, Race, UNIFIED_SCHEMA


class BerlinScraper(MajorScraper):
    """Scraper for Berlin Marathon results via mikatiming HTML portal."""

    BASE_URL = "https://berlin.r.mikatiming.com/{year}/"

    LIST_PARAMS = (
        "?pid=list&event=MAL&num_results=100&page={page}&lang=EN"
        "&search%5Bsex%5D={sex}"
    )

    DETAIL_URL = (
        "https://berlin.r.mikatiming.com/{year}/"
        "?content=detail&fpid=list&pid=list&idp={idp}"
        "&lang=EN_CAP&event={event_id}"
    )

    # Split name → unified schema field mapping
    SPLIT_MAP = {
        "5 km": "split_5k",
        "10 km": "split_10k",
        "15 km": "split_15k",
        "20 km": "split_20k",
        "Halb": "half_split",
        "25 km": "split_25k",
        "30 km": "split_30k",
        "35 km": "split_35k",
        "40 km": "split_40k",
    }

    def __init__(self, config: ScrapeConfig, fetch_splits: bool = False, max_pages: int = 0):
        """
        Args:
            config: Scrape configuration.
            fetch_splits: If True, fetch detail pages for full 5K split data.
                          Much slower (~54K extra requests for 2024).
            max_pages: Limit pages per gender for testing (0 = no limit).
        """
        if config.race != Race.BERLIN:
            raise ValueError("BerlinScraper only handles Race.BERLIN")
        super().__init__(config)
        self.fetch_splits = fetch_splits
        self.max_pages = max_pages
        self._event_id: Optional[str] = None  # Discovered from first page

    async def fetch_api_data(self) -> list[dict]:
        """Scrape all Berlin Marathon results for the configured year."""
        pw, browser, context = await self._new_browser_context()

        try:
            page = await context.new_page()

            # Note: search[sex]=D is invalid on mikatiming — returns M duplicates.
            # Berlin uses M/W only. Diverse runners appear in M or W categories.
            for gender_code, gender_label in [("M", "M"), ("W", "F")]:
                print(f"  Scraping {gender_label} runners...")
                await self._scrape_gender(page, gender_code, gender_label)
                print(f"    {len([r for r in self.raw_data if r.get('gender') == gender_label])} runners found")

            # Phase 2: Detail pages for splits (if enabled)
            if self.fetch_splits:
                runners_with_idp = [r for r in self.raw_data if r.get("_idp")]
                total = len(runners_with_idp)
                print(f"  Fetching splits for {total} runners...")

                for i, runner in enumerate(runners_with_idp):
                    if (i + 1) % 500 == 0 or i == 0:
                        print(f"    Progress: {i + 1}/{total}")
                    splits = await self._scrape_detail(page, runner["_idp"])
                    runner.update(splits)
                    await page.wait_for_timeout(self.config.rate_limit_ms)

        finally:
            await browser.close()
            await pw.stop()

        return self.raw_data

    async def _scrape_gender(self, page: Page, sex_code: str, gender_label: str):
        """Scrape all list pages for a single gender category."""
        total_pages = await self._get_total_pages(page, sex_code)
        if total_pages == 0:
            return

        limit = min(total_pages, self.max_pages) if self.max_pages > 0 else total_pages
        print(f"    {total_pages} pages total, scraping {limit}")

        for page_num in range(1, limit + 1):
            if page_num % 50 == 0:
                print(f"    Page {page_num}/{limit}")

            url = self._list_url(sex_code, page_num)
            try:
                await page.goto(url, wait_until="networkidle", timeout=30000)
            except Exception as e:
                print(f"    Warning: page {page_num} failed ({e}), skipping")
                continue

            runners = await self._parse_list_page(page, gender_label)
            self.raw_data.extend(runners)

            await page.wait_for_timeout(self.config.rate_limit_ms)

    async def _get_total_pages(self, page: Page, sex_code: str) -> int:
        """Fetch page 1 and extract the total page count from pagination."""
        url = self._list_url(sex_code, 1)
        await page.goto(url, wait_until="networkidle", timeout=30000)

        # Pagination links: "1 2 3 ... 356 >"
        # The second-to-last link (before ">") is the max page number
        page_links = await page.query_selector_all(".pages a")
        max_page = 1
        for link in page_links:
            text = (await link.inner_text()).strip()
            if text.isdigit():
                max_page = max(max_page, int(text))

        return max_page

    async def _parse_list_page(self, page: Page, gender: str) -> list[dict]:
        """Extract runner data from all li.list-group-item elements on the page."""
        items = await page.query_selector_all("li.list-group-item")
        runners = []

        for item in items:
            # Skip header/info items — data items have an h4 with a link
            name_el = await item.query_selector("h4.type-fullname a, h4 a")
            if not name_el:
                continue

            # Name and country: "Surname, Firstname (ETH)"
            full_name = (await name_el.inner_text()).strip()
            name, country = self._parse_name_country(full_name)

            # Detail page link → extract idp and event_id
            href = await name_el.get_attribute("href") or ""
            idp = self._extract_param(href, "idp")
            if not self._event_id:
                self._event_id = self._extract_param(href, "event")

            # Place (overall)
            place_el = await item.query_selector(".type-place.place-primary")
            place = await self._el_text(place_el)

            # Place (age class)
            ac_place_el = await item.query_selector(".type-place.place-secondary")
            ac_place = await self._el_text(ac_place_el)

            # Fields in the right section: bib, age_group, club, gun_time, finish_time
            fields = await item.query_selector_all(".pull-left .type-field, .pull-left .type-age_class")
            bib = await self._el_text(fields[0]) if len(fields) > 0 else ""
            age_group = await self._el_text(fields[1]) if len(fields) > 1 else ""

            time_fields = await item.query_selector_all(".pull-right .type-time")
            gun_time = await self._el_text(time_fields[0]) if len(time_fields) > 0 else ""
            finish_time = await self._el_text(time_fields[1]) if len(time_fields) > 1 else ""

            runners.append({
                "bib": bib,
                "name": name,
                "gender": gender,
                "age_group": age_group,
                "country": country,
                "finish_time": finish_time,
                "clock_time": gun_time,
                "overall_place": self._safe_int(place),
                "age_group_place": self._safe_int(ac_place),
                "_idp": idp,  # Internal: used for detail page fetching
            })

        return runners

    async def _scrape_detail(self, page: Page, idp: str) -> dict:
        """Fetch a runner's detail page and extract split times.

        Returns a dict with split fields (split_5k, split_10k, etc.).
        """
        if not self._event_id:
            return {}

        url = self.DETAIL_URL.format(
            year=self.config.year, idp=idp, event_id=self._event_id
        )

        try:
            await page.goto(url, wait_until="networkidle", timeout=20000)
        except Exception:
            return {}

        splits = {}

        # Table 5 (index 5) contains the full splits
        # Structure: Split | Time Of Day | Time | Diff | min/km | km/h
        tables = await page.query_selector_all("table")
        if len(tables) < 6:
            return splits

        split_table = tables[5]
        rows = await split_table.query_selector_all("tr")

        for row in rows[1:]:  # Skip header row
            # Split name is in a <th>, data values are in <td>s
            th = await row.query_selector("th")
            cells = await row.query_selector_all("td")
            if not th or len(cells) < 2:
                continue
            split_name = (await th.inner_text()).strip()
            elapsed_time = (await cells[1].inner_text()).strip()  # "Time" column (2nd td)

            field = self.SPLIT_MAP.get(split_name)
            if field:
                splits[field] = elapsed_time

        # Also extract gender place from Table 2
        # Table 2 uses <th> for labels, <td> for values
        if len(tables) >= 3:
            result_table = tables[2]
            result_rows = await result_table.query_selector_all("tr")
            for rrow in result_rows:
                th = await rrow.query_selector("th")
                td = await rrow.query_selector("td")
                if th and td:
                    label = (await th.inner_text()).strip()
                    value = (await td.inner_text()).strip()
                    if label == "Place (g)":
                        splits["gender_place"] = self._safe_int(value)

        return splits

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
                "overall_place": r.get("overall_place"),
                "gender_place": r.get("gender_place"),
                "age_group_place": r.get("age_group_place"),
            })

        if not rows:
            return pl.DataFrame(schema=UNIFIED_SCHEMA)
        return pl.DataFrame(rows, schema=UNIFIED_SCHEMA)

    # --- Helpers ---

    def _list_url(self, sex_code: str, page_num: int) -> str:
        base = self.BASE_URL.format(year=self.config.year)
        params = self.LIST_PARAMS.format(page=page_num, sex=sex_code)
        return base + params

    @staticmethod
    def _parse_name_country(text: str) -> tuple[str, str]:
        """Parse 'Surname, Firstname (ETH)' → ('Surname, Firstname', 'ETH')."""
        match = re.search(r"\(([A-Z]{2,3})\)\s*$", text)
        if match:
            country = match.group(1)
            name = text[: match.start()].strip()
            return name, country
        return text.strip(), ""

    @staticmethod
    def _extract_param(href: str, param: str) -> str:
        """Extract a query parameter from a relative URL."""
        if "?" in href:
            qs = href.split("?", 1)[1]
            parsed = parse_qs(qs)
            values = parsed.get(param, [])
            return values[0] if values else ""
        return ""

    @staticmethod
    async def _el_text(el) -> str:
        """Safely get inner text of an element."""
        if el is None:
            return ""
        text = await el.inner_text()
        return text.strip()

    @staticmethod
    def _safe_int(val) -> Optional[int]:
        if val is None:
            return None
        try:
            return int(str(val).strip())
        except (ValueError, TypeError):
            return None
