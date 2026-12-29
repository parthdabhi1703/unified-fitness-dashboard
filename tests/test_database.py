"""Unit tests for database.db using isolated temporary SQLite databases."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from collectors.seo_analyzer import analyze_website
from database.db import (
    get_all_pages_history,
    get_crawl_by_id,
    get_crawl_history,
    get_database_summary,
    get_latest_crawl,
    get_latest_pages_all_brands,
    init_db,
    save_crawl_results,
    sync_brands,
)

TEST_BRANDS = {
    "STHIROOT": {
        "website": "https://www.sthiroot.com/",
        "instagram": "https://www.instagram.com/sthiroot.in/",
    },
    "Meera Ayurveda": {
        "website": "https://www.meeraayurveda.com/",
        "instagram": "https://www.instagram.com/meeraayurveda/",
    },
    "Bellyvam": {
        "website": "https://www.bellyvam.com/",
        "instagram": "https://www.instagram.com/bellyvam/",
    },
}


class TestDatabaseLayer(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test_brandpulse.db"
        init_db(self.db_path)
        sync_brands(TEST_BRANDS, self.db_path)

    def tearDown(self):
        self._tmpdir.cleanup()

    def _sample_analysis(self, url="https://sthiroot.com/", word_count=200, status_code=200):
        return analyze_website([
            {
                "url": url,
                "status_code": status_code,
                "title": "STHIROOT Herbal Wellness Store for Daily Care",
                "meta_description": "A" * 130,
                "h1": "STHIROOT Home",
                "h1_count": 1,
                "h2_count": 2,
                "canonical_url": url,
                "word_count": word_count,
                "internal_links": 4,
                "external_links": 1,
                "rendering_type": "Requests",
            }
        ])

    def test_init_and_sync_brands(self):
        summary = get_database_summary(self.db_path)
        self.assertEqual(summary["brands"], 3)
        self.assertEqual(summary["crawl_runs"], 0)
        self.assertEqual(summary["page_records"], 0)

    def test_save_and_retrieve_latest_crawl(self):
        analysis = self._sample_analysis()
        crawl_id = save_crawl_results("STHIROOT", analysis, self.db_path)
        latest = get_latest_crawl("STHIROOT", self.db_path)

        self.assertIsNotNone(latest)
        self.assertEqual(latest["crawl_id"], crawl_id)
        self.assertEqual(latest["total_pages"], 1)
        self.assertEqual(latest["status"], "completed")
        self.assertEqual(latest["audited_pages"][0]["seo_score"], 100.0)

    def test_deduplicates_pages_within_single_crawl_run(self):
        analysis = analyze_website([
            {
                "url": "https://sthiroot.com/shop",
                "status_code": 200,
                "title": "Short",
                "meta_description": None,
                "h1": None,
                "h1_count": 0,
                "word_count": 20,
                "internal_links": 0,
                "external_links": 0,
                "rendering_type": "Requests",
            },
            {
                "url": "https://sthiroot.com/shop",
                "status_code": 200,
                "title": "STHIROOT Shop Natural Wellness Products",
                "meta_description": "B" * 130,
                "h1": "Shop STHIROOT",
                "h1_count": 1,
                "word_count": 400,
                "internal_links": 5,
                "external_links": 1,
                "rendering_type": "Playwright",
            },
        ])
        crawl_id = save_crawl_results("STHIROOT", analysis, self.db_path)
        saved = get_crawl_by_id(crawl_id, self.db_path)
        self.assertEqual(saved["total_pages"], 1)
        self.assertEqual(saved["audited_pages"][0]["word_count"], 400)
        self.assertEqual(saved["audited_pages"][0]["rendering_type"], "Playwright")

    def test_preserves_history_across_multiple_runs(self):
        id1 = save_crawl_results("STHIROOT", self._sample_analysis(word_count=50), self.db_path)
        id2 = save_crawl_results("STHIROOT", self._sample_analysis(word_count=300), self.db_path)

        history = get_crawl_history("STHIROOT", self.db_path)
        self.assertEqual(len(history), 2)
        self.assertEqual([h["id"] for h in history], [id2, id1])

        latest = get_latest_crawl("STHIROOT", self.db_path)
        self.assertEqual(latest["crawl_id"], id2)
        self.assertEqual(latest["audited_pages"][0]["word_count"], 300)

        all_pages = get_all_pages_history("STHIROOT", self.db_path)
        self.assertEqual(len(all_pages), 2)

        latest_all = get_latest_pages_all_brands(db_path=self.db_path)
        self.assertEqual(len(latest_all), 1)
        self.assertEqual(latest_all[0]["crawl_id"], id2)

    def test_unknown_brand_raises_value_error(self):
        with self.assertRaises(ValueError):
            save_crawl_results("NonExistent Brand", self._sample_analysis(), self.db_path)

    def test_malformed_json_does_not_crash_read(self):
        crawl_id = save_crawl_results("Bellyvam", self._sample_analysis("https://bellyvam.com/"), self.db_path)
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("UPDATE pages SET issues = '{bad json' WHERE crawl_id = ?", (crawl_id,))
        conn.commit()
        conn.close()

        latest = get_latest_crawl("Bellyvam", self.db_path)
        self.assertEqual(latest["audited_pages"][0]["issues"], [])


if __name__ == "__main__":
    unittest.main()
