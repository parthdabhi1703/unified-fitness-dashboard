# components/instagram_ui.py
"""Universal multi-profile Instagram Analytics & Competitive Intelligence UI."""

from __future__ import annotations

import logging
import os
from typing import Any

import pandas as pd
import streamlit as st

from analytics.instagram_analytics import (
    WEEKDAY_ORDER,
    build_multi_profile_comparison,
    build_profile_color_map,
    compute_account_overview,
    compute_caption_analysis,
    compute_content_type_analysis,
    compute_data_quality_report,
    compute_hashtag_intelligence,
    compute_outlier_analysis,
    compute_posting_patterns,
    filter_complete_posts,
    filter_posts_by_date,
    generate_smart_insights,
    posts_to_ig_dataframe,
)
from analytics.reports import (
    excel_export_available,
    generate_csv_bytes,
    generate_excel_bytes,
)
from collectors.instagram_collector import fetch_meta_graph_profile, get_meta_api_status
from collectors.universal_ig_importer import (
    STANDARD_FIELDS,
    auto_detect_column_mapping,
    process_csv_uploads,
    read_csv_safely,
)
from components.ig_charts import (
    caption_length_scatter,
    comparison_bar,
    comparison_content_type_chart,
    comparison_hashtag_chart,
    comparison_hour_chart,
    comparison_trend_chart,
    comparison_weekday_chart,
    content_type_comparison_chart,
    day_hour_heatmap,
    distribution_hist,
    hourly_engagement_chart,
    metric_over_time_chart,
    outlier_box_chart,
    top_hashtags_engagement_chart,
    top_hashtags_frequency_chart,
    top_posts_bar,
    weekday_engagement_chart,
)
from components.kpi_cards import render_kpi_row
from database.instagram_db import (
    create_profile,
    delete_import_batch,
    delete_profile,
    init_instagram_db,
    list_import_batches,
    list_profile_posts,
    list_profile_snapshots,
    list_profiles,
    record_profile_snapshot,
    save_analysis_run,
    update_profile,
    upsert_imported_posts,
)

logger = logging.getLogger(__name__)

IG_SECTIONS = [
    "Dashboard Overview",
    "Profile Manager",
    "Individual Profile Analytics",
    "Competitive Intelligence",
    "Import Center",
    "Data Quality",
    "Export Reports",
]

COMMON_TIMEZONES = ["Asia/Kolkata", "UTC", "America/New_York", "America/Los_Angeles", "Europe/London", "Asia/Dubai"]


def _fmt_num(value: Any, decimals: int = 0) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "Unavailable"
    if decimals == 0:
        return f"{int(round(float(value))):,}"
    return f"{float(value):,.{decimals}f}"


def _profile_selector_map(profiles: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        f"@{p['username']} ({p.get('stored_posts', 0)} posts)": p
        for p in profiles
    }


def _render_overview(profiles: list[dict[str, Any]]) -> None:
    st.subheader("Instagram Intelligence Overview")
    all_posts = list_profile_posts()
    batches = list_import_batches()
    total_followers = sum(int(p["followers"]) for p in profiles if p.get("followers") is not None)
    has_any_followers = any(p.get("followers") is not None for p in profiles)

    render_kpi_row([
        ("Tracked Profiles", len(profiles), None),
        ("Unique Posts Stored", len(all_posts), None),
        ("Import Batches", len(batches), None),
        ("Total Recorded Followers", f"{total_followers:,}" if has_any_followers else "Unavailable", None),
    ])

    st.divider()
    if not profiles:
        st.info("No profiles created yet. Open **Profile Manager** to add your first Instagram account.")
        return

    rows = []
    for p in profiles:
        rows.append({
            "Username": f"@{p['username']}",
            "Display Name": p.get("display_name") or f"@{p['username']}",
            "Category": p.get("profile_category") or "--",
            "Followers": p.get("followers"),
            "Followers Updated": str(p["followers_updated_at"])[:10] if p.get("followers_updated_at") else None,
            "Posts Stored": p.get("stored_posts", 0),
            "Import Batches": p.get("import_batches", 0),
            "Timezone": p.get("timezone") or "Asia/Kolkata",
            "Profile URL": p.get("profile_url"),
        })
    st.dataframe(
        pd.DataFrame(rows),
        use_container_width=True,
        hide_index=True,
        column_config={"Profile URL": st.column_config.LinkColumn("Profile URL")},
    )

    st.info(
        "Tip: Use **Import Center** to upload one or multiple overlapping CSV exports "
        "(duplicates are automatically merged by Shortcode → Canonical URL → Post ID)."
    )


