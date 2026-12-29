# Stage 5: Reporting, Instagram Intelligence & Deployment

**Status:** Implemented & Tested

## A. Multi-Format Report Generation (`analytics/reports.py`)
- **CSV Exports**: Individual brand crawl CSV, combined website report CSV, SEO issue summary CSV, historical comparison CSV, and crawl history CSV (with list flattening).
- **Excel Workbook (`.xlsx`)**: Multi-sheet workbook (`Pages`, `Brand Comparison`, `SEO Issues`, `Crawl History`, `Historical Delta`) using `openpyxl` when installed.
- **PDF Executive Report (`.pdf`)**: Multi-page executive summary built cleanly with zero mandatory third-party PDF dependencies (`_build_minimal_pdf()`), including disclaimer, KPIs, brand comparison, and top prioritized recommendations.

## B. Compliant Instagram Intelligence (`collectors/instagram_collector.py`)
Uses **only** permitted data sources:
1. **Official Meta Instagram Graph API**: Enabled when `INSTAGRAM_ACCESS_TOKEN` and brand Business/Creator Account IDs are configured via environment variables.
2. **Manual CSV Snapshot Import**: Downloadable CSV template, validation, engagement-rate calculation (`(avg_likes + avg_comments) / followers * 100`), and persistent SQLite storage in `instagram_snapshots`.

> **Compliance Guarantee:** Unauthorized scraping, authentication bypasses, private data collection, and anti-bot circumvention are intentionally excluded.

## C. Deployment Preparation
- Updated `requirements.txt` with version ranges.
- Added `.env.example` (no hardcoded secrets).
- Added `.streamlit/config.toml` (dark theme + headless production defaults).
- Added `.gitignore` (excludes `.env`, secrets, SQLite WAL/SHM files, generated exports).

### Deploying on Streamlit Community Cloud
1. Push the repository to GitHub (confirm `.env` and secrets are excluded).
2. Connect the repository in Streamlit Community Cloud with main file `app.py`.
3. Add optional secrets in **App Settings → Secrets** (`INSTAGRAM_ACCESS_TOKEN`, etc.).
4. Install Playwright Chromium only if hosting supports headless Chromium; otherwise the crawler operates cleanly with Requests + BeautifulSoup.

### SQLite Limitations for Production Multi-User Deployments
SQLite is ideal for the single-user portfolio MVP, but has important production constraints:
- **Ephemeral filesystems**: Cloud containers may reset local `data/brandpulse.db` on restart or redeploy.
- **Write concurrency**: High concurrent multi-user writes can cause lock contention despite WAL mode and `busy_timeout`.
- **Scaling path**: For multi-user SaaS production, migrate `database/db.py` to managed **PostgreSQL** (e.g., Supabase, Neon, RDS) with connection pooling and scheduled backups.
