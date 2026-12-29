# Universal Instagram CSV Import Guide

## Supported Export Columns & Automatic Aliases
You do **not** need every column in every CSV. The importer automatically maps common headers (and lets you override any mapping manually inside **Import Center → Column Mapping**):

| Standard Field | Recognized Aliases (Case/Space/Punctuation Insensitive) |
| --- | --- |
| `shortcode` | `Shortcode`, `short_code`, `code`, `post_code` |
| `post_url` | `URL`, `post_url`, `permalink`, `link`, `post_link`, `instagram_url` |
| `post_id` | `post_id`, `ID`, `media_id`, `ig_id`, `instagram_id` |
| `username` | `Username`, `account`, `profile_username`, `owner_username`, `handle` |
| `post_date` | `Date Created`, `Timestamp`, `post_date`, `published_at`, `created_at`, `taken_at`, `date` |
| `post_type` | `post_type`, `media_type`, `content_type`, `type`, `format` |
| `caption` | `Caption`, `description`, `text`, `post_caption` |
| `likes` | `Likes`, `like_count`, `total_likes`, `likes_count`, `Formatted Likes` *(fallback)* |
| `comments` | `Comments`, `comment_count`, `total_comments`, `comments_count`, `Formatted Comments` *(fallback)* |
| `views` | `Views`, `Views Shown`, `video_views`, `play_count`, `view_count`, `plays`, `Formatted Views` *(fallback)* |
| `shares` | `shares`, `share_count`, `reshares` |
| `saves` | `saves`, `save_count`, `saved`, `bookmarks` |
| `engagement_rate` | `Engagement Rate (%)`, `engagement_rate`, `er_pct`, `er`, `eng_rate` |
| `display_url` | `Display URL`, `thumbnail_url`, `thumbnail`, `image_url`, `media_url` |
| `collection_date` | `Collection Date`, `collected_at`, `scraped_at`, `exported_at`, `fetched_at` |

Raw numeric columns (`Likes`, `Comments`, `Views`) are always preferred over formatted equivalents (`Formatted Likes`, etc.). Compact strings such as `1,234`, `1.5K`, and `2.3M` are parsed automatically. Blank/`--`/`N/A` values stay `NULL` (**never** replaced with `0`).

## Deduplication Priority (Filename Is Never Used)
1. **Instagram Shortcode** (also extracted automatically from `/p/CODE/` or `/reel/CODE/` URLs when missing)
2. **Canonical Post URL** (query strings stripped, normalized `https://www.instagram.com/.../`)
3. **Unique Instagram Post ID**

Uploading 5 overlapping exports sorted by Likes, Comments, Views, Date, and ER containing the same 234 posts consolidates into **234 unique posts** (936 duplicates merged, NOT 1,170).

## Conflict Resolution Strategy
- Missing incoming values **never** overwrite valid stored values.
- Missing stored values are filled from incoming records.
- When two non-null numeric metrics disagree:
  1. Prefer the record with the newer `collection_date`.
  2. If `collection_date` ties or is missing, keep the higher valid count.
  3. Every conflict is logged on the import batch record and shown in **Import Center** & **Data Quality**.

## Importing Data for a New Profile
1. Open **Instagram Analytics → Import Center**.
2. Upload one or more `.csv` exports.
3. Inspect the auto-detected column mappings (override if any custom header wasn't matched).
4. Review the **Consolidation Preview** (raw rows, unique posts, duplicates, merged records, conflicts, invalid rows).
5. Select **Create New Profile** (username pre-filled if detected) or **Existing Profile**, confirm, and click **Confirm & Merge Into Database**.
