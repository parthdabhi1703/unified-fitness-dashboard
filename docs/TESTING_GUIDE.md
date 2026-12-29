# Testing Guide

## Strategy
Automated tests avoid unnecessary live crawling and instead use mocked HTTP responses, sample HTML/XML fixtures, and temporary SQLite databases.

## Running Tests
```bash
pytest -v
```
Or with Python's standard test runner if `pytest` is not installed:
```bash
python -m unittest discover -s tests -v
```

## Implemented Test Modules (`tests/`)
- `tests/test_crawler.py` — URL normalization, duplicate URL detection, sitemap XML parsing, HTML extraction, `robots.txt` rules, mocked network failure handling.
- `tests/test_seo_analyzer.py` — Scoring rubric sum (100), perfect page, missing H1 single-critical reporting, failed page handling, empty website analysis, `classify_issues()`.
- `tests/test_database.py` — Initialization, brand sync, atomic crawl saves, deduplication within crawl runs, historical preservation, invalid brand error, malformed JSON safety.
- `tests/test_analytics.py` — Overall KPIs, SEO breakdown, interactive filters, brand comparison, prioritized recommendations, previous-vs-latest delta comparison, trend sorting.
- `tests/test_reports_and_instagram.py` — CSV list flattening, Excel sanitization (tz-aware datetimes, nested lists/dicts, `inf`, XML control chars, empty DataFrames, sheet name sanitization/deduplication), `openpyxl` round-trip check, PDF validity, follower growth & zero-division safety, manual snapshot & post persistence, strict CSV validation (dates, negatives, URLs, duplicates, blank rows), templates, and Meta API token guard.
- `tests/test_playwright_crawler.py` — Playwright fallback trigger conditions, completeness extraction selection, system Chromium launch fallback, mocked DOM render, missing-package diagnostics, launch-failure reporting, single-page timeout isolation, degraded-run DB preservation, and legitimate shorter-content handling.
- `tests/test_universal_instagram.py` — Universal CSV auto-mapping (raw vs formatted preference & aliases), compact numbers & nullable preservation, Unix/ISO timestamps, URL canonicalization, hashtag extraction, 5×234-post overlapping export dedup (1,170 raw → 234 unique), conflict resolution logging, profile separation, idempotent re-imports, batch deletion, analytics/comparison/insights/outlier/data-quality tests, and empty datasets.
