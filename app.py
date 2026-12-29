
# app.py
"""Unified Fitness Dashboard - Unified Digital Intelligence & Website Analytics Platform."""

import logging
import os

import pandas as pd
import streamlit as st

from analytics.comparison import (
    build_brand_comparison,
    build_crawl_trend_df,
    compare_previous_vs_latest,
)
from analytics.metrics import (
    apply_page_filters,
    compute_overall_kpis,
    compute_seo_breakdown,
    pages_to_dataframe,
)
from analytics.recommendations import generate_recommendations
from analytics.reports import (
    build_historical_comparison_df,
    build_issue_summary_df,
    excel_export_available,
    generate_csv_bytes,
    generate_excel_bytes,
    generate_pdf_report_bytes,
)
from collectors.instagram_collector import (
    fetch_meta_graph_profile,
    get_csv_template,
    get_meta_api_status,
    parse_instagram_csv,
)
from collectors.seo_analyzer import analyze_website
from collectors.website_crawler import crawl_website
from components.auth import render_sidebar_auth_controls, require_authentication
from components.charts import (
    average_score_by_brand_chart,
    brand_completeness_chart,
    content_length_distribution_chart,
    historical_score_trend_chart,
    http_status_chart,
    internal_links_chart,
    issue_breakdown_chart,
    seo_score_distribution_chart,
)
from components.kpi_cards import render_kpi_row
from config import APP_NAME, APP_VERSION, BRANDS, configure_logging
from database.db import (
    get_crawl_history,
    get_database_summary,
    get_instagram_snapshots,
    get_latest_crawl,
    get_latest_pages_all_brands,
    init_db,
    save_crawl_results,
    save_instagram_snapshot,
    sync_brands,
)

configure_logging()
logger = logging.getLogger(__name__)

# Optional env-var mapping for official Meta Instagram Graph API account IDs
META_ACCOUNT_ENV_KEYS = {
    "STHIROOT": "INSTAGRAM_IG_USER_ID_STHIROOT",
    "Meera Ayurveda": "INSTAGRAM_IG_USER_ID_MEERA_AYURVEDA",
    "Bellyvam": "INSTAGRAM_IG_USER_ID_BELLYVAM",
}


# =====================================================
# PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title=f"{APP_NAME} | Digital Intelligence",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


# =====================================================
# AUTHENTICATION & AUTHORIZATION GATE
# =====================================================

authorized_email = require_authentication(APP_NAME)


# =====================================================
# DATABASE & SESSION STATE
# =====================================================

try:
    init_db()
    sync_brands(BRANDS)
except Exception as db_error:
    logger.exception("Failed to initialize database: %s", db_error)
    st.error(f"Database initialization error: {db_error}")
    st.stop()

if "crawl_results" not in st.session_state:
    st.session_state.crawl_results = {}
    for brand_name in BRANDS:
        try:
            saved_result = get_latest_crawl(brand_name)
            if saved_result:
                st.session_state.crawl_results[brand_name] = saved_result
        except Exception as load_error:
            logger.exception(
                "Failed to load saved crawl results for %s: %s",
                brand_name,
                load_error,
            )


# =====================================================
# CUSTOM CSS
# =====================================================

st.markdown("""
<style>
.block-container {
    padding-top: 2rem;
    padding-bottom: 2rem;
    max-width: 1500px;
}

[data-testid="stMetric"] {
    background: rgba(128,128,128,0.08);
    padding: 18px;
    border-radius: 12px;
    border: 1px solid rgba(128,128,128,0.15);
}

.brand-card {
    padding: 20px;
    border-radius: 14px;
    border: 1px solid rgba(128,128,128,0.2);
    background: rgba(128,128,128,0.04);
    min-height: 125px;
}
</style>
""", unsafe_allow_html=True)


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def get_all_pages(brand_filter=None):
    """Return latest audited pages from SQLite (falling back to session state)."""
    try:
        return get_latest_pages_all_brands(brand_name=brand_filter)
    except Exception as error:
        logger.exception("Database query failed; using session state: %s", error)
        collected = []
        for brand_name, data in st.session_state.crawl_results.items():
            if brand_filter and brand_name != brand_filter:
                continue
            for item in data.get("audited_pages", []):
                collected.append({"brand": brand_name, **item})
        return collected


def get_brand_results(brand_name):
    """Return cached crawl results for a single brand."""
    return st.session_state.crawl_results.get(brand_name)


