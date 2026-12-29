
# collectors/website_crawler.py
"""Hybrid website crawler using Requests, sitemap discovery, and Playwright fallback."""

from __future__ import annotations

import logging
import time
import xml.etree.ElementTree as ET
from collections import deque
from typing import Any
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from config import (
    CRAWL_DELAY_SECONDS,
    HEADERS,
    MAX_CRAWL_PAGES,
    PLAYWRIGHT_TIMEOUT_MS,
    REQUEST_TIMEOUT,
)

logger = logging.getLogger(__name__)


# =====================================================
# URL UTILITIES
# =====================================================

def normalize_url(url: str | None) -> str | None:
    """Normalize a URL for consistent identity and www/non-www deduplication.

    Removes fragments, lowercases the hostname, strips a leading ``www.``,
    removes default ports (80/443), and normalizes empty paths to ``/``.
    """
    if not url or not isinstance(url, str):
        return None

    url, _ = urldefrag(url.strip())
    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        return None

    if not parsed.hostname:
        return None

    if parsed.username or parsed.password:
        return None

    hostname = parsed.hostname.lower()
    if hostname.startswith("www."):
        hostname = hostname[4:]

    port = parsed.port
    netloc = hostname
    if port and not (
        parsed.scheme == "https" and port == 443
    ) and not (
        parsed.scheme == "http" and port == 80
    ):
        netloc = f"{hostname}:{port}"

    path = parsed.path.rstrip("/") or "/"

    return parsed._replace(
        netloc=netloc,
        path=path,
        fragment="",
    ).geturl()


def get_domain(url: str | None) -> str | None:
    """Return the normalized hostname for ``url``, or ``None`` if invalid."""
    normalized = normalize_url(url)
    if not normalized:
        return None
    return urlparse(normalized).hostname


def get_url_key(url: str | None) -> tuple[str | None, str, str] | None:
    """Create a canonical ``(hostname, path, query)`` key for duplicate detection."""
    normalized = normalize_url(url)
    if not normalized:
        return None

    parsed = urlparse(normalized)
    return (
        parsed.hostname,
        parsed.path.rstrip("/") or "/",
        parsed.query,
    )


# =====================================================
# ROBOTS.TXT
# =====================================================

def get_robots_parser(base_url: str, session: requests.Session) -> RobotFileParser:
    """Fetch and parse ``/robots.txt`` for ``base_url``.

    Behavior:
    - HTTP 200: parses returned rules.
    - HTTP 404: allows crawling (no robots.txt present per RFC 9309).
    - HTTP 401/403 or network error: fails closed (disallows crawling).
    """
    robots_url = urljoin(base_url, "/robots.txt")

    parser = RobotFileParser()
    parser.set_url(robots_url)

    try:
        response = session.get(robots_url, timeout=REQUEST_TIMEOUT)

        if response.status_code == 200:
            parser.parse(response.text.splitlines())
        elif response.status_code in (401, 403):
            logger.warning(
                "robots.txt returned %s at %s; disallowing crawl.",
                response.status_code,
                robots_url,
            )
            parser.parse(["User-agent: *", "Disallow: /"])
        else:
            parser.parse([])

    except requests.RequestException as error:
        logger.warning(
            "Unable to fetch robots.txt at %s (%s); disallowing crawl.",
            robots_url,
            error,
        )
        parser.parse(["User-agent: *", "Disallow: /"])

    return parser


# =====================================================
# SITEMAP DISCOVERY
# =====================================================

def parse_sitemap_xml(content: bytes | str) -> tuple[str, list[str]]:
    """Parse sitemap XML bytes/string into ``(kind, locations)``.

    ``kind`` is ``"index"``, ``"urls"``, or ``"unknown"``.
    Handles XML namespaces cleanly.
    """
    if not content:
        return "unknown", []

    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return "unknown", []

    root_name = root.tag.split("}")[-1].lower()
    urls: list[str] = []

    for element in root.iter():
        tag = element.tag.split("}")[-1].lower()
        if tag == "loc" and element.text:
            cleaned = element.text.strip()
            if cleaned:
                urls.append(cleaned)

    if root_name == "sitemapindex":
        return "index", urls
    if root_name == "urlset":
        return "urls", urls

    return "unknown", []