def _render_profile_manager(profiles: list[dict[str, Any]]) -> None:
    st.subheader("Profile Manager")

    tab_create, tab_edit, tab_batches, tab_api = st.tabs([
        "Create Profile",
        "Edit & Snapshots",
        "Import History & Cleanup",
        "Official Meta API",
    ])

    with tab_create:
        with st.form("ig_create_profile_form"):
            c1, c2, c3 = st.columns(3)
            new_user = c1.text_input("Username *", placeholder="e.g. sthiroot.in")
            new_name = c2.text_input("Display Name", placeholder="e.g. STHIROOT")
            new_tz = c3.selectbox("Default Timezone", COMMON_TIMEZONES, index=0)

            c4, c5, c6 = st.columns(3)
            new_url = c4.text_input("Profile URL (optional)", placeholder="https://www.instagram.com/handle/")
            new_cat = c5.text_input("Category (optional)", placeholder="Health & Wellness")
            new_followers = c6.number_input("Followers (optional, 0=skip)", min_value=0, step=1, value=0)

            new_bio = st.text_area("Bio / Notes (optional)", height=70)
            if st.form_submit_button("Create Profile", type="primary"):
                try:
                    pid = create_profile(
                        username=new_user,
                        display_name=new_name or None,
                        profile_url=new_url or None,
                        profile_category=new_cat or None,
                        bio=new_bio or None,
                        followers=int(new_followers) if new_followers > 0 else None,
                        timezone_name=new_tz,
                    )
                    st.success(f"Created profile @{new_user.strip().lstrip('@').lower()} (ID {pid}).")
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))

    with tab_edit:
        if not profiles:
            st.info("Create a profile first.")
        else:
            pmap = _profile_selector_map(profiles)
            choice = st.selectbox("Select Profile to Edit", list(pmap.keys()), key="edit_prof_sel")
            prof = pmap[choice]

            with st.form(f"ig_edit_prof_{prof['id']}"):
                ec1, ec2, ec3 = st.columns(3)
                e_user = ec1.text_input("Username", value=prof["username"])
                e_name = ec2.text_input("Display Name", value=prof.get("display_name") or "")
                tz_idx = COMMON_TIMEZONES.index(prof.get("timezone")) if prof.get("timezone") in COMMON_TIMEZONES else 0
                e_tz = ec3.selectbox("Timezone", COMMON_TIMEZONES, index=tz_idx)

                ec4, ec5, ec6 = st.columns(3)
                e_url = ec4.text_input("Profile URL", value=prof.get("profile_url") or "")
                e_cat = ec5.text_input("Category", value=prof.get("profile_category") or "")
                e_foll_str = ec6.text_input(
                    "Follower Count (blank = unavailable)",
                    value="" if prof.get("followers") is None else str(prof["followers"]),
                )

                ec7, ec8 = st.columns(2)
                e_follow_str = ec7.text_input(
                    "Following Count (blank = unavailable)",
                    value="" if prof.get("following") is None else str(prof["following"]),
                )
                e_posts_str = ec8.text_input(
                    "Total Posts Count (blank = unavailable)",
                    value="" if prof.get("posts_count") is None else str(prof["posts_count"]),
                )
                e_notes = st.text_area("Notes / Bio", value=prof.get("notes") or "", height=65)

                if st.form_submit_button("Save Profile Changes", type="primary"):
                    try:
                        def _opt_int(raw: str) -> int | None:
                            txt = raw.strip()
                            return None if not txt else int(txt.replace(",", ""))

                        update_profile(
                            profile_id=prof["id"],
                            username=e_user,
                            display_name=e_name,
                            profile_url=e_url,
                            profile_category=e_cat,
                            followers=_opt_int(e_foll_str),
                            following=_opt_int(e_follow_str),
                            posts_count=_opt_int(e_posts_str),
                            timezone_name=e_tz,
                            notes=e_notes,
                        )
                        st.success("Profile updated.")
                        st.rerun()
                    except ValueError as err:
                        st.error(f"Validation error: {err}")

            st.divider()
            st.markdown("#### Record Follower Snapshot")
            with st.form(f"ig_snap_form_{prof['id']}"):
                sc1, sc2, sc3, sc4 = st.columns(4)
                s_date = sc1.date_input("Snapshot Date")
                s_foll = sc2.text_input("Followers", placeholder="e.g. 2500")
                s_following = sc3.text_input("Following (optional)")
                s_posts = sc4.text_input("Posts (optional)")
                s_notes = st.text_input("Observation Notes (optional)")
                if st.form_submit_button("Save Follower Snapshot"):
                    try:
                        def _oi(v: str) -> int | None:
                            t = v.strip()
                            return None if not t else int(t.replace(",", ""))

                        record_profile_snapshot(
                            profile_id=prof["id"],
                            snapshot_date=s_date.isoformat(),
                            followers=_oi(s_foll),
                            following=_oi(s_following),
                            posts_count=_oi(s_posts),
                            data_source="manual_public_observation",
                            notes=s_notes,
                        )
                        st.success(f"Snapshot recorded for @{prof['username']} ({s_date.isoformat()}).")
                        st.rerun()
                    except ValueError as err:
                        st.error(f"Could not save snapshot: {err}")

            snaps = list_profile_snapshots(prof["id"])
            if snaps:
                st.dataframe(
                    pd.DataFrame(snaps)[["snapshot_date", "followers", "following", "posts_count", "data_source", "notes"]],
                    use_container_width=True,
                    hide_index=True,
                )

            with st.expander("Danger Zone: Delete Profile"):
                confirm_del_prof = st.checkbox(
                    f"I confirm permanently deleting @{prof['username']} and all its imported posts.",
                    key=f"confirm_del_prof_{prof['id']}",
                )
                if st.button("Delete Profile", disabled=not confirm_del_prof, key=f"btn_del_prof_{prof['id']}"):
                    delete_profile(prof["id"])
                    st.warning(f"Deleted profile @{prof['username']}.")
                    st.rerun()

    with tab_batches:
        batches = list_import_batches()
        if not batches:
            st.info("No CSV import batches stored yet.")
        else:
            bdf = pd.DataFrame([
                {
                    "Batch ID": b["id"],
                    "Profile": f"@{b['profile_username']}",
                    "Label": b["batch_label"],
                    "Files": ", ".join(b.get("filenames") or []),
                    "Raw Rows": b["raw_rows"],
                    "Unique Posts": b["unique_posts"],
                    "Duplicates": b["duplicate_rows"],
                    "Merged": b["merged_records"],
                    "Conflicts": b["conflicting_records"],
                    "Invalid": b["invalid_records"],
                    "Imported At": str(b["imported_at"])[:19].replace("T", " "),
                }
                for b in batches
            ])
            st.dataframe(bdf, use_container_width=True, hide_index=True)

            del_choice = st.selectbox(
                "Select Batch to Delete",
                [b["id"] for b in batches],
                format_func=lambda bid: f"Batch #{bid}",
                key="del_batch_select",
            )
            confirm_batch = st.checkbox(
                f"Confirm deleting Batch #{del_choice} and posts created exclusively by it.",
                key="confirm_del_batch",
            )
            if st.button("Delete Selected Batch", disabled=not confirm_batch):
                removed = delete_import_batch(int(del_choice))
                st.success(f"Deleted Batch #{del_choice} ({removed} post record(s) removed).")
                st.rerun()

    with tab_api:
        api_status = get_meta_api_status()
        if api_status["configured"]:
            st.success(api_status["message"])
            ig_user_id = st.text_input("Instagram Business/Creator Account ID", value=os.getenv("INSTAGRAM_IG_USER_ID", ""))
            if profiles:
                pmap = _profile_selector_map(profiles)
                target_label = st.selectbox("Link API Snapshot to Profile", list(pmap.keys()), key="meta_api_prof")
                if st.button("Sync via Official Meta Graph API"):
                    try:
                        snap = fetch_meta_graph_profile(ig_user_id)
                        record_profile_snapshot(
                            profile_id=pmap[target_label]["id"],
                            snapshot_date=snap["snapshot_date"],
                            followers=snap.get("followers"),
                            following=snap.get("following"),
                            posts_count=snap.get("posts_count"),
                            data_source="meta_graph_api",
                            notes=snap.get("notes", ""),
                        )
                        st.success("Synced official Meta Graph API snapshot.")
                    except Exception as api_err:
                        logger.exception("Meta API sync failed: %s", api_err)
                        st.error(f"Meta Graph API error: {api_err}")
        else:
            st.info(api_status["message"])
            st.caption("Authorized scraping bypasses are not implemented. Use CSV imports or official Meta Graph API credentials.")


