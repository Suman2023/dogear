"""SQLite storage: schema, migrations, and the full-text search index."""

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import DATA_DIR, DB_PATH, MEDIA_DIR
from .urls import domain_of, normalise

SCHEMA_VERSION = 3


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def db():
    """Yield a connection that always gets committed and closed.

    The previous implementation used ``with sqlite3.connect(...)`` directly,
    which commits but never closes — connections were leaking on every
    request and only cleaned up whenever the garbage collector felt like it.
    """

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


BOOKMARK_COLUMNS = {
    "url_key": "TEXT",
    "domain": "TEXT",
    "description": "TEXT",
    "site_name": "TEXT",
    "preview_image_url": "TEXT",
    "favicon_url": "TEXT",
    "preview_path": "TEXT",
    "favicon_path": "TEXT",
    "notes": "TEXT",
    "favorite": "INTEGER NOT NULL DEFAULT 0",
    "archived": "INTEGER NOT NULL DEFAULT 0",
    "reading_time": "INTEGER",
    "visit_count": "INTEGER NOT NULL DEFAULT 0",
    "last_visited_at": "TEXT",
    "http_status": "INTEGER",
    "checked_at": "TEXT",
    "enriched_at": "TEXT",
    "updated_at": "TEXT",
    # Where the bookmark came from, e.g. "Firefox" / "Android".
    "source_browser": "TEXT",
    "source_platform": "TEXT",
}


def init_db():
    with db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bookmarks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        existing = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(bookmarks)").fetchall()
        }

        for column, definition in BOOKMARK_COLUMNS.items():
            if column not in existing:
                conn.execute(
                    f"ALTER TABLE bookmarks ADD COLUMN {column} {definition}"
                )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tags (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                created_at TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bookmark_tags (
                bookmark_id INTEGER NOT NULL
                    REFERENCES bookmarks(id) ON DELETE CASCADE,
                tag_id INTEGER NOT NULL
                    REFERENCES tags(id) ON DELETE CASCADE,
                PRIMARY KEY (bookmark_id, tag_id)
            )
            """
        )

        # Appearance and other preferences, kept server side so every
        # device that opens the library looks the same.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )

        _backfill(conn)
        _create_indexes(conn)
        _init_fts(conn)

        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


def _backfill(conn):
    """Populate columns added by a migration for pre-existing rows."""

    rows = conn.execute(
        """
        SELECT id, url, created_at
        FROM bookmarks
        WHERE url_key IS NULL OR url_key = '' OR domain IS NULL
        """
    ).fetchall()

    for row in rows:
        url, url_key = normalise(row["url"])

        if not url_key:
            # Unusable URL — key on the id so the row stays addressable.
            url = row["url"]
            url_key = f"invalid:{row['id']}"

        conn.execute(
            "UPDATE bookmarks SET url = ?, url_key = ?, domain = ? WHERE id = ?",
            (url, url_key, domain_of(url), row["id"]),
        )

    conn.execute(
        "UPDATE bookmarks SET updated_at = created_at WHERE updated_at IS NULL"
    )

    # Normalisation can reveal duplicates that were distinct as raw strings
    # (trailing slashes, utm tags). Keep the oldest of each group.
    duplicates = conn.execute(
        """
        SELECT id FROM bookmarks
        WHERE id NOT IN (
            SELECT MIN(id) FROM bookmarks GROUP BY url_key
        )
        """
    ).fetchall()

    for row in duplicates:
        conn.execute("DELETE FROM bookmarks WHERE id = ?", (row["id"],))


def _create_indexes(conn):
    statements = [
        "CREATE INDEX IF NOT EXISTS idx_bookmarks_created "
        "ON bookmarks(created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_bookmarks_domain ON bookmarks(domain)",
        "CREATE INDEX IF NOT EXISTS idx_bookmarks_favorite "
        "ON bookmarks(favorite)",
        "CREATE INDEX IF NOT EXISTS idx_bookmarks_archived "
        "ON bookmarks(archived)",
        "CREATE INDEX IF NOT EXISTS idx_bookmark_tags_tag "
        "ON bookmark_tags(tag_id)",
    ]

    for statement in statements:
        conn.execute(statement)

    try:
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_bookmarks_url_key "
            "ON bookmarks(url_key)"
        )
    except sqlite3.IntegrityError:
        # Should not happen after the dedupe above, but a non-unique index
        # is better than refusing to start.
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_bookmarks_url_key_fallback "
            "ON bookmarks(url_key)"
        )


# --------------------------------------------------------------------------
# Full text search
# --------------------------------------------------------------------------

FTS_AVAILABLE = True


def _init_fts(conn):
    global FTS_AVAILABLE

    try:
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS bookmarks_fts USING fts5(
                title,
                description,
                site_name,
                url,
                notes,
                tags,
                tokenize = "unicode61 remove_diacritics 2"
            )
            """
        )
    except sqlite3.OperationalError:
        # SQLite built without FTS5 — searching falls back to LIKE.
        FTS_AVAILABLE = False
        return

    indexed = conn.execute("SELECT COUNT(*) AS n FROM bookmarks_fts").fetchone()
    total = conn.execute("SELECT COUNT(*) AS n FROM bookmarks").fetchone()

    if indexed["n"] != total["n"]:
        rebuild_index(conn)


