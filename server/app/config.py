"""Runtime configuration, all overridable through environment variables."""

import os
import secrets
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

DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_or_create_secret(env_name, filename):
    """An env var always wins; otherwise a secret is generated once and
    kept in the data directory, so a fresh install is locked down without
    any setup and every restart keeps working with the same key."""

    value = os.environ.get(env_name)

    if value:
        return value.strip()

    path = DATA_DIR / filename

    if path.exists():
        return path.read_text().strip()

    value = secrets.token_urlsafe(32)
    path.write_text(value)
    path.chmod(0o600)

    return value


# The one secret that stands in for a login: required on every API request,
# either directly (the extension) or exchanged for a session cookie (the
# web UI).
API_KEY = _load_or_create_secret("BOOKMARKS_API_KEY", ".api_key")

# Signs the web UI's session cookie. Separate from API_KEY so rotating one
# doesn't force the other to change.
SESSION_SECRET = _load_or_create_secret("BOOKMARKS_SESSION_SECRET", ".session_secret")

SESSION_MAX_AGE = _int("BOOKMARKS_SESSION_DAYS", 90) * 86400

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