def _render_import_center(profiles: list[dict[str, Any]]) -> None:
    st.subheader("Universal CSV Import Center")
    st.caption(
        "Supports single or multiple overlapping Instagram CSV exports with automatic "
        "column mapping, manual override, and strict deduplication: "
        "1. Shortcode → 2. Canonical Post URL → 3. Post ID (never filename)."
    )

    uploaded_files = st.file_uploader(
        "Upload one or more Instagram CSV exports",
        type=["csv"],
        accept_multiple_files=True,
        key="universal_ig_uploader",
    )
    if not uploaded_files:
        st.info("Upload CSV files to preview auto-detected column mappings and deduplication stats.")
        return

    file_tuples: list[tuple[str, bytes]] = [(f.name, f.getvalue()) for f in uploaded_files]

    # Preview headers from first file for optional manual mapping override
    preview_df = read_csv_safely(file_tuples[0][1])
    raw_columns = list(preview_df.columns)
    auto_map = auto_detect_column_mapping(raw_columns)

    with st.expander("Column Mapping (Auto-Detected — Override Any Field)", expanded=False):
        st.caption(
            "Automatically maps aliases such as `likes`/`like_count`, `views`/`plays`, "
            "`date_created`/`timestamp`, `shortcode`/`post_id`/`id`, `url`/`permalink`, etc. "
            "Raw numeric columns are preferred over formatted equivalents."
        )
        override_map: dict[str, str | None] = {}
        options = ["(Unmapped)"] + raw_columns
        cols = st.columns(3)
        for idx, field in enumerate(STANDARD_FIELDS):
            detected = auto_map.get(field)
            default_idx = options.index(detected) if detected in options else 0
            picked = cols[idx % 3].selectbox(
                field,
                options,
                index=default_idx,
                key=f"map_{field}_{file_tuples[0][0]}",
            )
            override_map[field] = None if picked == "(Unmapped)" else picked

    # Only pass manual override if the user changed something (otherwise auto-detect per file!)
    manual_override = override_map if override_map != auto_map else None

    consolidated, stats = process_csv_uploads(
        file_tuples,
        column_mapping=manual_override,
        data_source="csv_import",
    )

    st.markdown("#### Consolidation Preview")
    render_kpi_row([
        ("Files Uploaded", stats["files_uploaded"], None),
        ("Total Raw Rows", stats["raw_rows"], None),
        ("Unique Posts", stats["unique_posts"], None),
        ("Duplicate Rows", stats["duplicate_rows"], None),
    ])
    render_kpi_row([
        ("Merged Records", stats["merged_records"], None),
        ("Conflicting Records", stats["conflicting_records"], None),
        ("Invalid Records", stats["invalid_records"], None),
        (
            "Detected Username(s)",
            ", ".join(f"@{u}" for u in stats["detected_usernames"]) or "None",
            None,
        ),
    ])

    if stats["conflicts"]:
        with st.expander(f"View Conflict Resolution Log ({len(stats['conflicts'])})"):
            st.caption(
                "Strategy: never overwrite valid values with blanks; on conflicting non-null "
                "metrics prefer the newer collection_date (or higher count on tie)."
            )
            st.dataframe(pd.DataFrame(stats["conflicts"]).head(200), use_container_width=True, hide_index=True)

    if stats["invalid_details"]:
        with st.expander(f"View Invalid / Skipped Rows ({stats['invalid_records']})"):
            st.dataframe(pd.DataFrame(stats["invalid_details"]), use_container_width=True, hide_index=True)

    st.divider()
    st.markdown("#### Confirm Target Profile & Import")

    detected_primary = stats["detected_usernames"][0] if stats["detected_usernames"] else None
    mode_options = ["Existing Profile", "Create New Profile"] if profiles else ["Create New Profile"]
    target_mode = st.radio("Destination", mode_options, horizontal=True)

    selected_profile_id: int | None = None
    new_username_val = detected_primary or ""
    if target_mode == "Existing Profile":
        pmap = _profile_selector_map(profiles)
        labels = list(pmap.keys())
        default_idx = 0
        if detected_primary:
            for i, p in enumerate(pmap.values()):
                if p["username"].lower() == detected_primary.lower():
                    default_idx = i
                    break
        picked_label = st.selectbox("Confirm Profile", labels, index=default_idx)
        selected_profile_id = pmap[picked_label]["id"]
    else:
        nc1, nc2 = st.columns(2)
        new_username_val = nc1.text_input("New Profile Username", value=detected_primary or "")
        new_disp = nc2.text_input("Display Name (optional)", value="")

    batch_label = st.text_input(
        "Import Batch Label (optional)",
        value=f"{stats['files_uploaded']} CSV export(s) — {stats['unique_posts']} unique posts",
    )

    if st.button("Confirm & Merge Into Database", type="primary", disabled=stats["unique_posts"] == 0):
        try:
            if target_mode == "Create New Profile":
                selected_profile_id = create_profile(
                    username=new_username_val,
                    display_name=new_disp or None,
                )
            assert selected_profile_id is not None
            batch_id, result = upsert_imported_posts(
                profile_id=selected_profile_id,
                consolidated_posts=consolidated,
                import_stats=stats,
                batch_label=batch_label,
                filenames=[name for name, _ in file_tuples],
                column_mapping=manual_override or auto_map,
                data_source="csv_import",
            )
            st.success(
                f"Batch #{batch_id} saved! Inserted: **{result['db_inserted']}** new posts | "
                f"Merged: **{result['db_merged']}** existing | Unchanged: **{result['db_unchanged']}** | "
                f"Conflicts logged: **{result['conflicting_records']}**."
            )
        except Exception as err:
            logger.exception("Universal CSV import failed: %s", err)
            st.error(f"Import failed: {err}")


