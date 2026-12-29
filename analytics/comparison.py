# analytics/comparison.py
"""Cross-brand SEO comparison and historical crawl-to-crawl delta analysis."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from database.db import get_crawl_by_id, get_crawl_history


def build_brand_comparison(latest_pages: list[dict[str, Any]]) -> pd.DataFrame:
    """Build a side-by-side comparison scorecard per brand from stored pages."""
    if not latest_pages:
        return pd.DataFrame()

    grouped: dict[str, list[dict[str, Any]]] = {}
    for page in latest_pages:
        brand = page.get("brand") or "Unknown"
        grouped.setdefault(brand, []).append(page)

    rows: list[dict[str, Any]] = []
    for brand in sorted(grouped.keys()):
        items = grouped[brand]
        total = len(items)
        avg_score = round(sum(float(p.get("seo_score") or 0) for p in items) / total, 1)
        title_ok = sum(1 for p in items if (p.get("title") or "").strip())
        meta_ok = sum(1 for p in items if (p.get("meta_description") or "").strip())
        h1_ok = sum(
            1 for p in items
            if (p.get("h1") or "").strip() or int(p.get("h1_count") or 0) > 0
        )
        single_h1 = sum(1 for p in items if int(p.get("h1_count") or 0) == 1)
        avg_words = round(sum(int(p.get("word_count") or 0) for p in items) / total, 1)
        avg_internal = round(sum(int(p.get("internal_links") or 0) for p in items) / total, 1)
        tech_errors = sum(
            1 for p in items
            if p.get("status_code") != 200 or p.get("rendering_type") == "Failed"
        )
        critical_total = sum(len(p.get("critical_issues") or []) for p in items)
        warning_total = sum(len(p.get("warnings") or []) for p in items)

        rows.append({
            "Brand": brand,
            "Pages Crawled": total,
            "Average SEO Score": avg_score,
            "Title Completeness (%)": round(title_ok / total * 100, 1),
            "Meta Desc Completeness (%)": round(meta_ok / total * 100, 1),
            "H1 Completeness (%)": round(h1_ok / total * 100, 1),
            "Single H1 Rate (%)": round(single_h1 / total * 100, 1),
            "Metadata Completeness (%)": round(((title_ok + meta_ok) / (2 * total)) * 100, 1),
            "Avg Word Count": avg_words,
            "Avg Internal Links": avg_internal,
            "Technical Errors": tech_errors,
            "Critical Issues": critical_total,
            "Warnings": warning_total,
        })

    return pd.DataFrame(rows)


def build_crawl_trend_df(crawl_history: list[dict[str, Any]]) -> pd.DataFrame:
    """Return crawl history sorted chronologically with parsed timestamps."""
    if not crawl_history:
        return pd.DataFrame()
    df = pd.DataFrame(crawl_history).copy()
    df["started_dt"] = pd.to_datetime(df["started_at"], errors="coerce", utc=True)
    df = df.sort_values(["started_dt", "id"], ascending=True).reset_index(drop=True)
    return df


def compare_previous_vs_latest(
    brand_name: str,
    db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Compare the two most recent crawl runs for ``brand_name``.

    Returns ``None`` if fewer than two crawl runs exist.
    """
    history = get_crawl_history(brand_name=brand_name, db_path=db_path)
    if len(history) < 2:
        return None

    latest_run = get_crawl_by_id(history[0]["id"], db_path=db_path)
    previous_run = get_crawl_by_id(history[1]["id"], db_path=db_path)
    if not latest_run or not previous_run:
        return None

    prev_by_url = {p["url"]: p for p in previous_run["audited_pages"]}
    curr_by_url = {p["url"]: p for p in latest_run["audited_pages"]}

    all_urls = sorted(set(prev_by_url.keys()) | set(curr_by_url.keys()))
    page_deltas: list[dict[str, Any]] = []
    improved = 0
    deteriorated = 0
    unchanged = 0
    new_pages = 0
    removed_pages = 0

    for url in all_urls:
        prev = prev_by_url.get(url)
        curr = curr_by_url.get(url)
        if prev is None and curr is not None:
            new_pages += 1
            page_deltas.append({
                "url": url,
                "previous_score": None,
                "latest_score": float(curr.get("seo_score") or 0),
                "score_delta": None,
                "previous_words": None,
                "latest_words": int(curr.get("word_count") or 0),
                "change": "New",
            })
        elif curr is None and prev is not None:
            removed_pages += 1
            page_deltas.append({
                "url": url,
                "previous_score": float(prev.get("seo_score") or 0),
                "latest_score": None,
                "score_delta": None,
                "previous_words": int(prev.get("word_count") or 0),
                "latest_words": None,
                "change": "Removed",
            })
        elif prev is not None and curr is not None:
            prev_score = float(prev.get("seo_score") or 0)
            curr_score = float(curr.get("seo_score") or 0)
            delta = round(curr_score - prev_score, 2)
            if delta > 0:
                change = "Improved"
                improved += 1
            elif delta < 0:
                change = "Deteriorated"
                deteriorated += 1
            else:
                change = "Unchanged"
                unchanged += 1
            page_deltas.append({
                "url": url,
                "previous_score": prev_score,
                "latest_score": curr_score,
                "score_delta": delta,
                "previous_words": int(prev.get("word_count") or 0),
                "latest_words": int(curr.get("word_count") or 0),
                "change": change,
            })

    avg_delta = round(
        float(latest_run["average_score"]) - float(previous_run["average_score"]),
        2,
    )

    return {
        "brand": brand_name,
        "previous_crawl_id": previous_run["crawl_id"],
        "previous_started_at": previous_run["started_at"],
        "previous_avg_score": previous_run["average_score"],
        "previous_pages": previous_run["total_pages"],
        "latest_crawl_id": latest_run["crawl_id"],
        "latest_started_at": latest_run["started_at"],
        "latest_avg_score": latest_run["average_score"],
        "latest_pages": latest_run["total_pages"],
        "average_score_delta": avg_delta,
        "improved_count": improved,
        "deteriorated_count": deteriorated,
        "unchanged_count": unchanged,
        "new_pages_count": new_pages,
        "removed_pages_count": removed_pages,
        "page_deltas": page_deltas,
    }
