# Stage 5: Reporting, Instagram Intelligence & Deployment

**Status:** Implemented & Tested

## A. Multi-Format Report Generation (`analytics/reports.py`)
- **CSV Exports**: Combined website report CSV, individual brand crawl CSVs, SEO issue summary CSV, historical comparison CSV, and crawl history CSV (with nested list/dict flattening).
- **Excel Workbook (`.xlsx`)**: Multi-sheet workbook (`Pages`, `Brand Comparison`, `SEO Issues`, `Crawl History`, `Historical Delta`) using `openpyxl` with full sanitization (`sanitize_dataframe_for_excel`, `sanitize_sheet_name`):
  - Converts timezone-aware UTC datetimes (`crawl_dt`, etc.) to timezone-naive UTC datetimes (fixing the OpenPyXL `tz-aware datetime` export failure).
  - Flattens nested lists/dicts, strips illegal XML control characters, converts `inf`/`-inf` to blank cells, preserves numeric dtypes, handles empty sheets gracefully, and deduplicates sheet names <= 31 chars without forbidden characters.
- **PDF Executive Report (`.pdf`)**: Multi-page executive summary built cleanly with zero mandatory third-party PDF dependencies (`_build_minimal_pdf()`), including disclaimer, KPIs, brand comparison, and top prioritized recommendations.

## B. Compliant Instagram Intelligence (`collectors/instagram_collector.py`)
Uses **only** permitted data sources — every metric explicitly displays its source label:
1. **Manual Public Observation (`manual_public_observation`)**: Form-based entry for publicly visible profile snapshots (username, date, followers, following, posts, category, bio, URL, notes) and recent post observations (URL, date, Image/Reel/Carousel/Other, likes, comments, caption).
2. **CSV Import (`manual_csv`)**: Downloadable templates and strict validation (`YYYY-MM-DD`, non-negative counts, valid HTTP(S) URLs, blank-row skipping, duplicate date/URL reporting) for both profile snapshots and post observations.
3. **Official Meta Instagram Graph API (`meta_graph_api`)**: Enabled when `INSTAGRAM_ACCESS_TOKEN` and brand Business/Creator Account IDs are configured via environment variables.

### Calculated Analytics
- **Estimated Public-Interaction Engagement Rate (%)**: `((Average Likes + Average Comments) / Followers) × 100` *(explicitly labeled as an estimate, NOT official reach-based Meta engagement)*.
- **Follower Growth & Growth (%)**: `Latest Followers - Previous Followers` and `(Growth / Previous Followers) × 100` (safe on zero/missing previous counts).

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
