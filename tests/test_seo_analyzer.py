"""Unit tests for collectors.seo_analyzer."""

import unittest

from collectors.seo_analyzer import (
    SEO_SCORING_RULES,
    analyze_seo,
    analyze_website,
    classify_issues,
)


class TestSeoAnalyzer(unittest.TestCase):
    def test_scoring_rules_sum_to_100(self):
        self.assertEqual(sum(SEO_SCORING_RULES.values()), 100)

    def test_perfect_page_scores_100(self):
        page = {
            "url": "https://sthiroot.com/",
            "status_code": 200,
            "title": "STHIROOT Herbal Wellness Store for Everyday Health",
            "meta_description": (
                "Discover authentic Ayurvedic and herbal wellness products crafted "
                "for everyday balance, energy, and natural holistic care at STHIROOT."
            ),
            "h1": "Natural Herbal Wellness",
            "h1_count": 1,
            "internal_links": 5,
            "word_count": 450,
            "rendering_type": "Requests",
        }
        result = analyze_seo(page)
        self.assertEqual(result["seo_score"], 100)
        self.assertEqual(result["critical_issues"], [])
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["issues"], [])
        self.assertTrue(all(v["passed"] for v in result["score_breakdown"].values()))

    def test_missing_h1_is_reported_once_as_critical(self):
        page = {
            "url": "https://bellyvam.com/about",
            "status_code": 200,
            "title": "About Bellyvam Wellness Brand Today",
            "meta_description": "A" * 130,
            "h1": None,
            "h1_count": 0,
            "internal_links": 2,
            "word_count": 200,
            "rendering_type": "Requests",
        }
        result = analyze_seo(page)
        self.assertEqual(result["critical_issues"], ["Missing H1 heading"])
        self.assertEqual(result["issues"].count("Missing H1 heading"), 1)
        self.assertNotIn("No H1 heading detected", result["issues"])
        self.assertEqual(result["seo_score"], 75)

    def test_failed_page_logs_critical_issues(self):
        page = {
            "url": "https://meeraayurveda.com/down",
            "status_code": None,
            "title": None,
            "meta_description": None,
            "h1": None,
            "h1_count": 0,
            "internal_links": 0,
            "word_count": 0,
            "rendering_type": "Failed",
        }
        result = analyze_seo(page)
        self.assertEqual(result["seo_score"], 0)
        self.assertIn("Page failed to crawl", result["critical_issues"])
        self.assertIn("HTTP response is not 200", result["critical_issues"])

    def test_analyze_website_empty_list(self):
        result = analyze_website([])
        self.assertEqual(result["total_pages"], 0)
        self.assertEqual(result["average_score"], 0.0)
        self.assertEqual(result["audited_pages"], [])

    def test_classify_issues_separates_critical_and_warnings(self):
        critical, warnings = classify_issues([
            "Missing title",
            "Title length needs review",
            "HTTP response is not 200",
            "Low extracted content",
        ])
        self.assertEqual(critical, ["Missing title", "HTTP response is not 200"])
        self.assertEqual(warnings, ["Title length needs review", "Low extracted content"])


if __name__ == "__main__":
    unittest.main()
