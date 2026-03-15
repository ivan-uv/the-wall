# The Wall — World Marathon Majors Global Finisher Analysis

## Project Overview

A consolidated analytics platform for the seven Abbott World Marathon Majors (Tokyo, Boston, London, Berlin, Chicago, New York City, Sydney). The system solves the "fragmentation problem" — no centralized, publicly accessible repository currently standardizes finish times, splits, demographics, and environmental conditions across all seven majors.

The platform builds a normalized "Mega Dataset" and a "Competitiveness Engine" that empowers recreational runners with professional-grade performance insights, powered by DuckDB, Polars, and Playwright.

## Audit of Existing Marathon Result Repositories

Substantial historical data exists across community-driven platforms, but it is often incomplete and lacks recent race cycles.

| Data Repository | Marathons Covered | Years | Record Count | Notable Constraints |
| :---- | :---- | :---- | :---- | :---- |
| Andrew Miller (GitHub) | Berlin, Boston, Chicago, London, NYC | 1897-2019 | >2,000,000 | Lacks 2020-2025 data; inconsistent age/split data |
| Elizabeth McKeeby (Kaggle) | All US Marathons (inc. Majors) | 2023 | >500,000 | Single-year snapshot; lacks Tokyo and Berlin |
| Brian Rock (Kaggle) | US Major Marathons | 2024 | Variable | Focused on Boston qualification; missing international fields |
| Paulo Morales Castillo | Berlin Marathon | 1974-2023 | >1,000,000 | Deep historical context but limited to a single course |
| David (Kaggle) | Berlin Marathon | 1974-2019 | Anonymized | Excellent weather integration but lacks modern split data |
| Adrian3 (GitHub) | Boston Marathon | 1897-2018 | Historical | Primarily elite and overall finishers; lacks recreational splits |

These repositories can populate historical benchmarks, but a "Mega Dataset" suitable for a real-time dashboard requires primary scraping to capture the 2024 and 2025 cycles.

## Primary Data Acquisition via Scraping

The technical feasibility of scraping the seven majors varies significantly by timing provider and portal security. Playwright with JSON API interception is the primary strategy — 10x faster and more resilient than DOM parsing.

### Target Site Architecture

* **Berlin (Gold Standard):** JSON API backend reachable via static link without login. High-fidelity data including netTime, clockTime, ageClass, and intermediate splits. Modern versions must account for SHA1 hashing of names for privacy compliance.
* **Boston (BAA Iframe Barrier):** Results served through an iframe-based media portal (BAA Media). CSV downloads available for top finishers; full 28,000+ finisher list requires iterating through age groups and categories. Split data is rich — checkpoint times at 5K intervals are available.
* **Chicago:** Results portal with pagination. Split data typically available at 5K, 10K, half, 30K, and 40K checkpoints.
* **New York City (NYRR Portal):** High-traffic results portal with a limited "Export" button. Playwright scripts must simulate pagination and handle 59,000+ finishers without triggering rate limits.
* **London:** Results through the London Marathon website. Pagination-based access; split data varies by year.
* **Tokyo (Runnet Ecosystem):** Officialized via Runnet platform. Searchable by name, bib number, and age group. Requires handling Japanese-specific character sets and localization during cleaning.
* **Sydney:** Newest major. Limited historical data; results portal architecture still evolving.

### Overcoming Scraping Limitations

Many portals enforce a "500-result limit." The Scraper Orchestrator applies granular filters to reconstruct complete datasets — e.g., requesting "males aged 30-34 in the 3:30 to 3:45 time band" rather than "all finishers," iterating through discrete blocks.

## Normalization Framework for Course Difficulty

A central value proposition is comparing performance across courses with vastly different profiles.

### Elevation Profiles

| Marathon Course | Elevation Gain (m) | Elevation Loss (m) | Difficulty Profile | Key Technical Challenge |
| :---- | :---- | :---- | :---- | :---- |
| **Berlin** | 73 | 79 | Fastest | Minimal; ideal for steady-state pacing |
| **Chicago** | 74 | 73 | Very Fast | Functionally flat; susceptible to wind |
| **Tokyo** | 60 | 98 | Fast | Technical; numerous 90-degree turns |
| **London** | 127 | 161 | Moderate | Congestion in early narrow miles |
| **Boston** | 248 | 388 | Hard | The Newton Hills (Miles 16-21) |
| **New York City** | 246 | 251 | Hardest | Five bridges and rolling hills |
| **Sydney** | 317 | 400 | Elite/Hard | Significant rolling terrain; net downhill |

The "Course Multiplier" is non-linear. NYC's bridge climbs create "pacing breaks" that force deviation from theoretical aerobic capacity. Normalization produces a "Berlin Equivalent" time by applying course-specific multipliers to observed times.

### Environmental Variables

Weather conditions are often more impactful than the course profile itself.

* **Optimal Conditions:** Finish times peak between 2-13C (35-55F). A WBGT of 9C with low humidity is the human performance optimum.
* **The Heat Penalty:** Above 18C (65F), humidity becomes critical. Hot and humid conditions can slow a runner by up to 8% — ~15 minutes for a 3-hour marathoner.
* **The Chicago 2007 Case Study:** Extreme heat caused a massive slowdown and elevated DNF rates, demonstrating environmental volatility can override course flatness.

