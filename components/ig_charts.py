# components/ig_charts.py
"""Reusable dark-theme Plotly chart builders for Universal Instagram Analytics."""

from __future__ import annotations

import pandas as pd
import plotly.express as px


def distribution_hist(df: pd.DataFrame, column: str, title: str, label: str, color: str = "#4F8BF9"):
    clean = df.dropna(subset=[column])
    return px.histogram(
        clean,
        x=column,
        nbins=25,
        title=title,
        labels={column: label},
        color_discrete_sequence=[color],
    )


def metric_over_time_chart(df: pd.DataFrame, column: str, title: str, label: str, color: str = "#4F8BF9"):
    clean = df.dropna(subset=["post_dt_local", column]).sort_values("post_dt_local")
    return px.line(
        clean,
        x="post_dt_local",
        y=column,
        markers=True,
        title=title,
        hover_data=["shortcode", "post_type"],
        labels={"post_dt_local": "Post Date", column: label},
        color_discrete_sequence=[color],
    )


def top_posts_bar(df: pd.DataFrame, column: str, title: str, label: str, color: str = "#00C49F"):
    top = df.dropna(subset=[column]).sort_values(column, ascending=False).head(10).copy()
    top["short_label"] = top["shortcode"].fillna(top["post_id"].fillna("post")).astype(str)
    return px.bar(
        top.sort_values(column, ascending=True),
        x=column,
        y="short_label",
        orientation="h",
        title=title,
        hover_data=["post_date_only", "post_type", "post_url"],
        labels={column: label, "short_label": "Post"},
        color_discrete_sequence=[color],
    )


def weekday_engagement_chart(weekday_df: pd.DataFrame):
    return px.bar(
        weekday_df,
        x="weekday",
        y="median_engagement",
        text="posts",
        title="Median Engagement by Weekday (Bar label = post count)",
        labels={"weekday": "Weekday", "median_engagement": "Median Engagement"},
        color="sufficient_sample",
    )


def hourly_engagement_chart(hour_df: pd.DataFrame):
    return px.bar(
        hour_df,
        x="hour_label",
        y="median_engagement",
        text="posts",
        title="Median Engagement by Posting Hour (Bar label = post count)",
        labels={"hour_label": "Hour", "median_engagement": "Median Engagement"},
        color="sufficient_sample",
    )


def day_hour_heatmap(heatmap_df: pd.DataFrame):
    return px.imshow(
        heatmap_df,
        aspect="auto",
        title="Day vs. Hour Median Engagement Heatmap",
        labels={"x": "Hour of Day", "y": "Weekday", "color": "Median Eng."},
        color_continuous_scale="Viridis",
    )


def content_type_comparison_chart(ctype_df: pd.DataFrame):
    return px.bar(
        ctype_df,
        x="post_type",
        y="median_engagement",
        text="posts",
        color="post_type",
        title="Median Engagement by Content Type (Bar label = post count)",
        labels={"post_type": "Content Type", "median_engagement": "Median Engagement"},
    )


def top_hashtags_frequency_chart(hashtags_df: pd.DataFrame):
    top = hashtags_df.head(20).sort_values("frequency", ascending=True)
    return px.bar(
        top,
        x="frequency",
        y="hashtag",
        orientation="h",
        title="Top 20 Hashtags by Usage Frequency",
        labels={"frequency": "Posts Used", "hashtag": "Hashtag"},
    )


def top_hashtags_engagement_chart(hashtags_df: pd.DataFrame, min_sample: int = 5):
    eligible = hashtags_df[
        (hashtags_df["frequency"] >= min_sample) & hashtags_df["median_engagement"].notna()
    ].sort_values("median_engagement", ascending=False).head(20)
    return px.bar(
        eligible.sort_values("median_engagement", ascending=True),
        x="median_engagement",
        y="hashtag",
        orientation="h",
        title=f"Top Hashtags by Median Engagement (min {min_sample} posts)",
        labels={"median_engagement": "Median Engagement", "hashtag": "Hashtag"},
    )


def caption_length_scatter(df: pd.DataFrame):
    clean = df.dropna(subset=["engagement_total"])
    return px.scatter(
        clean,
        x="caption_word_count",
        y="engagement_total",
        color="caption_length_group",
        hover_data=["shortcode", "hashtag_count", "emoji_count"],
        title="Caption Length (Words) vs. Total Engagement",
        labels={"caption_word_count": "Caption Word Count", "engagement_total": "Total Engagement"},
    )


