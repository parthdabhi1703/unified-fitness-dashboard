# Unified Fitness Dashboard Architecture

## High-Level System Architecture

```mermaid
flowchart TD
    User["User (Web Browser)"] --> UI["app.py (Streamlit Dashboard)"]
    UI --> Config["config.py (Centralized Config & Logging)"]
    UI --> Crawler["collectors/website_crawler.py"]
    UI --> Analyzer["collectors/seo_analyzer.py"]
    UI --> DB["database/db.py (SQLite Layer)"]

    Crawler --> Robots["robots.txt Parser"]
    Crawler --> Sitemap["XML Sitemap Discovery"]
    Crawler --> Requests["Requests + BeautifulSoup (lxml)"]
    Requests -->|"word_count < 100 or h1_count == 0"| PW["Playwright Chromium Fallback"]

    Crawler -->|"list[page_dict]"| Analyzer
    Analyzer -->|"analysis dict"| DB
    DB --> SQLite[("data/brandpulse.db")]
    DB -->|"latest crawl & history"| UI
```

## Crawl & Persistence Sequence

```mermaid
sequenceDiagram
    participant U as User
    participant App as app.py
    participant C as website_crawler.py
    participant S as seo_analyzer.py
    participant DB as database/db.py

    U->>App: Click "Start Website Crawl"
    loop For each selected brand
        App->>C: crawl_website(brand_url)
        C-->>App: pages (list[dict])
        alt pages is non-empty
            App->>S: analyze_website(pages)
            S-->>App: analysis (dict)
            App->>DB: save_crawl_results(brand, analysis)
            DB-->>App: crawl_id
            App->>DB: get_latest_crawl(brand)
            DB-->>App: saved_snapshot
            App->>App: st.session_state.crawl_results[brand] = saved_snapshot
        else pages is empty or exception
            App->>App: Log error & show Streamlit warning/error
        end
    end
    App-->>U: Render status summary & updated tables/charts
```

## Module Responsibilities

| Path | Responsibility | Stage |
| --- | --- | --- |
| `config.py` | Environment-aware configuration, brand registry, DB path resolution, logging setup | 1 |
| `app.py` | Streamlit UI, sidebar navigation, session state, crawl orchestration, baseline charts/exports | 1 |
| `collectors/website_crawler.py` | URL normalization, `robots.txt` check, sitemap discovery, HTML parsing, Playwright fallback | 2 |
| `collectors/seo_analyzer.py` | Heuristic SEO scoring (0–100), critical vs. warning classification, suggestions, score breakdown | 2 |
| `database/db.py` | SQLite connection factory, schema creation, additive migrations, transactions, read/write helpers | 3 |
| `analytics/metrics.py` | KPI computation, SEO/content/HTTP breakdowns, and filter pipeline | 4 |
| `analytics/comparison.py` | Cross-brand scorecard, trend DataFrames, and previous-vs-latest delta analysis | 4 |
| `analytics/recommendations.py` | Prioritized rule-based SEO recommendations from stored issues | 4 |
| `components/charts.py`, `components/kpi_cards.py` | Reusable Plotly charts and Streamlit metric row components | 4 |
| `analytics/reports.py` | CSV, Excel (`.xlsx`), and PDF executive summary report builders | 5 |
| `collectors/instagram_collector.py` | Compliant Meta Instagram Graph API & manual CSV snapshot import | 5 |
| `debug_site.py`, `debug_sitemap.py`, `test_sitemap.py` | Manual developer diagnostic scripts | Utility |
