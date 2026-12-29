# collectors/instagram_collector.py
"""Compliant, modular Instagram analytics collector.

Uses ONLY permitted data sources:
1. Official Meta Instagram Graph API (requires authorized Business/Creator account
   credentials provided via environment variables).
2. Manual CSV snapshot imports supplied by the user.

Unauthorized scraping, authentication bypasses, private data collection, and
anti-bot circumvention are intentionally NOT implemented.
"""

from __future__ import annotations

import io
import logging
import os
from datetime import datetime, timezone
from typing import Any

import pandas as pd
import requests

from config import REQUEST_TIMEOUT

logger = logging.getLogger(__name__)

META_GRAPH_BASE_URL = "https://graph.facebook.com/v20.0"

EXPECTED_CSV_COLUMNS = [
    "snapshot_date",
    "followers",
    "following",
    "posts_count",
    "avg_likes",
    "avg_comments",
    "posts_last_30_days",
    "notes",
]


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
            else "INSTAGRAM_ACCESS_TOKEN not configured. Use manual CSV import or configure official Meta API credentials."
        ),
    }


def fetch_meta_graph_profile(
    ig_user_id: str,
    access_token: str | None = None,
) -> dict[str, Any]:
    """Fetch authorized Instagram Business/Creator profile metrics via Meta Graph API.

    Raises:
        ValueError: If credentials or account ID are missing.
        requests.RequestException: If the Meta Graph API request fails.
    """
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

    return {
        "snapshot_date": datetime.now(timezone.utc).date().isoformat(),
        "source": "meta_graph_api",
        "username": payload.get("username"),
        "followers": payload.get("followers_count"),
        "following": payload.get("follows_count"),
        "posts_count": payload.get("media_count"),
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
    """Compute engagement rate (%) per post when authorized metrics are present."""
    if not followers or followers <= 0:
        return None
    if avg_likes is None and avg_comments is None:
        return None
    interactions = float(avg_likes or 0) + float(avg_comments or 0)
    return round((interactions / float(followers)) * 100.0, 2)


def _to_int_or_none(value: Any) -> int | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def _to_float_or_none(value: Any) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_instagram_csv(
    csv_content: bytes | str,
    brand_name: str,
) -> list[dict[str, Any]]:
    """Parse a permitted manual Instagram snapshot CSV into validated record dicts.

    Required column: ``snapshot_date``. Optional metric columns:
    ``followers``, ``following``, ``posts_count``, ``avg_likes``, ``avg_comments``,
    ``posts_last_30_days``, ``notes``.
    """
    raw_text = csv_content.decode("utf-8-sig") if isinstance(csv_content, bytes) else csv_content
    df = pd.read_csv(io.StringIO(raw_text))
    df.columns = [str(col).strip().lower() for col in df.columns]

    if "snapshot_date" not in df.columns:
        raise ValueError(
            "CSV must include a 'snapshot_date' column (YYYY-MM-DD). "
            f"Optional columns: {', '.join(EXPECTED_CSV_COLUMNS[1:])}."
        )

    snapshots: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        raw_date = str(row.get("snapshot_date", "")).strip()
        if not raw_date or raw_date.lower() == "nan":
            continue

        followers = _to_int_or_none(row.get("followers"))
        following = _to_int_or_none(row.get("following"))
        posts_count = _to_int_or_none(row.get("posts_count"))
        avg_likes = _to_float_or_none(row.get("avg_likes"))
        avg_comments = _to_float_or_none(row.get("avg_comments"))
        posts_30d = _to_int_or_none(row.get("posts_last_30_days"))
        notes_val = row.get("notes")
        notes = "" if notes_val is None or pd.isna(notes_val) else str(notes_val).strip()

        engagement = compute_engagement_rate(avg_likes, avg_comments, followers)

        snapshots.append({
            "brand": brand_name,
            "snapshot_date": raw_date,
            "source": "manual_csv",
            "followers": followers,
            "following": following,
            "posts_count": posts_count,
            "avg_likes": avg_likes,
            "avg_comments": avg_comments,
            "engagement_rate": engagement,
            "posts_last_30_days": posts_30d,
            "notes": notes,
        })

    if not snapshots:
        raise ValueError("CSV file did not contain any valid snapshot rows.")

    return snapshots


def get_csv_template() -> bytes:
    """Return a header-only CSV template for manual Instagram metric imports."""
    return (",".join(EXPECTED_CSV_COLUMNS) + "\n").encode("utf-8")
