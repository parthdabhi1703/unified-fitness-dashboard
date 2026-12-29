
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
    ALLOWED_POST_TYPES,
    build_manual_post,
    build_manual_snapshot,
    fetch_meta_graph_profile,
    format_source_label,
    get_csv_template,
    get_meta_api_status,
    get_posts_csv_template,
    parse_instagram_csv_with_report,
    parse_instagram_posts_csv,
    summarize_instagram_brand,
)
from collectors.seo_analyzer import analyze_website
from collectors.website_crawler import (
    crawl_website_with_diagnostics,
    find_system_chromium,
    install_playwright_chromium,
    is_playwright_installed,
    run_playwright_diagnostics,
)
from components.auth import render_sidebar_auth_controls, require_authentication
from components.charts import (
    average_score_by_brand_chart,
    brand_completeness_chart,
    content_length_distribution_chart,
    historical_score_trend_chart,
    http_status_chart,
    instagram_brand_comparison_chart,
    instagram_follower_trend_chart,
    internal_links_chart,
    issue_breakdown_chart,
    seo_score_distribution_chart,
)
from components.instagram_ui import render_universal_instagram_page
from components.kpi_cards import render_kpi_row
from config import APP_NAME, APP_VERSION, BRANDS, configure_logging
from database.db import (
    get_crawl_history,
    get_database_summary,
    get_instagram_posts,
    get_instagram_snapshots,
    get_latest_crawl,
    get_latest_crawl_attempt,
    get_latest_pages_all_brands,
    init_db,
    save_crawl_results,
    save_instagram_post,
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
    if ig_snapshots and ig_snapshots[0].get("followers") is not None:
        ig_latest_followers = f"{ig_snapshots[0]['followers']:,}"
        ig_label = f"Latest IG Followers ({format_source_label(ig_snapshots[0].get('source'))})"
    else:
        ig_latest_followers = "Unavailable"
        ig_label = "Latest IG Followers"
    render_kpi_row([
        ("Total Crawl Runs", kpis["total_crawl_runs"], None),
        ("SEO Warnings", kpis["total_warnings"], None),
        ("Last Crawl", format_timestamp(kpis["last_crawl_at"]), None),
        (ig_label, ig_latest_followers, None),
    ])

    degraded_alerts = []
    for brand in brands_to_show:
        valid = get_latest_crawl(brand)
        attempt = get_latest_crawl_attempt(brand)
        if (
            attempt
            and attempt.get("status") in ("degraded", "failed")
            and (not valid or attempt.get("crawl_id") != valid.get("crawl_id"))
        ):
            degraded_alerts.append(
                f"{brand} (Crawl #{attempt['crawl_id']}: {attempt['status']})"
            )
    if degraded_alerts:
        st.warning(
            "Overview KPIs reflect the latest **valid** crawl per brand. "
            f"Newer incomplete crawl attempts exist for: {', '.join(degraded_alerts)}. "
            "Check **Website Analytics → Playwright & Deployment Diagnostics** or **Reports → Crawl History**."
        )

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

    # Surface immediate Playwright availability status (no silent failures)
    if not is_playwright_installed():
        st.warning(
            "Playwright Python package is NOT installed in this environment. "
            "JavaScript-rendered websites may return incomplete Requests-only content. "
            "Install via `pip install playwright` and `playwright install chromium`."
        )

    # Deployment diagnostics expander (protected behind Google OAuth gate)
    with st.expander("Playwright & Deployment Diagnostics", expanded=False):
        st.caption(
            "Runs a safe single-page diagnostic against one brand homepage "
            "(respects robots.txt; does not expose secrets or crawl all sites)."
        )
        diag_brand = st.selectbox(
            "Diagnostic Target Brand",
            list(BRANDS.keys()),
            key="pw_diag_brand",
        )
        d_col1, d_col2 = st.columns(2)
        if d_col1.button("Run Playwright Diagnostics", use_container_width=True):
            with st.spinner(f"Testing Playwright rendering on {diag_brand} homepage..."):
                diag_output = run_playwright_diagnostics(BRANDS[diag_brand]["website"])
                st.session_state["last_pw_diagnostics"] = diag_output
        if d_col2.button(
            "Install Playwright Chromium",
            disabled=not is_playwright_installed(),
            use_container_width=True,
        ):
            with st.spinner("Installing Playwright Chromium binary..."):
                ok, msg = install_playwright_chromium()
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

        sys_chrome = find_system_chromium()
        st.caption(
            f"Playwright package: **{'Installed' if is_playwright_installed() else 'Missing'}** | "
            f"System Chromium: **{sys_chrome or 'Not found'}**"
        )

        last_diag = st.session_state.get("last_pw_diagnostics")
        if last_diag:
            st.dataframe(
                pd.DataFrame(last_diag["checks"]),
                use_container_width=True,
                hide_index=True,
            )
            if last_diag.get("all_passed"):
                st.success(
                    f"All Playwright checks passed (launch source: {last_diag.get('launch_source')})."
                )
            else:
                st.error("One or more Playwright checks failed. See table above for exact causes.")

    if st.button(
        "🚀 Start Website Crawl",
        type="primary",
        use_container_width=True,
    ):
        progress = st.progress(0)
        status = st.empty()
        total = len(brands_to_show)
        succeeded_brands = []
        degraded_brands = []
        failed_brands = []

        for index, (brand, details) in enumerate(brands_to_show.items()):
            status.info(f"Crawling {brand}...")
            pages = []

            try:
                # 1. Crawl website with hybrid Requests + Playwright diagnostics
                pages, crawl_diag = crawl_website_with_diagnostics(
                    details["website"],
                    brand_name=brand,
                )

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

                # Surface Playwright failures explicitly rather than swallowing them
                if crawl_diag.get("playwright_failure_count", 0) > 0:
                    first_err = (
                        crawl_diag["playwright_errors"][0]["error"]
                        if crawl_diag.get("playwright_errors")
                        else "Playwright rendering failed (see server logs)."
                    )
                    st.warning(
                        f"{brand}: Playwright failed {crawl_diag['playwright_failure_count']} "
                        f"time(s) during crawl. Reason: {first_err}"
                    )

                # 2. Analyze crawled pages
                analysis = analyze_website(pages)

                # 3. Persist crawl attempt & quality diagnostics atomically
                crawl_id = save_crawl_results(
                    brand,
                    analysis,
                    diagnostics=crawl_diag,
                )

                # 4. Reload latest VALID crawl so degraded runs do not replace good data
                saved_valid = get_latest_crawl(brand)
                latest_attempt = get_latest_crawl_attempt(brand)
                st.session_state.crawl_results[brand] = saved_valid or latest_attempt or {
                    "crawl_id": crawl_id,
                    **analysis,
                }

                attempt_status = (latest_attempt or {}).get("status", "completed")
                if attempt_status in ("degraded", "failed"):
                    degraded_brands.append(brand)
                    reasons = "; ".join(
                        ((latest_attempt or {}).get("diagnostics") or {}).get("quality_reasons", [])
                    )
                    st.warning(
                        f"{brand}: Crawl #{crawl_id} marked **{attempt_status}** "
                        f"(avg score {analysis['average_score']}/100). "
                        f"{reasons or 'Incomplete extraction detected.'} "
                        "Preserved previous valid crawl data for dashboard metrics."
                    )
                else:
                    succeeded_brands.append(brand)

                logger.info(
                    "[DATABASE] Saved %s | Crawl ID: %s | Status: %s | Pages: %s | PW: %s | Avg Score: %s",
                    brand,
                    crawl_id,
                    attempt_status,
                    analysis["total_pages"],
                    crawl_diag.get("playwright_success_count", 0),
                    analysis["average_score"],
                )

            except Exception as error:
                logger.exception("Crawl pipeline failed for %s: %s", brand, error)
                failed_brands.append(brand)
                st.error(f"{brand}: {error}")

            progress.progress((index + 1) / total)

        if succeeded_brands and not failed_brands and not degraded_brands:
            status.success(
                f"Website crawling completed for: {', '.join(succeeded_brands)}."
            )
        elif succeeded_brands or degraded_brands:
            parts = []
            if succeeded_brands:
                parts.append(f"Succeeded: {', '.join(succeeded_brands)}")
            if degraded_brands:
                parts.append(f"Degraded (previous valid data preserved): {', '.join(degraded_brands)}")
            if failed_brands:
                parts.append(f"Failed: {', '.join(failed_brands)}")
            status.warning(" | ".join(parts))
        else:
            status.error(
                f"Website crawling failed for: {', '.join(failed_brands)}."
            )

    st.divider()

    for brand in brands_to_show:
        result = get_brand_results(brand)
        latest_attempt = get_latest_crawl_attempt(brand)
        if not result:
            continue

        st.subheader(brand)

        # Explicitly flag if a newer crawl attempt was degraded or failed
        if (
            latest_attempt
            and latest_attempt.get("crawl_id") != result.get("crawl_id")
            and latest_attempt.get("status") in ("degraded", "failed")
        ):
            reasons = "; ".join(
                (latest_attempt.get("diagnostics") or {}).get("quality_reasons", [])
            )
            st.warning(
                f"Latest crawl attempt (#{latest_attempt['crawl_id']}, "
                f"{latest_attempt['status']}, avg {latest_attempt['average_score']}/100) "
                f"was incomplete. Displaying preserved valid crawl #{result['crawl_id']} "
                f"({result['status']}). {reasons}"
            )

        audited_pages = result.get("audited_pages", [])
        pw_count = sum(1 for item in audited_pages if item.get("rendering_type") == "Playwright")
        req_count = sum(1 for item in audited_pages if item.get("rendering_type") == "Requests")

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Pages Crawled", result.get("total_pages", 0))
        m2.metric("Average SEO Score", f"{result.get('average_score', 0)}/100")
        m3.metric("Playwright / Requests", f"{pw_count} / {req_count}")
        m4.metric(
            "Pages With Issues",
            sum(bool(item.get("issues")) for item in audited_pages),
        )
        m5.metric("Run Status", str(result.get("status", "completed")).title())
        st.caption(
            f"Showing Crawl #{result.get('crawl_id', '--')} · "
            f"Crawled at {format_timestamp(result.get('started_at'))}"
        )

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
# INSTAGRAM ANALYTICS (UNIVERSAL MULTI-PROFILE PLATFORM)
# =====================================================

elif nav_page == "Instagram Analytics":
    render_universal_instagram_page()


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
        scope_label = active_brand_filter or "All Brands"
        scope_slug = (active_brand_filter or "combined").lower().replace(" ", "_")
        st.success(
            f"**{scope_label}:** {len(df)} latest crawled page(s) and "
            f"{len(history)} crawl run(s) ready for export."
        )

        r1, r2, r3 = st.columns(3)

        with r1:
            try:
                csv_bytes = generate_csv_bytes(df)
                st.download_button(
                    "📥 Download CSV Report",
                    data=csv_bytes,
                    file_name=f"unified_fitness_dashboard_{scope_slug}_report.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
            except Exception as csv_err:
                logger.exception("CSV report generation failed: %s", csv_err)
                st.error("Unable to prepare CSV report. Check application logs for details.")

        with r2:
            if excel_export_available():
                try:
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
                        file_name=f"unified_fitness_dashboard_{scope_slug}_report.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                    )
                except Exception as xlsx_err:
                    logger.exception("Excel workbook generation failed: %s", xlsx_err)
                    st.error("Unable to generate Excel workbook. Check application logs for details.")
            else:
                st.info("Install `openpyxl` (`pip install openpyxl`) to enable `.xlsx` workbook exports.")

        with r3:
            try:
                pdf_bytes = generate_pdf_report_bytes(
                    kpis=kpis,
                    comparison_df=comparison_df,
                    recommendations=generate_recommendations(report_pages),
                    brand_filter=active_brand_filter,
                )
                st.download_button(
                    "📄 Download PDF Executive Report",
                    data=pdf_bytes,
                    file_name=f"unified_fitness_dashboard_{scope_slug}_executive_report.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                )
            except Exception as pdf_err:
                logger.exception("PDF report generation failed: %s", pdf_err)
                st.error("Unable to generate PDF executive report. Check application logs for details.")

        st.divider()
        st.subheader("Individual Brand Reports")
        b_cols = st.columns(len(brands_to_show))
        for b_col, b_name in zip(b_cols, brands_to_show.keys()):
            b_pages = get_all_pages(b_name)
            b_slug = b_name.lower().replace(" ", "_")
            with b_col:
                st.write(f"**{b_name}**")
                if b_pages:
                    b_df = pages_to_dataframe(b_pages)
                    st.caption(f"{len(b_df)} latest page(s)")
                    st.download_button(
                        f"Download {b_name} CSV",
                        data=generate_csv_bytes(b_df),
                        file_name=f"unified_fitness_dashboard_{b_slug}.csv",
                        mime="text/csv",
                        key=f"rpt_brand_csv_{b_slug}",
                        use_container_width=True,
                    )
                else:
                    st.caption("No crawl data available yet.")

        if not issue_summary_df.empty:
            st.divider()
            st.subheader("SEO Issue Summary")
            st.dataframe(issue_summary_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download SEO Issue Summary CSV",
                data=generate_csv_bytes(issue_summary_df),
                file_name=f"unified_fitness_dashboard_{scope_slug}_seo_issues.csv",
                mime="text/csv",
            )

        if not historical_comp_df.empty:
            st.divider()
            st.subheader("Historical Comparison Summary")
            st.dataframe(historical_comp_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download Historical Comparison CSV",
                data=generate_csv_bytes(historical_comp_df),
                file_name=f"unified_fitness_dashboard_{scope_slug}_historical_comparison.csv",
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
        ("Instagram Posts", summary.get("instagram_posts", 0), None),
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


