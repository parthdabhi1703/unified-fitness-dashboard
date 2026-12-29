"""Unit tests for Stage 5 report generation, Excel sanitization, and Instagram collector."""

import io
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from analytics.reports import (
    excel_export_available,
    generate_csv_bytes,
    generate_excel_bytes,
    generate_pdf_report_bytes,
    sanitize_dataframe_for_excel,
    sanitize_sheet_name,
)
from collectors.instagram_collector import (
    build_manual_post,
    build_manual_snapshot,
    compute_engagement_rate,
    compute_follower_growth,
    fetch_meta_graph_profile,
    format_source_label,
    get_csv_template,
    get_posts_csv_template,
    parse_instagram_csv,
    parse_instagram_csv_with_report,
    parse_instagram_posts_csv,
    summarize_instagram_brand,
)
from database.db import (
    get_database_summary,
    get_instagram_posts,
    get_instagram_snapshots,
    init_db,
    save_instagram_post,
    save_instagram_snapshot,
    sync_brands,
)


class TestExcelSanitizationAndReports(unittest.TestCase):
    def test_csv_export_flattens_lists(self):
        df = pd.DataFrame([{"url": "https://sthiroot.com/", "issues": ["A", "B"]}])
        csv_text = generate_csv_bytes(df).decode("utf-8")
        self.assertIn("A; B", csv_text)

    def test_sanitize_sheet_name_length_chars_and_uniqueness(self):
        used: set[str] = set()
        n1 = sanitize_sheet_name("Very/Long*Sheet:Name?[With]Forbidden\\CharsHere", used)
        n2 = sanitize_sheet_name("Very/Long*Sheet:Name?[With]Forbidden\\CharsHere", used)
        self.assertLessEqual(len(n1), 31)
        self.assertLessEqual(len(n2), 31)
        self.assertNotEqual(n1.lower(), n2.lower())
        for bad in ("\\", "/", "?", "*", "[", "]", ":"):
            self.assertNotIn(bad, n1)
            self.assertNotIn(bad, n2)

    def test_sanitize_dataframe_strips_tz_nested_inf_and_control_chars(self):
        df = pd.DataFrame({
            "url": ["https://sthiroot.com/\x00clean", "https://bellyvam.com/"],
            "crawl_dt": pd.to_datetime(
                ["2026-12-29T20:22:11+00:00", pd.NaT],
                utc=True,
            ),
            "seo_score": [85.5, np.inf],
            "word_count": [500, 120],
            "issues": [["Title short", "Meta short"], {"nested": 1}],
            "obj_mixed": [pd.Timestamp("2026-12-29T10:00:00+05:30"), None],
        })
        sanitized = sanitize_dataframe_for_excel(df)
        self.assertIsNone(getattr(sanitized["crawl_dt"].dtype, "tz", None))
        self.assertTrue(pd.api.types.is_numeric_dtype(sanitized["seo_score"]))
        self.assertTrue(pd.isna(sanitized["seo_score"].iloc[1]))
        self.assertEqual(sanitized["url"].iloc[0], "https://sthiroot.com/clean")
        self.assertEqual(sanitized["issues"].iloc[0], "Title short; Meta short")
        self.assertIn("nested", sanitized["issues"].iloc[1])
        self.assertIsNone(getattr(sanitized["obj_mixed"].dtype, "tz", None))
        self.assertIsNone(sanitized["obj_mixed"].iloc[0].tzinfo)
        self.assertTrue(pd.isna(sanitized["obj_mixed"].iloc[1]))

    def test_sanitize_empty_dataframe(self):
        empty = sanitize_dataframe_for_excel(pd.DataFrame())
        self.assertEqual(list(empty.columns), ["Info"])
        self.assertEqual(empty["Info"].iloc[0], "No data available")

    @unittest.skipUnless(excel_export_available(), "openpyxl not installed in this environment")
    def test_excel_round_trip_with_openpyxl_all_five_sheets(self):
        import openpyxl

        pages_df = pd.DataFrame([{
            "url": "https://sthiroot.com/",
            "seo_score": 85.0,
            "issues": ["Title length needs review"],
            "crawl_dt": pd.Timestamp("2026-12-29T20:22:11+00:00"),
        }])
        sheets = {
            "Pages": pages_df,
            "Brand Comparison": pd.DataFrame([{"Brand": "STHIROOT", "Avg Score": 85.0}]),
            "SEO Issues": pd.DataFrame([{"Issue": "Missing H1", "Pages": 1}]),
            "Crawl History": pd.DataFrame([{"id": 1, "started_at": "2026-12-29T20:22:11+00:00"}]),
            "Historical Delta": pd.DataFrame(),
        }
        xlsx_bytes = generate_excel_bytes(sheets)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
        self.assertEqual(
            wb.sheetnames,
            ["Pages", "Brand Comparison", "SEO Issues", "Crawl History", "Historical Delta"],
        )

    def test_pdf_export_generates_valid_header_and_eof(self):
        kpis = {
            "brands_monitored": 3,
            "total_pages": 25,
            "average_seo_score": 78.5,
            "total_critical_issues": 4,
            "total_warnings": 10,
            "total_crawl_runs": 3,
            "last_crawl_at": "2026-12-30T00:00:00+00:00",
        }
        comp_df = pd.DataFrame([{
            "Brand": "STHIROOT",
            "Pages Crawled": 4,
            "Average SEO Score": 82.0,
            "Metadata Completeness (%)": 90.0,
            "H1 Completeness (%)": 100.0,
            "Technical Errors": 0,
        }])
        recs = [{
            "severity": "Critical",
            "brand": "Bellyvam",
            "issue": "Missing H1 heading",
            "affected_pages": 2,
            "recommended_action": "Add one clear H1 heading describing the primary topic.",
        }]
        pdf_bytes = generate_pdf_report_bytes(kpis, comp_df, recs)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", pdf_bytes)


