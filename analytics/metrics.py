# analytics/metrics.py
"""Database-driven KPI, SEO, content, linking, and filtering calculations."""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd


def pages_to_dataframe(pages: list[dict[str, Any]] | None) -> pd.DataFrame:
    """Convert a list of page dicts to a normalized DataFrame."""
    if not pages:
        return pd.DataFrame()
    df = pd.DataFrame(pages).copy()
    if "crawl_started_at" in df.columns:
        df["crawl_dt"] = pd.to_datetime(df["crawl_started_at"], errors="coerce", utc=True)
    if "seo_score" in df.columns:
        df["seo_score"] = pd.to_numeric(df["seo_score"], errors="coerce").fillna(0.0)
    if "word_count" in df.columns:
        df["word_count"] = pd.to_numeric(df["word_count"], errors="coerce").fillna(0).astype(int)
    if "internal_links" in df.columns:
        df["internal_links"] = pd.to_numeric(df["internal_links"], errors="coerce").fillna(0).astype(int)
    if "external_links" in df.columns:
        df["external_links"] = pd.to_numeric(df["external_links"], errors="coerce").fillna(0).astype(int)
    if "h1_count" in df.columns:
        df["h1_count"] = pd.to_numeric(df["h1_count"], errors="coerce").fillna(0).astype(int)
    return df


def compute_overall_kpis(
    latest_pages: list[dict[str, Any]],
    crawl_history: list[dict[str, Any]],
    brands_count: int,
) -> dict[str, Any]:
    """Compute top-level platform KPIs solely from stored database records."""
    total_pages = len(latest_pages)
    scores = [float(p.get("seo_score") or 0.0) for p in latest_pages]
    avg_score = round(sum(scores) / len(scores), 1) if scores else None
    total_critical = sum(len(p.get("critical_issues") or []) for p in latest_pages)
    total_warnings = sum(len(p.get("warnings") or []) for p in latest_pages)
    total_crawls = len(crawl_history)
    last_crawl_at = (
        max(
            (str(run.get("started_at") or "") for run in crawl_history),
            default=None,
        )
        or None
    )

    return {
        "brands_monitored": brands_count,
        "total_pages": total_pages,
        "average_seo_score": avg_score,
        "total_critical_issues": total_critical,
        "total_warnings": total_warnings,
        "total_crawl_runs": total_crawls,
        "last_crawl_at": last_crawl_at,
    }


def _classify_content_tier(word_count: int) -> str:
    if word_count < 100:
        return "Thin (<100)"
    if word_count < 300:
        return "Short (100-299)"
    if word_count < 800:
        return "Moderate (300-799)"
    return "Comprehensive (800+)"


def compute_seo_breakdown(pages: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate detailed SEO issue, content-length, linking, and HTTP summaries."""
    if not pages:
        return {
            "total_pages": 0,
            "missing_title": 0,
            "missing_meta_description": 0,
            "missing_h1": 0,
            "multiple_h1": 0,
            "http_errors": 0,
            "failed_pages": 0,
            "zero_internal_links": 0,
            "avg_word_count": 0.0,
            "avg_internal_links": 0.0,
            "avg_external_links": 0.0,
            "issue_counts": {},
            "content_tiers": {},
            "status_counts": {},
            "rendering_counts": {},
        }

    missing_title = 0
    missing_meta = 0
    missing_h1 = 0
    multiple_h1 = 0
    http_errors = 0
    failed_pages = 0
    zero_internal = 0
    total_words = 0
    total_internal = 0
    total_external = 0

    content_tiers = {
        "Thin (<100)": 0,
        "Short (100-299)": 0,
        "Moderate (300-799)": 0,
        "Comprehensive (800+)": 0,
    }
    status_counts: dict[str, int] = {}
    rendering_counts: dict[str, int] = {}

    for page in pages:
        title = (page.get("title") or "").strip()
        meta = (page.get("meta_description") or "").strip()
        h1_count = int(page.get("h1_count") or 0)
        h1_text = (page.get("h1") or "").strip()
        status_code = page.get("status_code")
        rendering = page.get("rendering_type") or "Unknown"
        words = int(page.get("word_count") or 0)
        internal_links = int(page.get("internal_links") or 0)
        external_links = int(page.get("external_links") or 0)

        if not title:
            missing_title += 1
        if not meta:
            missing_meta += 1
        if h1_count == 0 and not h1_text:
            missing_h1 += 1
        elif h1_count > 1:
            multiple_h1 += 1

        if rendering == "Failed":
            failed_pages += 1
        if status_code != 200:
            http_errors += 1

        if internal_links == 0:
            zero_internal += 1

        total_words += words
        total_internal += internal_links
        total_external += external_links

        tier = _classify_content_tier(words)
        content_tiers[tier] += 1

        status_label = str(status_code) if status_code is not None else "No Response"
        status_counts[status_label] = status_counts.get(status_label, 0) + 1
        rendering_counts[rendering] = rendering_counts.get(rendering, 0) + 1

    count = len(pages)
    issue_counts = {
        "Missing Title": missing_title,
        "Missing Meta Description": missing_meta,
        "Missing H1": missing_h1,
        "Multiple H1s": multiple_h1,
        "Non-200 / HTTP Error": http_errors,
        "Zero Internal Links": zero_internal,
        "Thin Content (<100 words)": content_tiers["Thin (<100)"],
    }

    return {
        "total_pages": count,
        "missing_title": missing_title,
        "missing_meta_description": missing_meta,
        "missing_h1": missing_h1,
        "multiple_h1": multiple_h1,
        "http_errors": http_errors,
        "failed_pages": failed_pages,
        "zero_internal_links": zero_internal,
        "avg_word_count": round(total_words / count, 1),
        "avg_internal_links": round(total_internal / count, 1),
        "avg_external_links": round(total_external / count, 1),
        "issue_counts": issue_counts,
        "content_tiers": content_tiers,
        "status_counts": status_counts,
        "rendering_counts": rendering_counts,
    }


def apply_page_filters(
    pages: list[dict[str, Any]],
    brand_filter: str | None = None,
    date_range: tuple[date, date] | None = None,
    score_range: tuple[float, float] | None = None,
    status_filter: str = "All",
) -> list[dict[str, Any]]:
    """Filter stored page dictionaries by brand, crawl date, SEO score, and status."""
    filtered: list[dict[str, Any]] = []

    for page in pages:
        if brand_filter and page.get("brand") != brand_filter:
            continue

        if score_range is not None:
            score = float(page.get("seo_score") or 0.0)
            if not (score_range[0] <= score <= score_range[1]):
                continue

        if date_range is not None:
            raw_ts = page.get("crawl_started_at")
            if raw_ts:
                parsed = pd.to_datetime(raw_ts, errors="coerce", utc=True)
                if pd.notna(parsed):
                    page_date = parsed.date()
                    if not (date_range[0] <= page_date <= date_range[1]):
                        continue

        status_code = page.get("status_code")
        rendering = page.get("rendering_type")
        if status_filter == "200 OK" and status_code != 200:
            continue
        if status_filter == "Non-200 / Errors" and status_code == 200:
            continue
        if status_filter == "Failed" and rendering != "Failed":
            continue

        filtered.append(page)

    return filtered
