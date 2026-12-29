# config.py
"""Centralized configuration for the Unified Fitness Dashboard platform."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("BRANDPULSE_DATA_DIR", str(BASE_DIR / "data")))
EXPORTS_DIR = Path(os.getenv("BRANDPULSE_EXPORTS_DIR", str(BASE_DIR / "exports")))

APP_NAME = "Unified Fitness Dashboard"
APP_VERSION = "1.0.0"

BRANDS = {
    "STHIROOT": {
        "website": "https://www.sthiroot.com/",
        "instagram": "https://www.instagram.com/sthiroot.in/",
    },
    "Meera Ayurveda": {
        "website": "https://www.meeraayurveda.com/",
        "instagram": "https://www.instagram.com/meeraayurveda/",
    },
    "Bellyvam": {
        "website": "https://www.bellyvam.com/",
        "instagram": "https://www.instagram.com/bellyvam/",
    },
}

DEFAULT_DB_PATH = DATA_DIR / "brandpulse.db"
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
)

MAX_CRAWL_PAGES = int(os.getenv("MAX_CRAWL_PAGES", "20"))
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "15"))
CRAWL_DELAY_SECONDS = float(os.getenv("CRAWL_DELAY_SECONDS", "0.5"))
PLAYWRIGHT_ENABLED = os.getenv("PLAYWRIGHT_ENABLED", "true").strip().lower() not in (
    "0",
    "false",
    "no",
)
PLAYWRIGHT_TIMEOUT_MS = int(os.getenv("PLAYWRIGHT_TIMEOUT_MS", "60000"))
PLAYWRIGHT_WAIT_MS = int(os.getenv("PLAYWRIGHT_WAIT_MS", "2000"))
PLAYWRIGHT_WORD_COUNT_THRESHOLD = int(
    os.getenv("PLAYWRIGHT_WORD_COUNT_THRESHOLD", "100")
)
PLAYWRIGHT_AUTO_INSTALL = os.getenv("PLAYWRIGHT_AUTO_INSTALL", "false").strip().lower() in (
    "1",
    "true",
    "yes",
)
PLAYWRIGHT_EXECUTABLE_PATH = os.getenv("PLAYWRIGHT_EXECUTABLE_PATH", "").strip() or None

_raw_js_domains = os.getenv(
    "JS_REQUIRED_DOMAINS",
    "sthiroot.com,meeraayurveda.com,bellyvam.com",
)
JS_REQUIRED_DOMAINS = {
    item.strip().lower().removeprefix("www.")
    for item in _raw_js_domains.split(",")
    if item.strip()
}

HEADERS = {
    "User-Agent": os.getenv(
        "BRANDPULSE_USER_AGENT",
        "UnifiedFitnessDashboardBot/1.0",
    )
}

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()


def configure_logging() -> None:
    """Configure application-wide structured console logging."""
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL, logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def resolve_db_path(database_url: str | None = None) -> Path:
    """Resolve a SQLite file path from a sqlite:/// URL or default path."""
    url = database_url or DATABASE_URL
    if url.startswith("sqlite:///"):
        raw_path = url[len("sqlite:///"):]
        path = Path(raw_path)
        if not path.is_absolute():
            path = BASE_DIR / path
        return path
    return DEFAULT_DB_PATH
