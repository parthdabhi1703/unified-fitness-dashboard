
# database/db.py
"""SQLite persistence layer for Unified Fitness Dashboard."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import resolve_db_path

logger = logging.getLogger(__name__)


# =====================================================
# DATABASE CONFIGURATION
# =====================================================

DB_PATH = resolve_db_path()
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def _effective_db_path(db_path: Path | str | None = None) -> Path:
    path = Path(db_path) if db_path is not None else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _safe_json_loads(raw: Any, default: Any = None) -> Any:
    """Safely parse a JSON column string without crashing on malformed data."""
    if default is None:
        default = []
    if isinstance(raw, (list, dict)):
        return raw
    if not raw or not isinstance(raw, str):
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Malformed JSON stored in database: %r", raw[:120])
        return default


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a configured SQLite connection with foreign keys and WAL enabled."""
    target = _effective_db_path(db_path)
    connection = sqlite3.connect(str(target), timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        connection.execute("PRAGMA journal_mode = WAL")
    except sqlite3.Error as error:
        logger.debug("Could not set WAL journal mode: %s", error)
    return connection


# =====================================================
# DATABASE INITIALIZATION & SAFE MIGRATIONS
# =====================================================

def _existing_columns(connection: sqlite3.Connection, table_name: str) -> set[str]:
    rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def _apply_migrations(connection: sqlite3.Connection) -> None:
    """Apply additive, non-destructive column migrations for older databases."""
    pages_cols = _existing_columns(connection, "pages")
    if "critical_issues" not in pages_cols:
        connection.execute(
            "ALTER TABLE pages ADD COLUMN critical_issues TEXT DEFAULT '[]'"
        )
    if "warnings" not in pages_cols:
        connection.execute(
            "ALTER TABLE pages ADD COLUMN warnings TEXT DEFAULT '[]'"
        )
    if "error_message" not in pages_cols:
        connection.execute(
            "ALTER TABLE pages ADD COLUMN error_message TEXT"
        )

    crawl_cols = _existing_columns(connection, "crawl_runs")
    if "finished_at" not in crawl_cols:
        connection.execute(
            "ALTER TABLE crawl_runs ADD COLUMN finished_at TEXT"
        )

    ig_cols = _existing_columns(connection, "instagram_snapshots")
    if ig_cols:
        if "username" not in ig_cols:
            connection.execute("ALTER TABLE instagram_snapshots ADD COLUMN username TEXT")
        if "profile_category" not in ig_cols:
            connection.execute("ALTER TABLE instagram_snapshots ADD COLUMN profile_category TEXT")
        if "bio" not in ig_cols:
            connection.execute("ALTER TABLE instagram_snapshots ADD COLUMN bio TEXT")
        if "profile_url" not in ig_cols:
            connection.execute("ALTER TABLE instagram_snapshots ADD COLUMN profile_url TEXT")


def init_db(db_path: Path | str | None = None) -> None:
    """Initialize database schema, indexes, and additive migrations safely."""
    connection = get_connection(db_path)

    try:
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS brands (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            website TEXT NOT NULL,
            instagram TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS crawl_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand_id INTEGER NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            total_pages INTEGER DEFAULT 0,
            average_score REAL DEFAULT 0,
            status TEXT DEFAULT 'completed',
            FOREIGN KEY (brand_id)
                REFERENCES brands(id)
                ON DELETE RESTRICT
        );

        CREATE TABLE IF NOT EXISTS pages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            crawl_id INTEGER NOT NULL,
            url TEXT NOT NULL,
            status_code INTEGER,
            title TEXT,
            meta_description TEXT,
            h1 TEXT,
            h1_count INTEGER DEFAULT 0,
            h2_count INTEGER DEFAULT 0,
            canonical_url TEXT,
            word_count INTEGER DEFAULT 0,
            internal_links INTEGER DEFAULT 0,
            external_links INTEGER DEFAULT 0,
            rendering_type TEXT,
            seo_score REAL DEFAULT 0,
            issues TEXT DEFAULT '[]',
            critical_issues TEXT DEFAULT '[]',
            warnings TEXT DEFAULT '[]',
            suggestions TEXT DEFAULT '[]',
            error_message TEXT,
            FOREIGN KEY (crawl_id)
                REFERENCES crawl_runs(id)
                ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_crawl_brand
            ON crawl_runs(brand_id, started_at);

        CREATE INDEX IF NOT EXISTS idx_crawl_status
            ON crawl_runs(status);

        CREATE INDEX IF NOT EXISTS idx_pages_crawl
            ON pages(crawl_id);

        CREATE INDEX IF NOT EXISTS idx_pages_url
            ON pages(url);

        CREATE INDEX IF NOT EXISTS idx_pages_seo_score
            ON pages(seo_score);

        CREATE INDEX IF NOT EXISTS idx_pages_status_code
            ON pages(status_code);

        CREATE TABLE IF NOT EXISTS instagram_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand_id INTEGER NOT NULL,
            snapshot_date TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'manual_csv',
            username TEXT,
            followers INTEGER,
            following INTEGER,
            posts_count INTEGER,
            profile_category TEXT,
            bio TEXT,
            profile_url TEXT,
            avg_likes REAL,
            avg_comments REAL,
            engagement_rate REAL,
            posts_last_30_days INTEGER,
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (brand_id)
                REFERENCES brands(id)
                ON DELETE RESTRICT,
            UNIQUE (brand_id, snapshot_date, source)
        );

        CREATE INDEX IF NOT EXISTS idx_ig_brand_date
            ON instagram_snapshots(brand_id, snapshot_date);

        CREATE TABLE IF NOT EXISTS instagram_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brand_id INTEGER NOT NULL,
            post_url TEXT NOT NULL,
            post_date TEXT,
            post_type TEXT,
            likes INTEGER,
            comments INTEGER,
            caption TEXT,
            source TEXT NOT NULL DEFAULT 'manual_public_observation',
            created_at TEXT NOT NULL,
            FOREIGN KEY (brand_id)
                REFERENCES brands(id)
                ON DELETE RESTRICT,
            UNIQUE (brand_id, post_url, source)
        );

        CREATE INDEX IF NOT EXISTS idx_ig_posts_brand_date
            ON instagram_posts(brand_id, post_date);
        """)

        _apply_migrations(connection)

        # Prevent duplicate URLs within any single crawl run when data is clean.
        dup_check = connection.execute("""
            SELECT COUNT(*) FROM (
                SELECT crawl_id, url
                FROM pages
                GROUP BY crawl_id, url
                HAVING COUNT(*) > 1
            )
        """).fetchone()[0]

        if dup_check == 0:
            connection.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_pages_crawl_url
                ON pages(crawl_id, url)
            """)
        else:
            logger.warning(
                "Found %s duplicate (crawl_id, url) groups; unique index skipped "
                "to preserve historical records.",
                dup_check,
            )

        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        logger.exception("Database initialization failed.")
        raise
    finally:
        connection.close()


