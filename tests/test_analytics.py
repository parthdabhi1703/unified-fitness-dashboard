"""Unit tests for Stage 4 analytics modules."""

import tempfile
import unittest
from datetime import date
from pathlib import Path

from analytics.comparison import (
    build_brand_comparison,
    build_crawl_trend_df,
    compare_previous_vs_latest,
)
from analytics.metrics import (
    apply_page_filters,
    compute_overall_kpis,
    compute_seo_breakdown,
)
from analytics.recommendations import generate_recommendations
from collectors.seo_analyzer import analyze_website
from database.db import init_db, save_crawl_results, sync_brands

BRANDS = {
    "STHIROOT": {"website": "https://www.sthiroot.com/", "instagram": ""},
    "Bellyvam": {"website": "https://www.bellyvam.com/", "instagram": ""},
}


class TestAnalyticsMetrics(unittest.TestCase):
    def setUp(self):
        self.pages = [
            {
                "brand": "STHIROOT",
                "url": "https://sthiroot.com/",
                "status_code": 200,
                "title": "STHIROOT Home",
                "meta_description": "A" * 130,
                "h1": "Home",
                "h1_count": 1,
                "word_count": 400,
                "internal_links": 5,
                "external_links": 1,
                "rendering_type": "Requests",
                "seo_score": 90.0,
                "critical_issues": [],
                "warnings": ["Title length needs review"],
                "crawl_started_at": "2026-12-20T10:00:00+00:00",
            },
            {
                "brand": "Bellyvam",
                "url": "https://bellyvam.com/missing",
                "status_code": 404,
                "title": None,
                "meta_description": None,
                "h1": None,
                "h1_count": 0,
                "word_count": 20,
                "internal_links": 0,
                "external_links": 0,
                "rendering_type": "Requests",
                "seo_score": 0.0,
                "critical_issues": ["Missing title", "Missing meta description", "Missing H1 heading", "HTTP response is not 200"],
                "warnings": ["No internal links detected", "Low extracted content"],
                "crawl_started_at": "2026-12-25T10:00:00+00:00",
            },
        ]

    def test_overall_kpis(self):
        history = [{"id": 1, "started_at": "2026-12-20T10:00:00+00:00"}]
        kpis = compute_overall_kpis(self.pages, history, 2)
        self.assertEqual(kpis["brands_monitored"], 2)
        self.assertEqual(kpis["total_pages"], 2)
        self.assertEqual(kpis["average_seo_score"], 45.0)
        self.assertEqual(kpis["total_critical_issues"], 4)
        self.assertEqual(kpis["total_crawl_runs"], 1)

    def test_seo_breakdown(self):
        bd = compute_seo_breakdown(self.pages)
        self.assertEqual(bd["missing_title"], 1)
        self.assertEqual(bd["missing_meta_description"], 1)
        self.assertEqual(bd["missing_h1"], 1)
        self.assertEqual(bd["http_errors"], 1)
        self.assertEqual(bd["zero_internal_links"], 1)
        self.assertEqual(bd["content_tiers"]["Thin (<100)"], 1)
        self.assertEqual(bd["content_tiers"]["Moderate (300-799)"], 1)

    def test_filters(self):
        self.assertEqual(len(apply_page_filters(self.pages, brand_filter="STHIROOT")), 1)
        self.assertEqual(len(apply_page_filters(self.pages, score_range=(80, 100))), 1)
        self.assertEqual(len(apply_page_filters(self.pages, status_filter="Non-200 / Errors")), 1)
        self.assertEqual(
            len(apply_page_filters(self.pages, date_range=(date(2026, 12, 21), date(2026, 12, 30)))),
            1,
        )

    def test_brand_comparison_and_recommendations(self):
        comp_df = build_brand_comparison(self.pages)
        self.assertEqual(len(comp_df), 2)
        recs = generate_recommendations(self.pages)
        self.assertTrue(len(recs) >= 4)
        self.assertEqual(recs[0]["severity"], "Critical")

    def test_previous_vs_latest_comparison(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "cmp.db"
            init_db(db_path)
            sync_brands(BRANDS, db_path)

            run1 = analyze_website([
                {
                    "url": "https://sthiroot.com/",
                    "status_code": 200,
                    "title": None,
                    "meta_description": None,
                    "h1": None,
                    "h1_count": 0,
                    "word_count": 50,
                    "internal_links": 0,
                    "external_links": 0,
                    "rendering_type": "Requests",
                }
            ])
            run2 = analyze_website([
                {
                    "url": "https://sthiroot.com/",
                    "status_code": 200,
                    "title": "STHIROOT Natural Wellness Store Online Now",
                    "meta_description": "A" * 130,
                    "h1": "STHIROOT",
                    "h1_count": 1,
                    "word_count": 300,
                    "internal_links": 4,
                    "external_links": 1,
                    "rendering_type": "Requests",
                },
                {
                    "url": "https://sthiroot.com/new-page",
                    "status_code": 200,
                    "title": "New Page Title Here for STHIROOT Store",
                    "meta_description": "B" * 130,
                    "h1": "New Page",
                    "h1_count": 1,
                    "word_count": 200,
                    "internal_links": 2,
                    "external_links": 0,
                    "rendering_type": "Requests",
                },
            ])
            save_crawl_results("STHIROOT", run1, db_path)
            save_crawl_results("STHIROOT", run2, db_path)

            delta = compare_previous_vs_latest("STHIROOT", db_path)
            self.assertIsNotNone(delta)
            self.assertEqual(delta["improved_count"], 1)
            self.assertEqual(delta["new_pages_count"], 1)
            self.assertGreater(delta["average_score_delta"], 0)

            trend_df = build_crawl_trend_df([
                {"id": 2, "brand": "STHIROOT", "started_at": "2026-12-25T00:00:00+00:00", "average_score": 100},
                {"id": 1, "brand": "STHIROOT", "started_at": "2026-12-20T00:00:00+00:00", "average_score": 20},
            ])
            self.assertEqual(list(trend_df["id"]), [1, 2])


if __name__ == "__main__":
    unittest.main()
