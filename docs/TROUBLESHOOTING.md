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
