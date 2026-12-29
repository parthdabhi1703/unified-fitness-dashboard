# Stage 1: Foundation & Dashboard

**Status:** Implemented (Audited & Fixed)

## Objective
Establish the core Streamlit application shell, centralized configuration, brand registry, sidebar navigation, and baseline views for monitoring STHIROOT, Meera Ayurveda, and Bellyvam.

## Implemented Files
- `app.py` — Main Streamlit entry point with page configuration, CSS styling, database initialization, session state bootstrapping, sidebar controls, and page routing.
- `config.py` — Centralized constants (`APP_NAME`, `APP_VERSION`, `BRANDS`, `DATABASE_URL`, `MAX_CRAWL_PAGES`, `REQUEST_TIMEOUT`, `CRAWL_DELAY_SECONDS`, `PLAYWRIGHT_TIMEOUT_MS`, `HEADERS`) with `.env` / environment-variable overrides and structured logging (`configure_logging()`).

## Features Implemented
1. **Streamlit App Setup**: Wide layout, title/icon configuration, custom metric & card styling compatible with Streamlit's dark theme.
2. **Sidebar Navigation**:
   - Brand selector (`All Brands`, `STHIROOT`, `Meera Ayurveda`, `Bellyvam`).
   - Radio-based navigation (`Overview`, `Website Analytics`, `Instagram Analytics`, `SEO Audit`, `Brand Comparison`, `Reports`).
3. **Brand Profiles**: Cards with direct website and Instagram links plus live crawl-status indicators.
4. **Baseline Views**:
   - `Overview`: KPI metrics (brands monitored, pages crawled, average SEO score, Instagram followers status) and platform module summaries.
   - `Website Analytics`: Crawl trigger button, progress bar, per-brand error isolation, summary metrics, page table, and CSV download.
   - `Instagram Analytics`: Placeholder displaying permitted integration notice and profile links.
   - `SEO Audit`: Average score, critical vs. warning issue counts, page-level audit table, and Plotly score distribution histogram.
   - `Brand Comparison`: Summary comparison table and bar chart of average SEO score by brand.
   - `Reports`: Combined CSV export, database summary metrics, and crawl history table/export.

## Issues Identified & Fixed During Audit
| Issue | Fix Applied |
| --- | --- |
| `name 'pages' is not defined` when clicking **Start Website Crawl** | Restored `pages = crawl_website(details["website"])` with explicit `pages = []` initialization before `try:`. |
| `Database Statistics` & `Crawl History` rendered on every page | Fixed indentation so both sections live strictly inside `elif nav_page == "Reports":`. |
| Status banner showed success even if crawls failed | Added `succeeded_brands` / `failed_brands` tracking for accurate success, warning, or error banners. |
| Empty DataFrame could raise `KeyError` on `display_columns` | Guarded column selection against available columns and empty `audited_pages`. |
| `Overview` KPIs ignored the sidebar brand filter | Passed `active_brand_filter` into `get_all_pages()`. |
| No structured terminal logging | Added `configure_logging()` in `config.py` and `logger` calls throughout `app.py`. |

## Known Limitations
- Multi-user authentication is not included (portfolio MVP).
- Instagram Analytics currently shows profile links until Stage 5 adds official API / CSV import support.
