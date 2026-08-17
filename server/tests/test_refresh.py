"""Refreshing a bookmark must be able to *remove* a bad preview.

This is the case someone hits when a page served a misleading image once
and no longer declares one. An earlier version always fell back to the
stored value, so a wrong preview could never be cleared.
"""

import asyncio

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    from app import config, db as db_module

    for module in (config, db_module):
        monkeypatch.setattr(module, "DATA_DIR", tmp_path)
        monkeypatch.setattr(module, "DB_PATH", tmp_path / "bookmarks.db")
        monkeypatch.setattr(module, "MEDIA_DIR", tmp_path / "media")

    (tmp_path / "media").mkdir(parents=True, exist_ok=True)

    db_module.init_db()

    return db_module


def insert(db_module, **overrides):
    fields = {
        "url": "https://example.com/page",
        "url_key": "http://example.com/page",
        "domain": "example.com",
        "title": "Example",
        "preview_image_url": "https://cdn.example.com/wrong.png",
        "preview_path": "wrong.png",
        "favicon_url": "https://example.com/favicon.ico",
        "favicon_path": "icon.png",
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }
    fields.update(overrides)

    columns = ", ".join(fields)
    placeholders = ", ".join("?" * len(fields))

    with db_module.db() as conn:
        cursor = conn.execute(
            f"INSERT INTO bookmarks ({columns}) VALUES ({placeholders})",
            tuple(fields.values()),
        )
        return cursor.lastrowid


def read(db_module, bookmark_id):
    with db_module.db() as conn:
        return conn.execute(
            "SELECT * FROM bookmarks WHERE id = ?", (bookmark_id,)
        ).fetchone()


def test_forced_refresh_clears_a_preview_the_page_no_longer_declares(
    store, monkeypatch
):
    from app import enrich

    bookmark_id = insert(store)

    async def page_without_an_image(url, user_agent=None):
        return {"title": "Example", "http_status": 200}

    downloaded = []

    async def record_download(source, referer=None, user_agent=None):
        downloaded.append(source)
        return "icon.png"

    monkeypatch.setattr(enrich, "fetch_metadata", page_without_an_image)
    monkeypatch.setattr(enrich, "cache_image", record_download)

    asyncio.run(enrich.enrich_bookmark(bookmark_id, force=True))

    row = read(store, bookmark_id)

    assert row["preview_image_url"] is None
    assert row["preview_path"] is None

    # The favicon is still refreshed; only the preview is dropped.
    assert downloaded == ["https://example.com/favicon.ico"]
    assert row["favicon_path"] == "icon.png"


def test_forced_refresh_adopts_a_new_preview(store, monkeypatch):
    from app import enrich

    bookmark_id = insert(store)

    async def page_with_a_new_image(url, user_agent=None):
        return {
            "preview_image_url": "https://cdn.example.com/right.png",
            "http_status": 200,
        }

    async def fake_download(source, referer=None, user_agent=None):
        return "right.png"

    monkeypatch.setattr(enrich, "fetch_metadata", page_with_a_new_image)
    monkeypatch.setattr(enrich, "cache_image", fake_download)

    asyncio.run(enrich.enrich_bookmark(bookmark_id, force=True))

    row = read(store, bookmark_id)

    assert row["preview_image_url"] == "https://cdn.example.com/right.png"
    assert row["preview_path"] == "right.png"


def test_ordinary_enrichment_keeps_what_is_already_there(store, monkeypatch):
    """Without force, existing metadata wins — only gaps get filled."""

    from app import enrich

    bookmark_id = insert(store, description=None)

    async def page(url, user_agent=None):
        return {
            "preview_image_url": "https://cdn.example.com/other.png",
            "description": "Filled in",
            "http_status": 200,
        }

    monkeypatch.setattr(enrich, "fetch_metadata", page)

    asyncio.run(enrich.enrich_bookmark(bookmark_id))

    row = read(store, bookmark_id)

    assert row["preview_image_url"] == "https://cdn.example.com/wrong.png"
    assert row["preview_path"] == "wrong.png"
    assert row["description"] == "Filled in"
