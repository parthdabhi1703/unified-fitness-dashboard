# Stage 2: Website Crawler & SEO Intelligence

**Status:** Implemented (Audited & Enhanced)

## Objective
Implement a polite, hybrid website crawler (Requests + BeautifulSoup/lxml + optional Playwright JavaScript rendering fallback) paired with a transparent, rule-based on-page SEO analyzer.

## Implemented Files
- `collectors/website_crawler.py` — URL normalization, `robots.txt` compliance, XML sitemap discovery, HTML metadata extraction, Playwright fallback, and crawl loop.
- `collectors/seo_analyzer.py` — Heuristic on-page SEO scoring (0–100), critical vs. warning issue classification, actionable suggestions, and per-criterion score breakdown.

## Crawling Pipeline
1. **Normalize starting URL** via `normalize_url()`: removes fragments, lowercases hostname, strips leading `www.`, drops default ports (`80`/`443`), normalizes empty path to `/`, rejects non-HTTP(S) and credentialed URLs.
2. **Fetch `robots.txt`** via `get_robots_parser()`:
   - HTTP `200`: parses directives with `urllib.robotparser.RobotFileParser`.
   - HTTP `404`: allows crawling (per RFC 9309).
   - HTTP `401`/`403` or network error: fails closed (`Disallow: /`).
3. **Discover sitemap URLs** via `discover_sitemap_urls()` and `parse_sitemap_xml()`:
   - Starts at `/sitemap.xml`, handles XML namespaces, recurses through `<sitemapindex>`, extracts `<urlset>` `<loc>` entries.
   - Filters to the normalized `allowed_domain` and deduplicates using `get_url_key()`.
4. **Crawl & Extract**:
   - Uses a persistent `requests.Session` with `UnifiedFitnessDashboardBot/1.0` User-Agent.
   - Enforces `robots.txt` before and after HTTP redirects.
   - Deduplicates both pre-redirect and post-redirect canonical URL keys.
   - Skips non-`text/html` responses.
   - Extracts title, meta description (case-insensitive `name="description"`), canonical link, H1/H2 counts, first H1 text, word count (excluding `script`, `style`, `noscript`, `svg`, `iframe`), internal links, and external links.
5. **Playwright JavaScript Rendering Fallback**:
   - Triggered when `enable_playwright=True` and extracted `word_count < 100` or `h1_count == 0`.
   - Uses headless Chromium with `wait_until="domcontentloaded"` and a 2-second settle wait.
   - Replaces the Requests result **only** if Playwright extracted strictly more words.
   - Gracefully logs and falls back to Requests data if Playwright or Chromium is unavailable.
6. **Rate Limiting**: Sleeps `CRAWL_DELAY_SECONDS` (default `0.5s`) between requests.

## Transparent SEO Scoring Rubric (100 Points Total)
| Criterion | Points | Severity if Failed |
| --- | --- | --- |
| Page `<title>` present | 15 | Critical (`Missing title`) |
| Meta description present | 15 | Critical (`Missing meta description`) |
| H1 heading present | 15 | Critical (`Missing H1 heading`) |
| HTTP status code == 200 | 15 | Critical (`HTTP response is not 200`) |
| Exactly one H1 heading | 10 | Warning (`Multiple H1 headings detected`) |
| Title length 30–60 chars | 10 | Warning (`Title length needs review`) |
| Meta description length 120–160 chars | 10 | Warning (`Meta description length needs review`) |
| At least 1 internal link | 5 | Warning (`No internal links detected`) |
| Extracted body word count >= 100 | 5 | Warning (`Low extracted content`) |

A failed page crawl (`rendering_type == "Failed"`) also logs a critical issue (`Page failed to crawl`).

> **Disclaimer:** Unified Fitness Dashboard SEO scores measure internal on-page hygiene only. They do **not** represent Google's actual ranking scores, Core Web Vitals, backlink authority, or indexing decisions.

## Issues Identified & Fixed During Audit
- **Playwright leak on launch failure**: Initialized `playwright = None` and closed `browser` and `playwright` independently inside `finally:`.
- **Duplicate H1 issues**: Previously emitted both `"Missing H1 heading"` and `"No H1 heading detected"` when `h1_count == 0`. Fixed so missing H1 emits one critical issue.
- **Redirect deduplication**: Added `final_key` tracking in `visited` so redirected URLs already listed in the sitemap are not crawled twice.
- **Case-insensitive meta description & canonical parsing**: Updated BeautifulSoup selectors to handle uppercase/mixed-case attribute values safely.
- **`get_domain(None)` guard**: Safely returns `None` when `normalize_url()` rejects a URL.
- **Critical vs. warning separation**: Added `critical_issues`, `warnings`, `score_breakdown`, and `classify_issues()` while preserving `issues` and `suggestions`.

## Observed Live Behavior (Prior Manual Runs)
- Playwright rendered the Meera Ayurveda homepage and extracted 1 H1 and approximately 1,266 words.
- Sitemap discovery previously found 4 STHIROOT URLs, 12 Meera Ayurveda URLs, and 9 Bellyvam URLs.

## Limitations
- Does not parse JavaScript-generated sitemaps or execute arbitrary click interactions.
- Only fetches `/sitemap.xml` unless referenced from a sitemap index (does not currently parse `Sitemap:` directives inside `robots.txt`).
- Playwright fallback requires `playwright` and Chromium installed (`playwright install chromium`).
- Sites returning `401`/`403` or failing `robots.txt` fetch are skipped conservatively.
