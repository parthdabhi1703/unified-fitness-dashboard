"""Comprehensive automated tests for Universal Instagram Analytics & Multi-Profile Intelligence."""

import csv
import io
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from analytics.instagram_analytics import (
    build_multi_profile_comparison,
    compute_account_overview,
    compute_caption_analysis,
    compute_content_type_analysis,
    compute_data_quality_report,
    compute_hashtag_intelligence,
    compute_outlier_analysis,
    compute_posting_patterns,
    filter_complete_posts,
    generate_smart_insights,
    posts_to_ig_dataframe,
)
from collectors.universal_ig_importer import (
    auto_detect_column_mapping,
    canonicalize_instagram_url,
    extract_hashtags,
    infer_post_type,
    merge_post_records,
    parse_compact_number,
    parse_timestamp_flexible,
    process_csv_uploads,
)
from database.db import init_db
from database.instagram_db import (
    create_profile,
    delete_import_batch,
    get_profile,
    init_instagram_db,
    list_import_batches,
    list_profile_posts,
    list_profiles,
    record_profile_snapshot,
    update_profile,
    upsert_imported_posts,
)


def _make_sample_export(rows: list[dict], sort_criteria: str) -> bytes:
    headers = [
        "ID", "Shortcode", "URL", "Views", "Views Shown", "Likes", "Comments",
        "Engagement Rate (%)", "Formatted Views", "Formatted Likes", "Formatted Comments",
        "Timestamp", "Date Created", "Caption", "Username", "Display URL",
        "Sort Criteria", "Sort Order", "Collection Date", "Total Content Collected",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=headers)
    writer.writeheader()
    for row in rows:
        writer.writerow({**row, "Sort Criteria": sort_criteria, "Sort Order": "desc"})
    return buf.getvalue().encode("utf-8")


