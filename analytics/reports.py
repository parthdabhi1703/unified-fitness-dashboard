# analytics/reports.py
"""Multi-format report generation (CSV, Excel, PDF) for Unified Fitness Dashboard."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from analytics.comparison import compare_previous_vs_latest
from analytics.recommendations import generate_recommendations


def _flatten_for_export(df: pd.DataFrame) -> pd.DataFrame:
    """Convert list/dict columns into readable semicolon-separated strings for CSV/Excel."""
    if df.empty:
        return df.copy()
    out = df.copy()
    for col in out.columns:
        if out[col].apply(lambda v: isinstance(v, (list, dict))).any():
            out[col] = out[col].apply(
                lambda v: "; ".join(str(x) for x in v) if isinstance(v, list) else str(v)
            )
    return out


def generate_csv_bytes(df: pd.DataFrame) -> bytes:
    """Serialize a DataFrame to UTF-8 CSV bytes."""
    return _flatten_for_export(df).to_csv(index=False).encode("utf-8")


def excel_export_available() -> bool:
    """Return True if ``openpyxl`` is installed for ``.xlsx`` exports."""
    try:
        import openpyxl  # noqa: F401
        return True
    except ImportError:
        return False


def generate_excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    """Generate a multi-sheet ``.xlsx`` workbook in memory using ``openpyxl``."""
    if not excel_export_available():
        raise RuntimeError(
            "Excel export requires 'openpyxl'. Install it with: pip install openpyxl"
        )

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for sheet_name, df in sheets.items():
            safe_name = sheet_name[:31].replace("/", "-").replace("\\", "-")
            export_df = _flatten_for_export(df) if not df.empty else pd.DataFrame({"Info": ["No data available"]})
            export_df.to_excel(writer, sheet_name=safe_name, index=False)
    buffer.seek(0)
    return buffer.getvalue()


def build_issue_summary_df(latest_pages: list[dict[str, Any]]) -> pd.DataFrame:
    """Return a prioritized SEO issue summary DataFrame from stored page records."""
    recs = generate_recommendations(latest_pages)
    if not recs:
        return pd.DataFrame()
    return pd.DataFrame(recs)


def build_historical_comparison_df(
    brands: list[str],
    db_path: Path | str | None = None,
) -> pd.DataFrame:
    """Return latest-vs-previous crawl comparison rows across all requested brands."""
    rows: list[dict[str, Any]] = []
    for brand in brands:
        comp = compare_previous_vs_latest(brand, db_path=db_path)
        if not comp:
            continue
        rows.append({
            "Brand": brand,
            "Previous Crawl ID": comp["previous_crawl_id"],
            "Previous Date": comp["previous_started_at"],
            "Previous Avg Score": comp["previous_avg_score"],
            "Latest Crawl ID": comp["latest_crawl_id"],
            "Latest Date": comp["latest_started_at"],
            "Latest Avg Score": comp["latest_avg_score"],
            "Score Delta": comp["average_score_delta"],
            "Improved Pages": comp["improved_count"],
            "Deteriorated Pages": comp["deteriorated_count"],
            "Unchanged Pages": comp["unchanged_count"],
            "New Pages": comp["new_pages_count"],
            "Removed Pages": comp["removed_pages_count"],
        })
    return pd.DataFrame(rows)


def _pdf_escape(text: str) -> str:
    """Escape text for PDF literal string objects using ASCII-safe latin-1 encoding."""
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_minimal_pdf(lines: list[tuple[str, int, bool]]) -> bytes:
    """Build a clean, multi-page standards-compliant PDF using Helvetica fonts.

    Each entry in ``lines`` is ``(text, font_size, is_bold)``.
    Works with zero third-party PDF dependencies.
    """
    page_width = 612
    page_height = 792
    margin_left = 48
    top_y = 748
    bottom_y = 50

    pages_content: list[list[str]] = []
    current: list[str] = []
    y = top_y

    for text, size, bold in lines:
        leading = size + 6
        if y - leading < bottom_y:
            pages_content.append(current)
            current = []
            y = top_y
        font_ref = "/F2" if bold else "/F1"
        safe_text = _pdf_escape(text)
        current.append(
            f"BT {font_ref} {size} Tf {margin_left} {y} Td ({safe_text}) Tj ET"
        )
        y -= leading

    if current or not pages_content:
        pages_content.append(current)

    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")  # placeholder
    pages_id = add_obj(b"")    # placeholder
    font_regular_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids: list[int] = []
    for content_lines in pages_content:
        stream_data = "\n".join(content_lines).encode("latin-1", "replace")
        content_id = add_obj(
            f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream"
        )
        page_id = add_obj(
            (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 {page_width} {page_height}] "
                f"/Resources << /Font << /F1 {font_regular_id} 0 R /F2 {font_bold_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")

    output = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode("ascii"))
        output.extend(obj)
        output.extend(b"\nendobj\n")

    xref_pos = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    output.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(output)


def _wrap_line(text: str, width: int = 92) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    buf = words[0]
    for word in words[1:]:
        if len(buf) + 1 + len(word) <= width:
            buf += " " + word
        else:
            lines.append(buf)
            buf = word
    lines.append(buf)
    return lines


def generate_pdf_report_bytes(
    kpis: dict[str, Any],
    comparison_df: pd.DataFrame,
    recommendations: list[dict[str, Any]],
    brand_filter: str | None = None,
) -> bytes:
    """Generate a Unified Fitness Dashboard PDF executive summary report strictly from stored data."""
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    scope = brand_filter if brand_filter else "All Brands"

    lines: list[tuple[str, int, bool]] = [
        ("Unified Fitness Dashboard - Digital Intelligence & SEO Report", 17, True),
        (f"Scope: {scope}   |   Generated: {timestamp}", 10, False),
        ("", 8, False),
        ("Disclaimer: SEO scores (0-100) measure internal on-page hygiene", 9, False),
        ("heuristics and are NOT equivalent to Google's proprietary ranking scores.", 9, False),
        ("", 10, False),
        ("1. Overall Performance Summary", 13, True),
        (f"- Brands Monitored: {kpis.get('brands_monitored', 0)}", 10, False),
        (f"- Pages Crawled (Latest Runs): {kpis.get('total_pages', 0)}", 10, False),
        (
            f"- Average SEO Score: {kpis['average_seo_score']}/100"
            if kpis.get("average_seo_score") is not None
            else "- Average SEO Score: N/A",
            10,
            False,
        ),
        (f"- Critical SEO Issues: {kpis.get('total_critical_issues', 0)}", 10, False),
        (f"- SEO Warnings: {kpis.get('total_warnings', 0)}", 10, False),
        (f"- Total Crawl Runs Recorded: {kpis.get('total_crawl_runs', 0)}", 10, False),
        (f"- Last Crawl Timestamp: {kpis.get('last_crawl_at') or 'Never'}", 10, False),
        ("", 10, False),
        ("2. Brand Comparison", 13, True),
    ]

    if not comparison_df.empty:
        for _, row in comparison_df.iterrows():
            summary = (
                f"{row['Brand']}: {row['Pages Crawled']} pages | "
                f"Avg Score {row['Average SEO Score']}/100 | "
                f"Metadata {row['Metadata Completeness (%)']}% | "
                f"H1 {row['H1 Completeness (%)']}% | "
                f"Tech Errors {row['Technical Errors']}"
            )
            for chunk in _wrap_line(summary, 94):
                lines.append((f"- {chunk}", 10, False))
    else:
        lines.append(("- No brand comparison data available yet.", 10, False))

    lines.append(("", 10, False))
    lines.append(("3. Top Prioritized SEO Recommendations", 13, True))

    if recommendations:
        for rec in recommendations[:20]:
            head = (
                f"[{rec['severity']}] {rec['brand']} - {rec['issue']} "
                f"({rec['affected_pages']} pages)"
            )
            lines.append((head, 10, True))
            for chunk in _wrap_line(f"Action: {rec['recommended_action']}", 90):
                lines.append((f"  {chunk}", 9, False))
    else:
        lines.append(("- No critical issues or warnings recorded in current crawl data.", 10, False))

    return _build_minimal_pdf(lines)
