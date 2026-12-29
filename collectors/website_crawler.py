
# collectors/website_crawler.py
"""Hybrid website crawler using Requests, sitemap discovery, and Playwright fallback."""

from __future__ import annotations

import importlib.util
import logging
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from config import (
    CRAWL_DELAY_SECONDS,
    HEADERS,
    JS_REQUIRED_DOMAINS,
    MAX_CRAWL_PAGES,
    PLAYWRIGHT_AUTO_INSTALL,
    PLAYWRIGHT_ENABLED,
    PLAYWRIGHT_EXECUTABLE_PATH,
    PLAYWRIGHT_TIMEOUT_MS,
    PLAYWRIGHT_WAIT_MS,
    PLAYWRIGHT_WORD_COUNT_THRESHOLD,
    REQUEST_TIMEOUT,
)

logger = logging.getLogger(__name__)

# Container-safe Chromium launch flags (required on Linux hosts such as Streamlit Cloud)
PLAYWRIGHT_LAUNCH_ARGS: list[str] = [
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
]

_SYSTEM_CHROMIUM_CANDIDATES: tuple[str, ...] = (
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
)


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
# HTML EXTRACTION & SELECTION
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


def should_trigger_playwright(
    page_data: dict[str, Any],
    domain: str | None = None,
    enable_playwright: bool = True,
    word_count_threshold: int | None = None,
) -> tuple[bool, str]:
    """Determine whether Playwright rendering should run for ``page_data``."""
    if not enable_playwright:
        return False, "playwright_disabled"

    threshold = (
        PLAYWRIGHT_WORD_COUNT_THRESHOLD
        if word_count_threshold is None
        else word_count_threshold
    )
    word_count = int(page_data.get("word_count") or 0)
    h1_count = int(page_data.get("h1_count") or 0)
    internal_links = int(page_data.get("internal_links") or 0)
    normalized_domain = (domain or "").lower().removeprefix("www.")

    if word_count < threshold:
        return True, f"low_word_count({word_count}<{threshold})"
    if h1_count == 0:
        return True, "missing_h1"
    if internal_links == 0 and word_count < (threshold * 3):
        return True, f"no_internal_links_and_short_body({word_count})"
    if normalized_domain and normalized_domain in JS_REQUIRED_DOMAINS:
        return True, f"js_required_domain({normalized_domain})"

    return False, "requests_content_complete"


def _extraction_quality_tuple(
    data: dict[str, Any],
    word_count_threshold: int,
) -> tuple[int, int, int, int, int, int]:
    """Rank extraction completeness (NOT SEO score) to pick the better valid result."""
    status_ok = 1 if data.get("status_code") == 200 else 0
    word_count = int(data.get("word_count") or 0)
    has_meaningful_body = 1 if word_count >= word_count_threshold else 0
    has_h1 = 1 if int(data.get("h1_count") or 0) > 0 else 0
    has_title = 1 if (data.get("title") or "").strip() else 0
    total_links = int(data.get("internal_links") or 0) + int(data.get("external_links") or 0)
    return (status_ok, has_meaningful_body, has_h1, has_title, word_count, total_links)


def select_better_extraction(
    requests_data: dict[str, Any],
    playwright_data: dict[str, Any],
    word_count_threshold: int | None = None,
) -> tuple[dict[str, Any], str]:
    """Compare Requests and Playwright extractions and return the better valid result.

    Guarantees ``rendering_type`` stays ``"Requests"`` unless Playwright's extraction
    genuinely succeeds and provides equal or better structural completeness.
    """
    threshold = (
        PLAYWRIGHT_WORD_COUNT_THRESHOLD
        if word_count_threshold is None
        else word_count_threshold
    )

    candidate = dict(playwright_data)
    # Only keep Playwright's result if it came back from Playwright with valid DOM data.
    if candidate.get("rendering_type") != "Playwright":
        return requests_data, "playwright_did_not_succeed"

    req_score = _extraction_quality_tuple(requests_data, threshold)
    pw_score = _extraction_quality_tuple(candidate, threshold)

    if pw_score > req_score:
        return candidate, "playwright_more_complete"

    return requests_data, "requests_kept_equal_or_better"


