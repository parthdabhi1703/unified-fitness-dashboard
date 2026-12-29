# Universal Instagram Analytics & Competitive Intelligence

Unified Fitness Dashboard includes a **reusable, multi-profile Instagram analytics platform** powered by user-provided CSV exports and authorized data sources (official Meta Instagram Graph API or manual public observations).

> **Compliance Notice:** Automated Instagram scraping, login bypasses, private API endpoints, and anti-bot circumvention are strictly excluded.

## Supported Workspace Sections
1. **Dashboard Overview** — Cross-profile KPI summary (tracked profiles, unique posts stored, import batches, recorded followers).
2. **Profile Manager** — Create/edit/delete profiles (no hardcoded 3-account limit), update follower counts/URLs/timezones, record follower snapshots, view import history, delete import batches with confirmation, optional official Meta Graph API sync.
3. **Individual Profile Analytics** — Date-range & timezone (`Asia/Kolkata` default) filtered views across:
   - **A. Account Overview** (likes/comments/views/engagement totals, means, medians, ER basis)
   - **B. Post Performance** (10 charts + sortable post table with clickable Instagram links)
   - **C. Posting Patterns** (weekday/hour averages & medians, day×hour heatmap, cadence, sample-size gating)
   - **D. Content Types** (Reels/Videos, Images, Carousels, Other, Unknown — never guesses)
   - **E. Hashtag Intelligence** (frequency, engagement, co-occurrence, count buckets, search)
   - **F. Caption Analysis** (word/char/emoji/hashtag counts across Short/Medium/Long/Very Long buckets)
   - **G. Outliers & Smart Insights** (IQR & modified z-score outliers + non-causal data-backed insights)
4. **Competitive Intelligence** — Select 2+ profiles with a common observation window, consistent per-profile colors, 12 comparison charts, top posts comparison, and fair comparison rules separating raw interactions from follower-normalized ER.
5. **Import Center** — Multi-CSV upload, automatic column detection with manual override dropdowns, live dedup & conflict preview, username auto-detection + explicit profile confirmation.
6. **Data Quality** — Field-level completeness %, conflict/invalid row logs from import batches, and non-destructive filtering.
7. **Export Reports** — Filtered CSV and sanitized multi-sheet Excel (`.xlsx`) exports (`Posts`, `Hashtags`, `Content Types`, `Weekday Patterns`, `Data Quality`).