Historical weather data for each race year is integrated to differentiate between a "slow" year in Boston (headwind and rain) versus a "fast" year in Chicago (crisp, dry air).

## Predictive Modeling — The Competitiveness Engine

Users input recent race data to receive predicted times for each major.

### Beyond Riegel

The standard Riegel Formula (`T2 = T1 * (D2/D1)^1.06`) assumes a pace decay of ~6% as distance doubles. For recreational runners (<40 mi/week), the exponent is too optimistic — actual exponents range from 1.08 to 1.15, making Riegel predictions ~10 minutes too fast for ~50% of runners.

### Prediction Approaches

1. **Extended Riegel Model:** Using two recent race results (e.g., 5K and Half Marathon) to calculate an individual-specific exponent. This identifies "Speed-Dominant" vs. "Endurance-Dominant" runners for personalized predictions.
2. **Multi-variable Regression:** Course difficulty multiplier + weather penalty coefficient + age-group adjustment applied to a runner's base performance.
3. **The Wall Index (Split Ratio) — where data permits:** Analyzing second-half vs first-half split ratios to categorize courses by "Blow-up Rate."

### Wall Index Data Availability

Split data availability varies significantly by race. The Wall Index is computed only for races with reliable split data:

| Marathon | Split Data Quality | Wall Index Feasibility |
| :---- | :---- | :---- |
| **Berlin** | Full 5K splits via JSON API | Full support |
| **Boston** | Checkpoint splits at 5K intervals | Full support |
| **Chicago** | 5K/10K/Half/30K/40K checkpoints | Full support |
| **London** | Half split typically available | Half-split only |
| **New York City** | Varies by year; half split common | Half-split only |
| **Tokyo** | Limited split data in public results | Not available |
| **Sydney** | Insufficient historical data | Not available |

Where split data is unavailable, the system falls back to finish-time-only analysis.

## Dashboard Features — Core KPIs

### Percentile Ranking by Major
Users enter age, gender, and target time to see where they would land in each Major's historical distribution. Example: a 3:15 is a "Top 8%" performance in Tokyo but only "Top 12%" in the faster Berlin field.

### The "Traveler's Tax" Coefficient
Analysis of finisher nationalities across the majors (e.g., 130 countries in NYC) reveals a performance tax on international travelers. The dashboard quantifies expected time loss when racing across multiple time zones vs. domestically.

### The Wall Predictor (Berlin, Boston, Chicago)
For races with full split data: given a runner's 10K or 20K split, predict final time with MAE of ~2 minutes after the 30K mark. For other races, a generalized pacing model based on the available data is applied.

### Berlin Equivalent Calculator
Convert any major marathon time into a Berlin Equivalent, accounting for course difficulty and weather conditions on that specific race day.

### Visualizations

| Category | Chart Type | Insight |
| :---- | :---- | :---- |
| **Pace Decay Profile** | Scatter Plot (Pace vs. Distance) | Identifies "The Wall" and fatigue patterns |
| **Finisher Density** | Cumulative Histogram | Shows "Middle of the Pack" positioning |
| **Course Comparison** | Radar Chart | Difficulty signatures across all 7 majors |
| **Weather Impact** | Overlay (Time vs. Temperature) | Quantifies environmental penalty per race year |

## Technical Architecture

### Phase 1: Environment and Dependencies

```bash
uv init the-wall
cd the-wall
uv add playwright polars duckdb pyarrow
uv run playwright install chromium
```

### Phase 2: Modular Scraper Architecture

Abstract Base Class pattern with race-specific API interception:

```python
from abc import ABC, abstractmethod
import polars as pl
from playwright.async_api import async_playwright

class MajorScraper(ABC):
    def __init__(self, year: int):
        self.year = year
        self.raw_data = []

    @abstractmethod
    async def fetch_api_data(self):
        """Implement JSON API interception per marathon."""
        pass

    def clean_schema(self, df: pl.DataFrame) -> pl.DataFrame:
        """Standardize gender, age group, and split names."""
        return df.rename({"net_time": "finish_time_sec"})
```

### Phase 3: Normalization and Analytics Layer

* **Storage:** Parquet files queried via DuckDB — high-speed percentile calculations across millions of rows without a server.
* **Normalization:** `berlin_equivalent = finish_time / course_multiplier / weather_penalty`
* **Wall Index:** `wall_index = second_half_time / first_half_time` (computed only where split data is available)

### Phase 4: Dashboard Deployment

Evidence.dev for Markdown-based BI reports combining SQL queries with narrative components. Fast, searchable, and mobile-friendly.

## What's Explicitly Out of Scope

* **Shoe/Gear Analysis:** Race results portals do not include shoe data. Elite podium gear coverage is too small a sample for meaningful recreational analysis.
* **Heart Rate / Wearable Integration:** Requires opt-in personal data not available in public results.
* **Real-time live tracking:** Focus is on post-race historical analysis.

