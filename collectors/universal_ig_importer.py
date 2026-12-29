# collectors/universal_ig_importer.py
"""Universal multi-CSV Instagram import, column mapping, normalization & deduplication engine.

Strictly handles user-provided CSV exports and authorized datasets.
Does NOT perform unauthorized scraping or bypass authentication/restrictions.

Deduplication priority (never uses filename!):
  1. Instagram Shortcode
  2. Canonical Post URL
  3. Unique Instagram Post ID

Missing values stay ``None`` (NULL) — they are NEVER coerced to ``0``.
"""

from __future__ import annotations

import io
import math
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import pandas as pd

# Standard target fields supported by the universal importer
STANDARD_FIELDS: tuple[str, ...] = (
    "shortcode",
    "post_url",
    "post_id",
    "username",
    "post_date",
    "post_type",
    "caption",
    "likes",
    "comments",
    "views",
    "shares",
    "saves",
    "engagement_rate",
    "display_url",
    "collection_date",
)

# Ordered alias lists (earlier aliases take priority when multiple columns match!)
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "shortcode": ("shortcode", "short_code", "code", "post_code"),
    "post_url": ("url", "post_url", "permalink", "link", "post_link", "instagram_url"),
    "post_id": ("post_id", "id", "media_id", "ig_id", "instagram_id"),
    "username": ("username", "account", "profile_username", "owner_username", "handle"),
    "post_date": (
        "date_created",
        "timestamp",
        "post_date",
        "published_at",
        "created_at",
        "taken_at",
        "date",
    ),
    "post_type": ("post_type", "media_type", "content_type", "type", "format"),
    "caption": ("caption", "description", "text", "post_caption"),
    "likes": ("likes", "like_count", "total_likes", "likes_count", "formatted_likes"),
    "comments": (
        "comments",
        "comment_count",
        "total_comments",
        "comments_count",
        "formatted_comments",
    ),
    "views": (
        "views",
        "views_shown",
        "video_views",
        "play_count",
        "view_count",
        "plays",
        "formatted_views",
    ),
    "shares": ("shares", "share_count", "reshares"),
    "saves": ("saves", "save_count", "saved", "bookmarks"),
    "engagement_rate": ("engagement_rate_pct", "engagement_rate", "er_pct", "er", "eng_rate"),
    "display_url": ("display_url", "thumbnail_url", "thumbnail", "image_url", "media_url"),
    "collection_date": (
        "collection_date",
        "collected_at",
        "scraped_at",
        "exported_at",
        "fetched_at",
    ),
}

_HASHTAG_RE = re.compile(r"#([A-Za-z0-9_]+)")
_SHORTCODE_URL_RE = re.compile(r"/(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,30})")
_COMPACT_NUM_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*([kKmMbB])?\s*$")

_NULL_TOKENS = {"", "nan", "none", "null", "n/a", "na", "--", "-", "unavailable"}


def _normalize_header(header: Any) -> str:
    """Normalize arbitrary CSV header names for resilient alias matching."""
    text = str(header or "").strip().lower()
    text = text.replace("(%)", "pct").replace("%", "pct")
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def auto_detect_column_mapping(columns: list[str]) -> dict[str, str | None]:
    """Automatically map CSV columns to standardized Instagram post fields.

    Prefers raw numeric columns (e.g., ``Likes``, ``Views``) over formatted
    equivalents (e.g., ``Formatted Likes``, ``Formatted Views``) when both exist.
    """
    normalized_to_raw: dict[str, str] = {}
    for col in columns:
        norm = _normalize_header(col)
        if norm and norm not in normalized_to_raw:
            normalized_to_raw[norm] = col

    mapping: dict[str, str | None] = {}
    used_raw: set[str] = set()

    for field in STANDARD_FIELDS:
        matched_raw: str | None = None
        for alias in COLUMN_ALIASES.get(field, ()):
            raw_col = normalized_to_raw.get(alias)
            if raw_col and raw_col not in used_raw:
                matched_raw = raw_col
                break
        if matched_raw:
            used_raw.add(matched_raw)
        mapping[field] = matched_raw

    return mapping