def discover_sitemap_urls(
    base_url: str,
    session: requests.Session,
    allowed_domain: str | None,
    max_pages: int,
) -> list[str]:
    """Discover unique same-domain URLs starting from ``/sitemap.xml``."""
    if not allowed_domain or max_pages <= 0:
        return []

    sitemap_queue: deque[str] = deque([urljoin(base_url, "/sitemap.xml")])
    visited_sitemaps: set[tuple[str | None, str, str] | None] = set()
    discovered: list[str] = []
    discovered_keys: set[tuple[str | None, str, str] | None] = set()

    while sitemap_queue and len(discovered) < max_pages:
        sitemap_url = sitemap_queue.popleft()
        sitemap_key = get_url_key(sitemap_url)

        if sitemap_key in visited_sitemaps:
            continue
        visited_sitemaps.add(sitemap_key)

        try:
            response = session.get(sitemap_url, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()

            sitemap_type, locations = parse_sitemap_xml(response.content)

            for location in locations:
                normalized = normalize_url(location)
                if not normalized:
                    continue

                if get_domain(normalized) != allowed_domain:
                    continue

                key = get_url_key(normalized)

                if sitemap_type == "index":
                    if key not in visited_sitemaps:
                        sitemap_queue.append(normalized)
                elif sitemap_type == "urls":
                    if key not in discovered_keys:
                        discovered.append(normalized)
                        discovered_keys.add(key)

                        if len(discovered) >= max_pages:
                            break

        except requests.RequestException as error:
            logger.warning("Sitemap fetch error for %s: %s", sitemap_url, error)

    return discovered


# =====================================================
# HTML EXTRACTION
# =====================================================

def _extract_attr_text(tag: Any, attr: str) -> str | None:
    """Safely extract a stripped string attribute from a BeautifulSoup tag."""
    if not tag:
        return None
    value = tag.get(attr)
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def extract_page_data(
    html: bytes | str,
    url: str,
    status_code: int | None,
    rendering_type: str,
) -> dict[str, Any]:
    """Extract SEO-relevant metadata, headings, links, and word count from HTML."""
    soup = BeautifulSoup(html or "", "lxml")

    title_tag = soup.find("title")
    description_tag = soup.find(
        "meta",
        attrs={"name": lambda value: isinstance(value, str) and value.lower() == "description"},
    )
    canonical_tag = soup.find(
        "link",
        attrs={"rel": lambda value: (
            any(v.lower() == "canonical" for v in value)
            if isinstance(value, list)
            else isinstance(value, str) and value.lower() == "canonical"
        )},
    )

    h1_tags = soup.find_all("h1")
    h2_tags = soup.find_all("h2")

    internal_links: set[tuple[str | None, str, str] | None] = set()
    external_links: set[str] = set()
    allowed_domain = get_domain(url)

    for link in soup.find_all("a", href=True):
        href = _extract_attr_text(link, "href")
        if not href:
            continue
        target = normalize_url(urljoin(url, href))
        if not target:
            continue

        if allowed_domain and get_domain(target) == allowed_domain:
            internal_links.add(get_url_key(target))
        else:
            external_links.add(target)

    for element in soup(["script", "style", "noscript", "svg", "iframe"]):
        element.decompose()

    body = soup.find("body")
    text = (
        body.get_text(" ", strip=True)
        if body
        else soup.get_text(" ", strip=True)
    )

    canonical_href = _extract_attr_text(canonical_tag, "href")
    canonical_url = urljoin(url, canonical_href) if canonical_href else None

    title_text = title_tag.get_text(" ", strip=True) if title_tag else None
    h1_text = h1_tags[0].get_text(" ", strip=True) if h1_tags else None

    return {
        "url": url,
        "status_code": status_code,
        "title": title_text or None,
        "meta_description": _extract_attr_text(description_tag, "content"),
        "h1": h1_text or None,
        "h1_count": len(h1_tags),
        "h2_count": len(h2_tags),
        "canonical_url": canonical_url,
        "word_count": len(text.split()),
        "internal_links": len(internal_links),
        "external_links": len(external_links),
        "rendering_type": rendering_type,
    }


# =====================================================
# PLAYWRIGHT FALLBACK
# =====================================================

def render_with_playwright(browser: Any, url: str) -> dict[str, Any]:
    """Render a page in headless Chromium via Playwright and extract metadata."""
    page = browser.new_page(user_agent=HEADERS["User-Agent"])

    try:
        response = page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=PLAYWRIGHT_TIMEOUT_MS,
        )
        # Allow client-side content to render.
        page.wait_for_timeout(2000)

        html = page.content()
        status_code = response.status if response else None

        return extract_page_data(
            html,
            normalize_url(page.url) or url,
            status_code,
            "Playwright",
        )
    finally:
        page.close()


# =====================================================
# HYBRID WEBSITE CRAWLER
# =====================================================