def _render_individual_analytics(profiles: list[dict[str, Any]]) -> None:
    if not profiles:
        st.info("No profiles available. Create a profile and import CSV data first.")
        return

    pmap = _profile_selector_map(profiles)
    c_sel, c_tz, c_min = st.columns([2, 1, 1])
    prof = pmap[c_sel.selectbox("Select Profile", list(pmap.keys()), key="ind_prof_sel")]
    tz_idx = COMMON_TIMEZONES.index(prof.get("timezone")) if prof.get("timezone") in COMMON_TIMEZONES else 0
    tz_name = c_tz.selectbox("Timezone", COMMON_TIMEZONES, index=tz_idx, key="ind_tz_sel")
    min_sample = int(c_min.number_input("Min Sample Size", min_value=2, max_value=30, value=3, step=1))

    raw_posts = list_profile_posts(profile_id=prof["id"])
    df = posts_to_ig_dataframe(raw_posts, tz_name=tz_name)
    if df.empty:
        st.info(f"No posts stored for @{prof['username']} yet. Upload exports in **Import Center**.")
        return

    valid_dates = df["post_date_only"].dropna()
    date_range = None
    if len(valid_dates) > 0:
        min_d, max_d = valid_dates.min(), valid_dates.max()
        picked = st.date_input("Post Date Range", value=(min_d, max_d), min_value=min_d, max_value=max_d, key="ind_date_rng")
        if isinstance(picked, tuple) and len(picked) == 2:
            date_range = picked
    df = filter_posts_by_date(df, date_range)
    if df.empty:
        st.warning("No posts match the selected date range.")
        return

    overview = compute_account_overview(
        df,
        username=f"@{prof['username']}",
        followers=prof.get("followers"),
        followers_updated_at=prof.get("followers_updated_at"),
    )

    tabs = st.tabs([
        "A. Account Overview",
        "B. Post Performance",
        "C. Posting Patterns",
        "D. Content Types",
        "E. Hashtags",
        "F. Captions",
        "G. Outliers & Insights",
    ])

    with tabs[0]:
        render_kpi_row([
            ("Username", overview["username"], None),
            ("Followers", _fmt_num(overview["followers"]), None),
            ("Posts Analyzed", overview["total_posts"], None),
            ("Date Span", f"{overview['first_post_date'] or '--'} → {overview['last_post_date'] or '--'}", None),
        ])
        render_kpi_row([
            ("Total Likes", _fmt_num(overview["total_likes"]), None),
            ("Total Comments", _fmt_num(overview["total_comments"]), None),
            ("Total Views", _fmt_num(overview["total_views"]), None),
            (
                "Engagement Rate (%)",
                f"{overview['follower_engagement_rate_pct']}%" if overview["follower_engagement_rate_pct"] is not None else "Unavailable",
                None,
            ),
        ])
        st.caption(f"Engagement Rate basis: **{overview['engagement_rate_basis']}**")
        render_kpi_row([
            ("Avg / Median Likes", f"{_fmt_num(overview['avg_likes'], 1)} / {_fmt_num(overview['median_likes'], 1)}", None),
            ("Avg / Median Comments", f"{_fmt_num(overview['avg_comments'], 1)} / {_fmt_num(overview['median_comments'], 1)}", None),
            ("Avg Total Engagement", _fmt_num(overview["avg_engagement"], 1), None),
            ("Median Total Engagement", _fmt_num(overview["median_engagement"], 1), None),
        ])

    with tabs[1]:
        c1, c2 = st.columns(2)
        c1.plotly_chart(distribution_hist(df, "likes", "Likes Distribution", "Likes"), use_container_width=True)
        c2.plotly_chart(distribution_hist(df, "comments", "Comments Distribution", "Comments", "#00C49F"), use_container_width=True)
        c3, c4 = st.columns(2)
        c3.plotly_chart(distribution_hist(df, "engagement_total", "Engagement Distribution", "Total Engagement", "#FF8042"), use_container_width=True)
        if df["views"].notna().any():
            c4.plotly_chart(distribution_hist(df, "views", "Views Distribution", "Views", "#AF52DE"), use_container_width=True)
        else:
            c4.info("Views data unavailable for this profile.")

        st.plotly_chart(metric_over_time_chart(df, "engagement_total", "Engagement Over Time", "Total Engagement", "#FF8042"), use_container_width=True)
        t1, t2 = st.columns(2)
        t1.plotly_chart(metric_over_time_chart(df, "likes", "Likes Over Time", "Likes", "#4F8BF9"), use_container_width=True)
        t2.plotly_chart(metric_over_time_chart(df, "comments", "Comments Over Time", "Comments", "#00C49F"), use_container_width=True)

        p1, p2, p3 = st.columns(3)
        p1.plotly_chart(top_posts_bar(df, "likes", "Top 10 Posts by Likes", "Likes", "#4F8BF9"), use_container_width=True)
        p2.plotly_chart(top_posts_bar(df, "comments", "Top 10 Posts by Comments", "Comments", "#00C49F"), use_container_width=True)
        p3.plotly_chart(top_posts_bar(df, "engagement_total", "Top 10 Posts by Engagement", "Total Engagement", "#FF8042"), use_container_width=True)

        st.markdown("#### All Posts (Sortable)")
        show_cols = [c for c in ["post_date_only", "shortcode", "post_type", "likes", "comments", "views", "engagement_total", "hashtag_count", "post_url"] if c in df.columns]
        st.dataframe(
            df[show_cols].sort_values("post_date_only", ascending=False),
            use_container_width=True,
            hide_index=True,
            column_config={"post_url": st.column_config.LinkColumn("Instagram Link")},
        )

    with tabs[2]:
        pat = compute_posting_patterns(df, min_sample=min_sample)
        render_kpi_row([
            ("Best Weekday (median)", f"{pat['best_weekday']['weekday']} ({pat['best_weekday']['posts']} posts)" if pat["best_weekday"] else "Insufficient sample", None),
            ("Best Hour (median)", f"{pat['best_hour']['hour_label']} ({pat['best_hour']['posts']} posts)" if pat["best_hour"] else "Insufficient sample", None),
            ("Posts / Week", _fmt_num(pat["posts_per_week"], 2), None),
            ("Posts / Month", _fmt_num(pat["posts_per_month"], 2), None),
        ])
        if not pat["weekday_stats"].empty:
            st.plotly_chart(weekday_engagement_chart(pat["weekday_stats"]), use_container_width=True)
        if not pat["hour_stats"].empty:
            st.plotly_chart(hourly_engagement_chart(pat["hour_stats"]), use_container_width=True)
        if not pat["heatmap"].empty:
            st.plotly_chart(day_hour_heatmap(pat["heatmap"]), use_container_width=True)
        st.caption(f"Timezone: **{tz_name}**. Only slots with >= {min_sample} posts are eligible for recommendations.")

    with tabs[3]:
        ctype_df = compute_content_type_analysis(df)
        if ctype_df.empty:
            st.info("No content-type breakdown available.")
        else:
            st.dataframe(ctype_df, use_container_width=True, hide_index=True)
            st.plotly_chart(content_type_comparison_chart(ctype_df), use_container_width=True)
            st.caption("Posts without an explicit format label or `/reel/` URL are marked **Unknown** (never guessed).")

    with tabs[4]:
        hdata = compute_hashtag_intelligence(df, min_sample=max(min_sample, 5))
        hdf = hdata["hashtags"]
        if hdf.empty:
            st.info("No hashtags found in captions for this profile.")
        else:
            h1, h2 = st.columns(2)
            h1.plotly_chart(top_hashtags_frequency_chart(hdf), use_container_width=True)
            h2.plotly_chart(top_hashtags_engagement_chart(hdf, min_sample=max(min_sample, 5)), use_container_width=True)

            search = st.text_input("Search Hashtags", placeholder="e.g. ayurveda")
            view_hdf = hdf[hdf["hashtag"].str.contains(search.strip().lower(), na=False)] if search.strip() else hdf
            st.dataframe(view_hdf, use_container_width=True, hide_index=True)

            if not hdata["co_occurrences"].empty:
                st.markdown("#### Top Hashtag Co-Occurrences")
                st.dataframe(hdata["co_occurrences"], use_container_width=True, hide_index=True)
            if not hdata["by_hashtag_count"].empty:
                st.markdown("#### Performance by Hashtag Count")
                st.dataframe(hdata["by_hashtag_count"], use_container_width=True, hide_index=True)
            st.caption("Hashtag statistics show co-occurrence and association only — they do not establish causality.")

    with tabs[5]:
        cap_df = compute_caption_analysis(df)
        if not cap_df.empty:
            st.dataframe(cap_df, use_container_width=True, hide_index=True)
            st.plotly_chart(caption_length_scatter(df), use_container_width=True)

    with tabs[6]:
        out = compute_outlier_analysis(df)
        if out["median"] is None:
            st.info("Insufficient engagement metrics for outlier analysis.")
        else:
            render_kpi_row([
                ("Median Engagement", _fmt_num(out["median"], 1), None),
                ("Mean Engagement", _fmt_num(out["mean"], 1), None),
                ("Above / Below Median", f"{out['above_median_count']} / {out['below_median_count']}", None),
                ("High Outliers (>Q3+1.5·IQR)", len(out["outliers_df"]), None),
            ])
            st.plotly_chart(outlier_box_chart(out["scored_df"]), use_container_width=True)
            o1, o2 = st.columns(2)
            with o1:
                st.markdown("#### Highest Performing Posts")
                st.dataframe(out["highest_df"][["shortcode", "post_date_only", "engagement_total", "percentile_rank", "outlier_score"]], use_container_width=True, hide_index=True)
            with o2:
                st.markdown("#### Lowest Performing Posts")
                st.dataframe(out["lowest_df"][["shortcode", "post_date_only", "engagement_total", "percentile_rank", "outlier_score"]], use_container_width=True, hide_index=True)

        st.divider()
        st.markdown("#### Smart Insights (Non-Causal)")
        insights = generate_smart_insights(df, min_sample=min_sample)
        if insights:
            st.dataframe(pd.DataFrame(insights), use_container_width=True, hide_index=True)
        else:
            st.caption("Collect more dated posts or engagement data to generate sample-backed insights.")


