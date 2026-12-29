# analytics/reports.py
"""Multi-format report generation (CSV, Excel, PDF) for Unified Fitness Dashboard."""

from __future__ import annotations

import io
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from analytics.comparison import compare_previous_vs_latest
from analytics.recommendations import generate_recommendations

# Illegal XML 1.0 control characters rejected by openpyxl / Excel
_EXCEL_ILLEGAL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
# Forbidden Excel worksheet name characters
_SHEET_FORBIDDEN_CHARS_RE = re.compile(r"[\\/*?:\[\]]")


def _sanitize_cell_value(value: Any, for_excel: bool = False) -> Any:
    """Convert nested, non-finite, control-char, or tz-aware values safely."""
    if value is None:
        return None

    # Handle pandas / numpy missing scalars (avoid ambiguity on array/list types)
    if isinstance(value, (list, tuple, set)):
        parts: list[str] = []
        for item in value:
            if isinstance(item, dict):
                parts.append(json.dumps(item, ensure_ascii=False, default=str))
            else:
                parts.append(str(item))
        text = "; ".join(parts)
        return _EXCEL_ILLEGAL_CHARS_RE.sub("", text) if for_excel else text

    if isinstance(value, dict):
        text = json.dumps(value, ensure_ascii=False, default=str)
        return _EXCEL_ILLEGAL_CHARS_RE.sub("", text) if for_excel else text

    if isinstance(value, (bool, np.bool_)):
        return bool(value)

    if isinstance(value, (float, np.floating)):
        fval = float(value)
        if not math.isfinite(fval):
            return None
        return fval

    if isinstance(value, (int, np.integer)):
        return int(value)

    if isinstance(value, pd.Timestamp):
        if pd.isna(value):
            return None
        if for_excel and value.tzinfo is not None:
            return value.tz_convert("UTC").tz_localize(None).to_pydatetime()
        return value.to_pydatetime()

    if isinstance(value, datetime):
        if for_excel and value.tzinfo is not None:
            return value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
        return _EXCEL_ILLEGAL_CHARS_RE.sub("", text) if for_excel else text

    if isinstance(value, str):
        return _EXCEL_ILLEGAL_CHARS_RE.sub("", value) if for_excel else value

    # Generic pandas NA/NaT check for remaining scalar objects
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    text = str(value)
    return _EXCEL_ILLEGAL_CHARS_RE.sub("", text) if for_excel else text


def _flatten_for_export(df: pd.DataFrame) -> pd.DataFrame:
    """Convert list/dict columns into readable semicolon-separated strings for CSV export."""
    if df is None or df.empty:
        return pd.DataFrame() if df is None else df.copy()
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].apply(lambda v: _sanitize_cell_value(v, for_excel=False))
    return out


def sanitize_sheet_name(raw_name: str, existing_names: set[str]) -> str:
    """Sanitize and deduplicate an Excel worksheet name (<=31 chars, no forbidden chars)."""
    cleaned = _SHEET_FORBIDDEN_CHARS_RE.sub("-", str(raw_name or "Sheet")).strip().strip("'")
    if not cleaned:
        cleaned = "Sheet"
    base = cleaned[:31]
    candidate = base
    suffix_idx = 2
    existing_lower = {name.lower() for name in existing_names}
    while candidate.lower() in existing_lower:
        suffix = f"_{suffix_idx}"
        candidate = f"{base[: 31 - len(suffix)]}{suffix}"
        suffix_idx += 1
    existing_names.add(candidate)
    return candidate


def _deduplicate_columns(columns: list[Any]) -> list[str]:
    """Ensure every DataFrame column name is a unique, non-empty string."""
    seen: dict[str, int] = {}
    result: list[str] = []
    for idx, col in enumerate(columns, start=1):
        name = str(col).strip() if col is not None else ""
        if not name:
            name = f"column_{idx}"
        count = seen.get(name, 0)
        seen[name] = count + 1
        result.append(name if count == 0 else f"{name}_{count + 1}")
    return result


def sanitize_dataframe_for_excel(df: pd.DataFrame | None) -> pd.DataFrame:
    """Prepare any DataFrame for safe OpenPyXL Excel serialization.

    Handles timezone-aware datetimes (converted to UTC naive), nested lists/dicts,
    NaN/NaT/infinity values, illegal XML control characters, and empty DataFrames
    without unnecessarily converting numeric columns to strings.
    """
    if df is None or df.empty or len(df.columns) == 0:
        return pd.DataFrame({"Info": ["No data available"]})

    out = df.copy()
    out.columns = _deduplicate_columns(list(out.columns))

    for col in out.columns:
        series = out[col]
        dtype = series.dtype

        if isinstance(dtype, pd.DatetimeTZDtype):
            # Excel does not support tz-aware datetimes; normalize to UTC naive.
            out[col] = series.dt.tz_convert("UTC").dt.tz_localize(None)
        elif pd.api.types.is_datetime64_any_dtype(dtype):
            out[col] = series
        elif pd.api.types.is_bool_dtype(dtype):
            out[col] = series
        elif pd.api.types.is_numeric_dtype(dtype):
            out[col] = series.replace([np.inf, -np.inf], np.nan)
        else:
            out[col] = series.apply(lambda v: _sanitize_cell_value(v, for_excel=True))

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
    """Generate a validated multi-sheet ``.xlsx`` workbook in memory using ``openpyxl``."""
    if not excel_export_available():
        raise RuntimeError(
            "Excel export requires 'openpyxl'. Install it with: pip install openpyxl"
        )

    if not sheets:
        sheets = {"Summary": pd.DataFrame({"Info": ["No data available"]})}

    buffer = io.BytesIO()
    used_names: set[str] = set()

    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for raw_sheet_name, df in sheets.items():
            safe_name = sanitize_sheet_name(raw_sheet_name, used_names)
            export_df = sanitize_dataframe_for_excel(df)
            export_df.to_excel(writer, sheet_name=safe_name, index=False)

            # Set modest readable column widths while guarding against openpyxl quirks
            worksheet = writer.sheets.get(safe_name)
            if worksheet is not None:
                for col_idx, col_name in enumerate(export_df.columns, start=1):
                    max_len = len(str(col_name))
                    if not export_df.empty:
                        sample_lengths = (
                            export_df[col_name]
                            .head(100)
                            .dropna()
                            .astype(str)
                            .str.len()
                        )
                        if not sample_lengths.empty:
                            max_len = max(max_len, int(sample_lengths.max()))
                    adjusted = min(max(max_len + 2, 12), 55)
                    col_letter = worksheet.cell(row=1, column=col_idx).column_letter
                    worksheet.column_dimensions[col_letter].width = adjusted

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
