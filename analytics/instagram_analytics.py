# analytics/instagram_analytics.py
"""Universal individual-profile & multi-profile Instagram analytics engine.

Strictly data-driven:
- Missing values remain NaN/None and are excluded from averages/medians rather than treated as 0.
- Timezone defaults to ``Asia/Kolkata`` (configurable per profile or session).
- Never claims causality for hashtags or posting windows; enforces minimum sample sizes.
- Distinguishes raw interaction engagement, follower-normalized ER (%), and reach-normalized ER.
"""

from __future__ import annotations

import itertools
import re
from collections import Counter
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

# Broad Unicode emoji pattern covering common emoticons, symbols & pictographs
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "]+"
)

WEEKDAY_ORDER = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

CAPTION_GROUP_ORDER = [
    "Short (0-25 words)",
    "Medium (26-75 words)",
    "Long (76-149 words)",
    "Very Long (150+ words)",
]

DEFAULT_COLOR_PALETTE = [
    "#4F8BF9",
    "#00C49F",
    "#FF8042",
    "#AF52DE",
    "#FFBB28",
    "#FF4B6E",
    "#2EC4B6",
    "#A8DADC",
    "#E76F51",
    "#57CC99",
]


def build_profile_color_map(profile_labels: list[str]) -> dict[str, str]:
    """Assign deterministic, consistent hex colors to profile labels across charts."""
    ordered = sorted(set(profile_labels))
    return {
        label: DEFAULT_COLOR_PALETTE[idx % len(DEFAULT_COLOR_PALETTE)]
        for idx, label in enumerate(ordered)
    }


def _caption_length_group(word_count: int) -> str:
    if word_count <= 25:
        return CAPTION_GROUP_ORDER[0]
    if word_count <= 75:
        return CAPTION_GROUP_ORDER[1]
    if word_count <= 149:
        return CAPTION_GROUP_ORDER[2]
    return CAPTION_GROUP_ORDER[3]


def _count_emojis(text: str | None) -> int:
    if not text:
        return 0
    return sum(len(match.group(0)) for match in _EMOJI_RE.finditer(text))