## Works Cited

1. Runnersfix — World Marathon Majors Guide, https://www.runnersfixcoaching.com/blog/world-marathon-majors-guide.html
2. About Abbott World Marathon Majors, https://www.worldmarathonmajors.com/about
3. London Marathon 2024 Results, Stats & Analysis, https://www.race-insight.com/en/results/london-marathon-2024
4. TCS New York City Marathon, https://www.nyrr.org/tcsnycmarathon
5. Data Analysis Reveals Impossible Sydney Marathon Result, https://www.marathoninvestigation.com/2025/09/sydney-marathon-analysis.html
6. World Marathon Majors — Stars, https://www.worldmarathonmajors.com/stars
7. AndrewMillerOnline/marathon-results — GitHub, https://github.com/AndrewMillerOnline/marathon-results
8. 2023 Marathon Analysis — Elizabeth McKeeby — Kaggle, https://www.kaggle.com/code/elizabethmckeeby/2023-marathon-analysis-elizabeth-mckeeby
9. 2024 Marathon Results — Kaggle, https://www.kaggle.com/datasets/runningwithrock/2024-marathon-results
10. Berlin Marathon Data: 1974-2023, https://paulomoralescastillo.com/berlin-marathon-dataset
11. Race Results 1897-2018 for the Boston Marathon Data Project, https://github.com/adrian3/Boston-Marathon-Data-Project
12. 2025 TCS New York City Marathon — NYRR Race Results, https://results.nyrr.org/event/M2025/overview
13. hmelberg/berlin-marathon — GitHub, https://github.com/hmelberg/berlin-marathon
14. HOW TO ACCESS RACE DATA VIA JSON API — Webscorer, https://www.webscorer.com/blog/post/how-to-access-race-data-via-json-api
15. Boston Marathon 2024: Results Search (Media), http://registration.baa.org/2024/cf/Media/iframe_ResultsSearch.cfm
16. Results — Boston Athletic Association, https://www.baa.org/races/boston-marathon/results/
17. Boston Marathon 2025: Results Search (Media), https://registration.baa.org/2025/cf/Media/iframe_ResultsSearch.cfm?mode=entry
18. Results — Boston Athletic Association, https://www.baa.org/races/boston-10k/results/
19. TCS New York City Marathon 2024 — NYRR Race Results, https://results.nyrr.org/event/M2024/result/65610
20. Individual Results — TCS New York City Marathon 2024, https://results.nyrr.org/event/M2024/finishers
21. Searchable Results Available — TOKYO MARATHON 2025, https://www.marathon.tokyo/en/about/past/2025/news/detail/news_003513.html
22. Results and Records from Past Races — TOKYO MARATHON 2025, https://www.marathon.tokyo/en/about/past/2025/
23. Tokyo Marathon 2025 searchable results are now official, https://www.marathon.tokyo/en/news/detail/news_20250312180042.html
24. How to scrape marathon results — YouTube, https://www.youtube.com/watch?v=GjvKpb111Xw
25. API — Post Race Series Results (BETA) — RunSignup, https://runsignup.com/API/v2/race-series/race-series-results.json/POST
26. Elevation profiles of World Marathon Majors courses, https://worldmarathoner.com/en/elevation-profiles-of-world-marathon-majors-courses/
27. The Abbott World Marathon Majors Ranked: From Easiest to Hardest, https://sportstoursinternational.ie/blog/the-abbott-world-marathon-majors-ranked-from-easiest-to-hardest/
28. Durability of physiological and biomechanical variables during a marathon, https://www.researchgate.net/publication/396559359
29. World Majors Marathons — Running performance analysis of elite runners, https://worldathletics.org/waendurancemedicine/news/an-investigation-on-world-majors-marathons-running-performance-analysis-of-elite-runners
30. Effects of Weather Parameters on Endurance Running Performance — PMC, https://pmc.ncbi.nlm.nih.gov/articles/PMC8677617/
31. Calculating the effects of heat and humidity on marathon performance, https://runningwritings.com/2025/04/heat-humidity-marathon-times.html
32. Large-Scale Marathon Study Identifies Ideal Weather Conditions, https://marathonhandbook.com/large-scale-marathon-study-identifies-ideal-weather-conditions-for-peak-marathon-performance/
33. Marathon Time Predictor: Why Your Calculator Is Wrong, https://runnersconnect.net/race-calculators/
34. Win Your Race Goal: A Generalized Approach to Prediction, https://pdxscholar.library.pdx.edu/cgi/viewcontent.cgi?article=1843&context=ece_fac
35. I Created the Running Dashboard I Always Wanted — Medium, https://medium.com/runners-life/i-created-the-running-dashboard-i-always-wanted-9a3677352298
36. An empirical study of race times in recreational endurance runners — PubMed, https://pubmed.ncbi.nlm.nih.gov/27570626/
37. Boston Marathon: Predict Finish Times — Nick Analytics, https://www.nickanalytics.com/boston-marathon-predict-finish-times-2/
38. Simple API — RaceResult.com, https://www.raceresult.com/nl/support/kbexport2?id=35919