def _render_competitive_intelligence(profiles: list[dict[str, Any]]) -> None:
    st.subheader("Instagram Competitive Intelligence")
    if len(profiles) < 2:
        st.info("Create at least two Instagram profiles and import data to compare them side by side.")
        return

    pmap = _profile_selector_map(profiles)
    default_labels = list(pmap.keys())[: min(3, len(pmap))]
    picked_labels = st.multiselect("Select 2+ Profiles to Compare", list(pmap.keys()), default=default_labels)
    if len(picked_labels) < 2:
        st.warning("Select at least two profiles to run a comparison.")
        return

    selected_profiles = [pmap[lbl] for lbl in picked_labels]
    selected_ids = [p["id"] for p in selected_profiles]
    raw_posts = list_profile_posts(profile_ids=selected_ids)
    posts_df = posts_to_ig_dataframe(raw_posts)

    if not posts_df.empty:
        valid_dates = posts_df["post_date_only"].dropna()
        if len(valid_dates) > 0:
            min_d, max_d = valid_dates.min(), valid_dates.max()
            dr = st.date_input("Common Observation Window", value=(min_d, max_d), min_value=min_d, max_value=max_d, key="comp_date_rng")
            if isinstance(dr, tuple) and len(dr) == 2:
                posts_df = filter_posts_by_date(posts_df, dr)

    comp_df = build_multi_profile_comparison(selected_profiles, posts_df)
    color_map = build_profile_color_map(comp_df["profile"].tolist())

    st.caption(
        "**Fair Comparison Rules:** Raw engagement (`likes + comments + shares/saves`), "
        "follower-normalized ER (`Avg Engagement / Followers × 100`), and reach-normalized ER "
        "are kept strictly distinct. Engagement rate displays **Unavailable** when followers are absent."
    )
    st.dataframe(comp_df, use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    c1.plotly_chart(comparison_bar(comp_df, "followers", "Followers Comparison", color_map), use_container_width=True)
    c2.plotly_chart(comparison_bar(comp_df, "avg_likes", "Average Likes Comparison", color_map), use_container_width=True)

    c3, c4 = st.columns(2)
    c3.plotly_chart(comparison_bar(comp_df, "avg_comments", "Average Comments Comparison", color_map), use_container_width=True)
    c4.plotly_chart(comparison_bar(comp_df, "avg_engagement_raw", "Average Raw Engagement Comparison", color_map), use_container_width=True)

    c5, c6 = st.columns(2)
    c5.plotly_chart(comparison_bar(comp_df, "median_engagement_raw", "Median Raw Engagement Comparison", color_map), use_container_width=True)
    c6.plotly_chart(comparison_bar(comp_df, "posts_per_week", "Posting Frequency (Posts/Week)", color_map), use_container_width=True)

    if not posts_df.empty:
        st.plotly_chart(comparison_content_type_chart(posts_df, color_map), use_container_width=True)
        w1, w2 = st.columns(2)
        w1.plotly_chart(comparison_weekday_chart(posts_df, WEEKDAY_ORDER, color_map), use_container_width=True)
        w2.plotly_chart(comparison_hour_chart(posts_df, color_map), use_container_width=True)

        trend_metric = st.selectbox("Trend Metric", ["engagement_total", "likes", "comments", "views"])
        st.plotly_chart(comparison_trend_chart(posts_df, trend_metric, f"Monthly Trend ({trend_metric})", color_map), use_container_width=True)

        hfig = comparison_hashtag_chart(posts_df, color_map)
        if hfig is not None:
            st.plotly_chart(hfig, use_container_width=True)

        st.markdown("#### Top Posts Comparison")
        top_all = posts_df.dropna(subset=["engagement_total"]).sort_values("engagement_total", ascending=False).head(15)
        tcols = [c for c in ["profile_label", "shortcode", "post_date_only", "post_type", "likes", "comments", "engagement_total", "post_url"] if c in top_all.columns]
        st.dataframe(
            top_all[tcols],
            use_container_width=True,
            hide_index=True,
            column_config={"post_url": st.column_config.LinkColumn("Post Link")},
        )

    st.divider()
    st.markdown("#### Competitive Smart Insights (Non-Causal)")
    insights = generate_smart_insights(posts_df, comparison_df=comp_df)
    if insights:
        st.dataframe(pd.DataFrame(insights), use_container_width=True, hide_index=True)
    else:
        st.caption("Import more posts across multiple profiles to generate comparison insights.")

    if st.button("Save Analysis Snapshot to History"):
        save_analysis_run(
            analysis_type="comparison",
            summary=comp_df.to_dict(orient="records"),
            parameters={"profile_ids": selected_ids},
        )
        st.success("Comparison run recorded in `instagram_analysis_runs`.")


def _render_data_quality(profiles: list[dict[str, Any]]) -> None:
    st.subheader("Data Quality & Completeness")
    if not profiles:
        st.info("No profiles available yet.")
        return
    pmap = _profile_selector_map(profiles)
    prof = pmap[st.selectbox("Select Profile", list(pmap.keys()), key="dq_prof_sel")]
    posts = list_profile_posts(profile_id=prof["id"])
    batches = list_import_batches(profile_id=prof["id"])
    df = posts_to_ig_dataframe(posts)

    report = compute_data_quality_report(df, import_batches=batches, followers=prof.get("followers"))
    render_kpi_row([
        ("Posts Analyzed", report["total_posts"], None),
        ("Core Completeness", f"{report['completeness_pct']}%", None),
        ("Duplicates Merged", report["duplicate_count_from_batches"], None),
        ("Conflicts Logged", report["conflict_count_from_batches"], None),
    ])

    if report["checks"]:
        st.dataframe(pd.DataFrame(report["checks"]), use_container_width=True, hide_index=True)

    st.markdown("#### Non-Destructive Completeness Filter Preview")
    fc1, fc2, fc3, fc4 = st.columns(4)
    filtered = filter_complete_posts(
        df,
        require_likes=fc1.checkbox("Require likes"),
        require_comments=fc2.checkbox("Require comments"),
        require_dates=fc3.checkbox("Require timestamps"),
        require_captions=fc4.checkbox("Require captions"),
    )
    st.caption(f"Preview retains **{len(filtered)}** of **{len(df)}** posts (stored database rows are untouched).")


def _render_export_reports(profiles: list[dict[str, Any]]) -> None:
    st.subheader("Export Instagram Analytics Reports")
    if not profiles:
        st.info("No profiles available to export.")
        return

    pmap = _profile_selector_map(profiles)
    prof = pmap[st.selectbox("Select Profile", list(pmap.keys()), key="exp_prof_sel")]
    posts = list_profile_posts(profile_id=prof["id"])
    df = posts_to_ig_dataframe(posts, tz_name=prof.get("timezone") or "Asia/Kolkata")
    if df.empty:
        st.info("Import posts for this profile before exporting reports.")
        return

    slug = prof["username"].replace(".", "_")
    hdata = compute_hashtag_intelligence(df)["hashtags"]
    ctype = compute_content_type_analysis(df)
    pat = compute_posting_patterns(df)["weekday_stats"]
    dq = pd.DataFrame(compute_data_quality_report(df, list_import_batches(prof["id"]), prof.get("followers"))["checks"])

    c1, c2 = st.columns(2)
    with c1:
        st.download_button(
            "📥 Download Filtered Posts CSV",
            data=generate_csv_bytes(df),
            file_name=f"ig_{slug}_posts.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with c2:
        if excel_export_available():
            try:
                xlsx = generate_excel_bytes({
                    "Posts": df,
                    "Hashtags": hdata,
                    "Content Types": ctype,
                    "Weekday Patterns": pat,
                    "Data Quality": dq,
                })
                st.download_button(
                    "📊 Download Excel Analytics Workbook",
                    data=xlsx,
                    file_name=f"ig_{slug}_analytics.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )
            except Exception as err:
                logger.exception("IG Excel export failed: %s", err)
                st.error("Unable to generate Excel workbook. Check server logs.")
        else:
            st.info("Install `openpyxl` to enable `.xlsx` export.")


def render_universal_instagram_page() -> None:
    """Entry point rendering the reusable Universal Instagram Analytics platform."""
    init_instagram_db(seed_examples=True)
    st.title("📸 Universal Instagram Analytics & Competitive Intelligence")
    st.caption(
        "Reusable multi-profile analytics powered by user-provided CSV exports and authorized "
        "data sources. Automated scraping and private bypasses are strictly excluded."
    )

    section = st.radio(
        "Instagram Workspace",
        IG_SECTIONS,
        horizontal=True,
        key="ig_workspace_section",
    )
    st.divider()

    profiles = list_profiles()
    if section == "Dashboard Overview":
        _render_overview(profiles)
    elif section == "Profile Manager":
        _render_profile_manager(profiles)
    elif section == "Individual Profile Analytics":
        _render_individual_analytics(profiles)
    elif section == "Competitive Intelligence":
        _render_competitive_intelligence(profiles)
    elif section == "Import Center":
        _render_import_center(profiles)
    elif section == "Data Quality":
        _render_data_quality(profiles)
    elif section == "Export Reports":
        _render_export_reports(profiles)