# =====================================================
# BRAND MANAGEMENT
# =====================================================

def sync_brands(
    brands: dict[str, dict[str, str]],
    db_path: Path | str | None = None,
) -> None:
    """Upsert configured brand definitions without altering crawl history."""
    connection = get_connection(db_path)

    try:
        now = datetime.now(timezone.utc).isoformat()
        for name, details in brands.items():
            connection.execute("""
                INSERT INTO brands (name, website, instagram, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name)
                DO UPDATE SET
                    website = excluded.website,
                    instagram = excluded.instagram
            """, (
                name,
                details["website"],
                details.get("instagram", ""),
                now,
            ))
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        logger.exception("Failed to synchronize brands.")
        raise
    finally:
        connection.close()


# =====================================================
# SAVE CRAWL RESULTS
# =====================================================

def _deduplicate_pages_for_run(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate page entries by URL within a single crawl run."""
    by_url: dict[str, dict[str, Any]] = {}
    for page in pages:
        url = (page.get("url") or "").strip()
        if not url:
            continue
        existing = by_url.get(url)
        if existing is None:
            by_url[url] = page
        else:
            # Prefer non-failed entry or higher word count.
            existing_failed = existing.get("rendering_type") == "Failed"
            current_failed = page.get("rendering_type") == "Failed"
            if existing_failed and not current_failed:
                by_url[url] = page
            elif (
                not current_failed
                and (page.get("word_count") or 0) > (existing.get("word_count") or 0)
            ):
                by_url[url] = page
    return list(by_url.values())


def save_crawl_results(
    brand_name: str,
    analysis: dict[str, Any],
    db_path: Path | str | None = None,
) -> int:
    """Persist a completed crawl run and its deduplicated pages atomically."""
    if not isinstance(analysis, dict):
        raise ValueError("analysis must be a dictionary returned by analyze_website().")

    connection = get_connection(db_path)

    try:
        connection.execute("BEGIN IMMEDIATE")

        brand = connection.execute(
            "SELECT id FROM brands WHERE name = ?",
            (brand_name,),
        ).fetchone()

        if not brand:
            raise ValueError(f"Brand not found: {brand_name}")

        raw_pages = analysis.get("audited_pages", []) or []
        pages = _deduplicate_pages_for_run(raw_pages)

        failed_count = sum(1 for p in pages if p.get("rendering_type") == "Failed")
        if not pages:
            status = "failed"
        elif failed_count == len(pages):
            status = "failed"
        elif failed_count > 0:
            status = "partial"
        else:
            status = "completed"

        avg_score = (
            round(sum(float(p.get("seo_score") or 0) for p in pages) / len(pages), 2)
            if pages
            else 0.0
        )

        now = datetime.now(timezone.utc).isoformat()

        cursor = connection.execute("""
            INSERT INTO crawl_runs (
                brand_id,
                started_at,
                finished_at,
                total_pages,
                average_score,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            brand["id"],
            now,
            now,
            len(pages),
            avg_score,
            status,
        ))

        crawl_id = int(cursor.lastrowid)

        for page in pages:
            issues = page.get("issues", [])
            critical_issues = page.get("critical_issues", [])
            warnings = page.get("warnings", [])
            suggestions = page.get("suggestions", [])

            connection.execute("""
                INSERT INTO pages (
                    crawl_id,
                    url,
                    status_code,
                    title,
                    meta_description,
                    h1,
                    h1_count,
                    h2_count,
                    canonical_url,
                    word_count,
                    internal_links,
                    external_links,
                    rendering_type,
                    seo_score,
                    issues,
                    critical_issues,
                    warnings,
                    suggestions,
                    error_message
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                crawl_id,
                page.get("url"),
                page.get("status_code"),
                page.get("title"),
                page.get("meta_description"),
                page.get("h1"),
                int(page.get("h1_count") or 0),
                int(page.get("h2_count") or 0),
                page.get("canonical_url"),
                int(page.get("word_count") or 0),
                int(page.get("internal_links") or 0),
                int(page.get("external_links") or 0),
                page.get("rendering_type"),
                float(page.get("seo_score") or 0),
                json.dumps(issues, ensure_ascii=False),
                json.dumps(critical_issues, ensure_ascii=False),
                json.dumps(warnings, ensure_ascii=False),
                json.dumps(suggestions, ensure_ascii=False),
                page.get("error") or page.get("error_message"),
            ))

        connection.commit()
        logger.info(
            "Saved crawl_id=%s for %s (%s pages, avg=%.2f, status=%s)",
            crawl_id,
            brand_name,
            len(pages),
            avg_score,
            status,
        )
        return crawl_id

    except Exception:
        connection.rollback()
        logger.exception("Transaction rolled back while saving crawl for %s.", brand_name)
        raise
    finally:
        connection.close()


# =====================================================
# READ QUERIES
# =====================================================

def _row_to_page_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a ``pages`` SQLite row into a clean dictionary."""
    page = dict(row)
    page.pop("id", None)
    page.pop("crawl_id", None)

    page["issues"] = _safe_json_loads(page.get("issues"), [])
    page["suggestions"] = _safe_json_loads(page.get("suggestions"), [])
    critical = _safe_json_loads(page.get("critical_issues"), [])
    warnings = _safe_json_loads(page.get("warnings"), [])

    # Gracefully classify legacy rows that only populated ``issues``
    if not critical and not warnings and page["issues"]:
        from collectors.seo_analyzer import classify_issues
        critical, warnings = classify_issues(page["issues"])

    page["critical_issues"] = critical
    page["warnings"] = warnings
    return page


def get_latest_crawl(
    brand_name: str,
    db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Retrieve the most recent crawl run and its audited pages for ``brand_name``."""
    connection = get_connection(db_path)

    try:
        crawl = connection.execute("""
            SELECT
                cr.id,
                cr.started_at,
                cr.finished_at,
                cr.total_pages,
                cr.average_score,
                cr.status
            FROM crawl_runs cr
            JOIN brands b ON b.id = cr.brand_id
            WHERE b.name = ?
            ORDER BY cr.id DESC
            LIMIT 1
        """, (brand_name,)).fetchone()

        if not crawl:
            return None

        rows = connection.execute("""
            SELECT *
            FROM pages
            WHERE crawl_id = ?
            ORDER BY id
        """, (crawl["id"],)).fetchall()

        audited_pages = [_row_to_page_dict(row) for row in rows]

        return {
            "crawl_id": crawl["id"],
            "started_at": crawl["started_at"],
            "finished_at": crawl["finished_at"],
            "total_pages": crawl["total_pages"],
            "average_score": crawl["average_score"],
            "status": crawl["status"],
            "audited_pages": audited_pages,
        }
    except sqlite3.Error:
        logger.exception("Failed to load latest crawl for %s.", brand_name)
        raise
    finally:
        connection.close()


def get_crawl_by_id(
    crawl_id: int,
    db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Retrieve a specific crawl run and its pages by ``crawl_id``."""
    connection = get_connection(db_path)

    try:
        crawl = connection.execute("""
            SELECT
                cr.id,
                b.name AS brand,
                cr.started_at,
                cr.finished_at,
                cr.total_pages,
                cr.average_score,
                cr.status
            FROM crawl_runs cr
            JOIN brands b ON b.id = cr.brand_id
            WHERE cr.id = ?
        """, (crawl_id,)).fetchone()

        if not crawl:
            return None

        rows = connection.execute(
            "SELECT * FROM pages WHERE crawl_id = ? ORDER BY id",
            (crawl_id,),
        ).fetchall()

        return {
            "crawl_id": crawl["id"],
            "brand": crawl["brand"],
            "started_at": crawl["started_at"],
            "finished_at": crawl["finished_at"],
            "total_pages": crawl["total_pages"],
            "average_score": crawl["average_score"],
            "status": crawl["status"],
            "audited_pages": [_row_to_page_dict(row) for row in rows],
        }
    except sqlite3.Error:
        logger.exception("Failed to load crawl_id=%s.", crawl_id)
        raise
    finally:
        connection.close()


def get_crawl_history(
    brand_name: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Retrieve crawl run history ordered newest-first."""
    connection = get_connection(db_path)

    try:
        query = """
            SELECT
                cr.id,
                b.name AS brand,
                cr.started_at,
                cr.total_pages,
                cr.average_score,
                cr.status
            FROM crawl_runs cr
            JOIN brands b ON b.id = cr.brand_id
        """
        params: tuple[Any, ...] = ()
        if brand_name:
            query += " WHERE b.name = ?"
            params = (brand_name,)

        query += " ORDER BY cr.id DESC"
        rows = connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error:
        logger.exception("Failed to load crawl history.")
        raise
    finally:
        connection.close()


def get_all_pages_history(
    brand_name: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return every stored page record joined with its brand and crawl timestamp."""
    connection = get_connection(db_path)

    try:
        query = """
            SELECT
                p.*,
                b.name AS brand,
                cr.id AS run_id,
                cr.started_at AS crawl_started_at,
                cr.status AS crawl_status
            FROM pages p
            JOIN crawl_runs cr ON cr.id = p.crawl_id
            JOIN brands b ON b.id = cr.brand_id
        """
        params: tuple[Any, ...] = ()
        if brand_name:
            query += " WHERE b.name = ?"
            params = (brand_name,)

        query += " ORDER BY cr.id DESC, p.id ASC"
        rows = connection.execute(query, params).fetchall()

        records: list[dict[str, Any]] = []
        for row in rows:
            page = _row_to_page_dict(row)
            page["brand"] = row["brand"]
            page["crawl_id"] = row["run_id"]
            page["crawl_started_at"] = row["crawl_started_at"]
            page["crawl_status"] = row["crawl_status"]
            records.append(page)
        return records
    except sqlite3.Error:
        logger.exception("Failed to load historical page records.")
        raise
    finally:
        connection.close()


def get_latest_pages_all_brands(
    brand_name: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return page records from the latest crawl run of each brand."""
    connection = get_connection(db_path)

    try:
        query = """
            SELECT
                p.*,
                b.name AS brand,
                cr.id AS run_id,
                cr.started_at AS crawl_started_at,
                cr.status AS crawl_status
            FROM pages p
            JOIN crawl_runs cr ON cr.id = p.crawl_id
            JOIN brands b ON b.id = cr.brand_id
            WHERE cr.id IN (
                SELECT MAX(id)
                FROM crawl_runs
                GROUP BY brand_id
            )
        """
        params: tuple[Any, ...] = ()
        if brand_name:
            query += " AND b.name = ?"
            params = (brand_name,)

        query += " ORDER BY b.name ASC, p.id ASC"
        rows = connection.execute(query, params).fetchall()

        records: list[dict[str, Any]] = []
        for row in rows:
            page = _row_to_page_dict(row)
            page["brand"] = row["brand"]
            page["crawl_id"] = row["run_id"]
            page["crawl_started_at"] = row["crawl_started_at"]
            page["crawl_status"] = row["crawl_status"]
            records.append(page)
        return records
    except sqlite3.Error:
        logger.exception("Failed to load latest page records.")
        raise
    finally:
        connection.close()


def save_instagram_snapshot(
    brand_name: str,
    snapshot: dict[str, Any],
    db_path: Path | str | None = None,
) -> int:
    """Upsert a compliant Instagram snapshot (Meta Graph API, manual observation, or CSV)."""
    connection = get_connection(db_path)

    try:
        brand = connection.execute(
            "SELECT id FROM brands WHERE name = ?",
            (brand_name,),
        ).fetchone()
        if not brand:
            raise ValueError(f"Brand not found: {brand_name}")

        now = datetime.now(timezone.utc).isoformat()
        cursor = connection.execute("""
            INSERT INTO instagram_snapshots (
                brand_id,
                snapshot_date,
                source,
                username,
                followers,
                following,
                posts_count,
                profile_category,
                bio,
                profile_url,
                avg_likes,
                avg_comments,
                engagement_rate,
                posts_last_30_days,
                notes,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(brand_id, snapshot_date, source)
            DO UPDATE SET
                username = COALESCE(excluded.username, instagram_snapshots.username),
                followers = excluded.followers,
                following = excluded.following,
                posts_count = excluded.posts_count,
                profile_category = COALESCE(excluded.profile_category, instagram_snapshots.profile_category),
                bio = COALESCE(excluded.bio, instagram_snapshots.bio),
                profile_url = COALESCE(excluded.profile_url, instagram_snapshots.profile_url),
                avg_likes = excluded.avg_likes,
                avg_comments = excluded.avg_comments,
                engagement_rate = excluded.engagement_rate,
                posts_last_30_days = excluded.posts_last_30_days,
                notes = excluded.notes
        """, (
            brand["id"],
            snapshot["snapshot_date"],
            snapshot.get("source", "manual_csv"),
            snapshot.get("username"),
            snapshot.get("followers"),
            snapshot.get("following"),
            snapshot.get("posts_count"),
            snapshot.get("profile_category"),
            snapshot.get("bio"),
            snapshot.get("profile_url"),
            snapshot.get("avg_likes"),
            snapshot.get("avg_comments"),
            snapshot.get("engagement_rate"),
            snapshot.get("posts_last_30_days"),
            snapshot.get("notes", ""),
            now,
        ))
        connection.commit()
        return int(cursor.lastrowid)
    except sqlite3.Error:
        connection.rollback()
        logger.exception("Failed to save Instagram snapshot for %s.", brand_name)
        raise
    finally:
        connection.close()


def get_instagram_snapshots(
    brand_name: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Retrieve stored Instagram snapshots ordered by date descending."""
    connection = get_connection(db_path)

    try:
        query = """
            SELECT
                s.id,
                b.name AS brand,
                s.snapshot_date,
                s.source,
                s.username,
                s.followers,
                s.following,
                s.posts_count,
                s.profile_category,
                s.bio,
                s.profile_url,
                s.avg_likes,
                s.avg_comments,
                s.engagement_rate,
                s.posts_last_30_days,
                s.notes,
                s.created_at
            FROM instagram_snapshots s
            JOIN brands b ON b.id = s.brand_id
        """
        params: tuple[Any, ...] = ()
        if brand_name:
            query += " WHERE b.name = ?"
            params = (brand_name,)
        query += " ORDER BY s.snapshot_date DESC, s.id DESC"
        rows = connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error:
        logger.exception("Failed to fetch Instagram snapshots.")
        raise
    finally:
        connection.close()


def save_instagram_post(
    brand_name: str,
    post: dict[str, Any],
    db_path: Path | str | None = None,
) -> int:
    """Upsert a manually observed or CSV-imported Instagram post record."""
    connection = get_connection(db_path)

    try:
        brand = connection.execute(
            "SELECT id FROM brands WHERE name = ?",
            (brand_name,),
        ).fetchone()
        if not brand:
            raise ValueError(f"Brand not found: {brand_name}")

        now = datetime.now(timezone.utc).isoformat()
        cursor = connection.execute("""
            INSERT INTO instagram_posts (
                brand_id,
                post_url,
                post_date,
                post_type,
                likes,
                comments,
                caption,
                source,
                created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(brand_id, post_url, source)
            DO UPDATE SET
                post_date = excluded.post_date,
                post_type = excluded.post_type,
                likes = excluded.likes,
                comments = excluded.comments,
                caption = excluded.caption
        """, (
            brand["id"],
            post["post_url"],
            post.get("post_date"),
            post.get("post_type"),
            post.get("likes"),
            post.get("comments"),
            post.get("caption", ""),
            post.get("source", "manual_public_observation"),
            now,
        ))
        connection.commit()
        return int(cursor.lastrowid)
    except sqlite3.Error:
        connection.rollback()
        logger.exception("Failed to save Instagram post for %s.", brand_name)
        raise
    finally:
        connection.close()


def get_instagram_posts(
    brand_name: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Retrieve stored Instagram post observations ordered by date descending."""
    connection = get_connection(db_path)

    try:
        query = """
            SELECT
                p.id,
                b.name AS brand,
                p.post_url,
                p.post_date,
                p.post_type,
                p.likes,
                p.comments,
                p.caption,
                p.source,
                p.created_at
            FROM instagram_posts p
            JOIN brands b ON b.id = p.brand_id
        """
        params: tuple[Any, ...] = ()
        if brand_name:
            query += " WHERE b.name = ?"
            params = (brand_name,)
        query += " ORDER BY p.post_date DESC, p.id DESC"
        rows = connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    except sqlite3.Error:
        logger.exception("Failed to fetch Instagram posts.")
        raise
    finally:
        connection.close()


def get_database_summary(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return aggregate row counts and last crawl timestamp for the database."""
    connection = get_connection(db_path)

    try:
        brands = connection.execute("SELECT COUNT(*) FROM brands").fetchone()[0]
        crawls = connection.execute("SELECT COUNT(*) FROM crawl_runs").fetchone()[0]
        pages = connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
        ig_snapshots = connection.execute(
            "SELECT COUNT(*) FROM instagram_snapshots"
        ).fetchone()[0]
        ig_posts = connection.execute(
            "SELECT COUNT(*) FROM instagram_posts"
        ).fetchone()[0]
        last_crawl = connection.execute(
            "SELECT MAX(started_at) FROM crawl_runs"
        ).fetchone()[0]

        return {
            "brands": brands,
            "crawl_runs": crawls,
            "page_records": pages,
            "instagram_snapshots": ig_snapshots,
            "instagram_posts": ig_posts,
            "last_crawl_at": last_crawl,
        }
    except sqlite3.Error:
        logger.exception("Failed to compute database summary.")
        raise
    finally:
        connection.close()