class TestUniversalCsvImporter(unittest.TestCase):
    def test_auto_detect_mapping_prefers_raw_over_formatted_and_aliases(self):
        cols = [
            "ID", "Shortcode", "URL", "Views", "Formatted Views",
            "Likes", "Formatted Likes", "Comments", "Formatted Comments",
            "Engagement Rate (%)", "Date Created", "Caption", "Username",
            "Display URL", "Collection Date",
        ]
        m = auto_detect_column_mapping(cols)
        self.assertEqual(m["likes"], "Likes")
        self.assertEqual(m["comments"], "Comments")
        self.assertEqual(m["views"], "Views")
        self.assertEqual(m["post_date"], "Date Created")
        self.assertEqual(m["shortcode"], "Shortcode")
        self.assertEqual(m["post_url"], "URL")
        self.assertEqual(m["post_id"], "ID")

        alt = auto_detect_column_mapping([
            "like_count", "comment_count", "published_at", "permalink", "plays", "description", "account"
        ])
        self.assertEqual(alt["likes"], "like_count")
        self.assertEqual(alt["comments"], "comment_count")
        self.assertEqual(alt["post_date"], "published_at")
        self.assertEqual(alt["post_url"], "permalink")
        self.assertEqual(alt["views"], "plays")
        self.assertEqual(alt["caption"], "description")
        self.assertEqual(alt["username"], "account")

    def test_compact_number_and_nullable_preservation(self):
        self.assertIsNone(parse_compact_number(""))
        self.assertIsNone(parse_compact_number("--"))
        self.assertIsNone(parse_compact_number(None))
        self.assertEqual(parse_compact_number("1,234"), 1234)
        self.assertEqual(parse_compact_number("1.5K"), 1500)
        self.assertEqual(parse_compact_number("2.3M"), 2_300_000)
        with self.assertRaises(ValueError):
            parse_compact_number(-5)

    def test_timestamp_url_hashtags_and_post_type(self):
        iso_s, err_s = parse_timestamp_flexible(1735459200)
        iso_ms, err_ms = parse_timestamp_flexible(1735459200000)
        self.assertIsNone(err_s)
        self.assertIsNone(err_ms)
        self.assertEqual(iso_s, iso_ms)
        _, bad = parse_timestamp_flexible("not-a-timestamp")
        self.assertIsNotNone(bad)

        canon, code = canonicalize_instagram_url("https://instagram.com/reel/AbCdEf12/?igsh=xyz")
        self.assertEqual(canon, "https://www.instagram.com/reel/AbCdEf12/")
        self.assertEqual(code, "AbCdEf12")
        self.assertEqual(infer_post_type(None, canon), "Reel / Video")
        self.assertEqual(infer_post_type(None, "https://www.instagram.com/p/AbCdEf12/"), "Unknown")
        self.assertEqual(extract_hashtags("Try #Ayurveda and #ayurveda #Wellness"), ["#ayurveda", "#wellness"])

    def test_five_overlapping_234_post_exports_deduplicate_to_234(self):
        base_rows = []
        for i in range(234):
            base_rows.append({
                "ID": f"100000{i}",
                "Shortcode": f"SC_{i:04d}",
                "URL": f"https://www.instagram.com/p/SC_{i:04d}/",
                "Views": 1000 + i * 10,
                "Views Shown": 1000 + i * 10,
                "Likes": 50 + i,
                "Comments": 5 + (i % 10),
                "Engagement Rate (%)": 4.2,
                "Formatted Views": f"{1000 + i * 10}",
                "Formatted Likes": f"{50 + i}",
                "Formatted Comments": f"{5 + (i % 10)}",
                "Timestamp": 1735000000 + i * 3600,
                "Date Created": "2026-12-20T10:00:00Z",
                "Caption": f"Post {i} #sthiroot #wellness",
                "Username": "sthiroot.in",
                "Display URL": f"https://cdn.example.com/{i}.jpg",
                "Collection Date": "2026-12-29T12:00:00Z",
                "Total Content Collected": 234,
            })

        files = [
            ("export_likes.csv", _make_sample_export(sorted(base_rows, key=lambda r: r["Likes"], reverse=True), "likes")),
            ("export_comments.csv", _make_sample_export(sorted(base_rows, key=lambda r: r["Comments"], reverse=True), "comments")),
            ("export_views.csv", _make_sample_export(sorted(base_rows, key=lambda r: r["Views"], reverse=True), "views")),
            ("export_date.csv", _make_sample_export(base_rows, "date")),
            ("export_er.csv", _make_sample_export(list(reversed(base_rows)), "engagement_rate")),
        ]

        posts, stats = process_csv_uploads(files)
        self.assertEqual(stats["files_uploaded"], 5)
        self.assertEqual(stats["raw_rows"], 1170)
        self.assertEqual(stats["unique_posts"], 234)
        self.assertEqual(stats["duplicate_rows"], 936)
        self.assertEqual(stats["conflicting_records"], 0)
        self.assertEqual(stats["invalid_records"], 0)
        self.assertEqual(len(posts), 234)
        self.assertEqual(stats["detected_usernames"], ["sthiroot.in"])

    def test_merge_preserves_valid_values_and_logs_conflicts(self):
        existing = {
            "shortcode": "ABC123",
            "post_url": "https://www.instagram.com/p/ABC123/",
            "likes": 100,
            "comments": 10,
            "views": 1000,
            "caption": "Hello #fit",
            "hashtags": ["#fit"],
            "collection_date": "2026-12-20T00:00:00+00:00",
            "source_file": "old.csv",
        }
        incoming_newer = {
            "shortcode": "ABC123",
            "likes": 150,
            "comments": None,  # must NOT overwrite 10!
            "views": 1200,
            "collection_date": "2026-12-25T00:00:00+00:00",
            "source_file": "new.csv",
        }
        merged, conflicts, changed = merge_post_records(existing, incoming_newer)
        self.assertTrue(changed)
        self.assertEqual(merged["likes"], 150)
        self.assertEqual(merged["comments"], 10)
        self.assertEqual(merged["views"], 1200)
        self.assertEqual(len(conflicts), 2)
        self.assertEqual(conflicts[0]["reason"], "newer_collection_date")


