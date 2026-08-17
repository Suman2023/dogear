"""Upgrading an existing install must not lose bookmarks.

These build a database with the original v2 schema, then run the current
init_db over it exactly as a real upgrade would.
"""

import sqlite3

import pytest

OLD_SCHEMA = """
CREATE TABLE bookmarks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT '',
    description TEXT,
    site_name TEXT,
    preview_image_url TEXT,
    favicon_url TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

OLD_ROWS = [
    ("https://example.com/kept", "Kept", "A description", "Example",
     None, None, "2024-01-05T10:00:00+00:00"),
    ("https://www.example.com/kept/", "Duplicate after normalising", None,
     None, None, None, "2024-02-05T10:00:00+00:00"),
    ("https://other.example/page?utm_source=news", "Tracking params", None,
     None, None, None, "2024-03-05T10:00:00+00:00"),
    ("https://third.example/x", "Third", None, None, None, None,
     "2024-04-05T10:00:00+00:00"),
]


@pytest.fixture()
def legacy_db(tmp_path, monkeypatch):
    path = tmp_path / "bookmarks.db"

    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA)
    conn.executemany(
        """
        INSERT INTO bookmarks
            (url, title, description, site_name, preview_image_url,
             favicon_url, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        OLD_ROWS,
    )
    conn.commit()
    conn.close()

    from app import config, db as db_module

    for module in (config, db_module):
        monkeypatch.setattr(module, "DATA_DIR", tmp_path)
        monkeypatch.setattr(module, "DB_PATH", path)
        monkeypatch.setattr(module, "MEDIA_DIR", tmp_path / "media")

    return path


def test_migration_keeps_data_and_adds_columns(legacy_db):
    from app.db import db, init_db

    init_db()

    with db() as conn:
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(bookmarks)")
        }

        assert {"url_key", "domain", "favorite", "archived", "notes"} <= columns

        rows = conn.execute(
            "SELECT * FROM bookmarks ORDER BY id"
        ).fetchall()

    # The www/trailing-slash duplicate collapses into the original.
    assert len(rows) == 3

    kept = rows[0]
    assert kept["title"] == "Kept"
    assert kept["description"] == "A description"
    assert kept["created_at"] == "2024-01-05T10:00:00+00:00"
    assert kept["domain"] == "example.com"
    assert kept["url_key"]

    # Tracking parameters are stripped from the stored URL.
    assert rows[1]["url"] == "https://other.example/page"


def test_migration_is_idempotent(legacy_db):
    from app.db import db, init_db

    init_db()
    init_db()
    init_db()

    with db() as conn:
        total = conn.execute("SELECT COUNT(*) AS n FROM bookmarks").fetchone()

    assert total["n"] == 3


def test_search_index_is_populated_for_migrated_rows(legacy_db):
    from app.db import FTS_AVAILABLE, db, init_db

    init_db()

    if not FTS_AVAILABLE:
        pytest.skip("SQLite built without FTS5")

    with db() as conn:
        indexed = conn.execute(
            "SELECT COUNT(*) AS n FROM bookmarks_fts"
        ).fetchone()

        hit = conn.execute(
            "SELECT rowid FROM bookmarks_fts WHERE bookmarks_fts MATCH ?",
            ('"kept"*',),
        ).fetchall()

    assert indexed["n"] == 3
    assert len(hit) == 1
