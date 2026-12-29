# analytics/recommendations.py
"""Rule-based prioritized SEO recommendations generated from stored audit records."""

from __future__ import annotations

from typing import Any

ISSUE_GUIDANCE: dict[str, str] = {
    "Page failed to crawl": "Check DNS, TLS, server uptime, timeouts, and firewall rules.",
    "HTTP response is not 200": "Fix broken links, server errors, or unnecessary redirects.",
    "Missing title": "Add a unique, descriptive <title> tag (30-60 characters).",
    "Missing meta description": "Add a compelling unique meta description (120-160 characters).",
    "Missing H1 heading": "Add one clear H1 heading describing the primary topic of the page.",
    "Multiple H1 headings detected": "Consolidate to a single primary H1 and use H2/H3 for subsections.",
    "Title length needs review": "Tune title length to roughly 30-60 characters to avoid truncation.",
    "Meta description length needs review": "Tune meta description length to roughly 120-160 characters.",
    "No internal links detected": "Add relevant internal links to improve discoverability and navigation.",
    "Low extracted content": "Add substantial descriptive text or confirm JS rendering extracted the body.",
}


def generate_recommendations(latest_pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate stored critical issues and warnings into prioritized action items."""
    if not latest_pages:
        return []

    buckets: dict[tuple[str, str, str], list[str]] = {}

    for page in latest_pages:
        brand = page.get("brand") or "Unknown"
        url = page.get("url") or ""

        for issue in page.get("critical_issues") or []:
            key = (brand, "Critical", issue)
            buckets.setdefault(key, []).append(url)

        for warning in page.get("warnings") or []:
            key = (brand, "Warning", warning)
            buckets.setdefault(key, []).append(url)

    recommendations: list[dict[str, Any]] = []
    for (brand, severity, issue), urls in buckets.items():
        unique_urls = sorted(set(urls))
        recommendations.append({
            "brand": brand,
            "severity": severity,
            "issue": issue,
            "affected_pages": len(unique_urls),
            "recommended_action": ISSUE_GUIDANCE.get(
                issue,
                "Review the affected URLs and resolve the reported on-page SEO finding.",
            ),
            "sample_urls": ", ".join(unique_urls[:3]),
        })

    severity_rank = {"Critical": 0, "Warning": 1}
    recommendations.sort(
        key=lambda item: (severity_rank.get(item["severity"], 2), -item["affected_pages"], item["brand"])
    )
    return recommendations