# =====================================================
# PLAYWRIGHT RUNTIME, LAUNCH & DIAGNOSTICS
# =====================================================

def is_playwright_installed() -> bool:
    """Return True if the ``playwright`` Python package is importable."""
    try:
        return importlib.util.find_spec("playwright") is not None
    except ValueError:
        return "playwright" in sys.modules


def find_system_chromium() -> str | None:
    """Locate an explicit or system-installed Chromium binary (e.g. from ``packages.txt``)."""
    env_path = PLAYWRIGHT_EXECUTABLE_PATH or os.getenv("PLAYWRIGHT_EXECUTABLE_PATH", "").strip()
    if env_path and Path(env_path).is_file():
        return env_path

    for binary in ("chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(binary)
        if found:
            return found

    for candidate in _SYSTEM_CHROMIUM_CANDIDATES:
        if Path(candidate).is_file():
            return candidate

    return None


def install_playwright_chromium(timeout_seconds: int = 300) -> tuple[bool, str]:
    """Install Playwright's managed Chromium binary safely via subprocess."""
    if not is_playwright_installed():
        return False, "Python package 'playwright' is not installed."

    cmd = [sys.executable, "-m", "playwright", "install", "chromium"]
    logger.info("[PLAYWRIGHT LAUNCH] Installing Chromium via: %s", " ".join(cmd))
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except Exception as error:
        return False, f"Failed to execute Playwright installer: {error}"

    if completed.returncode == 0:
        return True, "Playwright Chromium installed successfully."

    detail = (completed.stderr or completed.stdout or "").strip()
    return False, f"Installer exited with code {completed.returncode}: {detail[:400]}"


def launch_playwright_browser(
    playwright_instance: Any,
    allow_auto_install: bool = False,
) -> tuple[Any, str]:
    """Launch headless Chromium using env path, bundled binary, or system binary.

    Returns:
        ``(browser, launch_source)`` where ``launch_source`` is ``"env:<path>"``,
        ``"bundled"``, or ``"system:<path>"``.
    """
    errors: list[str] = []

    env_path = PLAYWRIGHT_EXECUTABLE_PATH or os.getenv("PLAYWRIGHT_EXECUTABLE_PATH", "").strip()
    if env_path:
        try:
            browser = playwright_instance.chromium.launch(
                headless=True,
                executable_path=env_path,
                args=PLAYWRIGHT_LAUNCH_ARGS,
            )
            return browser, f"env:{env_path}"
        except Exception as err:
            errors.append(f"env ({env_path}): {err}")

    # 1. Try Playwright's bundled Chromium (installed via `playwright install chromium`)
    try:
        browser = playwright_instance.chromium.launch(
            headless=True,
            args=PLAYWRIGHT_LAUNCH_ARGS,
        )
        return browser, "bundled"
    except Exception as err:
        errors.append(f"bundled: {err}")

    # 2. Try system Chromium (e.g. installed via Streamlit Cloud `packages.txt`)
    system_chromium = find_system_chromium()
    if system_chromium and system_chromium != env_path:
        try:
            browser = playwright_instance.chromium.launch(
                headless=True,
                executable_path=system_chromium,
                args=PLAYWRIGHT_LAUNCH_ARGS,
            )
            return browser, f"system:{system_chromium}"
        except Exception as err:
            errors.append(f"system ({system_chromium}): {err}")

    # 3. Optional explicit opt-in runtime install for ephemeral cloud containers
    if allow_auto_install:
        ok, install_msg = install_playwright_chromium()
        if ok:
            try:
                browser = playwright_instance.chromium.launch(
                    headless=True,
                    args=PLAYWRIGHT_LAUNCH_ARGS,
                )
                return browser, "bundled_auto_installed"
            except Exception as err:
                errors.append(f"bundled_after_install: {err}")
        else:
            errors.append(f"auto_install: {install_msg}")

    raise RuntimeError("Unable to launch Chromium. Attempts: " + " | ".join(errors))


def render_with_playwright(
    browser: Any,
    url: str,
    fallback_status_code: int | None = None,
    wait_ms: int | None = None,
) -> dict[str, Any]:
    """Render a page in headless Chromium via Playwright and extract via ``extract_page_data``."""
    settle_ms = PLAYWRIGHT_WAIT_MS if wait_ms is None else wait_ms
    page = browser.new_page(
        user_agent=HEADERS["User-Agent"],
        viewport={"width": 1280, "height": 800},
    )

    try:
        logger.info("[PLAYWRIGHT NAVIGATION] URL=%s", url)
        response = page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=PLAYWRIGHT_TIMEOUT_MS,
        )

        # Best-effort wait for SPA network hydration without failing on sticky beacons.
        try:
            page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            logger.debug("[PLAYWRIGHT NAVIGATION] networkidle wait timed out for %s; continuing", url)

        if settle_ms > 0:
            page.wait_for_timeout(settle_ms)

        html = page.content()
        status_code = response.status if response else fallback_status_code

        logger.info("[PLAYWRIGHT EXTRACTION] URL=%s | HTML bytes=%s", url, len(html or ""))
        extracted = extract_page_data(
            html,
            normalize_url(page.url) or url,
            status_code,
            "Playwright",
        )
        return extracted
    finally:
        page.close()