def outlier_box_chart(scored_df: pd.DataFrame):
    return px.box(
        scored_df,
        y="engagement_total",
        points="all",
        hover_data=["shortcode", "post_date_only", "percentile_rank", "outlier_score"],
        title="Engagement Distribution & Outlier Detection",
        labels={"engagement_total": "Total Engagement"},
    )


def comparison_bar(comp_df: pd.DataFrame, metric_col: str, title: str, color_map: dict[str, str]):
    clean = comp_df.dropna(subset=[metric_col])
    return px.bar(
        clean,
        x="profile",
        y=metric_col,
        color="profile",
        color_discrete_map=color_map,
        text=metric_col,
        title=title,
        labels={"profile": "Profile"},
    )


def comparison_trend_chart(posts_df: pd.DataFrame, metric_col: str, title: str, color_map: dict[str, str]):
    clean = posts_df.dropna(subset=["post_dt_local", metric_col]).copy()
    monthly = (
        clean.groupby(["profile_label", "month_label"], as_index=False)[metric_col]
        .median()
        .sort_values("month_label")
    )
    return px.line(
        monthly,
        x="month_label",
        y=metric_col,
        color="profile_label",
        color_discrete_map=color_map,
        markers=True,
        title=title,
        labels={"month_label": "Month", metric_col: f"Median {metric_col}", "profile_label": "Profile"},
    )


def comparison_content_type_chart(posts_df: pd.DataFrame, color_map: dict[str, str]):
    grouped = (
        posts_df.groupby(["profile_label", "post_type"], as_index=False)
        .size()
        .rename(columns={"size": "posts"})
    )
    return px.bar(
        grouped,
        x="post_type",
        y="posts",
        color="profile_label",
        color_discrete_map=color_map,
        barmode="group",
        title="Content Type Distribution Across Profiles",
        labels={"post_type": "Content Type", "posts": "Posts", "profile_label": "Profile"},
    )


def comparison_weekday_chart(posts_df: pd.DataFrame, weekday_order: list[str], color_map: dict[str, str]):
    clean = posts_df.dropna(subset=["weekday", "engagement_total"])
    grouped = clean.groupby(["profile_label", "weekday"], as_index=False)["engagement_total"].median()
    grouped["weekday"] = pd.Categorical(grouped["weekday"], categories=weekday_order, ordered=True)
    grouped = grouped.sort_values("weekday")
    return px.line(
        grouped,
        x="weekday",
        y="engagement_total",
        color="profile_label",
        color_discrete_map=color_map,
        markers=True,
        title="Median Engagement by Weekday Comparison",
        labels={"weekday": "Weekday", "engagement_total": "Median Engagement", "profile_label": "Profile"},
    )


def comparison_hour_chart(posts_df: pd.DataFrame, color_map: dict[str, str]):
    clean = posts_df.dropna(subset=["hour", "engagement_total"])
    grouped = clean.groupby(["profile_label", "hour"], as_index=False)["engagement_total"].median()
    grouped = grouped.sort_values("hour")
    return px.line(
        grouped,
        x="hour",
        y="engagement_total",
        color="profile_label",
        color_discrete_map=color_map,
        markers=True,
        title="Median Engagement by Posting Hour Comparison",
        labels={"hour": "Hour of Day", "engagement_total": "Median Engagement", "profile_label": "Profile"},
    )


def comparison_hashtag_chart(posts_df: pd.DataFrame, color_map: dict[str, str]):
    rows = []
    for _, row in posts_df.iterrows():
        label = row["profile_label"]
        for tag in (row["hashtags"] if isinstance(row["hashtags"], list) else []):
            rows.append({"profile_label": label, "hashtag": tag})
    if not rows:
        return None
    tdf = pd.DataFrame(rows)
    top_tags = tdf["hashtag"].value_counts().head(12).index.tolist()
    filtered = tdf[tdf["hashtag"].isin(top_tags)]
    grouped = filtered.groupby(["profile_label", "hashtag"], as_index=False).size().rename(columns={"size": "count"})
    return px.bar(
        grouped,
        x="hashtag",
        y="count",
        color="profile_label",
        color_discrete_map=color_map,
        barmode="group",
        title="Top Shared Hashtags Usage Comparison",
        labels={"hashtag": "Hashtag", "count": "Posts", "profile_label": "Profile"},
    )