def format_timestamp(raw_ts):
    """Format ISO-8601 UTC timestamp for compact display."""
    if not raw_ts:
        return "Never"
    parsed = pd.to_datetime(raw_ts, errors="coerce", utc=True)
    if pd.isna(parsed):
        return str(raw_ts)
    return parsed.strftime("%Y-%m-%d %H:%M UTC")


# =====================================================
# SIDEBAR
# =====================================================

with st.sidebar:
    st.title("📊 Unified Fitness Dashboard")
    st.caption("Unified Digital Intelligence")

    st.divider()

render_sidebar_auth_controls(authorized_email)

with st.sidebar:
    selected_brand = st.selectbox(
        "Select Brand",
        ["All Brands"] + list(BRANDS.keys()),
    )

    st.divider()

    nav_page = st.radio(
        "Navigation",
        [
            "Overview",
            "Website Analytics",
            "Instagram Analytics",
            "SEO Audit",
            "Brand Comparison",
            "Reports",
        ],
    )

    st.divider()

    st.caption(f"Version {APP_VERSION}")
    st.caption("Portfolio MVP · Stages 1-5")


active_brand_filter = None if selected_brand == "All Brands" else selected_brand
brands_to_show = (
    BRANDS
    if selected_brand == "All Brands"
    else {selected_brand: BRANDS[selected_brand]}
)


# =====================================================
# HEADER
# =====================================================

st.title("Unified Fitness Dashboard")
st.caption(
    "Unified digital intelligence for STHIROOT, "
    "Meera Ayurveda and Bellyvam."
)
st.divider()


# =====================================================
# OVERVIEW
# =====================================================

