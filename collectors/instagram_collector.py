# collectors/instagram_collector.py
"""Compliant, modular Instagram analytics collector.

Uses ONLY permitted data sources:
1. Official Meta Instagram Graph API (requires authorized Business/Creator account
   credentials provided via environment variables).
2. Manual public-profile observations recorded by authorized dashboard users.
3. Permitted manual CSV snapshot and post imports.

Unauthorized scraping, authentication bypasses, private data collection, and
anti-bot circumvention are intentionally NOT implemented.
"""

from __future__ import annotations

import io
import logging
import math
import os
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import requests

from config import REQUEST_TIMEOUT

logger = logging.getLogger(__name__)

META_GRAPH_BASE_URL = "https://graph.facebook.com/v20.0"

SOURCE_LABELS: dict[str, str] = {
    "manual_public_observation": "Manual Public Observation",
    "manual_csv": "CSV Import",
    "meta_graph_api": "Official Meta Graph API",
}

ALLOWED_POST_TYPES = ("Image", "Reel", "Carousel", "Other")

EXPECTED_CSV_COLUMNS = [
    "snapshot_date",
    "username",
    "followers",
    "following",
    "posts_count",
    "profile_category",
    "bio",
    "profile_url",
    "avg_likes",
    "avg_comments",
    "posts_last_30_days",
    "notes",
]

EXPECTED_POST_CSV_COLUMNS = [
    "post_url",
    "post_date",
    "post_type",
    "likes",
    "comments",
    "caption",
]


def format_source_label(source: str | None) -> str:
    """Return a readable source label for UI displays and reports."""
    if not source:
        return "Unknown Source"
    return SOURCE_LABELS.get(source, source.replace("_", " ").title())


def get_meta_api_status() -> dict[str, Any]:
    """Check whether official Meta Instagram Graph API credentials are configured."""
    token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
    configured = bool(token)
    return {
        "configured": configured,
        "provider": "Meta Instagram Graph API (Official)",
        "message": (
            "Meta API access token detected in environment."
            if configured
            else "INSTAGRAM_ACCESS_TOKEN not configured. Use manual public observations, CSV import, or configure official Meta API credentials."
        ),
    }


def fetch_meta_graph_profile(
    ig_user_id: str,
    access_token: str | None = None,
) -> dict[str, Any]:
    """Fetch authorized Instagram Business/Creator profile metrics via Meta Graph API."""
    token = (access_token or os.getenv("INSTAGRAM_ACCESS_TOKEN", "")).strip()
    if not token:
        raise ValueError(
            "Missing INSTAGRAM_ACCESS_TOKEN. Configure an official Meta Graph API token."
        )
    if not ig_user_id or not ig_user_id.strip():
        raise ValueError("Missing Instagram Business/Creator account ID (ig_user_id).")

    url = f"{META_GRAPH_BASE_URL}/{ig_user_id.strip()}"
    params = {
        "fields": "username,followers_count,follows_count,media_count",
        "access_token": token,
    }
    response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    payload = response.json()

    username = payload.get("username")
    return {
        "snapshot_date": datetime.now(timezone.utc).date().isoformat(),
        "source": "meta_graph_api",
        "username": username,
        "followers": payload.get("followers_count"),
        "following": payload.get("follows_count"),
        "posts_count": payload.get("media_count"),
        "profile_category": None,
        "bio": None,
        "profile_url": f"https://www.instagram.com/{username}/" if username else None,
        "avg_likes": None,
        "avg_comments": None,
        "engagement_rate": None,
        "posts_last_30_days": None,
        "notes": "Fetched via official Meta Instagram Graph API.",
    }


def compute_engagement_rate(
    avg_likes: float | None,
    avg_comments: float | None,
    followers: int | None,
) -> float | None:
    """Compute estimated public-interaction engagement rate (%) per post.

    Formula: ``((avg_likes + avg_comments) / followers) * 100``.
    Note: This is an estimated public-interaction metric, NOT official reach-based engagement.
    """
    if not followers or followers <= 0:
        return None
    if avg_likes is None and avg_comments is None:
        return None
    interactions = float(avg_likes or 0) + float(avg_comments or 0)
    return round((interactions / float(followers)) * 100.0, 2)


