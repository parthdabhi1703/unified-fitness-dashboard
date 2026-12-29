# API Reference

## `config.py`
- `configure_logging() -> None`: Configures structured console logging using `LOG_LEVEL`.
- `resolve_db_path(database_url: str | None = None) -> Path`: Resolves a SQLite filesystem path from `sqlite:///...` or falls back to `DEFAULT_DB_PATH`.

## `collectors/website_crawler.py`
- `normalize_url(url: str | None) -> str | None`: Strips fragments, lowercases host, removes leading `www.`, removes default ports `80`/`443`, normalizes empty path to `/`, rejects non-HTTP(S) and credentialed URLs.
- `get_domain(url: str | None) -> str | None`: Returns the normalized hostname or `None`.
- `get_url_key(url: str | None) -> tuple[str | None, str, str] | None`: Returns canonical `(hostname, path, query)` comparison key.
- `get_robots_parser(base_url: str, session: requests.Session) -> RobotFileParser`: Fetches `/robots.txt` (allows on 404; fails closed on 401/403/network errors).
- `parse_sitemap_xml(content: bytes | str) -> tuple[str, list[str]]`: Parses sitemap XML into `("index" | "urls" | "unknown", locations)`.
- `discover_sitemap_urls(base_url, session, allowed_domain, max_pages) -> list[str]`: Discovers unique same-domain URLs from `/sitemap.xml`.
- `extract_page_data(html, url, status_code, rendering_type) -> dict`: Extracts metadata, heading counts, canonical URL, word count, and internal/external link counts.
- `render_with_playwright(browser, url) -> dict`: Renders page in headless Chromium and extracts DOM metadata.
- `crawl_website(start_url: str, max_pages: int | None = None, crawl_delay: float | None = None, enable_playwright: bool = True) -> list[dict]`: Executes the hybrid crawl loop and returns extracted page dictionaries.

## `collectors/seo_analyzer.py`
- `SEO_SCORING_RULES: dict[str, int]`: Weights for the 9 scoring checks (sum = 100).
- `CRITICAL_ISSUE_LABELS: set[str]`: Labels classified as critical errors.
- `analyze_seo(page: dict) -> dict`: Returns `seo_score`, `critical_issues`, `warnings`, `issues`, `suggestions`, and `score_breakdown`.
- `classify_issues(issues: list[str] | None) -> tuple[list[str], list[str]]`: Splits a combined issue list into `(critical_issues, warnings)`.
- `analyze_website(pages: list[dict] | None) -> dict`: Returns `average_score`, `total_pages`, `critical_issue_count`, `warning_count`, and `audited_pages`.

## `database/db.py`
All functions accept an optional `db_path: Path | str | None = None` for isolated testing.
- `get_connection(db_path=None) -> sqlite3.Connection`
- `init_db(db_path=None) -> None`
- `sync_brands(brands, db_path=None) -> None`
- `save_crawl_results(brand_name, analysis, db_path=None) -> int`
- `get_latest_crawl(brand_name, db_path=None) -> dict | None`
- `get_crawl_by_id(crawl_id, db_path=None) -> dict | None`
- `get_crawl_history(brand_name=None, db_path=None) -> list[dict]`
- `get_all_pages_history(brand_name=None, db_path=None) -> list[dict]`
- `get_latest_pages_all_brands(brand_name=None, db_path=None) -> list[dict]`
- `save_instagram_snapshot(brand_name, snapshot, db_path=None) -> int`
- `get_instagram_snapshots(brand_name=None, db_path=None) -> list[dict]`
- `save_instagram_post(brand_name, post, db_path=None) -> int`
- `get_instagram_posts(brand_name=None, db_path=None) -> list[dict]`
- `get_database_summary(db_path=None) -> dict`

## `analytics/metrics.py`
- `pages_to_dataframe(pages) -> pd.DataFrame`
- `compute_overall_kpis(latest_pages, crawl_history, brands_count) -> dict`
- `compute_seo_breakdown(pages) -> dict`
- `apply_page_filters(pages, brand_filter=None, date_range=None, score_range=None, status_filter="All") -> list[dict]`

## `analytics/comparison.py`
- `build_brand_comparison(latest_pages) -> pd.DataFrame`
- `build_crawl_trend_df(crawl_history) -> pd.DataFrame`
- `compare_previous_vs_latest(brand_name, db_path=None) -> dict | None`

## `analytics/recommendations.py`
- `generate_recommendations(latest_pages) -> list[dict]`

## `analytics/reports.py`
- `sanitize_sheet_name(raw_name, existing_names) -> str`
- `sanitize_dataframe_for_excel(df) -> pd.DataFrame`
- `generate_csv_bytes(df) -> bytes`
- `excel_export_available() -> bool`
- `generate_excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes`
- `build_issue_summary_df(latest_pages) -> pd.DataFrame`
- `build_historical_comparison_df(brands, db_path=None) -> pd.DataFrame`
- `generate_pdf_report_bytes(kpis, comparison_df, recommendations, brand_filter=None) -> bytes`

## `collectors/instagram_collector.py`
- `SOURCE_LABELS: dict[str, str]`
- `format_source_label(source) -> str`
- `get_meta_api_status() -> dict`
- `fetch_meta_graph_profile(ig_user_id, access_token=None) -> dict`
- `compute_engagement_rate(avg_likes, avg_comments, followers) -> float | None`
- `compute_follower_growth(snapshots) -> dict`
- `summarize_instagram_brand(brand_name, snapshots, posts=None) -> dict`
- `validate_snapshot_date(raw_date, field_name="snapshot_date") -> str`
- `validate_non_negative_int(value, field_name) -> int | None`
- `validate_non_negative_float(value, field_name) -> float | None`
- `validate_http_url(raw_url, field_name="url", required=False) -> str | None`
- `build_manual_snapshot(...) -> dict`
- `build_manual_post(...) -> dict`
- `parse_instagram_csv_with_report(csv_content, brand_name) -> tuple[list[dict], dict]`
- `parse_instagram_csv(csv_content, brand_name) -> list[dict]`
- `parse_instagram_posts_csv(csv_content, brand_name) -> tuple[list[dict], dict]`
- `get_csv_template() -> bytes`
- `get_posts_csv_template() -> bytes`
