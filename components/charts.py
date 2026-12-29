# components/charts.py
"""Reusable Plotly chart builders for Unified Fitness Dashboard analytics."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.express as px


def seo_score_distribution_chart(df: pd.DataFrame):
    """Histogram of page SEO scores grouped by brand."""
    return px.histogram(
        df,
        x="seo_score",
        color="brand",
        nbins=10,
        range_x=[0, 100],
        title="Page SEO Score Distribution (0-100)",
        labels={"seo_score": "SEO Score", "count": "Pages", "brand": "Brand"},
    )


def average_score_by_brand_chart(comparison_df: pd.DataFrame):
    """Bar chart comparing average SEO score across brands."""
    return px.bar(
        comparison_df,
        x="Brand",
        y="Average SEO Score",
        color="Brand",
        range_y=[0, 100],
        text="Average SEO Score",
        title="Average SEO Score by Brand",
    )


def issue_breakdown_chart(seo_breakdown: dict[str, Any]):
    """Horizontal bar chart of SEO issue counts across analyzed pages."""
    items = [
        {"Issue": name, "Pages Affected": count}
        for name, count in seo_breakdown.get("issue_counts", {}).items()
    ]
    df = pd.DataFrame(items).sort_values("Pages Affected", ascending=True)
    return px.bar(
        df,
        x="Pages Affected",
        y="Issue",
        orientation="h",
        title="SEO Issues & Warnings Breakdown",
    )


def content_length_distribution_chart(seo_breakdown: dict[str, Any]):
    """Bar chart of page counts grouped by word-count tier."""
    items = [
        {"Content Tier": tier, "Pages": count}
        for tier, count in seo_breakdown.get("content_tiers", {}).items()
    ]
    df = pd.DataFrame(items)
    return px.bar(
        df,
        x="Content Tier",
        y="Pages",
        text="Pages",
        title="Content Length Distribution",
    )


def http_status_chart(df: pd.DataFrame):
    """Bar chart of HTTP status codes across crawled pages."""
    temp = df.copy()
    temp["status_label"] = temp["status_code"].apply(
        lambda val: str(int(val)) if pd.notna(val) else "No Response"
    )
    counts = (
        temp.groupby(["brand", "status_label"], as_index=False)
        .size()
        .rename(columns={"size": "Pages", "status_label": "HTTP Status", "brand": "Brand"})
    )
    return px.bar(
        counts,
        x="HTTP Status",
        y="Pages",
        color="Brand",
        barmode="group",
        title="HTTP Status Code Monitoring",
    )


def internal_links_chart(df: pd.DataFrame):
    """Scatter plot showing internal links vs. word count colored by SEO score."""
    return px.scatter(
        df,
        x="internal_links",
        y="word_count",
        color="brand",
        size="seo_score",
        hover_data=["url", "seo_score"],
        title="Internal Linking vs. Word Count (Sized by SEO Score)",
        labels={
            "internal_links": "Internal Links",
            "word_count": "Word Count",
            "brand": "Brand",
            "seo_score": "SEO Score",
        },
    )


def historical_score_trend_chart(trend_df: pd.DataFrame):
    """Line chart tracking average SEO score over crawl runs per brand."""
    return px.line(
        trend_df,
        x="started_dt",
        y="average_score",
        color="brand",
        markers=True,
        title="Historical Average SEO Score Trend",
        labels={
            "started_dt": "Crawl Timestamp (UTC)",
            "average_score": "Average SEO Score",
            "brand": "Brand",
        },
    )


def brand_completeness_chart(comparison_df: pd.DataFrame):
    """Grouped bar chart comparing metadata and heading completeness across brands."""
    metrics = [
        "Title Completeness (%)",
        "Meta Desc Completeness (%)",
        "H1 Completeness (%)",
        "Single H1 Rate (%)",
    ]
    melted = comparison_df.melt(
        id_vars="Brand",
        value_vars=metrics,
        var_name="Metric",
        value_name="Percentage",
    )
    return px.bar(
        melted,
        x="Metric",
        y="Percentage",
        color="Brand",
        barmode="group",
        range_y=[0, 100],
        title="Metadata & Heading Completeness by Brand (%)",
    )


def instagram_follower_trend_chart(snap_df: pd.DataFrame):
    """Line chart tracking stored Instagram follower counts over time by brand and source."""
    temp = snap_df.dropna(subset=["followers"]).copy()
    temp["snapshot_dt"] = pd.to_datetime(temp["snapshot_date"], errors="coerce")
    temp = temp.sort_values("snapshot_dt")
    return px.line(
        temp,
        x="snapshot_dt",
        y="followers",
        color="brand",
        markers=True,
        hover_data=["source_label", "following", "posts_count"],
        title="Instagram Follower History (by Recorded Source)",
        labels={
            "snapshot_dt": "Snapshot Date",
            "followers": "Followers",
            "brand": "Brand",
            "source_label": "Source",
        },
    )


def instagram_brand_comparison_chart(summary_df: pd.DataFrame):
    """Bar chart comparing latest recorded followers across brands."""
    temp = summary_df.dropna(subset=["followers"]).copy()
    return px.bar(
        temp,
        x="brand",
        y="followers",
        color="brand",
        text="followers",
        hover_data=["source_label", "estimated_engagement_rate"],
        title="Latest Recorded Followers by Brand",
        labels={
            "brand": "Brand",
            "followers": "Followers",
            "source_label": "Source",
        },
    )