def run_playwright_diagnostics(test_url: str | None = None) -> dict[str, Any]:
    """Run a safe 5-step Playwright deployment diagnostic against one permitted homepage.

    Checks:
      1. Playwright installed
      2. Chromium available
      3. Browser launch
      4. Page navigation
      5. HTML extraction

    Never exposes environment secrets and respects ``robots.txt``.
    """
    target_url = normalize_url(test_url or "https://www.sthiroot.com/")
    checks: list[dict[str, str]] = []
    sample_result: dict[str, Any] | None = None
    launch_source: str | None = None

    def _record(name: str, passed: bool, detail: str) -> None:
        checks.append({
            "Check": name,
            "Status": "PASS" if passed else "FAIL",
            "Detail": detail,
        })

    # 1. Playwright Python package
    pkg_ok = is_playwright_installed()
    _record(
        "Playwright installed",
        pkg_ok,
        "playwright Python package is importable."
        if pkg_ok
        else "playwright Python package is NOT installed (pip install playwright).",
    )
    if not pkg_ok:
        for pending in ("Chromium available", "Browser launch", "Page navigation", "HTML extraction"):
            _record(pending, False, "Skipped because Playwright package is not installed.")
        return {
            "checks": checks,
            "all_passed": False,
            "launch_source": None,
            "test_url": target_url,
            "sample_result": None,
        }

    playwright_ctx = None
    browser = None
    try:
        from playwright.sync_api import sync_playwright

        playwright_ctx = sync_playwright().start()

        # 2. Chromium executable check (bundled or system)
        bundled_path = None
        try:
            candidate = playwright_ctx.chromium.executable_path
            if candidate and Path(candidate).is_file():
                bundled_path = candidate
        except Exception:
            bundled_path = None

        system_path = find_system_chromium()
        chromium_found = bundled_path or system_path
        _record(
            "Chromium available",
            bool(chromium_found),
            f"Found Chromium binary: {chromium_found}"
            if chromium_found
            else "No bundled or system Chromium binary found. Install via packages.txt ('chromium') or 'playwright install chromium'.",
        )

        # 3. Browser launch
        try:
            browser, launch_source = launch_playwright_browser(
                playwright_ctx,
                allow_auto_install=False,
            )
            _record("Browser launch", True, f"Launched headless Chromium ({launch_source}).")
        except Exception as launch_err:
            _record("Browser launch", False, str(launch_err)[:300])
            _record("Page navigation", False, "Skipped because browser launch failed.")
            _record("HTML extraction", False, "Skipped because browser launch failed.")
            return {
                "checks": checks,
                "all_passed": False,
                "launch_source": None,
                "test_url": target_url,
                "sample_result": None,
            }

        # 4. Page navigation (respect robots.txt)
        if not target_url:
            _record("Page navigation", False, "Invalid diagnostic target URL.")
            _record("HTML extraction", False, "Skipped because navigation target is invalid.")
        else:
            session = requests.Session()
            session.headers.update(HEADERS)
            try:
                robots = get_robots_parser(target_url, session)
                allowed = robots.can_fetch(HEADERS["User-Agent"], target_url)
            finally:
                session.close()

            if not allowed:
                _record(
                    "Page navigation",
                    False,
                    f"Blocked by robots.txt for {target_url}; diagnostic respected restriction.",
                )
                _record("HTML extraction", False, "Skipped due to robots.txt restriction.")
            else:
                try:
                    sample_result = render_with_playwright(browser, target_url)
                    _record(
                        "Page navigation",
                        sample_result.get("status_code") is not None,
                        f"Navigated to {sample_result['url']} (HTTP {sample_result.get('status_code')}).",
                    )
                    # 5. HTML extraction
                    extracted_ok = bool(
                        sample_result.get("title")
                        or int(sample_result.get("word_count") or 0) > 0
                    )
                    _record(
                        "HTML extraction",
                        extracted_ok,
                        (
                            f"Title={bool(sample_result.get('title'))}, "
                            f"H1 count={sample_result.get('h1_count')}, "
                            f"Words={sample_result.get('word_count')}, "
                            f"Internal links={sample_result.get('internal_links')}."
                        ),
                    )
                except Exception as nav_err:
                    _record("Page navigation", False, str(nav_err)[:300])
                    _record("HTML extraction", False, "Skipped because page navigation failed.")

    except Exception as outer_err:
        _record("Browser launch", False, f"Playwright startup error: {str(outer_err)[:300]}")
        for pending in ("Page navigation", "HTML extraction"):
            if not any(c["Check"] == pending for c in checks):
                _record(pending, False, "Skipped due to startup error.")
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception as close_err:
                logger.warning("Error closing diagnostic browser: %s", close_err)
        if playwright_ctx is not None:
            try:
                playwright_ctx.stop()
            except Exception as stop_err:
                logger.warning("Error stopping diagnostic playwright: %s", stop_err)

    return {
        "checks": checks,
        "all_passed": all(c["Status"] == "PASS" for c in checks),
        "launch_source": launch_source,
        "test_url": target_url,
        "sample_result": sample_result,
    }