def posts_to_ig_dataframe(
    posts: list[dict[str, Any]] | None,
    tz_name: str = "Asia/Kolkata",
) -> pd.DataFrame:
    """Convert standardized post dictionaries into an enriched analytics DataFrame."""
    if not posts:
        return pd.DataFrame()

    df = pd.DataFrame(posts).copy()

    # Keep numeric columns genuinely nullable (float with NaN — never filled with 0!)
    for col in ("likes", "comments", "views", "shares", "saves", "engagement_total", "engagement_rate"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    # Compute engagement_total if missing while at least one interaction metric exists
    interaction_cols = ["likes", "comments", "shares", "saves"]
    has_any_interaction = df[interaction_cols].notna().any(axis=1)
    computed_total = df[interaction_cols].sum(axis=1, min_count=1)
    df["engagement_total"] = np.where(
        df["engagement_total"].notna(),
        df["engagement_total"],
        np.where(has_any_interaction, computed_total, np.nan),
    )

    # Parse post_date in UTC, then convert to configured local timezone
    if "post_date" in df.columns:
        dt_utc = pd.to_datetime(df["post_date"], errors="coerce", utc=True)
    else:
        dt_utc = pd.Series([pd.NaT] * len(df), dtype="datetime64[ns, UTC]")

    df["post_dt_utc"] = dt_utc
    try:
        dt_local = dt_utc.dt.tz_convert(tz_name)
    except Exception:
        dt_local = dt_utc.dt.tz_convert("Asia/Kolkata")
    df["post_dt_local"] = dt_local
    df["post_date_only"] = dt_local.dt.date
    df["weekday"] = dt_local.dt.day_name()
    df["hour"] = dt_local.dt.hour
    df["week_label"] = dt_local.dt.strftime("%Y-W%W")
    df["month_label"] = dt_local.dt.strftime("%Y-%m")

    # Normalize post type (never guess Unknown)
    if "post_type" not in df.columns:
        df["post_type"] = "Unknown"
    df["post_type"] = df["post_type"].fillna("Unknown").replace("", "Unknown")

    # Caption & hashtag features
    if "caption" not in df.columns:
        df["caption"] = None
    captions = df["caption"].fillna("").astype(str)
    df["caption_char_count"] = captions.str.len()
    df["caption_word_count"] = captions.apply(lambda t: len(t.split()) if t.strip() else 0)
    df["emoji_count"] = captions.apply(_count_emojis)
    df["caption_length_group"] = df["caption_word_count"].apply(_caption_length_group)

    if "hashtags" not in df.columns:
        df["hashtags"] = [[] for _ in range(len(df))]
    df["hashtags"] = df["hashtags"].apply(
        lambda v: v if isinstance(v, list) else []
    )
    df["hashtag_count"] = df["hashtags"].apply(len)

    # Consistent display label for profile grouping
    if "profile_username" in df.columns:
        df["profile_label"] = "@" + df["profile_username"].fillna(df.get("username", "unknown")).astype(str).str.lstrip("@")
    elif "username" in df.columns:
        df["profile_label"] = "@" + df["username"].fillna("unknown").astype(str).str.lstrip("@")
    else:
        df["profile_label"] = "@unknown"

    return df


def filter_posts_by_date(
    df: pd.DataFrame,
    date_range: tuple[date, date] | None = None,
) -> pd.DataFrame:
    """Filter an enriched posts DataFrame by local date range (inclusive)."""
    if df.empty or date_range is None or "post_date_only" not in df.columns:
        return df.copy()
    start_d, end_d = date_range
    mask = df["post_date_only"].apply(
        lambda d: d is not None and pd.notna(d) and start_d <= d <= end_d
    )
    return df[mask].copy()


def _safe_stat(series: pd.Series, func: str) -> float | None:
    clean = pd.to_numeric(series, errors="coerce").dropna()
    if clean.empty:
        return None
    if func == "sum":
        return float(clean.sum())
    if func == "mean":
        return round(float(clean.mean()), 2)
    if func == "median":
        return round(float(clean.median()), 2)
    return None


def compute_account_overview(
    df: pd.DataFrame,
    username: str,
    followers: int | None = None,
    followers_updated_at: str | None = None,
) -> dict[str, Any]:
    """Compute core KPI metrics for one Instagram profile (no zero-imputation!)."""
    if df.empty:
        return {
            "username": username,
            "followers": followers,
            "followers_updated_at": followers_updated_at,
            "total_posts": 0,
            "first_post_date": None,
            "last_post_date": None,
            "total_likes": None,
            "total_comments": None,
            "total_views": None,
            "avg_likes": None,
            "median_likes": None,
            "avg_comments": None,
            "median_comments": None,
            "avg_engagement": None,
            "median_engagement": None,
            "follower_engagement_rate_pct": None,
            "engagement_rate_basis": "Unavailable (no posts analyzed)",
            "avg_views": None,
        }

    valid_dates = df["post_dt_local"].dropna()
    avg_eng = _safe_stat(df["engagement_total"], "mean")
    er_pct: float | None = None
    er_basis = "Unavailable (follower count not provided)"

    if followers and followers > 0 and avg_eng is not None:
        er_pct = round((avg_eng / float(followers)) * 100.0, 2)
        er_basis = "Follower-normalized: (Avg Total Engagement / Followers) × 100"
    elif df["engagement_rate"].notna().any():
        er_pct = _safe_stat(df["engagement_rate"], "mean")
        er_basis = "CSV-provided engagement rate (source export definition)"

    return {
        "username": username,
        "followers": followers,
        "followers_updated_at": followers_updated_at,
        "total_posts": len(df),
        "first_post_date": valid_dates.min().strftime("%Y-%m-%d") if not valid_dates.empty else None,
        "last_post_date": valid_dates.max().strftime("%Y-%m-%d") if not valid_dates.empty else None,
        "total_likes": _safe_stat(df["likes"], "sum"),
        "total_comments": _safe_stat(df["comments"], "sum"),
        "total_views": _safe_stat(df["views"], "sum"),
        "avg_likes": _safe_stat(df["likes"], "mean"),
        "median_likes": _safe_stat(df["likes"], "median"),
        "avg_comments": _safe_stat(df["comments"], "mean"),
        "median_comments": _safe_stat(df["comments"], "median"),
        "avg_engagement": avg_eng,
        "median_engagement": _safe_stat(df["engagement_total"], "median"),
        "avg_views": _safe_stat(df["views"], "mean"),
        "follower_engagement_rate_pct": er_pct,
        "engagement_rate_basis": er_basis,
    }


def compute_posting_patterns(
    df: pd.DataFrame,
    min_sample: int = 3,
) -> dict[str, Any]:
    """Compute weekday, hour, heatmap, and cadence metrics with sample-size gating."""
    if df.empty or "post_dt_local" not in df.columns:
        dated = pd.DataFrame()
    else:
        dated = df.dropna(subset=["post_dt_local"]).copy()
    if dated.empty:
        return {
            "weekday_stats": pd.DataFrame(),
            "hour_stats": pd.DataFrame(),
            "heatmap": pd.DataFrame(),
            "best_weekday": None,
            "best_hour": None,
            "posts_per_week": None,
            "posts_per_month": None,
            "min_sample": min_sample,
        }

    weekday_rows = []
    for day in WEEKDAY_ORDER:
        sub = dated[dated["weekday"] == day]
        if sub.empty:
            continue
        weekday_rows.append({
            "weekday": day,
            "posts": len(sub),
            "avg_likes": _safe_stat(sub["likes"], "mean"),
            "avg_comments": _safe_stat(sub["comments"], "mean"),
            "avg_engagement": _safe_stat(sub["engagement_total"], "mean"),
            "median_engagement": _safe_stat(sub["engagement_total"], "median"),
            "sufficient_sample": len(sub) >= min_sample,
        })
    weekday_df = pd.DataFrame(weekday_rows)

    hour_rows = []
    for hr in sorted(dated["hour"].dropna().astype(int).unique()):
        sub = dated[dated["hour"] == hr]
        hour_rows.append({
            "hour": hr,
            "hour_label": f"{hr:02d}:00",
            "posts": len(sub),
            "avg_likes": _safe_stat(sub["likes"], "mean"),
            "avg_comments": _safe_stat(sub["comments"], "mean"),
            "avg_engagement": _safe_stat(sub["engagement_total"], "mean"),
            "median_engagement": _safe_stat(sub["engagement_total"], "median"),
            "sufficient_sample": len(sub) >= min_sample,
        })
    hour_df = pd.DataFrame(hour_rows)

    heatmap = dated.pivot_table(
        index="weekday",
        columns="hour",
        values="engagement_total",
        aggfunc="median",
    )
    heatmap = heatmap.reindex([d for d in WEEKDAY_ORDER if d in heatmap.index])

    best_weekday = None
    if not weekday_df.empty:
        eligible_days = weekday_df[
            weekday_df["sufficient_sample"] & weekday_df["median_engagement"].notna()
        ]
        if not eligible_days.empty:
            top = eligible_days.sort_values("median_engagement", ascending=False).iloc[0]
            best_weekday = {
                "weekday": top["weekday"],
                "median_engagement": float(top["median_engagement"]),
                "posts": int(top["posts"]),
            }

    best_hour = None
    if not hour_df.empty:
        eligible_hours = hour_df[
            hour_df["sufficient_sample"] & hour_df["median_engagement"].notna()
        ]
        if not eligible_hours.empty:
            top = eligible_hours.sort_values("median_engagement", ascending=False).iloc[0]
            best_hour = {
                "hour": int(top["hour"]),
                "hour_label": top["hour_label"],
                "median_engagement": float(top["median_engagement"]),
                "posts": int(top["posts"]),
            }

    span_days = max(1, (dated["post_dt_local"].max() - dated["post_dt_local"].min()).days + 1)
    posts_per_week = round(len(dated) / (span_days / 7.0), 2)
    posts_per_month = round(len(dated) / (span_days / 30.4375), 2)

    return {
        "weekday_stats": weekday_df,
        "hour_stats": hour_df,
        "heatmap": heatmap,
        "best_weekday": best_weekday,
        "best_hour": best_hour,
        "posts_per_week": posts_per_week,
        "posts_per_month": posts_per_month,
        "min_sample": min_sample,
    }


def compute_content_type_analysis(df: pd.DataFrame) -> pd.DataFrame:
    """Compare Reels/Videos, Images, Carousels, Other, and Unknown accurately."""
    if df.empty:
        return pd.DataFrame()
    rows = []
    for ctype, sub in df.groupby("post_type", sort=True):
        rows.append({
            "post_type": ctype,
            "posts": len(sub),
            "avg_likes": _safe_stat(sub["likes"], "mean"),
            "median_likes": _safe_stat(sub["likes"], "median"),
            "avg_comments": _safe_stat(sub["comments"], "mean"),
            "avg_engagement": _safe_stat(sub["engagement_total"], "mean"),
            "median_engagement": _safe_stat(sub["engagement_total"], "median"),
            "avg_views": _safe_stat(sub["views"], "mean"),
        })
    return pd.DataFrame(rows).sort_values("posts", ascending=False).reset_index(drop=True)


def compute_hashtag_intelligence(
    df: pd.DataFrame,
    min_sample: int = 5,
) -> dict[str, Any]:
    """Extract hashtag frequency, engagement stats, co-occurrences & count buckets."""
    if df.empty:
        return {
            "hashtags": pd.DataFrame(),
            "co_occurrences": pd.DataFrame(),
            "by_hashtag_count": pd.DataFrame(),
        }

    records_by_tag: dict[str, list[dict[str, Any]]] = {}
    pair_counts: Counter[tuple[str, str]] = Counter()

    for _, row in df.iterrows():
        tags = sorted(set(row["hashtags"])) if isinstance(row.get("hashtags"), list) else []
        for tag in tags:
            records_by_tag.setdefault(tag, []).append({
                "likes": row.get("likes"),
                "comments": row.get("comments"),
                "engagement": row.get("engagement_total"),
            })
        if len(tags) >= 2:
            for pair in itertools.combinations(tags[:25], 2):
                pair_counts[pair] += 1

    tag_rows = []
    for tag, entries in records_by_tag.items():
        tdf = pd.DataFrame(entries)
        freq = len(entries)
        tag_rows.append({
            "hashtag": tag,
            "frequency": freq,
            "avg_likes": _safe_stat(tdf["likes"], "mean"),
            "avg_comments": _safe_stat(tdf["comments"], "mean"),
            "avg_engagement": _safe_stat(tdf["engagement"], "mean"),
            "median_engagement": _safe_stat(tdf["engagement"], "median"),
            "total_engagement": _safe_stat(tdf["engagement"], "sum"),
            "sample_status": (
                f"Sufficient (>={min_sample})" if freq >= min_sample else f"Small (<{min_sample})"
            ),
        })

    hashtags_df = (
        pd.DataFrame(tag_rows).sort_values(["frequency", "hashtag"], ascending=[False, True]).reset_index(drop=True)
        if tag_rows
        else pd.DataFrame()
    )

    co_rows = [
        {"hashtag_a": a, "hashtag_b": b, "co_occurrences": cnt}
        for (a, b), cnt in pair_counts.most_common(30)
    ]
    co_df = pd.DataFrame(co_rows)

    def _tag_bucket(n: int) -> str:
        if n == 0:
            return "0 hashtags"
        if n <= 5:
            return "1-5 hashtags"
        if n <= 10:
            return "6-10 hashtags"
        if n <= 20:
            return "11-20 hashtags"
        return "21+ hashtags"

    temp = df.copy()
    temp["tag_bucket"] = temp["hashtag_count"].apply(_tag_bucket)
    bucket_rows = []
    for bucket in ("0 hashtags", "1-5 hashtags", "6-10 hashtags", "11-20 hashtags", "21+ hashtags"):
        sub = temp[temp["tag_bucket"] == bucket]
        if sub.empty:
            continue
        bucket_rows.append({
            "hashtag_bucket": bucket,
            "posts": len(sub),
            "avg_engagement": _safe_stat(sub["engagement_total"], "mean"),
            "median_engagement": _safe_stat(sub["engagement_total"], "median"),
        })

    return {
        "hashtags": hashtags_df,
        "co_occurrences": co_df,
        "by_hashtag_count": pd.DataFrame(bucket_rows),
    }


def compute_caption_analysis(df: pd.DataFrame) -> pd.DataFrame:
    """Group post metrics by caption length buckets."""
    if df.empty:
        return pd.DataFrame()
    rows = []
    for grp in CAPTION_GROUP_ORDER:
        sub = df[df["caption_length_group"] == grp]
        if sub.empty:
            continue
        rows.append({
            "caption_group": grp,
            "posts": len(sub),
            "avg_words": round(float(sub["caption_word_count"].mean()), 1),
            "avg_emojis": round(float(sub["emoji_count"].mean()), 1),
            "avg_hashtags": round(float(sub["hashtag_count"].mean()), 1),
            "avg_engagement": _safe_stat(sub["engagement_total"], "mean"),
            "median_engagement": _safe_stat(sub["engagement_total"], "median"),
        })
    return pd.DataFrame(rows)


def compute_outlier_analysis(df: pd.DataFrame) -> dict[str, Any]:
    """Identify viral/outlier posts using robust median & IQR statistics."""
    if df.empty or "engagement_total" not in df.columns:
        clean = pd.DataFrame()
    else:
        clean = df.dropna(subset=["engagement_total"]).copy()
    if clean.empty:
        return {
            "median": None,
            "mean": None,
            "q1": None,
            "q3": None,
            "iqr": None,
            "upper_fence": None,
            "above_median_count": 0,
            "below_median_count": 0,
            "outliers_df": pd.DataFrame(),
            "highest_df": pd.DataFrame(),
            "lowest_df": pd.DataFrame(),
            "scored_df": pd.DataFrame(),
        }

    vals = clean["engagement_total"]
    median = float(vals.median())
    mean = float(vals.mean())
    q1 = float(vals.quantile(0.25))
    q3 = float(vals.quantile(0.75))
    iqr = q3 - q1
    upper_fence = q3 + 1.5 * iqr

    mad = float((vals - median).abs().median())
    if mad > 0:
        clean["outlier_score"] = (0.6745 * (vals - median) / mad).round(2)
    else:
        clean["outlier_score"] = 0.0
    clean["percentile_rank"] = (vals.rank(pct=True) * 100.0).round(1)
    clean["is_high_outlier"] = vals > upper_fence

    return {
        "median": round(median, 2),
        "mean": round(mean, 2),
        "q1": round(q1, 2),
        "q3": round(q3, 2),
        "iqr": round(iqr, 2),
        "upper_fence": round(upper_fence, 2),
        "above_median_count": int((vals > median).sum()),
        "below_median_count": int((vals < median).sum()),
        "outliers_df": clean[clean["is_high_outlier"]].sort_values("engagement_total", ascending=False),
        "highest_df": clean.sort_values("engagement_total", ascending=False).head(10),
        "lowest_df": clean.sort_values("engagement_total", ascending=True).head(10),
        "scored_df": clean,
    }


def build_multi_profile_comparison(
    profiles: list[dict[str, Any]],
    posts_df: pd.DataFrame,
) -> pd.DataFrame:
    """Compare 2+ profiles side by side with strict metric-definition transparency."""
    rows: list[dict[str, Any]] = []
    for prof in profiles:
        pid = prof["id"]
        sub = posts_df[posts_df["profile_id"] == pid] if not posts_df.empty else pd.DataFrame()
        overview = compute_account_overview(
            sub,
            username=f"@{prof['username']}",
            followers=prof.get("followers"),
            followers_updated_at=prof.get("followers_updated_at"),
        )
        patterns = compute_posting_patterns(sub)
        rows.append({
            "profile_id": pid,
            "profile": f"@{prof['username']}",
            "followers": overview["followers"],
            "followers_snapshot_date": (
                str(prof["followers_updated_at"])[:10] if prof.get("followers_updated_at") else None
            ),
            "posts_analyzed": overview["total_posts"],
            "avg_likes": overview["avg_likes"],
            "median_likes": overview["median_likes"],
            "avg_comments": overview["avg_comments"],
            "median_comments": overview["median_comments"],
            "avg_engagement_raw": overview["avg_engagement"],
            "median_engagement_raw": overview["median_engagement"],
            "engagement_rate_pct": overview["follower_engagement_rate_pct"],
            "engagement_rate_basis": overview["engagement_rate_basis"],
            "avg_views": overview["avg_views"],
            "posts_per_week": patterns["posts_per_week"],
            "posts_per_month": patterns["posts_per_month"],
        })
    return pd.DataFrame(rows)


def generate_smart_insights(
    df: pd.DataFrame,
    comparison_df: pd.DataFrame | None = None,
    min_sample: int = 5,
) -> list[dict[str, Any]]:
    """Generate non-causal, data-backed insights showing metric, sample size, baseline & confidence."""
    insights: list[dict[str, Any]] = []

    def _confidence(n: int) -> str:
        if n >= 20:
            return "High"
        if n >= min_sample:
            return "Moderate"
        return "Low (small sample)"

    # Multi-profile comparison insights
    if comparison_df is not None and len(comparison_df) >= 2:
        with_likes = comparison_df.dropna(subset=["avg_likes"])
        if len(with_likes) >= 2:
            top = with_likes.sort_values("avg_likes", ascending=False).iloc[0]
            runner = with_likes.sort_values("avg_likes", ascending=False).iloc[1]
            insights.append({
                "title": "Higher Average Likes",
                "insight": (
                    f"{top['profile']} averages {top['avg_likes']:.1f} likes per post, "
                    f"ahead of {runner['profile']} ({runner['avg_likes']:.1f}) in this dataset."
                ),
                "supporting_metric": f"{top['avg_likes']:.1f} vs {runner['avg_likes']:.1f} avg likes",
                "sample_size": f"{int(top['posts_analyzed'])} vs {int(runner['posts_analyzed'])} posts",
                "baseline": "Dataset average (raw likes, not follower-normalized)",
                "confidence": _confidence(min(int(top["posts_analyzed"]), int(runner["posts_analyzed"]))),
            })

        with_med = comparison_df.dropna(subset=["median_engagement_raw"])
        if len(with_med) >= 2:
            top = with_med.sort_values("median_engagement_raw", ascending=False).iloc[0]
            runner = with_med.sort_values("median_engagement_raw", ascending=False).iloc[1]
            insights.append({
                "title": "Stronger Median Engagement",
                "insight": (
                    f"{top['profile']} records a higher median interaction count "
                    f"({top['median_engagement_raw']:.1f}) than {runner['profile']} "
                    f"({runner['median_engagement_raw']:.1f}), reducing viral outlier distortion."
                ),
                "supporting_metric": f"{top['median_engagement_raw']:.1f} vs {runner['median_engagement_raw']:.1f}",
                "sample_size": f"{int(top['posts_analyzed'])} vs {int(runner['posts_analyzed'])} posts",
                "baseline": "Median raw engagement (likes + comments + shares/saves if present)",
                "confidence": _confidence(min(int(top["posts_analyzed"]), int(runner["posts_analyzed"]))),
            })

        with_cadence = comparison_df.dropna(subset=["posts_per_week"])
        if len(with_cadence) >= 2:
            top = with_cadence.sort_values("posts_per_week", ascending=False).iloc[0]
            insights.append({
                "title": "Most Frequent Posting Cadence",
                "insight": (
                    f"{top['profile']} publishes approximately {top['posts_per_week']:.2f} posts/week "
                    f"across the selected observation window."
                ),
                "supporting_metric": f"{top['posts_per_week']:.2f} posts/week",
                "sample_size": f"{int(top['posts_analyzed'])} dated posts",
                "baseline": "Observed window span (first to last post)",
                "confidence": _confidence(int(top["posts_analyzed"])),
            })

    # Single-profile or pooled dataset insights
    if not df.empty:
        ctype_df = compute_content_type_analysis(df)
        known_types = ctype_df[
            (ctype_df["post_type"] != "Unknown")
            & (ctype_df["posts"] >= min_sample)
            & ctype_df["median_engagement"].notna()
        ]
        if len(known_types) >= 2:
            best_t = known_types.sort_values("median_engagement", ascending=False).iloc[0]
            other_t = known_types.sort_values("median_engagement", ascending=False).iloc[1]
            insights.append({
                "title": "Content Format Pattern",
                "insight": (
                    f"{best_t['post_type']} posts show higher median engagement "
                    f"({best_t['median_engagement']:.1f}) than {other_t['post_type']} "
                    f"({other_t['median_engagement']:.1f}) in this dataset."
                ),
                "supporting_metric": f"{best_t['median_engagement']:.1f} median engagement",
                "sample_size": f"{int(best_t['posts'])} vs {int(other_t['posts'])} posts",
                "baseline": "Median raw engagement by declared format",
                "confidence": _confidence(min(int(best_t["posts"]), int(other_t["posts"]))),
            })

        patterns = compute_posting_patterns(df, min_sample=min_sample)
        if patterns["best_weekday"]:
            bw = patterns["best_weekday"]
            overall_med = _safe_stat(df["engagement_total"], "median") or 0.0
            insights.append({
                "title": "Highest-Engagement Weekday",
                "insight": (
                    f"Posts published on {bw['weekday']} coincide with the highest median "
                    f"engagement ({bw['median_engagement']:.1f} vs overall median {overall_med:.1f})."
                ),
                "supporting_metric": f"{bw['median_engagement']:.1f} median engagement",
                "sample_size": f"{bw['posts']} posts on {bw['weekday']}",
                "baseline": f"Overall dataset median ({overall_med:.1f})",
                "confidence": _confidence(bw["posts"]),
            })

        hash_data = compute_hashtag_intelligence(df, min_sample=min_sample)["hashtags"]
        if not hash_data.empty:
            eligible_tags = hash_data[
                (hash_data["frequency"] >= min_sample) & hash_data["median_engagement"].notna()
            ]
            if not eligible_tags.empty:
                top_tag = eligible_tags.sort_values("median_engagement", ascending=False).iloc[0]
                overall_med = _safe_stat(df["engagement_total"], "median") or 0.0
                insights.append({
                    "title": "Frequent High-Engagement Hashtag",
                    "insight": (
                        f"{top_tag['hashtag']} appears in posts with median engagement "
                        f"{top_tag['median_engagement']:.1f} (association only — not causal)."
                    ),
                    "supporting_metric": f"{top_tag['median_engagement']:.1f} median engagement",
                    "sample_size": f"{int(top_tag['frequency'])} posts",
                    "baseline": f"Overall dataset median ({overall_med:.1f})",
                    "confidence": _confidence(int(top_tag["frequency"])),
                })

    return insights


def compute_data_quality_report(
    df: pd.DataFrame,
    import_batches: list[dict[str, Any]] | None = None,
    followers: int | None = None,
) -> dict[str, Any]:
    """Compute field-level completeness and data-quality diagnostics."""
    if df.empty:
        return {
            "total_posts": 0,
            "completeness_pct": 0.0,
            "checks": [],
            "missing_counts": {},
            "duplicate_count_from_batches": 0,
            "conflict_count_from_batches": 0,
            "invalid_count_from_batches": 0,
        }

    n = len(df)
    missing_likes = int(df["likes"].isna().sum())
    missing_comments = int(df["comments"].isna().sum())
    missing_timestamps = int(df["post_dt_utc"].isna().sum())
    missing_captions = int(df["caption"].isna().sum() | (df["caption"].fillna("").str.strip() == "").sum())
    missing_views = int(df["views"].isna().sum())
    invalid_urls = int(
        df["post_url"].apply(
            lambda u: bool(u) and not str(u).startswith(("http://", "https://"))
        ).sum()
        if "post_url" in df.columns
        else 0
    )

    core_cells_total = n * 4  # likes, comments, timestamp, caption
    core_cells_present = core_cells_total - (
        missing_likes + missing_comments + missing_timestamps + missing_captions
    )
    completeness_pct = round((core_cells_present / core_cells_total) * 100.0, 1)

    dup_total = sum(int(b.get("duplicate_rows") or 0) for b in (import_batches or []))
    conf_total = sum(int(b.get("conflicting_records") or 0) for b in (import_batches or []))
    inv_total = sum(int(b.get("invalid_records") or 0) for b in (import_batches or []))

    checks = [
        {"Metric": "Missing likes", "Count": missing_likes, "Completeness (%)": round((1 - missing_likes / n) * 100, 1)},
        {"Metric": "Missing comments", "Count": missing_comments, "Completeness (%)": round((1 - missing_comments / n) * 100, 1)},
        {"Metric": "Missing / invalid timestamps", "Count": missing_timestamps, "Completeness (%)": round((1 - missing_timestamps / n) * 100, 1)},
        {"Metric": "Missing captions", "Count": missing_captions, "Completeness (%)": round((1 - missing_captions / n) * 100, 1)},
        {"Metric": "Missing views (optional)", "Count": missing_views, "Completeness (%)": round((1 - missing_views / n) * 100, 1)},
        {"Metric": "Invalid URLs", "Count": invalid_urls, "Completeness (%)": round((1 - invalid_urls / n) * 100, 1)},
        {"Metric": "Duplicate rows merged (batches)", "Count": dup_total, "Completeness (%)": None},
        {"Metric": "Conflicting duplicate records", "Count": conf_total, "Completeness (%)": None},
        {"Metric": "Invalid rows skipped (batches)", "Count": inv_total, "Completeness (%)": None},
        {"Metric": "Follower count for ER (%)", "Count": 0 if (followers and followers > 0) else 1, "Completeness (%)": 100.0 if (followers and followers > 0) else 0.0},
    ]

    return {
        "total_posts": n,
        "completeness_pct": completeness_pct,
        "checks": checks,
        "missing_counts": {
            "likes": missing_likes,
            "comments": missing_comments,
            "timestamps": missing_timestamps,
            "captions": missing_captions,
            "views": missing_views,
            "invalid_urls": invalid_urls,
        },
        "duplicate_count_from_batches": dup_total,
        "conflict_count_from_batches": conf_total,
        "invalid_count_from_batches": inv_total,
    }


def filter_complete_posts(
    df: pd.DataFrame,
    require_likes: bool = False,
    require_comments: bool = False,
    require_dates: bool = False,
    require_captions: bool = False,
) -> pd.DataFrame:
    """Exclude incomplete records from calculations without modifying stored DB rows."""
    if df.empty:
        return df.copy()
    mask = pd.Series(True, index=df.index)
    if require_likes:
        mask &= df["likes"].notna()
    if require_comments:
        mask &= df["comments"].notna()
    if require_dates:
        mask &= df["post_dt_utc"].notna()
    if require_captions:
        mask &= df["caption"].fillna("").str.strip() != ""
    return df[mask].copy()
