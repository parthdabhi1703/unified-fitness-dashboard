# Installation Guide

## Prerequisites
- Python **3.11+** (tested on Python 3.12.6 on Windows)
- Internet access for live website crawling
- Optional: Chromium browser via Playwright for JS-rendered pages

## 1. Clone / Open Project Directory
```bash
cd unified-fitness-dashboard
```

## 2. Create & Activate Virtual Environment (Recommended)
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

## 3. Install Python Dependencies
```bash
pip install -r requirements.txt
```

## 4. Install Playwright Chromium (Optional — for JS Fallback)
```bash
playwright install chromium
```
If Playwright is skipped, Unified Fitness Dashboard still crawls using `requests` + `beautifulsoup4` and logs a warning whenever JS fallback is skipped.

## 5. Run the Streamlit Dashboard
```bash
streamlit run app.py
```
The dashboard opens at `http://localhost:8501`.

## 6. Environment Variables (Optional)
Create a `.env` file in the project root to override defaults:
```env
DATABASE_URL=sqlite:///data/brandpulse.db
MAX_CRAWL_PAGES=20
REQUEST_TIMEOUT=15
CRAWL_DELAY_SECONDS=0.5
PLAYWRIGHT_TIMEOUT_MS=60000
BRANDPULSE_USER_AGENT=UnifiedFitnessDashboardBot/1.0
LOG_LEVEL=INFO
```
