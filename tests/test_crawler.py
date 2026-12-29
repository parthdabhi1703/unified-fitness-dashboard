"""Unit tests for collectors.website_crawler using mocked HTTP and HTML fixtures."""

import unittest
from unittest.mock import MagicMock, patch

import requests

from collectors.website_crawler import (
    crawl_website,
    discover_sitemap_urls,
    extract_page_data,
    get_domain,
    get_robots_parser,
    get_url_key,
    normalize_url,
    parse_sitemap_xml,
)


class TestUrlUtilities(unittest.TestCase):
    def test_normalize_strips_www_fragment_and_default_port(self):
        self.assertEqual(
            normalize_url("https://WWW.Sthiroot.com:443/about/#team"),
            "https://sthiroot.com/about",
        )
        self.assertEqual(
            normalize_url("http://www.bellyvam.com:80"),
            "http://bellyvam.com/",
        )

    def test_normalize_rejects_invalid_and_credentialed_urls(self):
        self.assertIsNone(normalize_url(""))
        self.assertIsNone(normalize_url(None))
        self.assertIsNone(normalize_url("mailto:info@example.com"))
        self.assertIsNone(normalize_url("javascript:void(0)"))
        self.assertIsNone(normalize_url("https://user:pass@example.com/secret"))

    def test_get_domain_handles_invalid_url(self):
        self.assertEqual(get_domain("https://www.meeraayurveda.com/shop"), "meeraayurveda.com")
        self.assertIsNone(get_domain("not-a-url"))

    def test_get_url_key_deduplicates_www_and_trailing_slash(self):
        key1 = get_url_key("https://www.sthiroot.com/products/")
        key2 = get_url_key("http://sthiroot.com/products#reviews")
        self.assertEqual(key1, key2)
        self.assertNotEqual(key1, get_url_key("https://sthiroot.com/products?page=2"))


class TestSitemapParsing(unittest.TestCase):
    def test_parse_urlset_with_namespace(self):
        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <url><loc>https://www.sthiroot.com/</loc></url>
            <url><loc>https://www.sthiroot.com/about</loc></url>
        </urlset>"""
        kind, urls = parse_sitemap_xml(xml)
        self.assertEqual(kind, "urls")
        self.assertEqual(
            urls,
            ["https://www.sthiroot.com/", "https://www.sthiroot.com/about"],
        )

    def test_parse_sitemapindex(self):
        xml = b"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
            <sitemap><loc>https://www.bellyvam.com/sitemap_pages.xml</loc></sitemap>
        </sitemapindex>"""
        kind, urls = parse_sitemap_xml(xml)
        self.assertEqual(kind, "index")
        self.assertEqual(urls, ["https://www.bellyvam.com/sitemap_pages.xml"])

    def test_parse_malformed_xml(self):
        kind, urls = parse_sitemap_xml(b"<urlset><broken>")
        self.assertEqual(kind, "unknown")
        self.assertEqual(urls, [])

    def test_discover_sitemap_urls_deduplicates_and_filters_domain(self):
        index_xml = b"""<sitemapindex>
            <sitemap><loc>https://www.sthiroot.com/sitemap-pages.xml</loc></sitemap>
            <sitemap><loc>https://otherdomain.com/sitemap.xml</loc></sitemap>
        </sitemapindex>"""
        pages_xml = b"""<urlset>
            <url><loc>https://www.sthiroot.com/</loc></url>
            <url><loc>https://sthiroot.com/</loc></url>
            <url><loc>https://www.sthiroot.com/shop/</loc></url>
            <url><loc>https://external.com/ad</loc></url>
        </urlset>"""

        session = MagicMock()

        def fake_get(url, timeout=15):
            resp = MagicMock()
            resp.raise_for_status = MagicMock()
            if url.endswith("/sitemap.xml"):
                resp.content = index_xml
            else:
                resp.content = pages_xml
            return resp

        session.get.side_effect = fake_get

        found = discover_sitemap_urls(
            "https://www.sthiroot.com/",
            session,
            "sthiroot.com",
            max_pages=10,
        )
        self.assertEqual(found, ["https://sthiroot.com/", "https://sthiroot.com/shop"])


class TestHtmlExtraction(unittest.TestCase):
    def test_extract_page_data_case_insensitive_meta_and_links(self):
        html = """
        <html>
          <head>
            <title>STHIROOT Natural Wellness</title>
            <meta NAME="Description" CONTENT="Pure herbal wellness products for daily balance.">
            <link REL="Canonical" HREF="/home">
          </head>
          <body>
            <h1>Welcome to STHIROOT</h1>
            <h2>Our Story</h2>
            <p>""" + ("wellness " * 120) + """</p>
            <a href="/about">About</a>
            <a href="https://www.sthiroot.com/about/">About Duplicate</a>
            <a href="https://www.instagram.com/sthiroot.in/">Instagram</a>
            <script>ignored script words here</script>
          </body>
        </html>
        """
        data = extract_page_data(html, "https://sthiroot.com/", 200, "Requests")
        self.assertEqual(data["title"], "STHIROOT Natural Wellness")
        self.assertEqual(
            data["meta_description"],
            "Pure herbal wellness products for daily balance.",
        )
        self.assertEqual(data["h1"], "Welcome to STHIROOT")
        self.assertEqual(data["h1_count"], 1)
        self.assertEqual(data["h2_count"], 1)
        self.assertEqual(data["canonical_url"], "https://sthiroot.com/home")
        self.assertEqual(data["internal_links"], 1)
        self.assertEqual(data["external_links"], 1)
        self.assertGreaterEqual(data["word_count"], 120)
        self.assertEqual(data["rendering_type"], "Requests")


class TestCrawlWebsiteMocked(unittest.TestCase):
    def test_invalid_start_url_raises(self):
        with self.assertRaises(ValueError):
            crawl_website("ftp://invalid.example.com")

    def test_robots_403_fails_closed(self):
        session = MagicMock()
        resp = MagicMock(status_code=403, text="")
        session.get.return_value = resp
        parser = get_robots_parser("https://sthiroot.com/", session)
        self.assertFalse(parser.can_fetch("UnifiedFitnessDashboardBot/1.0", "https://sthiroot.com/"))

    def test_robots_404_allows_crawling(self):
        session = MagicMock()
        resp = MagicMock(status_code=404, text="")
        session.get.return_value = resp
        parser = get_robots_parser("https://sthiroot.com/", session)
        self.assertTrue(parser.can_fetch("UnifiedFitnessDashboardBot/1.0", "https://sthiroot.com/"))

    @patch("collectors.website_crawler.requests.Session")
    def test_crawl_handles_network_error_and_records_failed_page(self, mock_session_cls):
        session = mock_session_cls.return_value
        session.headers = {}

        def fake_get(url, timeout=15, allow_redirects=True):
            if url.endswith("/robots.txt"):
                return MagicMock(status_code=404, text="")
            if url.endswith("/sitemap.xml"):
                raise requests.ConnectionError("sitemap offline")
            raise requests.Timeout("page timed out")

        session.get.side_effect = fake_get

        pages = crawl_website(
            "https://www.sthiroot.com/",
            max_pages=2,
            crawl_delay=0,
            enable_playwright=False,
        )
        self.assertEqual(len(pages), 1)
        self.assertEqual(pages[0]["rendering_type"], "Failed")
        self.assertIsNone(pages[0]["status_code"])
        self.assertIn("timed out", pages[0]["error"])


if __name__ == "__main__":
    unittest.main()
