# Database Schema

Unified Fitness Dashboard uses **SQLite 3** (`data/brandpulse.db` by default) with `PRAGMA foreign_keys = ON`, `PRAGMA busy_timeout = 30000`, and `PRAGMA journal_mode = WAL`.

## Entity-Relationship Diagram

```mermaid
erDiagram
    brands ||--o{ crawl_runs : "has"
    crawl_runs ||--o{ pages : "contains"
    brands ||--o{ instagram_snapshots : "tracks"
    brands ||--o{ instagram_posts : "tracks"
    instagram_profiles ||--o{ instagram_posts : "owns"
    instagram_profiles ||--o{ instagram_import_batches : "imports"
    instagram_profiles ||--o{ instagram_profile_snapshots : "records"
    instagram_profiles ||--o{ instagram_analysis_runs : "runs"

    instagram_profiles {
        INTEGER id PK
        TEXT username UK "COLLATE NOCASE NOT NULL"
        TEXT display_name
        TEXT profile_url
        TEXT profile_category
        TEXT bio
        INTEGER followers "NULLABLE"
        INTEGER following "NULLABLE"
        INTEGER posts_count "NULLABLE"
        TEXT followers_updated_at
        TEXT timezone "DEFAULT Asia/Kolkata"
        TEXT notes
        TEXT created_at
        TEXT updated_at
    }

    instagram_import_batches {
        INTEGER id PK
        INTEGER profile_id FK "ON DELETE CASCADE"
        TEXT batch_label
        TEXT filenames_json
        INTEGER raw_rows
        INTEGER unique_posts
        INTEGER duplicate_rows
        INTEGER merged_records
        INTEGER conflicting_records
        INTEGER invalid_records
        TEXT conflicts_json
        TEXT invalid_json
        TEXT column_mapping_json
        TEXT data_source
        TEXT imported_at
    }

    instagram_profile_snapshots {
        INTEGER id PK
        INTEGER profile_id FK "ON DELETE CASCADE"
        TEXT snapshot_date "YYYY-MM-DD"
        INTEGER followers "NULLABLE"
        INTEGER following "NULLABLE"
        INTEGER posts_count "NULLABLE"
        TEXT data_source
        TEXT notes
        TEXT created_at
    }

    instagram_analysis_runs {
        INTEGER id PK
        INTEGER profile_id FK "NULLABLE ON DELETE CASCADE"
        TEXT analysis_type
        TEXT parameters_json
        TEXT summary_json
        TEXT created_at
    }

    instagram_snapshots {
        INTEGER id PK
        INTEGER brand_id FK "NOT NULL -> brands.id"
        TEXT snapshot_date "NOT NULL (YYYY-MM-DD)"
        TEXT source "manual_public_observation | manual_csv | meta_graph_api"
        TEXT username
        INTEGER followers
        INTEGER following
        INTEGER posts_count
        TEXT profile_category
        TEXT bio
        TEXT profile_url
        REAL avg_likes
        REAL avg_comments
        REAL engagement_rate
        INTEGER posts_last_30_days
        TEXT notes
        TEXT created_at "NOT NULL (UTC ISO-8601)"
    }

    instagram_posts {
        INTEGER id PK
        INTEGER brand_id FK "NOT NULL -> brands.id"
        TEXT post_url "NOT NULL (UNIQUE with brand_id, source)"
        TEXT post_date "YYYY-MM-DD"
        TEXT post_type "Image | Reel | Carousel | Other"
        INTEGER likes
        INTEGER comments
        TEXT caption
        TEXT source "manual_public_observation | manual_csv"
        TEXT created_at "NOT NULL (UTC ISO-8601)"
    }

    brands {
        INTEGER id PK
        TEXT name UK "NOT NULL"
        TEXT website "NOT NULL"
        TEXT instagram
        TEXT created_at "NOT NULL (UTC ISO-8601)"
    }

    crawl_runs {
        INTEGER id PK
        INTEGER brand_id FK "NOT NULL -> brands.id"
        TEXT started_at "NOT NULL (UTC ISO-8601)"
        TEXT finished_at "UTC ISO-8601"
        INTEGER total_pages "DEFAULT 0"
        INTEGER valid_pages "DEFAULT 0"
        INTEGER playwright_pages "DEFAULT 0"
        INTEGER degraded_pages "DEFAULT 0"
        REAL average_score "DEFAULT 0"
        TEXT status "completed | partial | degraded | failed"
        TEXT diagnostics_json "JSON diagnostics & quality_reasons"
    }

    pages {
        INTEGER id PK
        INTEGER crawl_id FK "NOT NULL -> crawl_runs.id ON DELETE CASCADE"
        TEXT url "NOT NULL (UNIQUE with crawl_id)"
        INTEGER status_code
        TEXT title
        TEXT meta_description
        TEXT h1
        INTEGER h1_count "DEFAULT 0"
        INTEGER h2_count "DEFAULT 0"
        TEXT canonical_url
        INTEGER word_count "DEFAULT 0"
        INTEGER internal_links "DEFAULT 0"
        INTEGER external_links "DEFAULT 0"
        TEXT rendering_type "Requests | Playwright | Failed"
        REAL seo_score "DEFAULT 0"
        TEXT issues "JSON array"
        TEXT critical_issues "JSON array"
        TEXT warnings "JSON array"
        TEXT suggestions "JSON array"
        TEXT error_message
    }
```

## Indexes

| Index Name | Table | Column(s) | Purpose |
| --- | --- | --- | --- |
| `sqlite_autoindex_brands_1` | `brands` | `name` (UNIQUE) | Enforce unique brand names & fast lookup |
| `idx_crawl_brand` | `crawl_runs` | `(brand_id, started_at)` | Fast brand history & latest-run queries |
| `idx_crawl_status` | `crawl_runs` | `status` | Filter runs by completion status |
| `idx_pages_crawl` | `pages` | `crawl_id` | Fast lookup of all pages in a crawl run |
| `idx_pages_url` | `pages` | `url` | Historical page-level comparisons across runs |
| `idx_pages_seo_score` | `pages` | `seo_score` | Score range filters & distributions |
| `idx_pages_status_code` | `pages` | `status_code` | HTTP error monitoring |
| `idx_pages_crawl_url` | `pages` | `(crawl_id, url)` (UNIQUE) | Prevent duplicate page URLs within one crawl run |
| `idx_ig_brand_date` | `instagram_snapshots` | `(brand_id, snapshot_date)` | Fast retrieval of latest Instagram snapshots per brand |
| `idx_ig_posts_brand_date` | `instagram_posts` | `(brand_id, post_date)` | Fast retrieval of manually recorded or imported Instagram posts |

## Constraints & Integrity Rules
- `brands.name` is `UNIQUE NOT NULL`.
- `crawl_runs.brand_id` references `brands(id)` with `ON DELETE RESTRICT` (prevents accidental history deletion).
- `pages.crawl_id` references `crawl_runs(id)` with `ON DELETE CASCADE`.
- `pages(crawl_id, url)` is unique (via `idx_pages_crawl_url`).
- Inserts in `save_crawl_results()` execute inside an explicit `BEGIN IMMEDIATE` transaction.