if nav_page == "Overview":
    st.subheader("Digital Performance Overview")

    latest_pages = get_all_pages(active_brand_filter)
    history = get_crawl_history(active_brand_filter)
    kpis = compute_overall_kpis(latest_pages, history, len(brands_to_show))

    render_kpi_row([
        ("Brands Monitored", kpis["brands_monitored"], None),
        ("Pages Crawled", kpis["total_pages"], None),
        (
            "Average SEO Score",
            f"{kpis['average_seo_score']}/100" if kpis["average_seo_score"] is not None else "--",
            None,
        ),
        ("Critical SEO Issues", kpis["total_critical_issues"], None),
    ])

    st.write("")
    ig_snapshots = get_instagram_snapshots(active_brand_filter)
    ig_latest_followers = (
        f"{ig_snapshots[0]['followers']:,}"
        if ig_snapshots and ig_snapshots[0].get("followers") is not None
        else "Unavailable"
    )
    render_kpi_row([
        ("Total Crawl Runs", kpis["total_crawl_runs"], None),
        ("SEO Warnings", kpis["total_warnings"], None),
        ("Last Crawl", format_timestamp(kpis["last_crawl_at"]), None),
        ("Latest IG Followers", ig_latest_followers, None),
    ])

    st.divider()

    st.subheader("Brand Profiles")
    columns = st.columns(len(brands_to_show))

    for column, (brand, details) in zip(columns, brands_to_show.items()):
        with column:
            st.markdown(
                f"""
                <div class="brand-card">
                    <h3>{brand}</h3>
                    <p>Digital presence monitoring</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown(f"🌐 [Visit Website]({details['website']})")
            st.markdown(f"📸 [Visit Instagram]({details['instagram']})")

            result = get_brand_results(brand)
            if result:
                st.success(
                    f"{result['total_pages']} pages audited · Avg {result['average_score']}/100"
                )
            else:
                st.caption("Not crawled yet")

    st.divider()

    st.subheader("Platform Modules")
    c1, c2, c3 = st.columns(3)
    c1.info("🌐 Website Intelligence\n\nHybrid Requests + Playwright crawler with sitemap & robots.txt support.")
    c2.info("📸 Instagram Intelligence\n\nOfficial Meta Graph API integration & permitted CSV snapshot imports.")
    c3.info("🔍 SEO & Analytics\n\nTransparent heuristic scoring, historical trends, and multi-format reports.")


# =====================================================
# WEBSITE ANALYTICS
# =====================================================

elif nav_page == "Website Analytics":
    st.title("🌐 Website Analytics")
    st.write("Crawl public website pages and inspect their metadata.")
    st.caption(
        "Crawling follows robots.txt and is limited to "
        "the configured maximum page count per website."
    )

    if st.button(
        "🚀 Start Website Crawl",
        type="primary",
        use_container_width=True,
    ):
        progress = st.progress(0)
        status = st.empty()
        total = len(brands_to_show)
        succeeded_brands = []
        failed_brands = []

        for index, (brand, details) in enumerate(brands_to_show.items()):
            status.info(f"Crawling {brand}...")
            pages = []

            try:
                # 1. Crawl website and store result in `pages`
                pages = crawl_website(details["website"])

                if not pages:
                    warning_message = (
                        f"{brand}: No pages returned by crawler "
                        "(verify robots.txt, connectivity, or site availability)."
                    )
                    logger.warning(warning_message)
                    st.warning(warning_message)
                    failed_brands.append(brand)
                    progress.progress((index + 1) / total)
                    continue

                # 2. Analyze crawled pages
                analysis = analyze_website(pages)

                # 3. Persist results permanently to SQLite
                crawl_id = save_crawl_results(brand, analysis)

                # 4. Reload persisted snapshot so session state matches DB
                saved_snapshot = get_latest_crawl(brand)
                st.session_state.crawl_results[brand] = saved_snapshot or {
                    "crawl_id": crawl_id,
                    **analysis,
                }

                succeeded_brands.append(brand)
                logger.info(
                    "[DATABASE] Saved %s | Crawl ID: %s | Pages: %s | Avg Score: %s",
                    brand,
                    crawl_id,
                    analysis["total_pages"],
                    analysis["average_score"],
                )

            except Exception as error:
                logger.exception("Crawl pipeline failed for %s: %s", brand, error)
                failed_brands.append(brand)
                st.error(f"{brand}: {error}")

            progress.progress((index + 1) / total)

        if succeeded_brands and not failed_brands:
            status.success(
                f"Website crawling completed for: {', '.join(succeeded_brands)}."
            )
        elif succeeded_brands and failed_brands:
            status.warning(
                f"Completed with errors. Succeeded: {', '.join(succeeded_brands)} | "
                f"Failed: {', '.join(failed_brands)}."
            )
        else:
            status.error(
                f"Website crawling failed for: {', '.join(failed_brands)}."
            )

    st.divider()

    for brand in brands_to_show:
        result = get_brand_results(brand)
        if not result:
            continue

        st.subheader(brand)

        audited_pages = result.get("audited_pages", [])
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Pages Crawled", result.get("total_pages", 0))
        m2.metric("Average SEO Score", f"{result.get('average_score', 0)}/100")
        m3.metric(
            "Pages With Issues",
            sum(bool(item.get("issues")) for item in audited_pages),
        )
        m4.metric("Last Crawled", format_timestamp(result.get("started_at")))

        if audited_pages:
            df = pd.DataFrame(audited_pages)
            display_columns = [
                col for col in [
                    "url",
                    "status_code",
                    "title",
                    "h1",
                    "word_count",
                    "internal_links",
                    "external_links",
                    "rendering_type",
                    "seo_score",
                ]
                if col in df.columns
            ]

            st.dataframe(
                df[display_columns],
                use_container_width=True,
                hide_index=True,
            )

            st.download_button(
                label=f"Download {brand} crawl CSV",
                data=generate_csv_bytes(df),
                file_name=f"{brand.lower().replace(' ', '_')}_crawl.csv",
                mime="text/csv",
                key=f"download_{brand}",
            )
        else:
            st.info(f"No page rows recorded for {brand}.")

        st.divider()

    if not any(get_brand_results(brand) for brand in brands_to_show):
        st.info("No crawl data available. Click Start Website Crawl.")


# =====================================================
# INSTAGRAM ANALYTICS
# =====================================================

elif nav_page == "Instagram Analytics":
    st.title("📸 Instagram Analytics")
    st.caption(
        "Compliant integration using ONLY the official Meta Instagram Graph API "
        "or permitted manual CSV snapshot imports. Unauthorized scraping is excluded."
    )

    api_status = get_meta_api_status()
    if api_status["configured"]:
        st.success(api_status["message"])
    else:
        st.info(api_status["message"])

    tab_overview, tab_import, tab_api = st.tabs([
        "Stored Snapshots",
        "Import CSV Snapshot",
        "Meta Graph API Sync",
    ])

    with tab_overview:
        snapshots = get_instagram_snapshots(active_brand_filter)
        if snapshots:
            snap_df = pd.DataFrame(snapshots)
            latest = snapshots[0]
            render_kpi_row([
                ("Latest Brand", latest.get("brand", "--"), None),
                (
                    "Followers",
                    f"{latest['followers']:,}" if latest.get("followers") is not None else "Unavailable",
                    None,
                ),
                (
                    "Posts",
                    f"{latest['posts_count']:,}" if latest.get("posts_count") is not None else "Unavailable",
                    None,
                ),
                (
                    "Engagement Rate",
                    f"{latest['engagement_rate']}%" if latest.get("engagement_rate") is not None else "Unavailable",
                    None,
                ),
            ])
            st.write("")
            display_cols = [
                col for col in [
                    "brand",
                    "snapshot_date",
                    "source",
                    "followers",
                    "following",
                    "posts_count",
                    "avg_likes",
                    "avg_comments",
                    "engagement_rate",
                    "posts_last_30_days",
                    "notes",
                ]
                if col in snap_df.columns
            ]
            st.dataframe(snap_df[display_cols], use_container_width=True, hide_index=True)
        else:
            st.warning(
                "No Instagram snapshot data stored yet. Metrics remain marked as "
                "Unavailable until authorized API data or a permitted CSV is imported."
            )

        st.subheader("Official Profile Links")
        link_cols = st.columns(len(brands_to_show))
        for col, (brand, details) in zip(link_cols, brands_to_show.items()):
            with col:
                st.write(f"**{brand}**")
                st.link_button("Open Instagram Profile", details["instagram"])

    with tab_import:
        st.write("Upload a CSV containing authorized or manually verified public snapshots.")
        st.download_button(
            "Download CSV Template",
            data=get_csv_template(),
            file_name="unified_fitness_dashboard_instagram_template.csv",
            mime="text/csv",
        )
        upload_brand = st.selectbox("Brand for Import", list(BRANDS.keys()))
        uploaded_file = st.file_uploader("Upload Instagram CSV", type=["csv"])
        if uploaded_file is not None and st.button("Import Snapshots", type="primary"):
            try:
                parsed_rows = parse_instagram_csv(uploaded_file.getvalue(), upload_brand)
                for row in parsed_rows:
                    save_instagram_snapshot(upload_brand, row)
                st.success(f"Imported {len(parsed_rows)} snapshot(s) for {upload_brand}.")
            except Exception as import_err:
                logger.exception("Instagram CSV import failed: %s", import_err)
                st.error(f"Import failed: {import_err}")

    with tab_api:
        st.write(
            "Sync authorized Instagram Business/Creator accounts via the official "
            "Meta Instagram Graph API using environment-configured credentials."
        )
        if not api_status["configured"]:
            st.warning(
                "Set `INSTAGRAM_ACCESS_TOKEN` and brand account IDs in `.env` "
                "(see `.env.example`) to enable official API syncing."
            )
        else:
            sync_brand = st.selectbox("Select Brand to Sync", list(BRANDS.keys()), key="ig_sync_brand")
            env_key = META_ACCOUNT_ENV_KEYS.get(sync_brand, "")
            ig_user_id = st.text_input(
                "Instagram Business/Creator Account ID",
                value=os.getenv(env_key, ""),
            )
            if st.button("Fetch from Meta Graph API"):
                try:
                    snapshot = fetch_meta_graph_profile(ig_user_id)
                    save_instagram_snapshot(sync_brand, snapshot)
                    st.success(f"Synced official Meta API snapshot for {sync_brand}.")
                except Exception as api_err:
                    logger.exception("Meta Graph API sync failed for %s: %s", sync_brand, api_err)
                    st.error(f"Meta Graph API error: {api_err}")


# =====================================================
# SEO AUDIT & ADVANCED ANALYTICS (STAGE 4)
# =====================================================

elif nav_page == "SEO Audit":
    st.title("🔍 SEO Audit & Advanced Analytics")
    st.caption(
        "Note: Unified Fitness Dashboard SEO scores (0-100) are internal on-page hygiene "
        "heuristics and are not equivalent to Google's ranking scores."
    )

    all_latest = get_all_pages(active_brand_filter)

    if not all_latest:
        st.warning("No SEO data available. Run the website crawler first.")
    else:
        # Interactive filters
        with st.expander("Filters", expanded=True):
            f1, f2, f3 = st.columns(3)
            score_range = f1.slider("SEO Score Range", 0, 100, (0, 100))
            status_filter = f2.selectbox(
                "HTTP / Page Status",
                ["All", "200 OK", "Non-200 / Errors", "Failed"],
            )

            dates = pd.to_datetime(
                [p.get("crawl_started_at") for p in all_latest if p.get("crawl_started_at")],
                errors="coerce",
                utc=True,
            ).dropna()
            date_range = None
            if len(dates) > 0:
                min_d = dates.min().date()
                max_d = dates.max().date()
                if min_d <= max_d:
                    picked = f3.date_input(
                        "Crawl Date Range",
                        value=(min_d, max_d),
                        min_value=min_d,
                        max_value=max_d,
                    )
                    if isinstance(picked, tuple) and len(picked) == 2:
                        date_range = picked

        filtered_pages = apply_page_filters(
            all_latest,
            brand_filter=active_brand_filter,
            date_range=date_range,
            score_range=score_range,
            status_filter=status_filter,
        )

        if not filtered_pages:
            st.info("No pages match the selected filters.")
        else:
            df = pages_to_dataframe(filtered_pages)
            breakdown = compute_seo_breakdown(filtered_pages)

            render_kpi_row([
                ("Filtered Pages", breakdown["total_pages"], None),
                ("Average SEO Score", f"{df['seo_score'].mean():.1f}/100", None),
                (
                    "Critical Issues",
                    sum(len(item.get("critical_issues", [])) for item in filtered_pages),
                    None,
                ),
                (
                    "Warnings",
                    sum(len(item.get("warnings", [])) for item in filtered_pages),
                    None,
                ),
            ])
            st.write("")
            render_kpi_row([
                ("Missing Titles", breakdown["missing_title"], None),
                ("Missing Meta Desc", breakdown["missing_meta_description"], None),
                ("Missing H1", breakdown["missing_h1"], None),
                ("HTTP Errors (Non-200)", breakdown["http_errors"], None),
            ])

            st.divider()

            col_a, col_b = st.columns(2)
            with col_a:
                st.plotly_chart(seo_score_distribution_chart(df), use_container_width=True)
            with col_b:
                st.plotly_chart(issue_breakdown_chart(breakdown), use_container_width=True)

            col_c, col_d = st.columns(2)
            with col_c:
                st.plotly_chart(content_length_distribution_chart(breakdown), use_container_width=True)
            with col_d:
                st.plotly_chart(http_status_chart(df), use_container_width=True)

            st.plotly_chart(internal_links_chart(df), use_container_width=True)

            st.subheader("Page-Level SEO Audit Details")
            audit_cols = [
                col for col in [
                    "brand",
                    "url",
                    "status_code",
                    "word_count",
                    "internal_links",
                    "seo_score",
                    "critical_issues",
                    "warnings",
                    "suggestions",
                ]
                if col in df.columns
            ]
            st.dataframe(df[audit_cols], use_container_width=True, hide_index=True)

            st.subheader("Prioritized SEO Recommendations")
            recs = generate_recommendations(filtered_pages)
            if recs:
                st.dataframe(pd.DataFrame(recs), use_container_width=True, hide_index=True)
            else:
                st.success("No critical issues or warnings detected in filtered pages.")


# =====================================================
# BRAND COMPARISON & HISTORICAL ANALYTICS
# =====================================================

elif nav_page == "Brand Comparison":
    st.title("📊 Brand Comparison & Historical Trends")

    latest_pages = get_all_pages(active_brand_filter)
    comparison_df = build_brand_comparison(latest_pages)
    history = get_crawl_history(active_brand_filter)
    trend_df = build_crawl_trend_df(history)

    if comparison_df.empty:
        st.info("Crawl websites first to compare brands.")
    else:
        st.subheader("Cross-Brand SEO Scorecard")
        st.dataframe(comparison_df, use_container_width=True, hide_index=True)

        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(average_score_by_brand_chart(comparison_df), use_container_width=True)
        with c2:
            st.plotly_chart(brand_completeness_chart(comparison_df), use_container_width=True)

    if not trend_df.empty:
        st.divider()
        st.subheader("Historical SEO Score Trends")
        st.plotly_chart(historical_score_trend_chart(trend_df), use_container_width=True)

    st.divider()
    st.subheader("Previous vs. Latest Crawl Comparison")
    compare_target = st.selectbox(
        "Select Brand for Crawl-to-Crawl Delta",
        list(brands_to_show.keys()),
    )
    delta_report = compare_previous_vs_latest(compare_target)
    if delta_report is None:
        st.info(
            f"Run at least two crawls for {compare_target} to compare "
            "improved and deteriorated pages over time."
        )
    else:
        render_kpi_row([
            ("Previous Avg Score", f"{delta_report['previous_avg_score']}/100", None),
            (
                "Latest Avg Score",
                f"{delta_report['latest_avg_score']}/100",
                f"{delta_report['average_score_delta']:+.2f}",
            ),
            ("Improved Pages", delta_report["improved_count"], None),
            ("Deteriorated Pages", delta_report["deteriorated_count"], None),
        ])
        delta_df = pd.DataFrame(delta_report["page_deltas"])
        st.dataframe(delta_df, use_container_width=True, hide_index=True)


# =====================================================
# REPORTS
# =====================================================

elif nav_page == "Reports":
    st.title("📑 Reports & Exports")

    report_pages = get_all_pages(active_brand_filter)
    history = get_crawl_history(active_brand_filter)
    comparison_df = build_brand_comparison(report_pages)
    issue_summary_df = build_issue_summary_df(report_pages)
    historical_comp_df = build_historical_comparison_df(list(brands_to_show.keys()))
    kpis = compute_overall_kpis(report_pages, history, len(brands_to_show))

    if report_pages:
        df = pages_to_dataframe(report_pages)
        st.success(f"{len(df)} latest crawled pages available for reporting.")

        r1, r2, r3 = st.columns(3)

        with r1:
            st.download_button(
                "📥 Download CSV Report",
                data=generate_csv_bytes(df),
                file_name="unified_fitness_dashboard_website_report.csv",
                mime="text/csv",
                use_container_width=True,
            )

        with r2:
            if excel_export_available():
                excel_bytes = generate_excel_bytes({
                    "Pages": df,
                    "Brand Comparison": comparison_df,
                    "SEO Issues": issue_summary_df,
                    "Crawl History": pd.DataFrame(history),
                    "Historical Delta": historical_comp_df,
                })
                st.download_button(
                    "📊 Download Excel Workbook",
                    data=excel_bytes,
                    file_name="unified_fitness_dashboard_report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                )
            else:
                st.caption("Install `openpyxl` (`pip install openpyxl`) to enable `.xlsx` export.")

        with r3:
            pdf_bytes = generate_pdf_report_bytes(
                kpis=kpis,
                comparison_df=comparison_df,
                recommendations=generate_recommendations(report_pages),
                brand_filter=active_brand_filter,
            )
            st.download_button(
                "📄 Download PDF Executive Report",
                data=pdf_bytes,
                file_name="unified_fitness_dashboard_executive_report.pdf",
                mime="application/pdf",
                use_container_width=True,
            )

        if not issue_summary_df.empty:
            st.subheader("SEO Issue Summary")
            st.dataframe(issue_summary_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download SEO Issue Summary CSV",
                data=generate_csv_bytes(issue_summary_df),
                file_name="unified_fitness_dashboard_seo_issues.csv",
                mime="text/csv",
            )

        if not historical_comp_df.empty:
            st.subheader("Historical Comparison Summary")
            st.dataframe(historical_comp_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download Historical Comparison CSV",
                data=generate_csv_bytes(historical_comp_df),
                file_name="unified_fitness_dashboard_historical_comparison.csv",
                mime="text/csv",
            )
    else:
        st.info("Run a website crawl to generate your first report.")

    st.divider()

    st.subheader("🗄️ Database Statistics")
    summary = get_database_summary()

    render_kpi_row([
        ("Registered Brands", summary["brands"], None),
        ("Total Crawl Runs", summary["crawl_runs"], None),
        ("Stored Page Records", summary["page_records"], None),
        ("Instagram Snapshots", summary["instagram_snapshots"], None),
    ])

    st.divider()

    st.subheader("📜 Crawl History")
    if history:
        history_df = pd.DataFrame(history)
        st.dataframe(history_df, use_container_width=True, hide_index=True)
        st.download_button(
            "Download Crawl History CSV",
            data=generate_csv_bytes(history_df),
            file_name="unified_fitness_dashboard_crawl_history.csv",
            mime="text/csv",
        )
    else:
        st.info("No historical crawl records available.")


# =====================================================
# FOOTER
# =====================================================

st.divider()
st.caption(
    f"{APP_NAME} v{APP_VERSION} | "
    "Python + Streamlit | Unified Fitness Dashboard Portfolio Project"
)


