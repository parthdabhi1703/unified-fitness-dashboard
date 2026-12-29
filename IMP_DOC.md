# IMP_DOC.md — Unified Fitness Dashboard (Complete Start-to-End Master Guide)

> **Project Name:** Unified Fitness Dashboard *(originally started as BrandPulse)*  
> **Repository:** https://github.com/parthdabhi1703/unified-fitness-dashboard.git  
> **Version:** `1.0.0`  
> **Stack:** Python 3.12 · Streamlit (`[auth]`) · Requests · BeautifulSoup4 · lxml · Playwright · SQLite · Pandas · Plotly · Authlib  
> **Purpose:** End-to-end engineering portfolio platform for website crawling, on-page SEO auditing, historical analytics, multi-format reporting, compliant Instagram tracking, and Google OAuth–protected dashboard access.

---

## Table of Contents

1. [Project Overview & Monitored Brands](#1-project-overview--monitored-brands)
2. [Folder Structure & File Map](#2-folder-structure--file-map)
3. [System Architecture & Diagrams](#3-system-architecture--diagrams)
4. [End-to-End Stage Breakdown (Stages 1–5 + Auth)](#4-end-to-end-stage-breakdown-stages-15--auth)
   - [Stage 1: Foundation & Dashboard](#stage-1-foundation--dashboard)
   - [Stage 2: Hybrid Website Crawler & SEO Intelligence](#stage-2-hybrid-website-crawler--seo-intelligence)
   - [Stage 3: SQLite Database Integration](#stage-3-sqlite-database-integration)
   - [Stage 4: Advanced Analytics](#stage-4-advanced-analytics)
   - [Stage 5: Reporting, Instagram Intelligence & Deployment](#stage-5-reporting-instagram-intelligence--deployment)
   - [Authentication & Authorization (Google OAuth + Allowlist)](#authentication--authorization-google-oauth--allowlist)
5. [Key Bugs Found & Fixed](#5-key-bugs-found--fixed)
6. [Database Schema & Indexes](#6-database-schema--indexes)
7. [SEO Scoring Rubric (Transparent 100-Point Heuristic)](#7-seo-scoring-rubric-transparent-100-point-heuristic)
8. [Verified Crawl Data & Test Results](#8-verified-crawl-data--test-results)
9. [Complete Setup Guide (From Zero to Running)](#9-complete-setup-guide-from-zero-to-running)
10. [Configuration: `.env` & `.streamlit/secrets.toml`](#10-configuration-env--streamlitsecretstoml)
11. [Deployment Guide & Production Notes](#11-deployment-guide--production-notes)
12. [Testing Guide](#12-testing-guide)
13. [Troubleshooting Guide](#13-troubleshooting-guide)
14. [Git History, Security Rules & Documentation Index](#14-git-history-security-rules--documentation-index)

---

## 1. Project Overview & Monitored Brands

**Unified Fitness Dashboard** monitors digital presence and on-page technical SEO health across three brands:

| Brand | Website | Instagram |
| --- | --- | --- |
| **STHIROOT** | https://www.sthiroot.com/ | https://www.instagram.com/sthiroot.in/ |
| **Meera Ayurveda** | https://www.meeraayurveda.com/ | https://www.instagram.com/meeraayurveda/ |
| **Bellyvam** | https://www.bellyvam.com/ | https://www.instagram.com/bellyvam/ |

### Core Design Principles
- **Real Data Only:** No fake analytics, placeholder counts, or fabricated metrics.
- **Polite & Compliant Collection:** Respects `robots.txt` (fails closed on network/401/403 errors), rate-limits requests (`0.5s` default), and excludes unauthorized Instagram scraping.
- **Fail-Closed Security:** Missing or invalid authentication configuration locks the dashboard before database initialization or rendering.
- **Historical Preservation:** Every crawl run is stored atomically; historical runs are never overwritten or deleted during normal crawling.
- **Transparent SEO Disclaimer:** On-page SEO scores (0–100) measure internal hygiene heuristics only. They are **not** equivalent to Google's proprietary search ranking scores.

### Project Rename Note
The repository began as **BrandPulse** and was renamed to **Unified Fitness Dashboard** (UI titles, report titles, download filenames, default User-Agent `UnifiedFitnessDashboardBot/1.0`, docs, and tests). The existing SQLite file path `data/brandpulse.db` was intentionally retained so previously crawled historical data remained intact without loss.

---

## 2. Folder Structure & File Map

```text
unified-fitness-dashboard/
├── app.py                              # Main Streamlit entry point & page router
├── config.py                           # Centralized env-aware config, brands & logging
├── requirements.txt                    # Python dependencies (incl. streamlit[auth], Authlib)
├── README.md                           # Concise quick-start overview
├── IMP_DOC.md                          # This complete start-to-end master document
├── .env.example                        # Optional environment variable template
├── .gitignore                          # Excludes .env, secrets.toml, SQLite WAL/SHM, exports
│
├── .streamlit/
│   ├── config.toml                     # Dark theme & headless server configuration
│   ├── secrets.toml.example            # Google OAuth & allowlist template (safe to commit)
│   └── secrets.toml                    # Local real secrets (NEVER commit — git-ignored)
│
├── components/
│   ├── __init__.py
│   ├── auth.py                         # Google OIDC auth gate + email allowlist enforcement
│   ├── charts.py                       # Reusable Plotly dark-theme chart builders
│   ├── kpi_cards.py                    # Reusable Streamlit KPI row component
│   ├── sidebar.py                      # Reserved placeholder
│   └── tables.py                       # Reserved placeholder
│
├── collectors/
│   ├── __init__.py
│   ├── website_crawler.py              # Hybrid crawler (Requests + BS4/lxml + Playwright)
│   ├── seo_analyzer.py                 # 100-point heuristic SEO scorer & severity splitter
│   └── instagram_collector.py          # Official Meta Graph API + manual CSV importer
│
├── analytics/
│   ├── __init__.py
│   ├── metrics.py                      # KPI aggregations, SEO breakdowns & filter pipeline
│   ├── comparison.py                   # Cross-brand scorecard & crawl-to-crawl deltas
│   ├── recommendations.py              # Rule-based prioritized SEO action items
│   └── reports.py                      # CSV, Excel (.xlsx) & zero-dep PDF report builders
│
├── database/
│   ├── __init__.py
│   ├── db.py                           # SQLite layer: schema, migrations, transactions, queries
│   ├── models.py                       # Reserved placeholder
│   └── seed.py                         # Reserved placeholder
│
├── data/
│   └── brandpulse.db                   # Persistent SQLite DB (3 brands, 3 runs, 25 pages)
│
├── tests/
│   ├── __init__.py
│   ├── test_auth.py                    # Auth config, allowlist, strict email_verified & UI tests
│   ├── test_crawler.py                 # URL normalization, sitemap XML, extraction & mocked crawl
│   ├── test_seo_analyzer.py            # Scoring rubric, critical vs warning, failed crawl tests
│   ├── test_database.py                # Migrations, transactions, dedup, history & JSON safety
│   ├── test_analytics.py               # KPIs, breakdowns, filters, comparison & delta tests
│   └── test_reports_and_instagram.py   # CSV/PDF exports, engagement rate, CSV import & API guard
│
├── docs/
│   ├── README.md
│   ├── STAGE_1_FOUNDATION.md
│   ├── STAGE_2_WEBSITE_CRAWLER.md
│   ├── STAGE_3_DATABASE.md
│   ├── STAGE_4_ADVANCED_ANALYTICS.md
│   ├── STAGE_5_REPORTING_DEPLOYMENT.md
│   ├── ARCHITECTURE.md
│   ├── DATABASE_SCHEMA.md
│   ├── API_REFERENCE.md
│   ├── AUTHENTICATION.md
│   ├── INSTALLATION_GUIDE.md
│   ├── TESTING_GUIDE.md
│   ├── TROUBLESHOOTING.md
│   └── PROJECT_STATUS.md
│
├── exports/                            # Local generated report output directory (git-ignored)
├── assets/                             # Static assets directory
├── pages/                              # Kept empty so Streamlit doesn't duplicate st.radio nav
├── debug_site.py                       # Manual diagnostic script for live site inspection
├── debug_sitemap.py                    # Manual diagnostic script for sitemap XML inspection
└── test_sitemap.py                     # Manual diagnostic script for sitemap URL discovery
```

---

## 3. System Architecture & Diagrams

### 3.1 High-Level Architecture

```mermaid
flowchart TD
    Visitor["User (Browser)"] --> Auth["components/auth.py<br/>Google OIDC + Email Allowlist"]
    Auth -->|"Authorized"| UI["app.py (Streamlit Dashboard)"]
    Auth -->|"Unconfigured / Logged Out / Denied"| Stop["st.stop() (Zero Data Exposed)"]

    UI --> Config["config.py (Config & Logging)"]
    UI --> Crawler["collectors/website_crawler.py"]
    UI --> Analyzer["collectors/seo_analyzer.py"]
    UI --> IG["collectors/instagram_collector.py"]
    UI --> Analytics["analytics/ (metrics, comparison,<br/>recommendations, reports)"]
    UI --> Charts["components/ (charts, kpi_cards)"]
    UI --> DB["database/db.py (SQLite Layer)"]

    Crawler --> Robots["robots.txt Parser"]
    Crawler --> Sitemap["XML Sitemap Discovery"]
    Crawler --> Requests["Requests + BeautifulSoup (lxml)"]
    Requests -->|"word_count < 100 or h1_count == 0"| PW["Playwright Chromium Fallback"]

    Crawler -->|"pages (list[dict])"| Analyzer
    Analyzer -->|"analysis (dict)"| DB
    IG -->|"Meta Graph API / Manual CSV"| DB
    DB --> SQLite[("data/brandpulse.db")]
    DB -->|"Latest Crawl, History & Snapshots"| Analytics
    Analytics --> UI
```

### 3.2 Crawl & Persistence Sequence

```mermaid
sequenceDiagram
    participant U as Authorized User
    participant App as app.py
    participant C as website_crawler.py
    participant S as seo_analyzer.py
    participant DB as database/db.py

    U->>App: Click "Start Website Crawl"
    loop For each selected brand independently
        App->>C: pages = crawl_website(details["website"])
        C-->>App: pages (list[dict])
        alt pages is non-empty
            App->>S: analysis = analyze_website(pages)
            S-->>App: analysis (dict)
            App->>DB: crawl_id = save_crawl_results(brand, analysis)
            DB-->>App: crawl_id
            App->>DB: saved = get_latest_crawl(brand)
            DB-->>App: saved snapshot
            App->>App: st.session_state.crawl_results[brand] = saved
        else empty pages or exception
            App->>App: Log technical error & show Streamlit warning/error
        end
    end
    App-->>U: Summary banner (success / partial / error) + updated UI
```

### 3.3 Authentication Gate Flow

```mermaid
flowchart TD
    Req["Visitor opens app URL"] --> Gate["require_authentication(APP_NAME)"]
    Gate --> Cfg{"secrets.toml valid &<br/>non-placeholder?"}
    Cfg -- No --> Setup["Setup Required Screen<br/>st.stop()"]
    Cfg -- Yes --> LoggedIn{"st.user.is_logged_in?"}
    LoggedIn -- No --> Login["Login Screen<br/>Continue with Google"]
    LoggedIn -- Yes --> Check{"email_verified is True<br/>AND email in allowlist?"}
    Check -- No --> Denied["Access Denied Screen<br/>Sign out + st.stop()"]
    Check -- Yes --> Dash["Load DB, Session State &<br/>Render Full Dashboard + Logout"]
```

---

## 4. End-to-End Stage Breakdown (Stages 1–5 + Auth)

### Stage 1: Foundation & Dashboard
- **Files:** `app.py`, `config.py`, `.streamlit/config.toml`
- **Features:**
  - Dark-themed wide-layout Streamlit interface with custom metric and brand card styling.
  - Sidebar brand filter (`All Brands`, `STHIROOT`, `Meera Ayurveda`, `Bellyvam`).
  - Single-page radio navigation across 6 views: **Overview**, **Website Analytics**, **Instagram Analytics**, **SEO Audit**, **Brand Comparison**, **Reports**.
  - Centralized environment-aware config (`load_dotenv()`) and structured logging (`configure_logging()`).

### Stage 2: Hybrid Website Crawler & SEO Intelligence
- **Files:** `collectors/website_crawler.py`, `collectors/seo_analyzer.py`
- **Crawling Flow:**
  1. **URL Normalization (`normalize_url`)**: Strips `#fragments`, lowercases hostname, strips leading `www.`, drops default ports (`80`/`443`), normalizes empty path to `/`, rejects non-HTTP(S) and credentialed URLs.
  2. **`robots.txt` Compliance (`get_robots_parser`)**: Parses rules on HTTP `200`; allows crawling on HTTP `404` (RFC 9309); fails closed (`Disallow: /`) on HTTP `401`/`403` or network errors. Checks `robots.txt` both before and after redirects.
  3. **XML Sitemap Discovery (`discover_sitemap_urls`, `parse_sitemap_xml`)**: Fetches `/sitemap.xml`, handles XML namespaces, recurses `<sitemapindex>`, deduplicates `<urlset>` `<loc>` entries on canonical `(hostname, path, query)` keys.
  4. **HTML Extraction (`extract_page_data`)**: Extracts title, case-insensitive meta description, canonical link, H1/H2 counts, first H1 text, word count (excluding `script`, `style`, `noscript`, `svg`, `iframe`), internal links, and external links.
  5. **Playwright Fallback (`render_with_playwright`)**: Launches headless Chromium only when `enable_playwright=True` and `word_count < 100` or `h1_count == 0`. Keeps rendered output strictly if `rendered["word_count"] > page_data["word_count"]`. Safely closes `browser` and `playwright` independently in `finally:`.
  6. **Rate Limiting**: Sleeps `CRAWL_DELAY_SECONDS` (`0.5s` default) between requests.
- **SEO Analyzer:**
  - Separates **critical issues** (`critical_issues`) from **warnings** (`warnings`) while keeping combined `issues` and `suggestions` for backward compatibility.
  - Emits transparent per-check `score_breakdown` dict summing to 100 points.
  - Provides `classify_issues()` to classify legacy DB records gracefully.

### Stage 3: SQLite Database Integration
- **File:** `database/db.py`
- **Guarantees:**
  - `PRAGMA foreign_keys = ON`, `PRAGMA busy_timeout = 30000`, `PRAGMA journal_mode = WAL`.
  - Additive, non-destructive column migrations (`_apply_migrations`) checked via `PRAGMA table_info(...)`.
  - Explicit `BEGIN IMMEDIATE` / `commit` / `rollback` transaction in `save_crawl_results()`.
  - Within-run URL deduplication (`_deduplicate_pages_for_run`, preferring non-failed entries or higher word count) backed by `UNIQUE INDEX idx_pages_crawl_url ON pages(crawl_id, url)`.
  - Safe JSON deserialization (`_safe_json_loads`) preventing dashboard crashes on malformed JSON.
  - Optional `db_path` parameter on every function for isolated temporary-DB unit testing.

### Stage 4: Advanced Analytics
- **Files:** `analytics/metrics.py`, `analytics/comparison.py`, `analytics/recommendations.py`, `components/charts.py`, `components/kpi_cards.py`
- **Capabilities:**
  - **Overall KPIs:** Brands monitored, crawled pages, average SEO score, critical issues, warnings, total crawl runs, last crawl timestamp, latest Instagram followers.
  - **SEO Breakdown:** Missing title/meta/H1 counts, multiple H1s, HTTP errors, zero internal links, content-length tiers (`Thin <100`, `Short 100-299`, `Moderate 300-799`, `Comprehensive 800+`).
  - **Visualizations (Plotly):** Score distribution histogram, issues horizontal bar, content tier distribution, HTTP status monitoring, internal linking vs. word count scatter, average score by brand, metadata/heading completeness grouped bar, historical score trend line.
  - **Historical Delta Comparison:** `compare_previous_vs_latest(brand)` compares the two most recent crawl runs and classifies each URL as `Improved`, `Deteriorated`, `Unchanged`, `New`, or `Removed`.
  - **Interactive Filters:** Sidebar brand selector, SEO score range slider, HTTP/page status filter (`All`, `200 OK`, `Non-200 / Errors`, `Failed`), and crawl date range picker.
  - **Prioritized Recommendations:** Groups stored critical issues and warnings by brand, severity, and affected URL count with actionable remediation guidance.

### Stage 5: Reporting, Instagram Intelligence & Deployment
- **Files:** `analytics/reports.py`, `collectors/instagram_collector.py`, `requirements.txt`, `.env.example`, `.streamlit/config.toml`, `.gitignore`
- **Report Exports:**
  - **CSV:** Combined website report, individual brand crawl CSVs, SEO issue summary, historical comparison, and crawl history (nested list/dict fields flattened cleanly).
  - **Excel (`.xlsx`):** Multi-sheet workbook (`Pages`, `Brand Comparison`, `SEO Issues`, `Crawl History`, `Historical Delta`) via `openpyxl` with full sanitization (`sanitize_dataframe_for_excel`, `sanitize_sheet_name`): converts UTC tz-aware `crawl_dt` datetimes to UTC naive (fixing the OpenPyXL export exception), handles `inf`/`-inf`/`NaT`/nested lists & dicts/XML control characters, preserves numeric dtypes, handles empty sheets gracefully, and deduplicates sheet names <= 31 chars.
  - **PDF (`.pdf`):** Multi-page executive summary generated via a clean pure-Python Helvetica PDF builder (`_build_minimal_pdf`) — works with zero extra PDF dependencies.
- **Compliant Instagram Integration:**
  - **Manual Public Observation (`manual_public_observation`):** Dashboard forms for publicly visible profile snapshots (username, date, followers, following, posts, category, bio, profile URL, notes) and recent post observations (URL, date, Image/Reel/Carousel/Other, likes, comments, caption).
  - **CSV Import (`manual_csv`):** Separate templates & strict validation (`YYYY-MM-DD` dates, non-negative counts, valid HTTP(S) URLs, blank-row skipping, duplicate date/URL reporting) for both profile snapshots and post observations.
  - **Official Meta Instagram Graph API (`meta_graph_api`):** Used only when `INSTAGRAM_ACCESS_TOKEN` and brand Business/Creator Account IDs are provided via environment variables.
  - **Analytics:** Follower growth & growth %, average likes/comments, estimated public-interaction engagement rate `((avg_likes + avg_comments) / followers) × 100` (explicitly labeled as an estimate), follower trend line chart, brand comparison bar chart, post performance table, and snapshot history. Every metric displays its explicit source.
  - Zero unauthorized scraping, zero auth bypasses, zero anti-bot circumvention.

### Authentication & Authorization (Google OAuth + Allowlist)
- **Files:** `components/auth.py`, `.streamlit/secrets.toml.example`, `docs/AUTHENTICATION.md`, `tests/test_auth.py`
- **Implementation:**
  - Uses Streamlit's native OpenID Connect APIs: `st.login()`, `st.user`, and `st.logout()` (supported on installed `streamlit 1.59.2`; requires `Authlib`).
  - Gate `require_authentication(APP_NAME)` executes immediately after `st.set_page_config()` — before DB init, session state loading, or any page rendering.
  - Strict verification: requires **both** `email_verified is True` (exact Python `bool`) and normalized lowercase email present in `st.secrets["access"]["allowed_emails"]`.
  - Fail-closed validation rejects missing `secrets.toml`, missing keys, placeholder markers (`YOUR_GOOGLE_CLIENT_ID`, etc.), invalid `redirect_uri` (must start with `http(s)://` and end with `/oauth2callback`), and empty allowlists.
  - Sidebar displays logged-in email and **Logout** button (clears `st.session_state["crawl_results"]` before calling `st.logout()`).

---

## 5. Key Bugs Found & Fixed

| # | Area | Bug Found | Fix Applied |
| --- | --- | --- | --- |
| 1 | `app.py` | `name 'pages' is not defined` on clicking **Start Website Crawl** | Restored `pages = crawl_website(details["website"])` with explicit `pages = []` initialization before `try:`. |
| 2 | `app.py` | `Database Statistics` and `Crawl History` rendered on every page | Fixed indentation so both live strictly inside `elif nav_page == "Reports":`. |
| 3 | `app.py` | Success banner displayed even if all brand crawls failed | Tracked `succeeded_brands` vs. `failed_brands` for accurate `success` / `warning` / `error` status banners. |
| 4 | `app.py` | Potential `KeyError` on empty DataFrame column selection | Guarded `display_columns` against `df.columns` and empty `audited_pages`. |
| 5 | `app.py` | Overview KPIs ignored the sidebar brand filter | Passed `active_brand_filter` into `get_all_pages()`. |
| 6 | `website_crawler.py` | Playwright process leaked if `chromium.launch()` failed | Initialized `playwright = None` and cleaned up `browser` and `playwright` independently in `finally:`. |
| 7 | `website_crawler.py` | Redirected URLs could be crawled twice | Tracked post-redirect canonical key `final_key` in `visited` and re-checked `robots.txt`. |
| 8 | `website_crawler.py` | Case-sensitive `meta[name="description"]` & unguarded `get_domain(None)` | Used case-insensitive selectors and guarded invalid URLs safely. |
| 9 | `seo_analyzer.py` | Duplicate H1 issues (`Missing H1 heading` + `No H1 heading detected`) | Consolidated to one critical issue when H1 is missing; separated `critical_issues` vs. `warnings`. |
| 10 | `database/db.py` | No DB-level uniqueness preventing duplicate URLs inside one crawl run | Added `UNIQUE INDEX idx_pages_crawl_url ON pages(crawl_id, url)` + in-memory deduplication before insert. |
| 11 | `.streamlit/config.toml` | `enableCORS = false` conflicted with `enableXsrfProtection = true` | Set `enableCORS = true` to match Streamlit's secure configuration. |
| 12 | `analytics/reports.py` | Excel export crashed in `openpyxl` on UTC tz-aware `crawl_dt` column (and lacked full cell/sheet sanitization) | Added `sanitize_dataframe_for_excel()` & `sanitize_sheet_name()` converting tz-aware datetimes to UTC naive, handling lists/dicts/`inf`/XML control chars, preserving numeric columns, and deduplicating sheet names <= 31 chars. Wrapped Reports downloads in error-safe `try/except`. |
| 13 | `packages.txt`, `website_crawler.py`, `database/db.py`, `app.py` | Streamlit Cloud returned Requests-only crawls (0–4 words, H1=None, scores 47.5/55.0/45.0) because Chromium & OS libs were missing and degraded runs silently replaced valid Playwright crawls | Added root `packages.txt` (`chromium`, `fonts-liberation`), required `playwright>=1.45,<2.0`, smart env/bundled/system Chromium launcher with container-safe flags, 5-step Playwright diagnostics panel, structured `[PLAYWRIGHT *]` logging, completeness-based `select_better_extraction()`, and crawl-quality DB protection keeping valid Playwright runs when newer runs are `degraded`/`failed`. |

---

## 6. Database Schema & Indexes

```mermaid
erDiagram
    brands ||--o{ crawl_runs : "has"
    crawl_runs ||--o{ pages : "contains"
    brands ||--o{ instagram_snapshots : "tracks"

    brands {
        INTEGER id PK
        TEXT name UK "NOT NULL"
        TEXT website "NOT NULL"
        TEXT instagram
        TEXT created_at "UTC ISO-8601"
    }

    crawl_runs {
        INTEGER id PK
        INTEGER brand_id FK "ON DELETE RESTRICT"
        TEXT started_at "UTC ISO-8601"
        TEXT finished_at "UTC ISO-8601"
        INTEGER total_pages "DEFAULT 0"
        REAL average_score "DEFAULT 0"
        TEXT status "completed | partial | failed"
    }

    pages {
        INTEGER id PK
        INTEGER crawl_id FK "ON DELETE CASCADE"
        TEXT url "UNIQUE with crawl_id"
        INTEGER status_code
        TEXT title
        TEXT meta_description
        TEXT h1
        INTEGER h1_count
        INTEGER h2_count
        TEXT canonical_url
        INTEGER word_count
        INTEGER internal_links
        INTEGER external_links
        TEXT rendering_type "Requests | Playwright | Failed"
        REAL seo_score
        TEXT issues "JSON array"
        TEXT critical_issues "JSON array"
        TEXT warnings "JSON array"
        TEXT suggestions "JSON array"
        TEXT error_message
    }

    instagram_snapshots {
        INTEGER id PK
        INTEGER brand_id FK "ON DELETE RESTRICT"
        TEXT snapshot_date "YYYY-MM-DD"
        TEXT source "meta_graph_api | manual_csv"
        INTEGER followers
        INTEGER following
        INTEGER posts_count
        REAL avg_likes
        REAL avg_comments
        REAL engagement_rate
        INTEGER posts_last_30_days
        TEXT notes
        TEXT created_at "UTC ISO-8601"
    }
```

### Indexes
- `idx_crawl_brand` on `crawl_runs(brand_id, started_at)`
- `idx_crawl_status` on `crawl_runs(status)`
- `idx_pages_crawl` on `pages(crawl_id)`
- `idx_pages_url` on `pages(url)`
- `idx_pages_seo_score` on `pages(seo_score)`
- `idx_pages_status_code` on `pages(status_code)`
- `idx_pages_crawl_url` (UNIQUE) on `pages(crawl_id, url)`
- `idx_ig_brand_date` on `instagram_snapshots(brand_id, snapshot_date)`

---

## 7. SEO Scoring Rubric (Transparent 100-Point Heuristic)

| Criterion | Points | Severity if Failed | Issue Label |
| --- | ---: | --- | --- |
| `<title>` present | 15 | Critical | `Missing title` |
| Meta description present | 15 | Critical | `Missing meta description` |
| H1 heading present | 15 | Critical | `Missing H1 heading` |
| HTTP status == `200` | 15 | Critical | `HTTP response is not 200` |
| Exactly one H1 heading | 10 | Warning | `Multiple H1 headings detected` |
| Title length 30–60 chars | 10 | Warning | `Title length needs review` |
| Meta description length 120–160 chars | 10 | Warning | `Meta description length needs review` |
| At least 1 internal link | 5 | Warning | `No internal links detected` |
| Word count >= 100 | 5 | Warning | `Low extracted content` |
| **Total** | **100** | | *(Failed fetches also log `Page failed to crawl`)* |

---

## 8. Verified Crawl Data & Test Results

### 8.1 Live Crawl Data Stored in `data/brandpulse.db`
Checkpointed cleanly (`WAL checkpoint: [(0, 0, 0)]`, `brands=3, crawl_runs=3, page_records=25`):

| Brand | Pages Crawled | Avg SEO Score | Title / Meta / H1 % | Avg Word Count | Avg Internal Links | Tech Errors | Critical Issues | Warnings |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| **Bellyvam** | 9 | 85.6/100 | 100% / 100% / 100% | 788.8 | 8.0 | 0 | 0 | 13 |
| **Meera Ayurveda** | 12 | 81.2/100 | 100% / 100% / 91.7% | 440.9 | 13.2 | 0 | 1 | 21 |
| **STHIROOT** | 4 | 76.2/100 | 100% / 100% / 75.0% | 508.0 | 14.8 | 0 | 1 | 7 |

- All 25 pages rendered via Playwright with HTTP `200`.
- Aggregate average word count: **576.9** · Average internal links: **11.6** · Average external links: **3.8**.
- Content tiers: `Thin (<100)`: 1 · `Short (100-299)`: 10 · `Moderate (300-799)`: 9 · `Comprehensive (800+)`: 5.

### 8.2 Automated Verification Status
| Verification | Result | Notes |
| --- | --- | --- |
| `python -m unittest discover -s tests -v` | **51 / 51 Passed** | Covers crawler, SEO analyzer, DB, analytics, reports, Instagram, and auth gate. |
| Streamlit `AppTest` (all 6 pages, authorized mock user) | **6 / 6 Passed** | Overview, Website Analytics, Instagram Analytics, SEO Audit, Brand Comparison, Reports. |
| Auth failure states (`AppTest`) | **Passed** | Missing secrets, logged-out screen, unauthorized email, unverified email. |
| `git check-ignore -v .streamlit/secrets.toml` | **Ignored** | Matched by `.gitignore:10`. |
| **Live Google OAuth login (local)** | **Pending user setup** | Needs `pip install "streamlit[auth]"` (installs `Authlib`) + real Google Cloud OAuth credentials. |
| **Live Google OAuth login (deployed)** | **Pending deployment** | Needs production `/oauth2callback` URI registered in Google Cloud Console. |

---

## 9. Complete Setup Guide (From Zero to Running)

### Step 1: Clone the Repository
```bash
git clone https://github.com/parthdabhi1703/unified-fitness-dashboard.git
cd unified-fitness-dashboard
```

### Step 2: Create & Activate a Virtual Environment
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Step 3: Install Dependencies (Including Authlib for Google OAuth)
```bash
pip install -r requirements.txt
```
*(Or explicitly ensure auth support: `pip install "streamlit[auth]>=1.42"`)*

### Step 4: Install Playwright Chromium (Optional — for JS-Rendered Sites)
```bash
playwright install chromium
```
If skipped, crawling continues with Requests + BeautifulSoup and logs a warning whenever JS fallback is unavailable.

### Step 5: Configure Google OAuth (Required Before Dashboard Access)
1. Go to [Google Cloud Console](https://console.cloud.google.com/).
2. Create/select a project → open **Google Auth Platform** (or **APIs & Services → OAuth consent screen**).
3. Configure consent screen and add test/approved user emails if in *Testing* mode.
4. Create an **OAuth Client ID** (**Web application**).
5. Add **Authorized redirect URIs**:
   - Local: `http://localhost:8501/oauth2callback`
   - Production: `https://YOUR-DEPLOYED-DOMAIN/oauth2callback`
6. Generate a random `cookie_secret`:
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
7. Copy `.streamlit/secrets.toml.example` → `.streamlit/secrets.toml` and fill in your real values.

### Step 6: Run the App
```bash
streamlit run app.py
```
Open `http://localhost:8501` → sign in with an approved, verified Google account.

---

## 10. Configuration: `.env` & `.streamlit/secrets.toml`

### Optional `.env` (Non-OAuth Settings)
Copy `.env.example` → `.env`:
```env
DATABASE_URL=sqlite:///data/brandpulse.db
MAX_CRAWL_PAGES=20
REQUEST_TIMEOUT=15
CRAWL_DELAY_SECONDS=0.5
PLAYWRIGHT_TIMEOUT_MS=60000
BRANDPULSE_USER_AGENT=UnifiedFitnessDashboardBot/1.0
LOG_LEVEL=INFO

# Optional: Official Meta Instagram Graph API Credentials
INSTAGRAM_ACCESS_TOKEN=
INSTAGRAM_IG_USER_ID_STHIROOT=
INSTAGRAM_IG_USER_ID_MEERA_AYURVEDA=
INSTAGRAM_IG_USER_ID_BELLYVAM=
```

### Required `.streamlit/secrets.toml` (Never Commit!)
```toml
[auth]
redirect_uri = "http://localhost:8501/oauth2callback"
cookie_secret = "YOUR_GENERATED_LONG_RANDOM_SECRET"
client_id = "YOUR_GOOGLE_CLIENT_ID.apps.googleusercontent.com"
client_secret = "YOUR_GOOGLE_CLIENT_SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

[access]
allowed_emails = [
    "your-approved-email@gmail.com",
]
```

---

## 11. Deployment Guide & Production Notes

### Streamlit Community Cloud
1. Push code to GitHub (verify `.streamlit/secrets.toml` and `.env` are NOT committed).
2. Connect `parthdabhi1703/unified-fitness-dashboard` in Streamlit Community Cloud with main file `app.py`.
3. Add secrets in **App Settings → Secrets** using `redirect_uri = "https://<your-app>.streamlit.app/oauth2callback"`.
4. Register that exact production redirect URI in Google Cloud Console.
5. Verify both authorized sign-in, unauthorized denial, and logout on the live URL.

### Render / VPS Hosting
- Always terminate HTTPS in front of Streamlit (Google OAuth requires HTTPS for non-localhost redirect URIs).
- Provide `.streamlit/secrets.toml` via secret files/environment mount and keep `cookie_secret` stable across restarts.
- Run with `streamlit run app.py --server.port $PORT --server.address 0.0.0.0`.

### SQLite Production Limitations
SQLite works great for a single-user portfolio MVP, but for multi-user cloud production:
- **Ephemeral filesystems:** Cloud containers can wipe local `data/brandpulse.db` on restart or redeploy.
- **Write contention:** Heavy concurrent writes can contend even with WAL mode and `busy_timeout = 30000`.
- **Upgrade path:** Migrate `database/db.py` to managed **PostgreSQL** (Supabase, Neon, RDS) with connection pooling and automated backups.

---

## 12. Testing Guide

Run the full automated suite (uses mocked HTTP, HTML/XML fixtures, mocked `st.user`, and isolated temporary SQLite databases):

```bash
python -m unittest discover -s tests -v
```

Or with `pytest` (if installed):

```bash
pytest -v
```

### Test Files
- `tests/test_auth.py` — Config validation, fail-closed missing secrets, placeholder detection, redirect URI checks, strict `email_verified` check, allowlist normalization, login/denied/authorized UI flows.
- `tests/test_crawler.py` — URL normalization, duplicate key checks, sitemap XML parsing, case-insensitive extraction, `robots.txt` 403/404 behavior, mocked network error handling.
- `tests/test_seo_analyzer.py` — 100-point rubric sum, perfect page, single critical missing-H1 check, failed page handling, empty list handling, `classify_issues()`.
- `tests/test_database.py` — Schema init, brand sync, save/load latest crawl, per-run URL deduplication, history preservation, unknown brand error, malformed JSON safety.
- `tests/test_analytics.py` — KPIs, SEO breakdown, interactive filters, brand comparison, recommendations, previous-vs-latest crawl delta comparison.
- `tests/test_reports_and_instagram.py` — CSV list flattening, PDF header/EOF validity, engagement rate math, CSV snapshot import + SQLite persistence, missing Meta API token guard.

---

## 13. Troubleshooting Guide

| Error / Symptom | Likely Cause | Solution |
| --- | --- | --- |
| `Authentication is not configured` | Missing `.streamlit/secrets.toml` or placeholder values remain | Copy `.streamlit/secrets.toml.example` → `.streamlit/secrets.toml` and replace every placeholder with real values. |
| `Missing dependency authlib` | `Authlib` not installed | Run `pip install "streamlit[auth]"` (or `pip install -r requirements.txt`). |
| `redirect_uri_mismatch` (Google) | URI in `secrets.toml` differs from Google Cloud Console | Match scheme, domain, port, and `/oauth2callback` exactly in both places. |
| `Access denied` after Google login | Email not in `allowed_emails` or `email_verified != true` | Add exact email to `[access].allowed_emails` and use a verified Google account. |
| `name 'pages' is not defined` | Outdated `app.py` missing `crawl_website()` call | Already fixed in current `app.py`; pull latest `main`. |
| `[PLAYWRIGHT ERROR]` | Playwright or Chromium not installed | Run `pip install playwright && playwright install chromium`. App continues with Requests-only crawling. |
| `[ROBOTS BLOCKED]` | Site blocks bots or `robots.txt` fetch failed | Expected fail-closed behavior. Do not bypass `robots.txt`. |
| Excel export disabled | `openpyxl` not installed | Run `pip install openpyxl`. CSV & PDF exports still work. |
| `database is locked` | Multiple concurrent writers on SQLite | Avoid running duplicate Streamlit writer instances against the same file. |
| `use_container_width` deprecation warning | Streamlit 1.59+ prefers `width="stretch"` | Cosmetic warning only; functionality is unaffected. |

---

## 14. Git History, Security Rules & Documentation Index

### Git Repository & Key Commits
- **Remote:** `https://github.com/parthdabhi1703/unified-fitness-dashboard.git` (branch `main`)
- **`1ca1d01`** — *Rename project to Unified Fitness Dashboard and complete Stages 1-5* (48 files, includes fixed crawler/analyzer/DB, Stage 4 analytics, Stage 5 reporting & Instagram, 13 docs, 35 tests, checkpointed SQLite DB)
- **`cd1734e`** — *Add Google OAuth authentication gate and email allowlist authorization* (8 files, `components/auth.py`, `.streamlit/secrets.toml.example`, `docs/AUTHENTICATION.md`, `tests/test_auth.py`, updated `requirements.txt`, `app.py`, `docs/`)

### Non-Negotiable Security Checklist
- [x] `.streamlit/secrets.toml` is listed in `.gitignore` and verified ignored by `git check-ignore`.
- [x] `.env`, SQLite WAL/SHM files, and generated exports are listed in `.gitignore`.
- [x] No Google Client IDs, Client Secrets, cookie secrets, or Meta access tokens are hardcoded in source code.
- [ ] Run live Google OAuth verification locally and after deploying with separate redirect URIs.

### Detailed Docs (`docs/`)
- [docs/README.md](docs/README.md) — Documentation hub
- [docs/STAGE_1_FOUNDATION.md](docs/STAGE_1_FOUNDATION.md) — Stage 1 details
- [docs/STAGE_2_WEBSITE_CRAWLER.md](docs/STAGE_2_WEBSITE_CRAWLER.md) — Stage 2 details
- [docs/STAGE_3_DATABASE.md](docs/STAGE_3_DATABASE.md) — Stage 3 details
- [docs/STAGE_4_ADVANCED_ANALYTICS.md](docs/STAGE_4_ADVANCED_ANALYTICS.md) — Stage 4 details
- [docs/STAGE_5_REPORTING_DEPLOYMENT.md](docs/STAGE_5_REPORTING_DEPLOYMENT.md) — Stage 5 details
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Architecture & module map
- [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — Database schema & indexes
- [docs/API_REFERENCE.md](docs/API_REFERENCE.md) — Function signatures & contracts
- [docs/AUTHENTICATION.md](docs/AUTHENTICATION.md) — Google OAuth & allowlist guide
- [docs/INSTALLATION_GUIDE.md](docs/INSTALLATION_GUIDE.md) — Installation steps
- [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md) — Automated testing guide
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — Common errors & fixes
- [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) — Live stage-wise status tracker
