
# collectors/seo_analyzer.py
"""Transparent on-page SEO heuristic analyzer.

Note: Unified Fitness Dashboard SEO scores (0-100) measure internal on-page hygiene checks
(metadata, headings, HTTP status, links, and extracted word count). They are
NOT equivalent to Google's proprietary search ranking scores.
"""

from __future__ import annotations

from typing import Any

# Transparent scoring rubric (must sum to 100)
SEO_SCORING_RULES: dict[str, int] = {
    "title_present": 15,
    "meta_description_present": 15,
    "h1_present": 15,
    "single_h1": 10,
    "title_length": 10,
    "meta_description_length": 10,
    "http_200": 15,
    "internal_links": 5,
    "content_length": 5,
}

# Critical issue messages used consistently for classification and analytics
CRITICAL_ISSUE_LABELS = {
    "Missing title",
    "Missing meta description",
    "Missing H1 heading",
    "HTTP response is not 200",
    "Page failed to crawl",
}


def analyze_seo(page: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a single crawled page dictionary and return transparent SEO results.

    Separates critical errors (``critical_issues``) from non-critical
    recommendations/warnings (``warnings``), while retaining the combined
    ``issues`` list and ``suggestions`` list for backward compatibility.
    """
    score = 0
    critical_issues: list[str] = []
    warnings: list[str] = []
    suggestions: list[str] = []
    breakdown: dict[str, dict[str, Any]] = {}

    title = (page.get("title") or "").strip()
    description = (page.get("meta_description") or "").strip()
    h1 = (page.get("h1") or "").strip()
    h1_count = int(page.get("h1_count") or 0)
    status_code = page.get("status_code")
    internal_links = int(page.get("internal_links") or 0)
    word_count = int(page.get("word_count") or 0)
    rendering_type = page.get("rendering_type") or ""

    if rendering_type == "Failed":
        critical_issues.append("Page failed to crawl")
        suggestions.append("Verify URL accessibility, DNS, TLS, and server uptime.")

    # 1. Title exists (15 pts) - Critical
    if title:
        score += SEO_SCORING_RULES["title_present"]
        breakdown["title_present"] = {"points": 15, "max": 15, "passed": True}
    else:
        critical_issues.append("Missing title")
        suggestions.append("Add a descriptive page title.")
        breakdown["title_present"] = {"points": 0, "max": 15, "passed": False}

    # 2. Meta description exists (15 pts) - Critical
    if description:
        score += SEO_SCORING_RULES["meta_description_present"]
        breakdown["meta_description_present"] = {"points": 15, "max": 15, "passed": True}
    else:
        critical_issues.append("Missing meta description")
        suggestions.append("Add a unique meta description.")
        breakdown["meta_description_present"] = {"points": 0, "max": 15, "passed": False}

    # 3. H1 exists (15 pts) - Critical
    if h1 or h1_count > 0:
        score += SEO_SCORING_RULES["h1_present"]
        breakdown["h1_present"] = {"points": 15, "max": 15, "passed": True}
    else:
        critical_issues.append("Missing H1 heading")
        suggestions.append("Add a clear, single main H1 heading describing the page.")
        breakdown["h1_present"] = {"points": 0, "max": 15, "passed": False}

    # 4. Exactly one H1 (10 pts) - Warning if >1 (missing already flagged above)
    if h1_count == 1:
        score += SEO_SCORING_RULES["single_h1"]
        breakdown["single_h1"] = {"points": 10, "max": 10, "passed": True}
    elif h1_count > 1:
        warnings.append("Multiple H1 headings detected")
        suggestions.append("Review the heading hierarchy and prefer one primary H1 per page.")
        breakdown["single_h1"] = {"points": 0, "max": 10, "passed": False}
    else:
        breakdown["single_h1"] = {"points": 0, "max": 10, "passed": False}

    # 5. Title length 30-60 chars (10 pts) - Warning
    if 30 <= len(title) <= 60:
        score += SEO_SCORING_RULES["title_length"]
        breakdown["title_length"] = {"points": 10, "max": 10, "passed": True}
    else:
        warnings.append("Title length needs review")
        if title:
            suggestions.append(
                f"Adjust title length ({len(title)} chars) to roughly 30-60 characters."
            )
        breakdown["title_length"] = {"points": 0, "max": 10, "passed": False}

    # 6. Meta description length 120-160 chars (10 pts) - Warning
    if 120 <= len(description) <= 160:
        score += SEO_SCORING_RULES["meta_description_length"]
        breakdown["meta_description_length"] = {"points": 10, "max": 10, "passed": True}
    else:
        warnings.append("Meta description length needs review")
        if description:
            suggestions.append(
                f"Adjust meta description length ({len(description)} chars) to roughly 120-160 characters."
            )
        breakdown["meta_description_length"] = {"points": 0, "max": 10, "passed": False}

    # 7. HTTP response == 200 (15 pts) - Critical
    if status_code == 200:
        score += SEO_SCORING_RULES["http_200"]
        breakdown["http_200"] = {"points": 15, "max": 15, "passed": True}
    else:
        critical_issues.append("HTTP response is not 200")
        suggestions.append(
            f"Investigate HTTP status ({status_code if status_code is not None else 'no response'})."
        )
        breakdown["http_200"] = {"points": 0, "max": 15, "passed": False}

    # 8. Internal links > 0 (5 pts) - Warning
    if internal_links > 0:
        score += SEO_SCORING_RULES["internal_links"]
        breakdown["internal_links"] = {"points": 5, "max": 5, "passed": True}
    else:
        warnings.append("No internal links detected")
        suggestions.append("Add relevant internal links to improve crawlability and navigation.")
        breakdown["internal_links"] = {"points": 0, "max": 5, "passed": False}

    # 9. Content length >= 100 words (5 pts) - Warning
    if word_count >= 100:
        score += SEO_SCORING_RULES["content_length"]
        breakdown["content_length"] = {"points": 5, "max": 5, "passed": True}
    else:
        warnings.append("Low extracted content")
        suggestions.append(
            "Expand meaningful body content or verify client-side rendering extracted all text."
        )
        breakdown["content_length"] = {"points": 0, "max": 5, "passed": False}

    issues = critical_issues + warnings

    return {
        "seo_score": score,
        "critical_issues": critical_issues,
        "warnings": warnings,
        "issues": issues,
        "suggestions": suggestions,
        "score_breakdown": breakdown,
    }


def classify_issues(issues: list[str] | None) -> tuple[list[str], list[str]]:
    """Split a legacy combined ``issues`` list into ``(critical_issues, warnings)``."""
    if not issues:
        return [], []
    critical: list[str] = []
    warnings: list[str] = []
    for item in issues:
        if item in CRITICAL_ISSUE_LABELS:
            critical.append(item)
        else:
            warnings.append(item)
    return critical, warnings


def analyze_website(pages: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Run SEO analysis across all crawled pages for a single website."""
    if not pages:
        return {
            "average_score": 0.0,
            "total_pages": 0,
            "critical_issue_count": 0,
            "warning_count": 0,
            "audited_pages": [],
        }

    audited_pages: list[dict[str, Any]] = []
    total_critical = 0
    total_warnings = 0

    for page in pages:
        audit = analyze_seo(page)
        total_critical += len(audit["critical_issues"])
        total_warnings += len(audit["warnings"])
        audited_pages.append({**page, **audit})

    average_score = round(
        sum(item["seo_score"] for item in audited_pages) / len(audited_pages),
        2,
    )

    return {
        "average_score": average_score,
        "total_pages": len(audited_pages),
        "critical_issue_count": total_critical,
        "warning_count": total_warnings,
        "audited_pages": audited_pages,
    }

