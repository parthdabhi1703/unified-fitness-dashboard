# Stage 3: Database Integration

**Status:** Implemented (Audited, Hardened & Migrated)

## Objective
Provide durable, transactional SQLite persistence for monitored brands, crawl run history, and per-page SEO audit records so results survive Streamlit restarts without losing historical data.

## Implemented File
- `database/db.py` — Connection management, schema initialization, additive migrations, brand sync, atomic crawl saves, deduplication, historical queries, and database summary statistics.

## Database File
Default path: `data/brandpulse.db` (resolved from `config.DATABASE_URL` or overridable via `db_path` argument on every function for isolated testing).

## Key Safeguards
1. **Foreign Keys Enabled**: Every connection executes `PRAGMA foreign_keys = ON`.
2. **Busy Timeout & WAL Mode**: `PRAGMA busy_timeout = 30000` and `PRAGMA journal_mode = WAL` improve concurrency under Streamlit reruns.
3. **Atomic Transactions**: `save_crawl_results()` wraps crawl run + page inserts in `BEGIN IMMEDIATE` / `commit()`, rolling back on any error.
4. **No Duplicate Records per Crawl Run**:
   - `_deduplicate_pages_for_run()` collapses duplicate URLs inside a run (preferring non-failed entries or higher word count).
   - `UNIQUE INDEX idx_pages_crawl_url ON pages(crawl_id, url)` enforces uniqueness at the database layer.
5. **Additive, Non-Destructive Migrations**:
   - `_apply_migrations()` inspects `PRAGMA table_info(...)` and adds missing columns (`critical_issues`, `warnings`, `error_message`, `finished_at`) without dropping or altering existing rows.
6. **Historical Preservation**: Normal crawling always inserts a new `crawl_runs` record; previous runs are never deleted.
7. **Safe JSON Handling**: `_safe_json_loads()` guards against malformed JSON strings in stored rows.
8. **Backward-Compatible Legacy Read**: Rows saved before `critical_issues`/`warnings` existed are automatically classified in memory via `collectors.seo_analyzer.classify_issues()`.

## Current Database Status (Audited)
- `data/brandpulse.db` schema migrated cleanly with all indexes created.
- 3 registered brands verified: `STHIROOT`, `Meera Ayurveda`, `Bellyvam`.
- No duplicate `(crawl_id, url)` groups exist.
- Prior to fixing the `pages` undefined error in `app.py`, `crawl_runs` and `pages` were empty (`0` rows).

## Query Functions Available
- `init_db(db_path=None)`
- `sync_brands(brands, db_path=None)`
- `save_crawl_results(brand_name, analysis, db_path=None)`
- `get_latest_crawl(brand_name, db_path=None)`
- `get_crawl_by_id(crawl_id, db_path=None)`
- `get_crawl_history(brand_name=None, db_path=None)`
- `get_all_pages_history(brand_name=None, db_path=None)`
- `get_latest_pages_all_brands(brand_name=None, db_path=None)`
- `get_database_summary(db_path=None)`

See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) for full table definitions, column details, and ER diagram.
