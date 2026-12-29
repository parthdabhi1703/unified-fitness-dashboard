"""Unit tests for Playwright fallback, diagnostics, extraction selection, and crawl-quality DB protection."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from collectors.seo_analyzer import analyze_website
from collectors.website_crawler import (
    crawl_website_with_diagnostics,
    launch_playwright_browser,
    render_with_playwright,
    run_playwright_diagnostics,
    select_better_extraction,
    should_trigger_playwright,
)
from database.db import (
    evaluate_crawl_quality,
    get_crawl_history,
    get_latest_crawl,
    get_latest_crawl_attempt,
    get_latest_pages_all_brands,
    init_db,
    save_crawl_results,
    sync_brands,
)


class TestFallbackAndExtractionSelection(unittest.TestCase):
    def test_should_trigger_playwright_conditions(self):
        thin = {"word_count": 4, "h1_count": 1, "internal_links": 5}
        ok, reason = should_trigger_playwright(thin, domain="example.com", word_count_threshold=100)
        self.assertTrue(ok)
        self.assertIn("low_word_count", reason)

        no_h1 = {"word_count": 400, "h1_count": 0, "internal_links": 5}
        ok, reason = should_trigger_playwright(no_h1, domain="example.com")
        self.assertTrue(ok)
        self.assertEqual(reason, "missing_h1")

        no_links = {"word_count": 150, "h1_count": 1, "internal_links": 0}
        ok, reason = should_trigger_playwright(no_links, domain="example.com", word_count_threshold=100)
        self.assertTrue(ok)
        self.assertIn("no_internal_links", reason)

        js_domain = {"word_count": 350, "h1_count": 1, "internal_links": 6}
        ok, reason = should_trigger_playwright(js_domain, domain="www.meeraayurveda.com")
        self.assertTrue(ok)
        self.assertIn("js_required_domain", reason)

        complete = {"word_count": 500, "h1_count": 1, "internal_links": 10}
        ok, reason = should_trigger_playwright(complete, domain="static-example.com")
        self.assertFalse(ok)
        self.assertEqual(reason, "requests_content_complete")

        disabled, reason = should_trigger_playwright(thin, domain="sthiroot.com", enable_playwright=False)
        self.assertFalse(disabled)
        self.assertEqual(reason, "playwright_disabled")

    def test_select_better_extraction_prefers_complete_playwright(self):
        req = {
            "url": "https://sthiroot.com/",
            "status_code": 200,
            "title": "STHIROOT",
            "h1_count": 0,
            "word_count": 50,
            "internal_links": 0,
            "external_links": 0,
            "rendering_type": "Requests",
        }
        pw_same_words_with_h1 = {
            **req,
            "h1_count": 1,
            "internal_links": 8,
            "rendering_type": "Playwright",
        }
        chosen, reason = select_better_extraction(req, pw_same_words_with_h1)
        self.assertEqual(chosen["rendering_type"], "Playwright")
        self.assertEqual(reason, "playwright_more_complete")

    def test_select_better_extraction_keeps_better_requests_data(self):
        req = {
            "url": "https://example.com/",
            "status_code": 200,
            "title": "Real Title",
            "h1_count": 1,
            "word_count": 600,
            "internal_links": 10,
            "external_links": 2,
            "rendering_type": "Requests",
        }
        pw_empty = {
            "url": "https://example.com/",
            "status_code": 200,
            "title": "Real Title",
            "h1_count": 0,
            "word_count": 10,
            "internal_links": 0,
            "external_links": 0,
            "rendering_type": "Playwright",
        }
        chosen, reason = select_better_extraction(req, pw_empty)
        self.assertEqual(chosen["rendering_type"], "Requests")
        self.assertEqual(reason, "requests_kept_equal_or_better")

        # Never accept non-Playwright result as Playwright
        pw_failed = {**req, "word_count": 900, "rendering_type": "Failed"}
        chosen2, reason2 = select_better_extraction(req, pw_failed)
        self.assertEqual(chosen2["rendering_type"], "Requests")
        self.assertEqual(reason2, "playwright_did_not_succeed")


class TestPlaywrightLaunchAndRenderMocked(unittest.TestCase):
    def test_launch_falls_back_to_system_chromium_when_bundled_missing(self):
        mock_pw = MagicMock()
        mock_browser = MagicMock()
        mock_pw.chromium.launch.side_effect = [
            Exception("Executable doesn't exist at /root/.cache/ms-playwright"),
            mock_browser,
        ]
        with patch("collectors.website_crawler.find_system_chromium", return_value="/usr/bin/chromium"):
            browser, source = launch_playwright_browser(mock_pw, allow_auto_install=False)
        self.assertIs(browser, mock_browser)
        self.assertEqual(source, "system:/usr/bin/chromium")

    def test_render_with_playwright_extracts_real_dom(self):
        mock_browser = MagicMock()
        mock_page = MagicMock()
        mock_response = MagicMock(status=200)
        mock_page.goto.return_value = mock_response
        mock_page.url = "https://sthiroot.com/"
        mock_page.content.return_value = (
            "<html><head><title>STHIROOT</title>"
            "<meta name='description' content='Wellness brand'></head>"
            "<body><h1>STHIROOT Store</h1><p>"
            + ("ayurveda " * 150)
            + "</p><a href='/shop'>Shop</a></body></html>"
        )
        mock_browser.new_page.return_value = mock_page

        result = render_with_playwright(mock_browser, "https://sthiroot.com/", wait_ms=0)
        self.assertEqual(result["rendering_type"], "Playwright")
        self.assertEqual(result["status_code"], 200)
        self.assertEqual(result["h1_count"], 1)
        self.assertGreaterEqual(result["word_count"], 150)
        self.assertEqual(result["internal_links"], 1)
        mock_page.close.assert_called_once()

    def test_diagnostics_reports_missing_playwright_package(self):
        with patch("collectors.website_crawler.is_playwright_installed", return_value=False):
            diag = run_playwright_diagnostics("https://www.sthiroot.com/")
        self.assertFalse(diag["all_passed"])
        by_name = {c["Check"]: c["Status"] for c in diag["checks"]}
        self.assertEqual(by_name["Playwright installed"], "FAIL")
        self.assertEqual(by_name["Chromium available"], "FAIL")
        self.assertEqual(by_name["Browser launch"], "FAIL")

    @patch("collectors.website_crawler.requests.Session")
    def test_launch_failure_records_diagnostics_and_preserves_requests(self, mock_session_cls):
        session = mock_session_cls.return_value
        session.headers = {}

        def fake_get(url, timeout=15, allow_redirects=True):
            resp = MagicMock()
            if url.endswith("/robots.txt"):
                resp.status_code = 404
                resp.text = ""
                return resp
            if url.endswith("/sitemap.xml"):
                resp.status_code = 404
                resp.raise_for_status.side_effect = Exception("no sitemap")
                return resp
            resp.status_code = 200
            resp.url = "https://sthiroot.com/"
            resp.headers = {"Content-Type": "text/html"}
            resp.content = b"<html><head><title>App</title></head><body><div id='root'>Loading</div></body></html>"
            return resp

        session.get.side_effect = fake_get

        fake_pw_mod = MagicMock()
        fake_pw_mod.sync_playwright.return_value.start.return_value = MagicMock()

        with (
            patch.dict("sys.modules", {"playwright": MagicMock(), "playwright.sync_api": fake_pw_mod}),
            patch("collectors.website_crawler.discover_sitemap_urls", return_value=[]),
            patch("collectors.website_crawler.launch_playwright_browser", side_effect=RuntimeError("Chromium missing")),
        ):
            pages, diag = crawl_website_with_diagnostics(
                "https://www.sthiroot.com/",
                max_pages=2,
                crawl_delay=0,
                enable_playwright=True,
                brand_name="STHIROOT",
            )

        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]["rendering_type"], "Requests")
        self.assertEqual(diag["playwright_triggered_count"], 1)
        self.assertEqual(diag["playwright_success_count"], 0)
        self.assertEqual(diag["playwright_failure_count"], 1)
        self.assertIn("Chromium missing", diag["launch_error"])

    @patch("collectors.website_crawler.requests.Session")
    def test_single_page_timeout_does_not_disable_playwright_for_next_page(self, mock_session_cls):
        session = mock_session_cls.return_value
        session.headers = {}

        def fake_get(url, timeout=15, allow_redirects=True):
            resp = MagicMock()
            if url.endswith("/robots.txt"):
                resp.status_code = 404
                resp.text = ""
                return resp
            resp.status_code = 200
            resp.url = url
            resp.headers = {"Content-Type": "text/html"}
            resp.content = b"<html><head><title>SPA</title></head><body></body></html>"
            return resp

        session.get.side_effect = fake_get

        pw_page_ok = {
            "url": "https://sthiroot.com/about",
            "status_code": 200,
            "title": "About STHIROOT",
            "meta_description": "About page",
            "h1": "About Us",
            "h1_count": 1,
            "h2_count": 1,
            "canonical_url": None,
            "word_count": 320,
            "internal_links": 5,
            "external_links": 1,
            "rendering_type": "Playwright",
        }

        fake_pw_mod = MagicMock()
        fake_pw_mod.sync_playwright.return_value.start.return_value = MagicMock()

        with (
            patch.dict("sys.modules", {"playwright": MagicMock(), "playwright.sync_api": fake_pw_mod}),
            patch("collectors.website_crawler.discover_sitemap_urls", return_value=["https://sthiroot.com/about"]),
            patch("collectors.website_crawler.launch_playwright_browser", return_value=(MagicMock(), "bundled")),
            patch("collectors.website_crawler.render_with_playwright", side_effect=[TimeoutError("timeout on /"), pw_page_ok]),
        ):
            pages, diag = crawl_website_with_diagnostics(
                "https://www.sthiroot.com/",
                max_pages=2,
                crawl_delay=0,
                enable_playwright=True,
                brand_name="STHIROOT",
            )

        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0]["rendering_type"], "Requests")
        self.assertEqual(pages[1]["rendering_type"], "Playwright")
        self.assertEqual(pages[1]["word_count"], 320)
        self.assertEqual(diag["playwright_triggered_count"], 2)
        self.assertEqual(diag["playwright_failure_count"], 1)
        self.assertEqual(diag["playwright_success_count"], 1)


class TestCrawlQualityAndHistoryProtection(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "quality.db"
        init_db(self.db_path)
        sync_brands(
            {"STHIROOT": {"website": "https://www.sthiroot.com/", "instagram": ""}},
            self.db_path,
        )

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_degraded_requests_run_does_not_replace_good_playwright_crawl(self):
        good_analysis = analyze_website([
            {
                "url": "https://sthiroot.com/",
                "status_code": 200,
                "title": "STHIROOT Official Natural Wellness Store",
                "meta_description": "A" * 130,
                "h1": "STHIROOT Wellness",
                "h1_count": 1,
                "word_count": 520,
                "internal_links": 14,
                "external_links": 2,
                "rendering_type": "Playwright",
            }
        ])
        good_id = save_crawl_results(
            "STHIROOT",
            good_analysis,
            db_path=self.db_path,
            diagnostics={"playwright_success_count": 1, "playwright_failure_count": 0},
        )

        bad_analysis = analyze_website([
            {
                "url": "https://sthiroot.com/",
                "status_code": 200,
                "title": "STHIROOT",
                "meta_description": "A" * 130,
                "h1": None,
                "h1_count": 0,
                "word_count": 2,
                "internal_links": 0,
                "external_links": 0,
                "rendering_type": "Requests",
            }
        ])
        bad_id = save_crawl_results(
            "STHIROOT",
            bad_analysis,
            db_path=self.db_path,
            diagnostics={"playwright_success_count": 0, "playwright_failure_count": 1},
        )

        latest_valid = get_latest_crawl("STHIROOT", db_path=self.db_path)
        latest_attempt = get_latest_crawl_attempt("STHIROOT", db_path=self.db_path)
        latest_pages = get_latest_pages_all_brands(db_path=self.db_path)
        history = get_crawl_history("STHIROOT", db_path=self.db_path)

        # Latest valid remains the good Playwright run!
        self.assertEqual(latest_valid["crawl_id"], good_id)
        self.assertEqual(latest_valid["status"], "completed")
        self.assertEqual(latest_valid["audited_pages"][0]["rendering_type"], "Playwright")
        self.assertEqual(latest_pages[0]["crawl_id"], good_id)

        # Degraded run is preserved & marked degraded!
        self.assertEqual(latest_attempt["crawl_id"], bad_id)
        self.assertEqual(latest_attempt["status"], "degraded")
        self.assertEqual(len(history), 2)
        self.assertEqual([h["status"] for h in history], ["degraded", "completed"])

    def test_legitimate_shorter_playwright_content_stays_completed(self):
        prev = [{"url": "https://sthiroot.com/", "word_count": 500, "h1_count": 1}]
        curr = [{
            "url": "https://sthiroot.com/",
            "status_code": 200,
            "word_count": 260,
            "h1_count": 1,
            "internal_links": 8,
            "rendering_type": "Playwright",
        }]
        quality = evaluate_crawl_quality(
            curr,
            diagnostics={"playwright_success_count": 1, "playwright_failure_count": 0},
            previous_valid_pages=prev,
        )
        self.assertEqual(quality["status"], "completed")
        self.assertEqual(quality["degraded_pages"], 0)


if __name__ == "__main__":
    unittest.main()