def rebuild_index(conn):
    if not FTS_AVAILABLE:
        return

    conn.execute("DELETE FROM bookmarks_fts")

    for row in conn.execute("SELECT id FROM bookmarks").fetchall():
        index_bookmark(conn, row["id"])


def index_bookmark(conn, bookmark_id):
    """Refresh one row in the search index."""

    if not FTS_AVAILABLE:
        return

    row = conn.execute(
        "SELECT * FROM bookmarks WHERE id = ?", (bookmark_id,)
    ).fetchone()

    conn.execute("DELETE FROM bookmarks_fts WHERE rowid = ?", (bookmark_id,))

    if row is None:
        return

    tags = " ".join(
        item["name"]
        for item in conn.execute(
            """
            SELECT t.name FROM tags t
            JOIN bookmark_tags bt ON bt.tag_id = t.id
            WHERE bt.bookmark_id = ?
            """,
            (bookmark_id,),
        ).fetchall()
    )

    conn.execute(
        """
        INSERT INTO bookmarks_fts (
            rowid, title, description, site_name, url, notes, tags
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            bookmark_id,
            row["title"] or "",
            row["description"] or "",
            row["site_name"] or "",
            row["url"] or "",
            row["notes"] or "",
            tags,
        ),
    )


def unindex_bookmark(conn, bookmark_id):
    if FTS_AVAILABLE:
        conn.execute(
            "DELETE FROM bookmarks_fts WHERE rowid = ?", (bookmark_id,)
        )


TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def fts_query(text):
    """Turn free text into a prefix-matching FTS5 query."""

    terms = TOKEN_RE.findall(text or "")

    if not terms:
        return None

    return " AND ".join(f'"{term}"*' for term in terms)


# --------------------------------------------------------------------------
# Tags
# --------------------------------------------------------------------------

TAG_CLEAN_RE = re.compile(r"[^\w\s/&+.-]", re.UNICODE)


def clean_tag(name):
    if not name:
        return None

    name = TAG_CLEAN_RE.sub("", str(name))
    name = " ".join(name.split()).strip(" -/")

    return name[:40].lower() or None


def tag_ids(conn, names):
    """Resolve tag names to ids, creating any that are missing."""

    ids = []
    timestamp = now()

    for raw in names or []:
        name = clean_tag(raw)

        if not name:
            continue

        row = conn.execute(
            "SELECT id FROM tags WHERE name = ?", (name,)
        ).fetchone()

        if row:
            ids.append(row["id"])
            continue

        cursor = conn.execute(
            "INSERT INTO tags (name, created_at) VALUES (?, ?)",
            (name, timestamp),
        )
        ids.append(cursor.lastrowid)

    return ids


def set_tags(conn, bookmark_id, names):
    conn.execute(
        "DELETE FROM bookmark_tags WHERE bookmark_id = ?", (bookmark_id,)
    )
    add_tags(conn, bookmark_id, names)


def add_tags(conn, bookmark_id, names):
    for tag_id in tag_ids(conn, names):
        conn.execute(
            "INSERT OR IGNORE INTO bookmark_tags (bookmark_id, tag_id) "
            "VALUES (?, ?)",
            (bookmark_id, tag_id),
        )


def remove_tags(conn, bookmark_id, names):
    for raw in names or []:
        name = clean_tag(raw)

        if not name:
            continue

        conn.execute(
            """
            DELETE FROM bookmark_tags
            WHERE bookmark_id = ?
              AND tag_id IN (SELECT id FROM tags WHERE name = ?)
            """,
            (bookmark_id, name),
        )


def tags_for(conn, bookmark_ids):
    """Map ``{bookmark_id: [tag names]}`` for a page of results."""

    if not bookmark_ids:
        return {}

    placeholders = ",".join("?" * len(bookmark_ids))

    rows = conn.execute(
        f"""
        SELECT bt.bookmark_id AS id, t.name AS name
        FROM bookmark_tags bt
        JOIN tags t ON t.id = bt.tag_id
        WHERE bt.bookmark_id IN ({placeholders})
        ORDER BY t.name
        """,
        tuple(bookmark_ids),
    ).fetchall()

    grouped = {}

    for row in rows:
        grouped.setdefault(row["id"], []).append(row["name"])

    return grouped


def read_settings(conn):
    return {
        row["key"]: row["value"]
        for row in conn.execute("SELECT key, value FROM settings").fetchall()
    }


def write_settings(conn, values):
    timestamp = now()

    for key, value in values.items():
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE
                SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, str(value), timestamp),
        )


def prune_orphan_tags(conn):
    conn.execute(
        """
        DELETE FROM tags
        WHERE id NOT IN (SELECT DISTINCT tag_id FROM bookmark_tags)
        """
    )
