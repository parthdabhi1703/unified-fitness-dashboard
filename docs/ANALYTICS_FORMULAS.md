# Instagram Analytics Formulas & Methodology

## Engagement Metrics
- **Raw Total Engagement (`engagement_total`):** Sum of all available non-null interaction counts for a post:
  `likes + comments (+ shares + saves if present)`. Returns `NULL` if every interaction field is missing (never imputes `0`).
- **Follower-Normalized Engagement Rate (%):**
  `(Avg Total Engagement / Followers) × 100`
  Only computed when `followers > 0` and engagement values exist. Displayed as **Unavailable** otherwise.
- **CSV-Provided Engagement Rate:** When no follower count exists but the export supplies `Engagement Rate (%)`, the dashboard explicitly labels the basis as *"CSV-provided engagement rate (source export definition)"* and avoids equating it to reach-based Meta ER.

## Fair Comparison Rules
- **Raw Engagement**, **Follower-Normalized ER (%)**, and **Reach-Normalized ER (%)** are distinct metrics and must never be compared as equivalent.
- Follower snapshot dates are shown beside follower counts.
- Competitive comparisons support a shared date window.

## Posting Cadence & Timing
- Timestamps are parsed as UTC (supports Unix seconds, Unix ms, ISO-8601, and standard date strings) and converted to the profile's configured timezone (`Asia/Kolkata` default).
- `posts_per_week = posts / (span_days / 7.0)`
- `posts_per_month = posts / (span_days / 30.4375)`
- Best weekday / hour recommendations require `posts >= min_sample` (default `3`) and rank by **median engagement** to reduce viral distortion.

## Outlier Detection
- **IQR Upper Fence:** `Q3 + 1.5 × (Q3 - Q1)`
- **Modified Z-Score:** `0.6745 × (x - median) / MAD` (`0.0` when `MAD == 0`)
- **Percentile Rank:** Rank / N × 100.

## Caption Length Groups
- **Short:** 0–25 words
- **Medium:** 26–75 words
- **Long:** 76–149 words
- **Very Long:** 150+ words

## Hashtags & Smart Insights
- Hashtags are extracted case-insensitively (`#([A-Za-z0-9_]+)`) and deduplicated per post.
- Hashtag and timing stats express **association only — never causation**.
- Insights display supporting metric, sample size, baseline, and confidence label (`High` >= 20, `Moderate` >= `min_sample`, `Low` < `min_sample`).

## Data Quality Completeness (%)
Computed over the 4 core fields (`likes`, `comments`, `timestamp`, `caption`):
`(Present Core Cells / (Total Posts × 4)) × 100`.
