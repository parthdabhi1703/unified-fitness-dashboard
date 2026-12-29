# Unified Fitness Dashboard — Unified Digital Intelligence & Website Analytics Platform

Portfolio-grade Python + Streamlit analytics platform monitoring **STHIROOT**, **Meera Ayurveda**, and **Bellyvam**.

## Monitored Brands
- **STHIROOT** — https://www.sthiroot.com/ | https://www.instagram.com/sthiroot.in/
- **Meera Ayurveda** — https://www.meeraayurveda.com/ | https://www.instagram.com/meeraayurveda/
- **Bellyvam** — https://www.bellyvam.com/ | https://www.instagram.com/bellyvam/

## Technology Stack
Python · Streamlit · Requests · BeautifulSoup4 · lxml · Playwright (optional JS fallback) · SQLite · Pandas · Plotly · SQL

## Key Features (Stages 1–5)
- **Stage 1 — Foundation & Dashboard**: Dark-themed Streamlit UI, brand filter, navigation, persistent session hydration.
- **Stage 2 — Hybrid Website Crawler & SEO Intelligence**: `robots.txt` compliance, XML sitemap discovery, `www`/non-`www` normalization, duplicate prevention, Playwright fallback, transparent 0–100 on-page SEO heuristic rubric with critical vs. warning separation.
- **Stage 3 — SQLite Database Integration**: Atomic transactions, foreign keys, WAL mode, additive migrations, unique `(crawl_id, url)` enforcement, full crawl history preservation.
- **Stage 4 — Advanced Analytics**: Overall KPIs, SEO issue breakdowns, content-length tiers, internal link analysis, HTTP status monitoring, historical score trends, previous-vs-latest page comparisons, cross-brand scorecard, prioritized recommendations, and interactive filters.
- **Stage 5 — Reporting, Instagram & Deployment**: CSV exports (combined + per-brand), multi-sheet Excel (`.xlsx` via `openpyxl` with tz-aware datetime & cell sanitization), zero-dependency PDF executive summary export; compliant Instagram module (manual public-profile & post observations, strictly validated CSV imports for snapshots & posts, official Meta Graph API — zero unauthorized scraping); Google OAuth + email allowlist gate; `.env.example`, `.streamlit/config.toml`, `.streamlit/secrets.toml.example`, and `.gitignore`.

## Quick Start
```bash
pip install -r requirements.txt
# Optional for JS rendering fallback:
playwright install chromium
# Run dashboard:
streamlit run app.py
# Run automated tests:
python -m unittest discover -s tests -v
```

## Documentation
Full technical documentation lives in [`docs/`](docs/README.md):
- [Architecture](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [API Reference](docs/API_REFERENCE.md)
- [Installation Guide](docs/INSTALLATION_GUIDE.md)
- [Testing Guide](docs/TESTING_GUIDE.md)
- [Instagram Analytics](docs/INSTAGRAM_ANALYTICS.md)
- [CSV Import Guide](docs/CSV_IMPORT_GUIDE.md)
- [Analytics Formulas](docs/ANALYTICS_FORMULAS.md)
- [Authentication (Google OAuth)](docs/AUTHENTICATION.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Project Status](docs/PROJECT_STATUS.md)

> **Disclaimer:** Unified Fitness Dashboard SEO scores measure internal on-page hygiene checks and are **not** equivalent to Google's proprietary ranking scores.