def crawl_website(
    start_url: str,
    max_pages: int | None = None,
    crawl_delay: float | None = None,
    enable_playwright: bool = True,
) -> list[dict[str, Any]]:
    """Crawl public pages of a website using Requests with optional Playwright fallback.

    Args:
        start_url: Entry URL for the target website.
        max_pages: Maximum number of pages to crawl. Defaults to ``config.MAX_CRAWL_PAGES``.
        crawl_delay: Delay in seconds between page requests. Defaults to ``config.CRAWL_DELAY_SECONDS``.
        enable_playwright: Whether to attempt Playwright rendering for thin HTML pages.

    Returns:
        A list of extracted page dictionaries.
    """
    if max_pages is None:
        max_pages = MAX_CRAWL_PAGES
    if crawl_delay is None:
        crawl_delay = CRAWL_DELAY_SECONDS

    normalized_start = normalize_url(start_url)
    if not normalized_start:
        raise ValueError(f"Invalid starting website URL: {start_url!r}")

    allowed_domain = get_domain(normalized_start)
    if not allowed_domain:
        raise ValueError(f"Could not determine domain from URL: {start_url!r}")

    session = requests.Session()
    session.headers.update(HEADERS)

    robots = get_robots_parser(normalized_start, session)

    sitemap_urls = discover_sitemap_urls(
        normalized_start,
        session,
        allowed_domain,
        max_pages,
    )

    queue: deque[str] = deque([normalized_start])
    for sitemap_url in sitemap_urls:
        queue.append(sitemap_url)

    visited: set[tuple[str | None, str, str] | None] = set()
    results: list[dict[str, Any]] = []

    playwright = None
    browser = None

    try:
        while queue and len(results) < max_pages:
            raw_url = queue.popleft()
            url = normalize_url(raw_url)
            if not url:
                continue

            key = get_url_key(url)
            if key in visited:
                continue

            if get_domain(url) != allowed_domain:
                continue

            visited.add(key)

            if not robots.can_fetch(HEADERS["User-Agent"], url):
                logger.info("[ROBOTS BLOCKED] %s", url)
                continue

            try:
                response = session.get(
                    url,
                    timeout=REQUEST_TIMEOUT,
                    allow_redirects=True,
                )

                final_url = normalize_url(response.url)
                if not final_url:
                    continue

                if get_domain(final_url) != allowed_domain:
                    continue

                final_key = get_url_key(final_url)
                if final_key != key and final_key in visited:
                    logger.debug("[REDIRECT DUPLICATE] %s -> %s", url, final_url)
                    continue
                visited.add(final_key)

                if not robots.can_fetch(HEADERS["User-Agent"], final_url):
                    logger.info("[ROBOTS BLOCKED AFTER REDIRECT] %s", final_url)
                    continue

                content_type = response.headers.get("Content-Type", "").lower()
                if "text/html" not in content_type:
                    logger.debug("[SKIPPED NON-HTML] %s (%s)", final_url, content_type)
                    continue

                page_data = extract_page_data(
                    response.content,
                    final_url,
                    response.status_code,
                    "Requests",
                )

                needs_browser = (
                    enable_playwright
                    and (
                        page_data["word_count"] < 100
                        or page_data["h1_count"] == 0
                    )
                )

                if needs_browser:
                    try:
                        if browser is None:
                            from playwright.sync_api import sync_playwright

                            playwright = sync_playwright().start()
                            browser = playwright.chromium.launch(headless=True)

                        logger.info("[JS FALLBACK] %s", final_url)
                        rendered = render_with_playwright(browser, final_url)

                        # Use rendered data only if it extracted more content.
                        if rendered["word_count"] > page_data["word_count"]:
                            page_data = rendered

                    except Exception as error:
                        logger.warning(
                            "[PLAYWRIGHT ERROR] %s: %s",
                            final_url,
                            error,
                        )

                results.append(page_data)
                logger.info(
                    "[CRAWLED] %s | %s | Status: %s | Words: %s",
                    final_url,
                    page_data["rendering_type"],
                    page_data["status_code"],
                    page_data["word_count"],
                )

                if crawl_delay > 0:
                    time.sleep(crawl_delay)

            except requests.RequestException as error:
                logger.error("[CRAWL ERROR] %s: %s", url, error)
                results.append({
                    "url": url,
                    "status_code": None,
                    "title": None,
                    "meta_description": None,
                    "h1": None,
                    "h1_count": 0,
                    "h2_count": 0,
                    "canonical_url": None,
                    "word_count": 0,
                    "internal_links": 0,
                    "external_links": 0,
                    "rendering_type": "Failed",
                    "error": str(error),
                })

    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception as close_err:
                logger.warning("Error closing browser: %s", close_err)
        if playwright is not None:
            try:
                playwright.stop()
            except Exception as stop_err:
                logger.warning("Error stopping playwright: %s", stop_err)
        session.close()

    logger.info(
        "Crawl completed: %s unique pages for %s",
        len(results),
        normalized_start,
    )

    return results