def parse_compact_number(value: Any, allow_float: bool = False) -> int | float | None:
    """Parse numeric or compact count strings (e.g. ``1,234``, ``1.5K``, ``2.3M``).

    Returns ``None`` for blank/missing tokens — NEVER converts missing values to ``0``.
    Raises ``ValueError`` for negative numbers or malformed non-null strings.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"Unexpected boolean value: {value!r}")
    if isinstance(value, (int, float)):
        fval = float(value)
        if not math.isfinite(fval):
            return None
        if fval < 0:
            raise ValueError(f"Negative metric value not allowed: {fval}")
        return round(fval, 4) if allow_float else int(round(fval))

    text = str(value).strip()
    if text.lower() in _NULL_TOKENS:
        return None

    cleaned = text.replace(",", "").replace(" ", "")
    if cleaned.endswith("%"):
        cleaned = cleaned[:-1]

    match = _COMPACT_NUM_RE.match(cleaned)
    if not match:
        raise ValueError(f"Unrecognized numeric value: {text!r}")

    num = float(match.group(1))
    suffix = (match.group(2) or "").lower()
    multiplier = {"": 1.0, "k": 1_000.0, "m": 1_000_000.0, "b": 1_000_000_000.0}[suffix]
    result = num * multiplier
    if result < 0:
        raise ValueError(f"Negative metric value not allowed: {text!r}")
    if allow_float:
        return round(result, 4)
    return int(round(result))


def parse_timestamp_flexible(value: Any) -> tuple[str | None, str | None]:
    """Parse Unix timestamps (s/ms), ISO-8601, or common date strings into UTC ISO-8601.

    Returns ``(iso_utc_string | None, error_reason | None)``.
    """
    if value is None:
        return None, None
    if isinstance(value, float) and math.isnan(value):
        return None, None

    text = str(value).strip()
    if text.lower() in _NULL_TOKENS:
        return None, None

    # Numeric Unix epoch seconds or milliseconds
    try:
        num = float(text)
        if math.isfinite(num) and num > 0:
            if num > 1e11:  # milliseconds
                num /= 1000.0
            dt = datetime.fromtimestamp(num, tz=timezone.utc)
            if 2010 <= dt.year <= 2100:
                return dt.isoformat(), None
    except ValueError:
        pass

    # Strict ISO / pandas parsing
    parsed = pd.to_datetime(text, errors="coerce", utc=True)
    if pd.isna(parsed):
        return None, f"Invalid timestamp: {text!r}"
    if not (2010 <= parsed.year <= 2100):
        return None, f"Out-of-range timestamp year ({parsed.year}): {text!r}"
    return parsed.to_pydatetime().isoformat(), None


def canonicalize_instagram_url(raw_url: Any) -> tuple[str | None, str | None]:
    """Normalize an Instagram post URL and extract its shortcode if present.

    Returns ``(canonical_url | None, extracted_shortcode | None)``.
    """
    if raw_url is None:
        return None, None
    text = str(raw_url).strip()
    if text.lower() in _NULL_TOKENS:
        return None, None

    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None, None

    host = parsed.netloc.lower()
    if host.startswith("m."):
        host = host[2:]
    if "instagram.com" in host and not host.startswith("www."):
        host = "www.instagram.com"

    path = parsed.path.rstrip("/")
    match = _SHORTCODE_URL_RE.search(path)
    shortcode = match.group(1) if match else None
    canonical = f"https://{host}{path}/" if path else None
    return canonical, shortcode


def extract_hashtags(caption: str | None) -> list[str]:
    """Extract unique lowercase hashtags from a caption while preserving order."""
    if not caption:
        return []
    seen: set[str] = set()
    ordered: list[str] = []
    for tag in _HASHTAG_RE.findall(caption):
        lower = f"#{tag.lower()}"
        if lower not in seen:
            seen.add(lower)
            ordered.append(lower)
    return ordered


def infer_post_type(raw_type: Any, post_url: str | None = None) -> str:
    """Map explicit post type labels cleanly; mark ``Unknown`` rather than guessing."""
    text = str(raw_type or "").strip().lower()
    if text and text not in _NULL_TOKENS:
        if any(k in text for k in ("reel", "video", "clip", "igtv")):
            return "Reel / Video"
        if any(k in text for k in ("carousel", "sidecar", "album", "graphsidecar")):
            return "Carousel"
        if any(k in text for k in ("image", "photo", "graphimage", "single")):
            return "Image"
        return "Other"

    if post_url and ("/reel/" in post_url.lower() or "/reels/" in post_url.lower()):
        return "Reel / Video"
    return "Unknown"


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value).strip()
    if text.lower() in _NULL_TOKENS:
        return None
    return text


def _compute_engagement_total(record: dict[str, Any]) -> int | None:
    """Sum available interaction metrics; return ``None`` if all are missing."""
    vals = [
        record.get("likes"),
        record.get("comments"),
        record.get("shares"),
        record.get("saves"),
    ]
    present = [int(v) for v in vals if v is not None]
    if not present:
        return None
    return sum(present)


def _identity_keys(record: dict[str, Any]) -> list[tuple[str, str]]:
    """Return ordered identity keys (never uses filename!)."""
    keys: list[tuple[str, str]] = []
    if record.get("shortcode"):
        keys.append(("shortcode", str(record["shortcode"]).strip()))
    if record.get("post_url"):
        keys.append(("url", str(record["post_url"]).strip()))
    if record.get("post_id"):
        keys.append(("post_id", str(record["post_id"]).strip()))
    return keys


def _parse_collection_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    parsed = pd.to_datetime(val, errors="coerce", utc=True)
    if pd.isna(parsed):
        return None
    return parsed.to_pydatetime()


def merge_post_records(
    existing: dict[str, Any],
    incoming: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    """Merge complementary fields from ``incoming`` into ``existing`` safely.

    Resolution strategy (documented):
    - Missing values in ``incoming`` NEVER overwrite valid values in ``existing``.
    - Missing values in ``existing`` are filled from ``incoming``.
    - When two non-null numeric metrics conflict:
        * Prefer the record with the newer ``collection_date``.
        * If ``collection_date`` ties or is absent, keep the higher valid count.
      Every conflict is recorded in the returned ``conflicts`` list.

    Returns ``(merged_record, conflicts, changed)``.
    """
    merged = dict(existing)
    conflicts: list[dict[str, Any]] = []
    changed = False

    identity = (
        existing.get("shortcode")
        or incoming.get("shortcode")
        or existing.get("post_url")
        or incoming.get("post_url")
        or existing.get("post_id")
        or incoming.get("post_id")
        or "unknown"
    )

    existing_coll = _parse_collection_dt(existing.get("collection_date"))
    incoming_coll = _parse_collection_dt(incoming.get("collection_date"))
    incoming_is_newer = (
        incoming_coll is not None
        and (existing_coll is None or incoming_coll > existing_coll)
    )

    # Fill missing scalar/text fields (never overwrite valid with None)
    text_fields = (
        "post_id", "shortcode", "post_url", "username", "post_date",
        "caption", "display_url", "collection_date",
    )
    for field in text_fields:
        old_val = existing.get(field)
        new_val = incoming.get(field)
        if not old_val and new_val:
            merged[field] = new_val
            changed = True

    # Post type: upgrade Unknown -> explicit type
    old_type = existing.get("post_type") or "Unknown"
    new_type = incoming.get("post_type") or "Unknown"
    if old_type == "Unknown" and new_type != "Unknown":
        merged["post_type"] = new_type
        changed = True

    # Recompute hashtags from merged caption
    merged_tags = extract_hashtags(merged.get("caption"))
    if merged_tags != (existing.get("hashtags") or []):
        merged["hashtags"] = merged_tags
        changed = True

    # Merge numeric fields with explicit conflict resolution
    numeric_fields = ("likes", "comments", "views", "shares", "saves", "engagement_rate")
    for field in numeric_fields:
        old_val = existing.get(field)
        new_val = incoming.get(field)
        if new_val is None:
            continue
        if old_val is None:
            merged[field] = new_val
            changed = True
            continue
        if float(old_val) != float(new_val):
            if incoming_is_newer:
                resolved = new_val
                reason = "newer_collection_date"
            elif existing_coll is not None and incoming_coll is not None and existing_coll > incoming_coll:
                resolved = old_val
                reason = "kept_existing_newer_collection_date"
            elif float(new_val) > float(old_val):
                resolved = new_val
                reason = "higher_count_tiebreaker"
            else:
                resolved = old_val
                reason = "kept_existing_higher_count"

            conflicts.append({
                "identity": identity,
                "field": field,
                "existing_value": old_val,
                "incoming_value": new_val,
                "resolved_value": resolved,
                "reason": reason,
                "source_files": sorted({
                    str(f) for f in (existing.get("source_file"), incoming.get("source_file")) if f
                }),
            })
            if resolved != old_val:
                merged[field] = resolved
                changed = True

    # Track merged source file provenance
    old_files = [s.strip() for s in str(existing.get("source_file") or "").split(";") if s.strip()]
    new_files = [s.strip() for s in str(incoming.get("source_file") or "").split(";") if s.strip()]
    combined_files = sorted(set(old_files) | set(new_files))
    joined_files = "; ".join(combined_files) if combined_files else None
    if joined_files != existing.get("source_file"):
        merged["source_file"] = joined_files
        changed = True

    # Recompute engagement total from merged interactions
    new_total = _compute_engagement_total(merged)
    if new_total != existing.get("engagement_total"):
        merged["engagement_total"] = new_total
        changed = True

    return merged, conflicts, changed


def read_csv_safely(content: bytes | str) -> pd.DataFrame:
    """Read CSV bytes/text tolerating UTF-8 BOM and common encodings."""
    if isinstance(content, str):
        return pd.read_csv(io.StringIO(content), dtype=object)

    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = content.decode(encoding)
            return pd.read_csv(io.StringIO(text), dtype=object)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(io.StringIO(content.decode("utf-8", errors="replace")), dtype=object)


def process_csv_uploads(
    files: list[tuple[str, bytes | str]],
    column_mapping: dict[str, str | None] | None = None,
    data_source: str = "csv_import",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse, normalize, deduplicate, and merge posts across one or more CSV exports.

    Returns ``(unique_posts, stats_dict)``.
    """
    unique_posts: list[dict[str, Any]] = []
    index_by_key: dict[tuple[str, str], int] = {}

    raw_rows = 0
    duplicate_rows = 0
    merged_records = 0
    invalid_records = 0
    conflicts: list[dict[str, Any]] = []
    invalid_details: list[dict[str, Any]] = []
    detected_usernames: set[str] = set()
    used_mappings: dict[str, dict[str, str | None]] = {}

    for filename, raw_content in files:
        df = read_csv_safely(raw_content)
        file_mapping = (
            column_mapping
            if column_mapping is not None
            else auto_detect_column_mapping(list(df.columns))
        )
        used_mappings[filename] = file_mapping

        def _get(row: pd.Series, field: str) -> Any:
            col = file_mapping.get(field)
            if not col or col not in row.index:
                return None
            return row.get(col)

        for row_idx, (_, row) in enumerate(df.iterrows(), start=2):
            raw_rows += 1
            try:
                raw_url = _get(row, "post_url")
                canonical_url, url_shortcode = canonicalize_instagram_url(raw_url)
                if raw_url is not None and _clean_text(raw_url) and not canonical_url:
                    invalid_records += 1
                    invalid_details.append({
                        "file": filename,
                        "row": row_idx,
                        "reason": f"Invalid post URL: {_clean_text(raw_url)!r}",
                    })
                    continue

                shortcode = _clean_text(_get(row, "shortcode")) or url_shortcode
                post_id = _clean_text(_get(row, "post_id"))
                if post_id and post_id.endswith(".0"):
                    post_id = post_id[:-2]

                if not shortcode and not canonical_url and not post_id:
                    invalid_records += 1
                    invalid_details.append({
                        "file": filename,
                        "row": row_idx,
                        "reason": "Missing post identifier (shortcode, URL, or post ID).",
                    })
                    continue

                post_date, date_err = parse_timestamp_flexible(_get(row, "post_date"))
                if date_err:
                    invalid_records += 1
                    invalid_details.append({"file": filename, "row": row_idx, "reason": date_err})
                    continue

                collection_date, _ = parse_timestamp_flexible(_get(row, "collection_date"))
                likes = parse_compact_number(_get(row, "likes"), allow_float=False)
                comments = parse_compact_number(_get(row, "comments"), allow_float=False)
                views = parse_compact_number(_get(row, "views"), allow_float=False)
                shares = parse_compact_number(_get(row, "shares"), allow_float=False)
                saves = parse_compact_number(_get(row, "saves"), allow_float=False)
                er = parse_compact_number(_get(row, "engagement_rate"), allow_float=True)

                caption = _clean_text(_get(row, "caption"))
                username = _clean_text(_get(row, "username"))
                if username:
                    username = username.lstrip("@").lower()
                    detected_usernames.add(username)

                display_url = _clean_text(_get(row, "display_url"))
                post_type = infer_post_type(_get(row, "post_type"), canonical_url)

                record: dict[str, Any] = {
                    "post_id": post_id,
                    "shortcode": shortcode,
                    "post_url": canonical_url,
                    "username": username,
                    "post_date": post_date,
                    "post_type": post_type,
                    "caption": caption,
                    "hashtags": extract_hashtags(caption),
                    "likes": likes,
                    "comments": comments,
                    "views": views,
                    "shares": shares,
                    "saves": saves,
                    "engagement_rate": er,
                    "display_url": display_url,
                    "collection_date": collection_date,
                    "source_file": filename,
                    "data_source": data_source,
                }
                record["engagement_total"] = _compute_engagement_total(record)

                keys = _identity_keys(record)
                matched_idx: int | None = None
                for key in keys:
                    if key in index_by_key:
                        matched_idx = index_by_key[key]
                        break

                if matched_idx is None:
                    new_idx = len(unique_posts)
                    unique_posts.append(record)
                    for key in keys:
                        index_by_key[key] = new_idx
                else:
                    duplicate_rows += 1
                    merged, row_conflicts, changed = merge_post_records(
                        unique_posts[matched_idx],
                        record,
                    )
                    unique_posts[matched_idx] = merged
                    if changed:
                        merged_records += 1
                    if row_conflicts:
                        conflicts.extend(row_conflicts)
                    # Register any newly merged identity keys back to the same index
                    for key in _identity_keys(merged):
                        index_by_key[key] = matched_idx

            except ValueError as err:
                invalid_records += 1
                invalid_details.append({"file": filename, "row": row_idx, "reason": str(err)})

    stats = {
        "files_uploaded": len(files),
        "raw_rows": raw_rows,
        "unique_posts": len(unique_posts),
        "duplicate_rows": duplicate_rows,
        "merged_records": merged_records,
        "conflicting_records": len(conflicts),
        "invalid_records": invalid_records,
        "conflicts": conflicts,
        "invalid_details": invalid_details[:200],
        "detected_usernames": sorted(detected_usernames),
        "column_mappings": used_mappings,
    }
    return unique_posts, stats
