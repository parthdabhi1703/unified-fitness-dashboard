# database/instagram_db.py
"""Normalized, universal multi-profile Instagram SQLite persistence layer.

Coexists cleanly inside the existing ``data/brandpulse.db`` database without
modifying or deleting website crawling tables (``brands``, ``crawl_runs``, ``pages``)
or legacy brand-linked tables (``instagram_snapshots``).
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from database.db import _existing_columns, _safe_json_loads, get_connection

logger = logging.getLogger(__name__)

# Starter example profiles (seeded ONLY when instagram_profiles is completely empty;
# users can freely edit, delete, or add any number of profiles).
DEFAULT_EXAMPLE_PROFILES = (
    {
        "username": "sthiroot.in",
        "display_name": "STHIROOT",
        "profile_url": "https://www.instagram.com/sthiroot.in/",
        "profile_category": "Health & Wellness",
    },
    {
        "username": "meeraayurveda",
        "display_name": "Meera Ayurveda",
        "profile_url": "https://www.instagram.com/meeraayurveda/",
        "profile_category": "Ayurveda & Wellness",
    },
    {
        "username": "bellyvam",
        "display_name": "Bellyvam",
        "profile_url": "https://www.instagram.com/bellyvam/",
        "profile_category": "Wellness",
    },
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_username(username: str | None) -> str:
    return str(username or "").strip().lstrip("@").lower()


def init_instagram_db(
    db_path: Path | str | None = None,
    seed_examples: bool = True,
) -> None:
    """Create and migrate universal Instagram tables safely, preserving existing rows."""
    connection = get_connection(db_path)

    try:
        connection.executescript("""
        CREATE TABLE IF NOT EXISTS instagram_profiles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            display_name TEXT,
            profile_url TEXT,
            profile_category TEXT,
            bio TEXT,
            followers INTEGER,
            following INTEGER,
            posts_count INTEGER,
            followers_updated_at TEXT,
            timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
            notes TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS instagram_import_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL,
            batch_label TEXT,
            filenames_json TEXT DEFAULT '[]',
            raw_rows INTEGER DEFAULT 0,
            unique_posts INTEGER DEFAULT 0,
            duplicate_rows INTEGER DEFAULT 0,
            merged_records INTEGER DEFAULT 0,
            conflicting_records INTEGER DEFAULT 0,
            invalid_records INTEGER DEFAULT 0,
            conflicts_json TEXT DEFAULT '[]',
            invalid_json TEXT DEFAULT '[]',
            column_mapping_json TEXT DEFAULT '{}',
            data_source TEXT NOT NULL DEFAULT 'csv_import',
            imported_at TEXT NOT NULL,
            FOREIGN KEY (profile_id)
                REFERENCES instagram_profiles(id)
                ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS instagram_profile_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER NOT NULL,
            snapshot_date TEXT NOT NULL,
            followers INTEGER,
            following INTEGER,
            posts_count INTEGER,
            data_source TEXT NOT NULL DEFAULT 'manual_public_observation',
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (profile_id)
                REFERENCES instagram_profiles(id)
                ON DELETE CASCADE,
            UNIQUE (profile_id, snapshot_date, data_source)
        );

        CREATE TABLE IF NOT EXISTS instagram_analysis_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            profile_id INTEGER,
            analysis_type TEXT NOT NULL,
            parameters_json TEXT DEFAULT '{}',
            summary_json TEXT DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (profile_id)
                REFERENCES instagram_profiles(id)
                ON DELETE CASCADE
        );
        """)

        # Ensure instagram_posts exists and carries all standardized nullable fields
        # while staying backward-compatible with legacy brand_id callers.
        existing_post_cols = _existing_columns(connection, "instagram_posts")
        if not existing_post_cols:
            connection.execute("""
                CREATE TABLE instagram_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    brand_id INTEGER,
                    post_id TEXT,
                    profile_id INTEGER,
                    shortcode TEXT,
                    post_url TEXT,
                    username TEXT,
                    post_date TEXT,
                    post_type TEXT,
                    caption TEXT,
                    hashtags TEXT DEFAULT '[]',
                    likes INTEGER,
                    comments INTEGER,
                    views INTEGER,
                    shares INTEGER,
                    saves INTEGER,
                    engagement_total INTEGER,
                    engagement_rate REAL,
                    display_url TEXT,
                    collection_date TEXT,
                    source_file TEXT,
                    data_source TEXT NOT NULL DEFAULT 'manual_public_observation',
                    source TEXT DEFAULT 'manual_public_observation',
                    batch_id INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    FOREIGN KEY (profile_id)
                        REFERENCES instagram_profiles(id)
                        ON DELETE CASCADE,
                    FOREIGN KEY (batch_id)
                        REFERENCES instagram_import_batches(id)
                        ON DELETE SET NULL
                )
            """)
        else:
            # Check if legacy table enforces NOT NULL on brand_id or post_url;
            # rebuild safely (preserving EVERY existing row!) so profile_id imports work cleanly.
            table_info = connection.execute("PRAGMA table_info(instagram_posts)").fetchall()
            notnull_map = {r["name"]: r["notnull"] for r in table_info}
            needs_rebuild = (notnull_map.get("brand_id") == 1) or (notnull_map.get("post_url") == 1)

            if needs_rebuild:
                old_cols = {r["name"] for r in table_info}
                connection.execute("ALTER TABLE instagram_posts RENAME TO instagram_posts_legacy_tmp")
                connection.execute("""
                    CREATE TABLE instagram_posts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        brand_id INTEGER,
                        post_id TEXT,
                        profile_id INTEGER,
                        shortcode TEXT,
                        post_url TEXT,
                        username TEXT,
                        post_date TEXT,
                        post_type TEXT,
                        caption TEXT,
                        hashtags TEXT DEFAULT '[]',
                        likes INTEGER,
                        comments INTEGER,
                        views INTEGER,
                        shares INTEGER,
                        saves INTEGER,
                        engagement_total INTEGER,
                        engagement_rate REAL,
                        display_url TEXT,
                        collection_date TEXT,
                        source_file TEXT,
                        data_source TEXT NOT NULL DEFAULT 'manual_public_observation',
                        source TEXT DEFAULT 'manual_public_observation',
                        batch_id INTEGER,
                        created_at TEXT NOT NULL,
                        updated_at TEXT,
                        FOREIGN KEY (brand_id)
                            REFERENCES brands(id)
                            ON DELETE RESTRICT,
                        FOREIGN KEY (profile_id)
                            REFERENCES instagram_profiles(id)
                            ON DELETE CASCADE,
                        FOREIGN KEY (batch_id)
                            REFERENCES instagram_import_batches(id)
                            ON DELETE SET NULL,
                        UNIQUE (brand_id, post_url, source)
                    )
                """)
                new_cols = _existing_columns(connection, "instagram_posts")
                shared_cols = sorted(old_cols & new_cols)
                if shared_cols:
                    cols_sql = ", ".join(shared_cols)
                    connection.execute(
                        f"INSERT INTO instagram_posts ({cols_sql}) "
                        f"SELECT {cols_sql} FROM instagram_posts_legacy_tmp"
                    )
                connection.execute("DROP TABLE instagram_posts_legacy_tmp")
            else:
                # Non-destructive additive column migrations preserving existing rows
                additions = (
                    ("post_id", "TEXT"),
                    ("profile_id", "INTEGER"),
                    ("shortcode", "TEXT"),
                    ("username", "TEXT"),
                    ("hashtags", "TEXT DEFAULT '[]'"),
                    ("views", "INTEGER"),
                    ("shares", "INTEGER"),
                    ("saves", "INTEGER"),
                    ("engagement_total", "INTEGER"),
                    ("engagement_rate", "REAL"),
                    ("display_url", "TEXT"),
                    ("collection_date", "TEXT"),
                    ("source_file", "TEXT"),
                    ("data_source", "TEXT DEFAULT 'manual_public_observation'"),
                    ("batch_id", "INTEGER"),
                    ("updated_at", "TEXT"),
                )
                for col_name, col_type in additions:
                    if col_name not in existing_post_cols:
                        connection.execute(
                            f"ALTER TABLE instagram_posts ADD COLUMN {col_name} {col_type}"
                        )

        # Required indexes
        connection.executescript("""
        CREATE INDEX IF NOT EXISTS idx_ig_profiles_username
            ON instagram_profiles(username);

        CREATE INDEX IF NOT EXISTS idx_ig_posts_profile_id
            ON instagram_posts(profile_id);

        CREATE INDEX IF NOT EXISTS idx_ig_posts_post_date
            ON instagram_posts(post_date);

        CREATE INDEX IF NOT EXISTS idx_ig_posts_shortcode
            ON instagram_posts(shortcode);

        CREATE INDEX IF NOT EXISTS idx_ig_posts_batch_id
            ON instagram_posts(batch_id);

        CREATE INDEX IF NOT EXISTS idx_ig_batches_profile
            ON instagram_import_batches(profile_id, imported_at);

        CREATE INDEX IF NOT EXISTS idx_ig_prof_snaps_profile_date
            ON instagram_profile_snapshots(profile_id, snapshot_date);
        """)

        if seed_examples:
            count = connection.execute(
                "SELECT COUNT(*) FROM instagram_profiles"
            ).fetchone()[0]
            if count == 0:
                now = _utc_now()
                for item in DEFAULT_EXAMPLE_PROFILES:
                    connection.execute("""
                        INSERT OR IGNORE INTO instagram_profiles (
                            username, display_name, profile_url, profile_category,
                            timezone, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, 'Asia/Kolkata', ?, ?)
                    """, (
                        item["username"],
                        item["display_name"],
                        item["profile_url"],
                        item["profile_category"],
                        now,
                        now,
                    ))

        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        logger.exception("Failed to initialize universal Instagram schema.")
        raise
    finally:
        connection.close()


# =====================================================
# PROFILE MANAGEMENT
# =====================================================

def list_profiles(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """List all Instagram profiles with post and batch counts."""
    connection = get_connection(db_path)
    try:
        rows = connection.execute("""
            SELECT
                p.*,
                (SELECT COUNT(*) FROM instagram_posts ip WHERE ip.profile_id = p.id) AS stored_posts,
                (SELECT COUNT(*) FROM instagram_import_batches b WHERE b.profile_id = p.id) AS import_batches
            FROM instagram_profiles p
            ORDER BY p.username ASC
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        connection.close()