class TestUniversalInstagramDbAndAnalytics(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "ig_universal.db"
        init_db(self.db_path)
        init_instagram_db(self.db_path, seed_examples=False)

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_profile_separation_reimport_and_batch_delete(self):
        p1 = create_profile("sthiroot.in", display_name="STHIROOT", followers=2000, db_path=self.db_path)
        p2 = create_profile("meeraayurveda", display_name="Meera", followers=5000, db_path=self.db_path)
        update_profile(p1, followers=2200, db_path=self.db_path)
        self.assertEqual(get_profile(p1, self.db_path)["followers"], 2200)
        record_profile_snapshot(p1, "2026-12-29", followers=2300, db_path=self.db_path)

        csv_a = _make_sample_export([
            {
                "ID": "1", "Shortcode": "SHARED1", "URL": "https://www.instagram.com/p/SHARED1/",
                "Views": 500, "Views Shown": 500, "Likes": 100, "Comments": 10,
                "Engagement Rate (%)": 5.0, "Formatted Views": "500", "Formatted Likes": "100",
                "Formatted Comments": "10", "Timestamp": 1735000000, "Date Created": "2026-12-20T10:00:00Z",
                "Caption": "Hello #wellness #ayurveda", "Username": "sthiroot.in",
                "Display URL": "", "Collection Date": "2026-12-29", "Total Content Collected": 1,
            }
        ], "likes")
        posts_a, stats_a = process_csv_uploads([("a.csv", csv_a)])
        batch1, res1 = upsert_imported_posts(p1, posts_a, stats_a, filenames=["a.csv"], db_path=self.db_path)
        self.assertEqual(res1["db_inserted"], 1)

        # Re-importing identical data into same profile must NOT duplicate
        batch2, res2 = upsert_imported_posts(p1, posts_a, stats_a, filenames=["a_reimport.csv"], db_path=self.db_path)
        self.assertEqual(res2["db_inserted"], 0)
        self.assertEqual(len(list_profile_posts(p1, db_path=self.db_path)), 1)

        # Importing same shortcode into a DIFFERENT profile must stay isolated
        upsert_imported_posts(p2, posts_a, stats_a, filenames=["p2.csv"], db_path=self.db_path)
        self.assertEqual(len(list_profile_posts(p1, db_path=self.db_path)), 1)
        self.assertEqual(len(list_profile_posts(p2, db_path=self.db_path)), 1)
        self.assertEqual(len(list_profiles(self.db_path)), 2)

        # Batch delete removes only posts belonging to that batch
        deleted = delete_import_batch(batch1, db_path=self.db_path)
        self.assertEqual(deleted, 1)
        self.assertEqual(len(list_profile_posts(p1, db_path=self.db_path)), 0)
        self.assertEqual(len(list_profile_posts(p2, db_path=self.db_path)), 1)
        self.assertGreaterEqual(len(list_import_batches(db_path=self.db_path)), 2)

    def test_analytics_comparison_insights_and_data_quality(self):
        p1 = create_profile("prof_a", followers=1000, db_path=self.db_path)
        p2 = create_profile("prof_b", followers=None, db_path=self.db_path)

        posts_a = [
            {
                "profile_id": p1, "profile_username": "prof_a", "shortcode": f"A{i}",
                "post_url": f"https://www.instagram.com/reel/A{i}/", "post_type": "Reel / Video",
                "post_date": f"2026-12-{10 + i:02d}T10:00:00+00:00",
                "likes": 100 if i < 6 else 900, "comments": 10, "views": 1000,
                "caption": "Morning wellness routine #yoga #health", "hashtags": ["#yoga", "#health"],
            }
            for i in range(7)
        ]
        posts_b = [
            {
                "profile_id": p2, "profile_username": "prof_b", "shortcode": f"B{i}",
                "post_url": f"https://www.instagram.com/p/B{i}/", "post_type": "Image",
                "post_date": f"2026-12-{10 + i:02d}T14:00:00+00:00",
                "likes": None if i == 0 else 80, "comments": 5, "views": None,
                "caption": "" if i == 0 else "Daily tip #health", "hashtags": [] if i == 0 else ["#health"],
            }
            for i in range(6)
        ]

        df_all = posts_to_ig_dataframe(posts_a + posts_b, tz_name="Asia/Kolkata")
        df_a = df_all[df_all["profile_id"] == p1]
        df_b = df_all[df_all["profile_id"] == p2]

        ov_a = compute_account_overview(df_a, "@prof_a", followers=1000)
        ov_b = compute_account_overview(df_b, "@prof_b", followers=None)
        self.assertIsNotNone(ov_a["follower_engagement_rate_pct"])
        self.assertIsNone(ov_b["follower_engagement_rate_pct"])  # No followers -> unavailable!
        self.assertEqual(ov_b["median_likes"], 80.0)  # Missing NOT treated as 0!

        patterns = compute_posting_patterns(df_a, min_sample=3)
        self.assertIsNotNone(patterns["posts_per_week"])
        self.assertEqual(len(compute_content_type_analysis(df_all)), 2)
        hdata = compute_hashtag_intelligence(df_all, min_sample=3)
        self.assertFalse(hdata["hashtags"].empty)
        self.assertFalse(hdata["co_occurrences"].empty)
        self.assertFalse(compute_caption_analysis(df_a).empty)

        outliers = compute_outlier_analysis(df_a)
        self.assertGreaterEqual(len(outliers["outliers_df"]), 1)

        comp = build_multi_profile_comparison(list_profiles(self.db_path), df_all)
        self.assertEqual(len(comp), 2)
        insights = generate_smart_insights(df_all, comparison_df=comp, min_sample=3)
        self.assertTrue(len(insights) >= 3)

        dq = compute_data_quality_report(df_b, followers=None)
        self.assertEqual(dq["missing_counts"]["likes"], 1)
        self.assertEqual(dq["missing_counts"]["captions"], 1)
        self.assertLess(dq["completeness_pct"], 100.0)
        self.assertEqual(len(filter_complete_posts(df_b, require_likes=True)), 5)

    def test_empty_dataset_graceful(self):
        empty = posts_to_ig_dataframe([])
        ov = compute_account_overview(empty, "@empty")
        self.assertEqual(ov["total_posts"], 0)
        self.assertIsNone(ov["avg_likes"])
        self.assertEqual(compute_data_quality_report(empty)["completeness_pct"], 0.0)
        self.assertIsNone(compute_outlier_analysis(empty)["median"])


if __name__ == "__main__":
    unittest.main()
