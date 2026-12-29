# Troubleshooting Guide

## 1. `name 'pages' is not defined` on Start Website Crawl
- **Cause:** Older `app.py` omitted `pages = crawl_website(details["website"])` inside the `try:` block before calling `analyze_website(pages)`.
- **Resolution:** Fixed in `app.py`. Ensure `pages = []` is initialized and assigned from `crawl_website(details["website"])`.

## 2. `Database Statistics` & `Crawl History` appear on every page
- **Cause:** Indentation issue in `app.py` placed these sections outside `elif nav_page == "Reports":`.
- **Resolution:** Fixed in `app.py`.

## 3. `[PLAYWRIGHT ERROR] No module named 'playwright'` or Chromium not found
- **Cause:** Playwright or its Chromium browser binary is not installed in the active Python environment.
- **Resolution:** Run `pip install playwright` followed by `playwright install chromium`. Unified Fitness Dashboard continues working with Requests-only extraction in the meantime.

## 4. `[ROBOTS BLOCKED]` or `Unable to fetch robots.txt`
- **Cause:** Target site either disallows bots via `/robots.txt` or returned a network error/`401`/`403` when fetching it. Unified Fitness Dashboard intentionally fails closed to remain polite and compliant.
- **Resolution:** Check the target site's `/robots.txt` manually and verify outbound network connectivity. Do not bypass `robots.txt` restrictions.

## 5. `sqlite3.OperationalError: database is locked`
- **Cause:** Concurrent writes from multiple Streamlit reruns/processes.
- **Resolution:** `database/db.py` sets `busy_timeout = 30000` and `journal_mode = WAL`. Avoid launching multiple duplicate writers against the same SQLite file.

## 6. Empty results or missing `display_columns` error
- **Cause:** Crawler returned 0 pages (e.g., all blocked by `robots.txt`).
- **Resolution:** `app.py` now checks `if not pages:` and guards `DataFrame` column selection.

## 7. Excel workbook export fails with `Excel does not support datetimes with timezones`
- **Cause:** `pages_to_dataframe()` produces a UTC timezone-aware `crawl_dt` column (`datetime64[ns, UTC]`), which `openpyxl` rejects directly.
- **Resolution:** Fixed via `sanitize_dataframe_for_excel()` and `sanitize_sheet_name()` in `analytics/reports.py`, which normalize tz-aware datetimes to UTC naive, flatten nested lists/dicts, remove `inf`/illegal XML chars, and safely deduplicate sheet names.

## 8. Instagram CSV import rejected
- **Cause:** Invalid date format (must be strict `YYYY-MM-DD`), negative followers/likes/comments, missing `snapshot_date` / `post_url`, or invalid URL scheme.
- **Resolution:** Download the exact template from **Instagram Analytics → Import CSV** and correct the flagged row number shown in the error banner.

## 9. Deployed Crawl Returns `Requests` Only (0–4 Words, H1=None, Low SEO Scores)
- **Cause:** Streamlit Community Cloud installs `playwright` from `requirements.txt` but does NOT automatically install the Chromium binary or OS shared libraries. Previously, `packages.txt` was missing, launch failures were logged only to server logs, and `get_latest_crawl()` let degraded Requests-only runs replace healthy Playwright runs.
- **Resolution:**
  1. Ensure root `packages.txt` (`chromium`, `fonts-liberation`) and `requirements.txt` (`playwright>=1.45,<2.0`) are committed and redeploy/reboot Streamlit Community Cloud.
  2. Open **Website Analytics → Playwright & Deployment Diagnostics** and click **Run Playwright Diagnostics** to verify all 5 checks pass.
  3. If system Chromium cannot be used on your host, click **Install Playwright Chromium** in Diagnostics (or set `PLAYWRIGHT_AUTO_INSTALL=true` in deployment Secrets/env).
  4. Historical valid Playwright crawls are now protected from being overwritten by degraded Requests-only attempts.