# =====================================================
# HYBRID WEBSITE CRAWLER
# =====================================================

def crawl_website_with_diagnostics(
    start_url: str,
    max_pages: int | None = None,
    crawl_delay: float | None = None,
    enable_playwright: bool | None = None,
    brand_name: str | None = None,
    word_count_threshold: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Crawl public pages using Requests + Playwright fallback, returning ``(pages, diagnostics)``."""
    if max_pages is None:
        max_pages = MAX_CRAWL_PAGES
    if crawl_delay is None:
        crawl_delay = CRAWL_DELAY_SECONDS
    if enable_playwright is None:
        enable_playwright = PLAYWRIGHT_ENABLED
    if word_count_threshold is None:
        word_count_threshold = PLAYWRIGHT_WORD_COUNT_THRESHOLD

    normalized_start = normalize_url(start_url)
    if not normalized_start:
        raise ValueError(f"Invalid starting website URL: {start_url!r}")

    allowed_domain = get_domain(normalized_start)
    if not allowed_domain:
        raise ValueError(f"Could not determine domain from URL: {start_url!r}")

    brand_label = brand_name or allowed_domain
    logger.info(
        "[CRAWL START] Brand=%s | URL=%s | MaxPages=%s | PlaywrightEnabled=%s",
        brand_label,
        normalized_start,
        max_pages,
        enable_playwright,
    )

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

    diagnostics: dict[str, Any] = {
        "brand": brand_label,
        "start_url": normalized_start,
        "playwright_enabled": bool(enable_playwright),
        "playwright_package_installed": is_playwright_installed(),
        "playwright_available": False,
        "launch_source": None,
        "playwright_triggered_count": 0,
        "playwright_success_count": 0,
        "playwright_failure_count": 0,
        "playwright_errors": [],
        "requests_only_count": 0,
        "failed_count": 0,
        "total_pages": 0,
        "rendering_counts": {},
    }

    playwright_ctx = None
    browser = None
    launch_failed_reason: str | None = None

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
                logger.info("[ROBOTS BLOCKED] Brand=%s | URL=%s", brand_label, url)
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
                    logger.info("[ROBOTS BLOCKED AFTER REDIRECT] Brand=%s | URL=%s", brand_label, final_url)
                    continue

                content_type = response.headers.get("Content-Type", "").lower()
                if "text/html" not in content_type:
                    logger.debug("[SKIPPED NON-HTML] %s (%s)", final_url, content_type)
                    continue

                logger.info(
                    "[REQUESTS SUCCESS] Brand=%s | URL=%s | Status=%s | Bytes=%s",
                    brand_label,
                    final_url,
                    response.status_code,
                    len(response.content or b""),
                )

                requests_data = extract_page_data(
                    response.content,
                    final_url,
                    response.status_code,
                    "Requests",
                )
                words_before = requests_data["word_count"]
                logger.info(
                    "[REQUESTS EXTRACTION] Brand=%s | URL=%s | Status=%s | Words=%s | H1=%s | Links=%s/%s",
                    brand_label,
                    final_url,
                    requests_data["status_code"],
                    words_before,
                    requests_data["h1_count"],
                    requests_data["internal_links"],
                    requests_data["external_links"],
                )

                page_data = requests_data
                needs_browser, trigger_reason = should_trigger_playwright(
                    requests_data,
                    domain=allowed_domain,
                    enable_playwright=bool(enable_playwright),
                    word_count_threshold=word_count_threshold,
                )

                if needs_browser:
                    diagnostics["playwright_triggered_count"] += 1
                    logger.info(
                        "[PLAYWRIGHT TRIGGERED] Brand=%s | URL=%s | Reason=%s | WordsBefore=%s | H1Before=%s",
                        brand_label,
                        final_url,
                        trigger_reason,
                        words_before,
                        requests_data["h1_count"],
                    )

                    if launch_failed_reason is not None:
                        diagnostics["playwright_failure_count"] += 1
                        logger.warning(
                            "[PLAYWRIGHT FAILURE] Brand=%s | URL=%s | Stage=launch_cached | Reason=%s",
                            brand_label,
                            final_url,
                            launch_failed_reason,
                        )
                    else:
                        try:
                            if browser is None:
                                logger.info(
                                    "[PLAYWRIGHT LAUNCH] Brand=%s | URL=%s | Starting Chromium",
                                    brand_label,
                                    final_url,
                                )
                                from playwright.sync_api import sync_playwright

                                playwright_ctx = sync_playwright().start()
                                browser, launch_source = launch_playwright_browser(
                                    playwright_ctx,
                                    allow_auto_install=PLAYWRIGHT_AUTO_INSTALL,
                                )
                                diagnostics["playwright_available"] = True
                                diagnostics["launch_source"] = launch_source
                                logger.info(
                                    "[PLAYWRIGHT LAUNCH] Brand=%s | Ready | Source=%s",
                                    brand_label,
                                    launch_source,
                                )
                        except Exception as launch_err:
                            launch_failed_reason = str(launch_err)
                            diagnostics["playwright_failure_count"] += 1
                            if len(diagnostics["playwright_errors"]) < 20:
                                diagnostics["playwright_errors"].append({
                                    "url": final_url,
                                    "stage": "launch",
                                    "error": launch_failed_reason[:400],
                                })
                            logger.error(
                                "[PLAYWRIGHT FAILURE] Brand=%s | URL=%s | Stage=launch | Error=%s",
                                brand_label,
                                final_url,
                                launch_failed_reason,
                            )

                        # Run per-page navigation if browser launched (errors do NOT disable future pages)
                        if browser is not None:
                            try:
                                rendered = render_with_playwright(
                                    browser,
                                    final_url,
                                    fallback_status_code=requests_data["status_code"],
                                )
                                chosen, pick_reason = select_better_extraction(
                                    requests_data,
                                    rendered,
                                    word_count_threshold=word_count_threshold,
                                )
                                page_data = chosen
                                if chosen.get("rendering_type") == "Playwright":
                                    diagnostics["playwright_success_count"] += 1
                                    logger.info(
                                        "[PLAYWRIGHT SUCCESS] Brand=%s | URL=%s | WordsBefore=%s | WordsAfter=%s | H1=%s | Status=%s | Reason=%s",
                                        brand_label,
                                        final_url,
                                        words_before,
                                        chosen["word_count"],
                                        chosen["h1_count"],
                                        chosen["status_code"],
                                        pick_reason,
                                    )
                                else:
                                    logger.info(
                                        "[PLAYWRIGHT SUCCESS] Brand=%s | URL=%s | KeptRequests | WordsBefore=%s | WordsAfter=%s | Reason=%s",
                                        brand_label,
                                        final_url,
                                        words_before,
                                        rendered["word_count"],
                                        pick_reason,
                                    )
                            except Exception as page_err:
                                err_text = str(page_err)
                                diagnostics["playwright_failure_count"] += 1
                                if len(diagnostics["playwright_errors"]) < 20:
                                    diagnostics["playwright_errors"].append({
                                        "url": final_url,
                                        "stage": "render",
                                        "error": err_text[:400],
                                    })
                                logger.error(
                                    "[PLAYWRIGHT FAILURE] Brand=%s | URL=%s | Stage=render | WordsBefore=%s | Error=%s",
                                    brand_label,
                                    final_url,
                                    words_before,
                                    err_text,
                                )

                if page_data.get("rendering_type") == "Requests":
                    diagnostics["requests_only_count"] += 1

                results.append(page_data)
                logger.info(
                    "[FINAL EXTRACTION] Brand=%s | URL=%s | Rendering=%s | Status=%s | WordsBefore=%s | WordsAfter=%s | H1=%s",
                    brand_label,
                    page_data["url"],
                    page_data["rendering_type"],
                    page_data["status_code"],
                    words_before,
                    page_data["word_count"],
                    page_data["h1_count"],
                )

                if crawl_delay > 0:
                    time.sleep(crawl_delay)

            except requests.RequestException as error:
                diagnostics["failed_count"] += 1
                logger.error(
                    "[FINAL EXTRACTION] Brand=%s | URL=%s | Rendering=Failed | Error=%s",
                    brand_label,
                    url,
                    error,
                )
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
        if playwright_ctx is not None:
            try:
                playwright_ctx.stop()
            except Exception as stop_err:
                logger.warning("Error stopping playwright: %s", stop_err)
        session.close()

    rendering_counts: dict[str, int] = {}
    for item in results:
        rtype = str(item.get("rendering_type") or "Unknown")
        rendering_counts[rtype] = rendering_counts.get(rtype, 0) + 1

    diagnostics["total_pages"] = len(results)
    diagnostics["rendering_counts"] = rendering_counts
    if launch_failed_reason:
        diagnostics["launch_error"] = launch_failed_reason[:400]

    logger.info(
        "[CRAWL COMPLETE] Brand=%s | URL=%s | Pages=%s | Rendering=%s | PWTriggered=%s | PWSuccess=%s | PWFail=%s",
        brand_label,
        normalized_start,
        len(results),
        rendering_counts,
        diagnostics["playwright_triggered_count"],
        diagnostics["playwright_success_count"],
        diagnostics["playwright_failure_count"],
    )

    return results, diagnostics


def crawl_website(
    start_url: str,
    max_pages: int | None = None,
    crawl_delay: float | None = None,
    enable_playwright: bool | None = None,
    brand_name: str | None = None,
    word_count_threshold: int | None = None,
) -> list[dict[str, Any]]:
    """Backward-compatible wrapper returning only the list of crawled page dicts."""
    pages, _ = crawl_website_with_diagnostics(
        start_url=start_url,
        max_pages=max_pages,
        crawl_delay=crawl_delay,
        enable_playwright=enable_playwright,
        brand_name=brand_name,
        word_count_threshold=word_count_threshold,
    )
    return pages

