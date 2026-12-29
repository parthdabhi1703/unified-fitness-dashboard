"""Unit tests for Stage 5 report generation and compliant Instagram collector."""

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from analytics.reports import (
    generate_csv_bytes,
    generate_pdf_report_bytes,
)
from collectors.instagram_collector import (
    compute_engagement_rate,
    fetch_meta_graph_profile,
    get_csv_template,
    parse_instagram_csv,
)
from database.db import (
    get_instagram_snapshots,
    init_db,
    save_instagram_snapshot,
    sync_brands,
)


class TestReportsAndInstagram(unittest.TestCase):
    def test_csv_export_flattens_lists(self):
        df = pd.DataFrame([{"url": "https://sthiroot.com/", "issues": ["A", "B"]}])
        csv_text = generate_csv_bytes(df).decode("utf-8")
        self.assertIn("A; B", csv_text)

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

    def test_engagement_rate_calculation(self):
        self.assertEqual(compute_engagement_rate(50, 10, 1000), 6.0)
        self.assertIsNone(compute_engagement_rate(50, 10, 0))
        self.assertIsNone(compute_engagement_rate(None, None, 1000))

    def test_parse_instagram_csv_and_persist(self):
        csv_data = (
            "snapshot_date,followers,following,posts_count,avg_likes,avg_comments,posts_last_30_days,notes\n"
            "2026-12-29,2500,120,85,100,25,12,Manually verified snapshot\n"
        )
        rows = parse_instagram_csv(csv_data, "STHIROOT")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["engagement_rate"], 5.0)
        self.assertEqual(rows[0]["followers"], 2500)

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "ig.db"
            init_db(db_path)
            sync_brands({"STHIROOT": {"website": "https://www.sthiroot.com/", "instagram": ""}}, db_path)
            save_instagram_snapshot("STHIROOT", rows[0], db_path)
            loaded = get_instagram_snapshots("STHIROOT", db_path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["followers"], 2500)

    def test_csv_template_and_missing_token_guard(self):
        template = get_csv_template().decode("utf-8")
        self.assertIn("snapshot_date", template)
        with self.assertRaises(ValueError):
            fetch_meta_graph_profile("12345", access_token="")


if __name__ == "__main__":
    unittest.main()