def get_profile(profile_id: int, db_path: Path | str | None = None) -> dict[str, Any] | None:
    connection = get_connection(db_path)
    try:
        row = connection.execute(
            "SELECT * FROM instagram_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def get_profile_by_username(username: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    clean = _normalize_username(username)
    if not clean:
        return None
    connection = get_connection(db_path)
    try:
        row = connection.execute(
            "SELECT * FROM instagram_profiles WHERE LOWER(username) = ?",
            (clean,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def create_profile(
    username: str,
    display_name: str | None = None,
    profile_url: str | None = None,
    profile_category: str | None = None,
    bio: str | None = None,
    followers: int | None = None,
    following: int | None = None,
    posts_count: int | None = None,
    timezone_name: str = "Asia/Kolkata",
    notes: str | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Create a new Instagram profile. Raises ValueError if username is blank or duplicate."""
    clean_user = _normalize_username(username)
    if not clean_user:
        raise ValueError("Instagram username cannot be empty.")
    if followers is not None and followers < 0:
        raise ValueError("Followers cannot be negative.")
    if following is not None and following < 0:
        raise ValueError("Following cannot be negative.")
    if posts_count is not None and posts_count < 0:
        raise ValueError("Posts count cannot be negative.")

    url = (profile_url or "").strip() or f"https://www.instagram.com/{clean_user}/"
    now = _utc_now()
    followers_ts = now if followers is not None else None

    connection = get_connection(db_path)
    try:
        cursor = connection.execute("""
            INSERT INTO instagram_profiles (
                username, display_name, profile_url, profile_category, bio,
                followers, following, posts_count, followers_updated_at,
                timezone, notes, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            clean_user,
            (display_name or "").strip() or f"@{clean_user}",
            url,
            (profile_category or "").strip() or None,
            (bio or "").strip() or None,
            followers,
            following,
            posts_count,
            followers_ts,
            timezone_name or "Asia/Kolkata",
            (notes or "").strip() or None,
            now,
            now,
        ))
        connection.commit()
        return int(cursor.lastrowid)
    except sqlite3.IntegrityError as err:
        connection.rollback()
        raise ValueError(f"Profile '@{clean_user}' already exists.") from err
    finally:
        connection.close()


def update_profile(
    profile_id: int,
    username: str | None = None,
    display_name: str | None = None,
    profile_url: str | None = None,
    profile_category: str | None = None,
    bio: str | None = None,
    followers: int | None = None,
    following: int | None = None,
    posts_count: int | None = None,
    timezone_name: str | None = None,
    notes: str | None = None,
    db_path: Path | str | None = None,
) -> None:
    """Update profile metadata cleanly (nullable counts preserved when explicitly None)."""
    existing = get_profile(profile_id, db_path=db_path)
    if not existing:
        raise ValueError(f"Profile ID {profile_id} not found.")

    clean_user = _normalize_username(username) if username is not None else existing["username"]
    if not clean_user:
        raise ValueError("Instagram username cannot be empty.")
    if followers is not None and followers < 0:
        raise ValueError("Followers cannot be negative.")
    if following is not None and following < 0:
        raise ValueError("Following cannot be negative.")
    if posts_count is not None and posts_count < 0:
        raise ValueError("Posts count cannot be negative.")

    now = _utc_now()
    followers_ts = existing.get("followers_updated_at")
    if followers != existing.get("followers") and followers is not None:
        followers_ts = now

    connection = get_connection(db_path)
    try:
        connection.execute("""
            UPDATE instagram_profiles
            SET username = ?,
                display_name = ?,
                profile_url = ?,
                profile_category = ?,
                bio = ?,
                followers = ?,
                following = ?,
                posts_count = ?,
                followers_updated_at = ?,
                timezone = ?,
                notes = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            clean_user,
            display_name if display_name is not None else existing.get("display_name"),
            profile_url if profile_url is not None else existing.get("profile_url"),
            profile_category if profile_category is not None else existing.get("profile_category"),
            bio if bio is not None else existing.get("bio"),
            followers,
            following,
            posts_count,
            followers_ts,
            timezone_name or existing.get("timezone") or "Asia/Kolkata",
            notes if notes is not None else existing.get("notes"),
            now,
            profile_id,
        ))
        connection.commit()
    except sqlite3.IntegrityError as err:
        connection.rollback()
        raise ValueError(f"Another profile already uses username '@{clean_user}'.") from err
    finally:
        connection.close()


def delete_profile(profile_id: int, db_path: Path | str | None = None) -> None:
    """Delete a profile and its associated imported datasets (cascades via FK)."""
    connection = get_connection(db_path)
    try:
        connection.execute("DELETE FROM instagram_profiles WHERE id = ?", (profile_id,))
        connection.commit()
    finally:
        connection.close()


# =====================================================
# PROFILE SNAPSHOTS
# =====================================================

def record_profile_snapshot(
    profile_id: int,
    snapshot_date: str,
    followers: int | None = None,
    following: int | None = None,
    posts_count: int | None = None,
    data_source: str = "manual_public_observation",
    notes: str = "",
    db_path: Path | str | None = None,
) -> int:
    """Upsert a timestamped follower/profile snapshot for a profile."""
    if followers is not None and followers < 0:
        raise ValueError("Followers cannot be negative.")
    now = _utc_now()
    connection = get_connection(db_path)
    try:
        cursor = connection.execute("""
            INSERT INTO instagram_profile_snapshots (
                profile_id, snapshot_date, followers, following, posts_count,
                data_source, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id, snapshot_date, data_source)
            DO UPDATE SET
                followers = COALESCE(excluded.followers, instagram_profile_snapshots.followers),
                following = COALESCE(excluded.following, instagram_profile_snapshots.following),
                posts_count = COALESCE(excluded.posts_count, instagram_profile_snapshots.posts_count),
                notes = excluded.notes
        """, (profile_id, snapshot_date, followers, following, posts_count, data_source, notes, now))

        # Keep profile's latest cached followers in sync if provided
        if followers is not None:
            connection.execute("""
                UPDATE instagram_profiles
                SET followers = ?, followers_updated_at = ?, updated_at = ?
                WHERE id = ?
            """, (followers, snapshot_date, now, profile_id))

        connection.commit()
        return int(cursor.lastrowid)
    finally:
        connection.close()


def list_profile_snapshots(profile_id: int, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    connection = get_connection(db_path)
    try:
        rows = connection.execute("""
            SELECT * FROM instagram_profile_snapshots
            WHERE profile_id = ?
            ORDER BY snapshot_date DESC, id DESC
        """, (profile_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        connection.close()


# =====================================================
# IMPORT BATCHES & MERGE-SAFE POST PERSISTENCE
# =====================================================

def _find_matching_existing_post(
    connection: sqlite3.Connection,
    profile_id: int,
    record: dict[str, Any],
) -> sqlite3.Row | None:
    """Find an existing post for ``profile_id`` using strict dedup priority:
    1. Shortcode
    2. Canonical Post URL
    3. Unique Instagram post_id
    """
    shortcode = (record.get("shortcode") or "").strip()
    post_url = (record.get("post_url") or "").strip()
    post_id = (record.get("post_id") or "").strip()

    if shortcode:
        row = connection.execute(
            "SELECT * FROM instagram_posts WHERE profile_id = ? AND shortcode = ? LIMIT 1",
            (profile_id, shortcode),
        ).fetchone()
        if row:
            return row

    if post_url:
        row = connection.execute(
            "SELECT * FROM instagram_posts WHERE profile_id = ? AND post_url = ? LIMIT 1",
            (profile_id, post_url),
        ).fetchone()
        if row:
            return row

    if post_id:
        row = connection.execute(
            "SELECT * FROM instagram_posts WHERE profile_id = ? AND post_id = ? LIMIT 1",
            (profile_id, post_id),
        ).fetchone()
        if row:
            return row

    return None


def _row_to_post_dict(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["hashtags"] = _safe_json_loads(item.get("hashtags"), [])
    return item


def upsert_imported_posts(
    profile_id: int,
    consolidated_posts: list[dict[str, Any]],
    import_stats: dict[str, Any],
    batch_label: str | None = None,
    filenames: list[str] | None = None,
    column_mapping: dict[str, Any] | None = None,
    data_source: str = "csv_import",
    db_path: Path | str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Atomically save an import batch and merge posts into ``profile_id``.

    Uses strict priority (shortcode -> canonical post URL -> post_id), never
    overwrites valid values with ``None``, and logs every non-null conflict.
    """
    from collectors.universal_ig_importer import merge_post_records

    connection = get_connection(db_path)
    now = _utc_now()
    db_inserted = 0
    db_merged = 0
    db_unchanged = 0
    db_conflicts: list[dict[str, Any]] = list(import_stats.get("conflicts") or [])

    try:
        connection.execute("BEGIN IMMEDIATE")

        profile = connection.execute(
            "SELECT id, username FROM instagram_profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()
        if not profile:
            raise ValueError(f"Instagram profile ID {profile_id} not found.")

        batch_cursor = connection.execute("""
            INSERT INTO instagram_import_batches (
                profile_id, batch_label, filenames_json,
                raw_rows, unique_posts, duplicate_rows,
                merged_records, conflicting_records, invalid_records,
                conflicts_json, invalid_json, column_mapping_json,
                data_source, imported_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            profile_id,
            batch_label or f"Import {now[:19].replace('T', ' ')}",
            json.dumps(filenames or [], ensure_ascii=False),
            int(import_stats.get("raw_rows", 0)),
            int(import_stats.get("unique_posts", len(consolidated_posts))),
            int(import_stats.get("duplicate_rows", 0)),
            int(import_stats.get("merged_records", 0)),
            int(import_stats.get("conflicting_records", 0)),
            int(import_stats.get("invalid_records", 0)),
            json.dumps(db_conflicts, ensure_ascii=False),
            json.dumps(import_stats.get("invalid_details") or [], ensure_ascii=False),
            json.dumps(column_mapping or {}, ensure_ascii=False),
            data_source,
            now,
        ))
        batch_id = int(batch_cursor.lastrowid)

        for incoming in consolidated_posts:
            # Always scope username to record or profile fallback without mixing profiles
            record = dict(incoming)
            record["profile_id"] = profile_id
            if not record.get("username"):
                record["username"] = profile["username"]

            existing_row = _find_matching_existing_post(connection, profile_id, record)

            if existing_row is None:
                connection.execute("""
                    INSERT INTO instagram_posts (
                        post_id, profile_id, shortcode, post_url, username,
                        post_date, post_type, caption, hashtags,
                        likes, comments, views, shares, saves,
                        engagement_total, engagement_rate, display_url,
                        collection_date, source_file, data_source, source,
                        batch_id, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    record.get("post_id"),
                    profile_id,
                    record.get("shortcode"),
                    record.get("post_url"),
                    record.get("username"),
                    record.get("post_date"),
                    record.get("post_type") or "Unknown",
                    record.get("caption"),
                    json.dumps(record.get("hashtags") or [], ensure_ascii=False),
                    record.get("likes"),
                    record.get("comments"),
                    record.get("views"),
                    record.get("shares"),
                    record.get("saves"),
                    record.get("engagement_total"),
                    record.get("engagement_rate"),
                    record.get("display_url"),
                    record.get("collection_date"),
                    record.get("source_file"),
                    record.get("data_source") or data_source,
                    record.get("data_source") or data_source,
                    batch_id,
                    now,
                    now,
                ))
                db_inserted += 1
            else:
                existing_dict = _row_to_post_dict(existing_row)
                merged, conflicts, changed = merge_post_records(existing_dict, record)
                if conflicts:
                    db_conflicts.extend(conflicts)
                if changed:
                    connection.execute("""
                        UPDATE instagram_posts
                        SET post_id = ?, shortcode = ?, post_url = ?, username = ?,
                            post_date = ?, post_type = ?, caption = ?, hashtags = ?,
                            likes = ?, comments = ?, views = ?, shares = ?, saves = ?,
                            engagement_total = ?, engagement_rate = ?, display_url = ?,
                            collection_date = ?, source_file = ?, data_source = ?,
                            updated_at = ?
                        WHERE id = ?
                    """, (
                        merged.get("post_id"),
                        merged.get("shortcode"),
                        merged.get("post_url"),
                        merged.get("username"),
                        merged.get("post_date"),
                        merged.get("post_type") or "Unknown",
                        merged.get("caption"),
                        json.dumps(merged.get("hashtags") or [], ensure_ascii=False),
                        merged.get("likes"),
                        merged.get("comments"),
                        merged.get("views"),
                        merged.get("shares"),
                        merged.get("saves"),
                        merged.get("engagement_total"),
                        merged.get("engagement_rate"),
                        merged.get("display_url"),
                        merged.get("collection_date"),
                        merged.get("source_file"),
                        merged.get("data_source") or data_source,
                        now,
                        existing_row["id"],
                    ))
                    db_merged += 1
                else:
                    db_unchanged += 1

        # Persist combined conflict summary onto the batch record
        total_merged = int(import_stats.get("merged_records", 0)) + db_merged
        total_conflicts = len(db_conflicts)
        connection.execute("""
            UPDATE instagram_import_batches
            SET merged_records = ?, conflicting_records = ?, conflicts_json = ?
            WHERE id = ?
        """, (total_merged, total_conflicts, json.dumps(db_conflicts, ensure_ascii=False), batch_id))

        connection.commit()

        return batch_id, {
            **import_stats,
            "batch_id": batch_id,
            "db_inserted": db_inserted,
            "db_merged": db_merged,
            "db_unchanged": db_unchanged,
            "merged_records": total_merged,
            "conflicting_records": total_conflicts,
            "conflicts": db_conflicts,
        }
    except Exception:
        connection.rollback()
        logger.exception("Transaction rolled back while importing Instagram posts.")
        raise
    finally:
        connection.close()


def list_profile_posts(
    profile_id: int | None = None,
    profile_ids: list[int] | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Fetch standardized Instagram posts scoped strictly by profile_id."""
    connection = get_connection(db_path)
    try:
        query = """
            SELECT ip.*, p.username AS profile_username, p.display_name AS profile_display_name
            FROM instagram_posts ip
            JOIN instagram_profiles p ON p.id = ip.profile_id
        """
        params: list[Any] = []
        if profile_id is not None:
            query += " WHERE ip.profile_id = ?"
            params.append(profile_id)
        elif profile_ids:
            placeholders = ",".join("?" for _ in profile_ids)
            query += f" WHERE ip.profile_id IN ({placeholders})"
            params.extend(profile_ids)
        query += " ORDER BY ip.post_date DESC, ip.id DESC"
        rows = connection.execute(query, tuple(params)).fetchall()
        return [_row_to_post_dict(r) for r in rows]
    finally:
        connection.close()


def list_import_batches(
    profile_id: int | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    connection = get_connection(db_path)
    try:
        query = """
            SELECT b.*, p.username AS profile_username
            FROM instagram_import_batches b
            JOIN instagram_profiles p ON p.id = b.profile_id
        """
        params: tuple[Any, ...] = ()
        if profile_id is not None:
            query += " WHERE b.profile_id = ?"
            params = (profile_id,)
        query += " ORDER BY b.id DESC"
        rows = connection.execute(query, params).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["filenames"] = _safe_json_loads(item.get("filenames_json"), [])
            item["conflicts"] = _safe_json_loads(item.get("conflicts_json"), [])
            item["invalid_details"] = _safe_json_loads(item.get("invalid_json"), [])
            item["column_mapping"] = _safe_json_loads(item.get("column_mapping_json"), {})
            out.append(item)
        return out
    finally:
        connection.close()


def delete_import_batch(batch_id: int, db_path: Path | str | None = None) -> int:
    """Delete an import batch and posts created solely by that batch."""
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        cur = connection.execute("DELETE FROM instagram_posts WHERE batch_id = ?", (batch_id,))
        deleted_posts = cur.rowcount
        connection.execute("DELETE FROM instagram_import_batches WHERE id = ?", (batch_id,))
        connection.commit()
        return int(deleted_posts)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def save_analysis_run(
    analysis_type: str,
    summary: dict[str, Any],
    profile_id: int | None = None,
    parameters: dict[str, Any] | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Persist an analysis run summary for auditability."""
    connection = get_connection(db_path)
    try:
        cur = connection.execute("""
            INSERT INTO instagram_analysis_runs (
                profile_id, analysis_type, parameters_json, summary_json, created_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            profile_id,
            analysis_type,
            json.dumps(parameters or {}, ensure_ascii=False, default=str),
            json.dumps(summary, ensure_ascii=False, default=str),
            _utc_now(),
        ))
        connection.commit()
        return int(cur.lastrowid)
    finally:
        connection.close()