class TestInstagramMonitoringAndValidation(unittest.TestCase):
    def test_engagement_rate_calculation(self):
        self.assertEqual(compute_engagement_rate(50, 10, 1000), 6.0)
        self.assertIsNone(compute_engagement_rate(50, 10, 0))
        self.assertIsNone(compute_engagement_rate(None, None, 1000))

    def test_follower_growth_and_zero_division_safety(self):
        growth = compute_follower_growth([
            {"id": 1, "snapshot_date": "2026-12-01", "followers": 1000},
            {"id": 2, "snapshot_date": "2026-12-29", "followers": 1250},
        ])
        self.assertEqual(growth["follower_growth"], 250)
        self.assertEqual(growth["follower_growth_pct"], 25.0)

        zero_prev = compute_follower_growth([
            {"id": 1, "snapshot_date": "2026-12-01", "followers": 0},
            {"id": 2, "snapshot_date": "2026-12-29", "followers": 100},
        ])
        self.assertEqual(zero_prev["follower_growth"], 100)
        self.assertIsNone(zero_prev["follower_growth_pct"])

        single = compute_follower_growth([
            {"id": 1, "snapshot_date": "2026-12-29", "followers": 500},
        ])
        self.assertIsNone(single["follower_growth"])

    def test_manual_snapshot_and_post_persistence(self):
        snap = build_manual_snapshot(
            brand_name="STHIROOT",
            snapshot_date="2026-12-29",
            followers=2500,
            following=120,
            posts_count=85,
            username="@sthiroot.in",
            profile_category="Health & Wellness",
            bio="Holistic wellness",
            profile_url="https://www.instagram.com/sthiroot.in/",
            notes="Verified publicly",
        )
        post = build_manual_post(
            brand_name="STHIROOT",
            post_url="https://www.instagram.com/p/ABC123/",
            post_date="2026-12-28",
            post_type="Reel",
            likes=120,
            comments=30,
            caption="Morning routine",
        )
        self.assertEqual(snap["username"], "sthiroot.in")
        self.assertEqual(format_source_label(snap["source"]), "Manual Public Observation")

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "ig.db"
            init_db(db_path)
            sync_brands({"STHIROOT": {"website": "https://www.sthiroot.com/", "instagram": ""}}, db_path)
            save_instagram_snapshot("STHIROOT", snap, db_path)
            save_instagram_post("STHIROOT", post, db_path)

            snaps = get_instagram_snapshots("STHIROOT", db_path)
            posts = get_instagram_posts("STHIROOT", db_path)
            summary = summarize_instagram_brand("STHIROOT", snaps, posts)
            db_sum = get_database_summary(db_path)

            self.assertEqual(len(snaps), 1)
            self.assertEqual(len(posts), 1)
            self.assertEqual(db_sum["instagram_posts"], 1)
            self.assertEqual(summary["estimated_engagement_rate"], 6.0)
            self.assertEqual(summary["source_label"], "Manual Public Observation")

    def test_csv_validation_rejects_bad_dates_and_negatives(self):
        bad_date = "snapshot_date,followers\n2026-99-99,100\n"
        with self.assertRaises(ValueError):
            parse_instagram_csv(bad_date, "STHIROOT")

        negative_followers = "snapshot_date,followers\n2026-12-29,-5\n"
        with self.assertRaises(ValueError):
            parse_instagram_csv(negative_followers, "STHIROOT")

        negative_likes = "snapshot_date,followers,avg_likes\n2026-12-29,100,-1\n"
        with self.assertRaises(ValueError):
            parse_instagram_csv(negative_likes, "STHIROOT")

    def test_csv_deduplicates_dates_and_skips_blanks(self):
        csv_data = (
            "snapshot_date,followers,following,posts_count,avg_likes,avg_comments,notes\n"
            "2026-12-29,2400,120,84,90,15,Earlier row\n"
            ",100,10,5,1,0,Blank date row\n"
            "2026-12-29,2500,120,85,100,25,Updated row\n"
        )
        rows, stats = parse_instagram_csv_with_report(csv_data, "STHIROOT")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["followers"], 2500)
        self.assertEqual(rows[0]["engagement_rate"], 5.0)
        self.assertEqual(stats["duplicates_replaced"], 1)
        self.assertEqual(stats["blank_rows_skipped"], 1)

    def test_posts_csv_import_and_validation(self):
        posts_csv = (
            "post_url,post_date,post_type,likes,comments,caption\n"
            "https://www.instagram.com/p/1/,2026-12-20,reel,100,20,Test reel\n"
            "https://www.instagram.com/p/1/,2026-12-20,Reel,150,25,Updated reel\n"
        )
        posts, stats = parse_instagram_posts_csv(posts_csv, "Bellyvam")
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["likes"], 150)
        self.assertEqual(posts[0]["post_type"], "Reel")
        self.assertEqual(stats["duplicates_replaced"], 1)

        with self.assertRaises(ValueError):
            parse_instagram_posts_csv("post_url,likes\nnot-a-url,10\n", "Bellyvam")

    def test_templates_and_missing_token_guard(self):
        self.assertIn("snapshot_date", get_csv_template().decode("utf-8"))
        self.assertIn("post_url", get_posts_csv_template().decode("utf-8"))
        with self.assertRaises(ValueError):
            fetch_meta_graph_profile("12345", access_token="")


if __name__ == "__main__":
    unittest.main()
