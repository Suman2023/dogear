"""Runtime configuration, all overridable through environment variables."""

import os
from pathlib import Path


def _int(name, default):
    try:
        return int(os.environ[name])
    except (KeyError, ValueError):
        return default


def _float(name, default):
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = Path(
    os.environ.get("BOOKMARKS_DATA_DIR") or BASE_DIR / "data"
).resolve()

DB_PATH = DATA_DIR / "bookmarks.db"
MEDIA_DIR = DATA_DIR / "media"
STATIC_DIR = BASE_DIR / "static"

# A believable desktop user agent: a surprising number of sites serve empty
# Open Graph tags (or a challenge page) to obvious bots, which is one of the
# reasons previews used to come back blank.
USER_AGENT = os.environ.get(
    "BOOKMARKS_USER_AGENT",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36",
)

# Some sites (Wikipedia most notably) reject anonymous browser-shaped
# requests but welcome clients that identify themselves. Used as a retry.
POLITE_USER_AGENT = os.environ.get(
    "BOOKMARKS_POLITE_USER_AGENT",
    "Dogear/3.0 (personal bookmark manager; single-user; "
    "+https://github.com/Suman2023/dogear)",
)

FETCH_TIMEOUT = _float("BOOKMARKS_FETCH_TIMEOUT", 15.0)
CHECK_TIMEOUT = _float("BOOKMARKS_CHECK_TIMEOUT", 10.0)

MAX_HTML_BYTES = _int("BOOKMARKS_MAX_HTML_BYTES", 3_000_000)
MAX_IMAGE_BYTES = _int("BOOKMARKS_MAX_IMAGE_BYTES", 8_000_000)

# How many pages to enrich / link-check at once.
ENRICH_CONCURRENCY = _int("BOOKMARKS_ENRICH_CONCURRENCY", 4)
CHECK_CONCURRENCY = _int("BOOKMARKS_CHECK_CONCURRENCY", 8)

PAGE_SIZE_DEFAULT = _int("BOOKMARKS_PAGE_SIZE", 24)
PAGE_SIZE_MAX = _int("BOOKMARKS_PAGE_SIZE_MAX", 100)

WORDS_PER_MINUTE = 220