def compute_follower_growth(
    snapshots: list[dict[str, Any]],
) -> dict[str, int | float | None]:
    """Compute follower growth and percentage change between latest two snapshots with follower counts."""
    valid = [
        s for s in snapshots
        if s.get("followers") is not None and s.get("snapshot_date")
    ]
    if len(valid) < 2:
        return {
            "latest_followers": valid[0]["followers"] if valid else None,
            "previous_followers": None,
            "follower_growth": None,
            "follower_growth_pct": None,
        }

    ordered = sorted(
        valid,
        key=lambda item: (str(item.get("snapshot_date")), int(item.get("id") or 0)),
        reverse=True,
    )
    latest = int(ordered[0]["followers"])
    previous = int(ordered[1]["followers"])
    growth = latest - previous
    growth_pct = round((growth / previous) * 100.0, 2) if previous > 0 else None

    return {
        "latest_followers": latest,
        "previous_followers": previous,
        "follower_growth": growth,
        "follower_growth_pct": growth_pct,
    }


def summarize_instagram_brand(
    brand_name: str,
    snapshots: list[dict[str, Any]],
    posts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Summarize stored Instagram metrics for a brand while preserving source attribution."""
    brand_snaps = [s for s in snapshots if s.get("brand") == brand_name]
    brand_posts = [p for p in (posts or []) if p.get("brand") == brand_name]

    if not brand_snaps and not brand_posts:
        return {
            "brand": brand_name,
            "has_data": False,
            "source_label": "Unavailable",
            "snapshot_date": None,
            "followers": None,
            "following": None,
            "posts_count": None,
            "follower_growth": None,
            "follower_growth_pct": None,
            "avg_likes": None,
            "avg_comments": None,
            "estimated_engagement_rate": None,
            "tracked_posts": 0,
        }

    ordered_snaps = sorted(
        brand_snaps,
        key=lambda s: (str(s.get("snapshot_date") or ""), int(s.get("id") or 0)),
        reverse=True,
    )
    latest = ordered_snaps[0] if ordered_snaps else {}
    growth_info = compute_follower_growth(ordered_snaps)

    likes_vals = [float(p["likes"]) for p in brand_posts if p.get("likes") is not None]
    comments_vals = [float(p["comments"]) for p in brand_posts if p.get("comments") is not None]

    avg_likes = (
        round(sum(likes_vals) / len(likes_vals), 1)
        if likes_vals
        else latest.get("avg_likes")
    )
    avg_comments = (
        round(sum(comments_vals) / len(comments_vals), 1)
        if comments_vals
        else latest.get("avg_comments")
    )

    followers = latest.get("followers")
    engagement = compute_engagement_rate(avg_likes, avg_comments, followers)
    if engagement is None:
        engagement = latest.get("engagement_rate")

    return {
        "brand": brand_name,
        "has_data": True,
        "source": latest.get("source"),
        "source_label": format_source_label(latest.get("source")) if latest else "Post Observations Only",
        "snapshot_date": latest.get("snapshot_date"),
        "username": latest.get("username"),
        "followers": followers,
        "following": latest.get("following"),
        "posts_count": latest.get("posts_count"),
        "profile_category": latest.get("profile_category"),
        "follower_growth": growth_info["follower_growth"],
        "follower_growth_pct": growth_info["follower_growth_pct"],
        "avg_likes": avg_likes,
        "avg_comments": avg_comments,
        "estimated_engagement_rate": engagement,
        "tracked_posts": len(brand_posts),
    }


def validate_snapshot_date(raw_date: Any, field_name: str = "snapshot_date") -> str:
    """Validate and normalize a date string strictly to ``YYYY-MM-DD``."""
    text = str(raw_date or "").strip()
    if not text or text.lower() == "nan":
        raise ValueError(f"Missing required {field_name} (expected YYYY-MM-DD).")
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError(
            f"Invalid {field_name} '{text}'. Expected strict YYYY-MM-DD format."
        ) from error
    return parsed.date().isoformat()


def validate_non_negative_int(value: Any, field_name: str) -> int | None:
    """Parse an optional non-negative integer field, rejecting negatives and non-numbers."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    try:
        parsed = float(text)
    except ValueError as error:
        raise ValueError(f"Invalid integer for '{field_name}': {text!r}.") from error
    if not math.isfinite(parsed):
        raise ValueError(f"'{field_name}' must be a finite number.")
    if parsed < 0:
        raise ValueError(f"'{field_name}' cannot be negative (got {parsed}).")
    if not parsed.is_integer():
        raise ValueError(f"'{field_name}' must be a whole number (got {text!r}).")
    return int(parsed)


def validate_non_negative_float(value: Any, field_name: str) -> float | None:
    """Parse an optional non-negative float field, rejecting negatives and non-numbers."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return None
    try:
        parsed = float(text)
    except ValueError as error:
        raise ValueError(f"Invalid number for '{field_name}': {text!r}.") from error
    if not math.isfinite(parsed):
        raise ValueError(f"'{field_name}' must be a finite number.")
    if parsed < 0:
        raise ValueError(f"'{field_name}' cannot be negative (got {parsed}).")
    return round(parsed, 2)


def validate_http_url(raw_url: Any, field_name: str = "url", required: bool = False) -> str | None:
    """Validate an HTTP(S) URL string."""
    text = str(raw_url or "").strip()
    if not text or text.lower() == "nan":
        if required:
            raise ValueError(f"Missing required {field_name}.")
        return None
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid {field_name} '{text}'. Must start with http:// or https://.")
    return text


def build_manual_snapshot(
    brand_name: str,
    snapshot_date: str,
    followers: int | None = None,
    following: int | None = None,
    posts_count: int | None = None,
    username: str = "",
    profile_category: str = "",
    bio: str = "",
    profile_url: str = "",
    avg_likes: float | None = None,
    avg_comments: float | None = None,
    posts_last_30_days: int | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """Validate and construct a manual public-profile Instagram observation record."""
    clean_date = validate_snapshot_date(snapshot_date)
    clean_followers = validate_non_negative_int(followers, "followers")
    clean_following = validate_non_negative_int(following, "following")
    clean_posts = validate_non_negative_int(posts_count, "posts_count")
    clean_avg_likes = validate_non_negative_float(avg_likes, "avg_likes")
    clean_avg_comments = validate_non_negative_float(avg_comments, "avg_comments")
    clean_posts_30d = validate_non_negative_int(posts_last_30_days, "posts_last_30_days")
    clean_url = validate_http_url(profile_url, "profile_url", required=False)

    return {
        "brand": brand_name,
        "snapshot_date": clean_date,
        "source": "manual_public_observation",
        "username": username.strip().lstrip("@") or None,
        "followers": clean_followers,
        "following": clean_following,
        "posts_count": clean_posts,
        "profile_category": profile_category.strip() or None,
        "bio": bio.strip() or None,
        "profile_url": clean_url,
        "avg_likes": clean_avg_likes,
        "avg_comments": clean_avg_comments,
        "engagement_rate": compute_engagement_rate(
            clean_avg_likes, clean_avg_comments, clean_followers
        ),
        "posts_last_30_days": clean_posts_30d,
        "notes": notes.strip(),
    }


def build_manual_post(
    brand_name: str,
    post_url: str,
    post_date: str | None = None,
    post_type: str = "Image",
    likes: int | None = None,
    comments: int | None = None,
    caption: str = "",
    source: str = "manual_public_observation",
) -> dict[str, Any]:
    """Validate and construct a manual or CSV-imported Instagram post record."""
    clean_url = validate_http_url(post_url, "post_url", required=True)
    clean_date = (
        validate_snapshot_date(post_date, "post_date")
        if post_date and str(post_date).strip() and str(post_date).strip().lower() != "nan"
        else None
    )
    normalized_type = str(post_type or "Other").strip().title()
    if normalized_type not in ALLOWED_POST_TYPES:
        normalized_type = "Other"

    return {
        "brand": brand_name,
        "post_url": clean_url,
        "post_date": clean_date,
        "post_type": normalized_type,
        "likes": validate_non_negative_int(likes, "likes"),
        "comments": validate_non_negative_int(comments, "comments"),
        "caption": str(caption or "").strip(),
        "source": source,
    }


def parse_instagram_csv_with_report(
    csv_content: bytes | str,
    brand_name: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse and strictly validate a profile snapshot CSV, reporting duplicates and skipped rows."""
    raw_text = (
        csv_content.decode("utf-8-sig")
        if isinstance(csv_content, bytes)
        else csv_content
    )
    if not raw_text.strip():
        raise ValueError("Uploaded CSV file is empty.")

    df = pd.read_csv(io.StringIO(raw_text))
    df.columns = [str(col).strip().lower() for col in df.columns]

    if "snapshot_date" not in df.columns:
        raise ValueError(
            "CSV must include a 'snapshot_date' column (YYYY-MM-DD). "
            f"Optional columns: {', '.join(EXPECTED_CSV_COLUMNS[1:])}."
        )

    by_date: dict[str, dict[str, Any]] = {}
    duplicates_replaced = 0
    blank_rows_skipped = 0

    for row_num, (_, row) in enumerate(df.iterrows(), start=2):
        raw_date = row.get("snapshot_date")
        if raw_date is None or (isinstance(raw_date, float) and pd.isna(raw_date)) or not str(raw_date).strip():
            blank_rows_skipped += 1
            continue

        try:
            snap_date = validate_snapshot_date(raw_date)
            followers = validate_non_negative_int(row.get("followers"), "followers")
            following = validate_non_negative_int(row.get("following"), "following")
            posts_count = validate_non_negative_int(row.get("posts_count"), "posts_count")
            avg_likes = validate_non_negative_float(row.get("avg_likes"), "avg_likes")
            avg_comments = validate_non_negative_float(row.get("avg_comments"), "avg_comments")
            posts_30d = validate_non_negative_int(row.get("posts_last_30_days"), "posts_last_30_days")
            profile_url = validate_http_url(row.get("profile_url"), "profile_url", required=False)
        except ValueError as err:
            raise ValueError(f"Row {row_num}: {err}") from err

        def _clean_text(val: Any) -> str:
            if val is None or (isinstance(val, float) and pd.isna(val)):
                return ""
            txt = str(val).strip()
            return "" if txt.lower() == "nan" else txt

        username = _clean_text(row.get("username")).lstrip("@") or None
        category = _clean_text(row.get("profile_category")) or None
        bio = _clean_text(row.get("bio")) or None
        notes = _clean_text(row.get("notes"))

        record = {
            "brand": brand_name,
            "snapshot_date": snap_date,
            "source": "manual_csv",
            "username": username,
            "followers": followers,
            "following": following,
            "posts_count": posts_count,
            "profile_category": category,
            "bio": bio,
            "profile_url": profile_url,
            "avg_likes": avg_likes,
            "avg_comments": avg_comments,
            "engagement_rate": compute_engagement_rate(avg_likes, avg_comments, followers),
            "posts_last_30_days": posts_30d,
            "notes": notes,
        }

        if snap_date in by_date:
            duplicates_replaced += 1
        by_date[snap_date] = record

    snapshots = list(by_date.values())
    if not snapshots:
        raise ValueError("CSV file did not contain any valid snapshot rows.")

    return snapshots, {
        "rows_imported": len(snapshots),
        "duplicates_replaced": duplicates_replaced,
        "blank_rows_skipped": blank_rows_skipped,
    }


def parse_instagram_csv(
    csv_content: bytes | str,
    brand_name: str,
) -> list[dict[str, Any]]:
    """Backward-compatible wrapper returning only validated snapshot records."""
    snapshots, _ = parse_instagram_csv_with_report(csv_content, brand_name)
    return snapshots


def parse_instagram_posts_csv(
    csv_content: bytes | str,
    brand_name: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse and validate a post-level observation CSV."""
    raw_text = (
        csv_content.decode("utf-8-sig")
        if isinstance(csv_content, bytes)
        else csv_content
    )
    if not raw_text.strip():
        raise ValueError("Uploaded posts CSV file is empty.")

    df = pd.read_csv(io.StringIO(raw_text))
    df.columns = [str(col).strip().lower() for col in df.columns]

    if "post_url" not in df.columns:
        raise ValueError(
            "Posts CSV must include a 'post_url' column. "
            f"Optional columns: {', '.join(EXPECTED_POST_CSV_COLUMNS[1:])}."
        )

    by_url: dict[str, dict[str, Any]] = {}
    duplicates_replaced = 0

    for row_num, (_, row) in enumerate(df.iterrows(), start=2):
        try:
            post = build_manual_post(
                brand_name=brand_name,
                post_url=row.get("post_url"),
                post_date=None if pd.isna(row.get("post_date")) else str(row.get("post_date")),
                post_type="Other" if pd.isna(row.get("post_type")) else str(row.get("post_type")),
                likes=row.get("likes"),
                comments=row.get("comments"),
                caption="" if pd.isna(row.get("caption")) else str(row.get("caption")),
                source="manual_csv",
            )
        except ValueError as err:
            raise ValueError(f"Row {row_num}: {err}") from err

        if post["post_url"] in by_url:
            duplicates_replaced += 1
        by_url[post["post_url"]] = post

    posts = list(by_url.values())
    if not posts:
        raise ValueError("Posts CSV did not contain any valid rows.")

    return posts, {
        "rows_imported": len(posts),
        "duplicates_replaced": duplicates_replaced,
    }


def get_csv_template() -> bytes:
    """Return a header-only CSV template for manual Instagram profile snapshots."""
    return (",".join(EXPECTED_CSV_COLUMNS) + "\n").encode("utf-8")


def get_posts_csv_template() -> bytes:
    """Return a header-only CSV template for manual Instagram post observations."""
    return (",".join(EXPECTED_POST_CSV_COLUMNS) + "\n").encode("utf-8")

