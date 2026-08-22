import sys
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER_DIR))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A TestClient backed by a throwaway database in tmp_path."""

    # config is read at import time, so point it somewhere disposable first.
    from app import config

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "bookmarks.db")
    monkeypatch.setattr(config, "MEDIA_DIR", tmp_path / "media")

    (tmp_path / "media").mkdir(parents=True, exist_ok=True)

    from app import db as db_module

    monkeypatch.setattr(db_module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "bookmarks.db")
    monkeypatch.setattr(db_module, "MEDIA_DIR", tmp_path / "media")

    # Never touch the network during tests.
    from app import enrich

    async def no_enrichment(bookmark_id, force=False):
        return bookmark_id

    async def no_batch(ids, force=False):
        return None

    monkeypatch.setattr(enrich, "enrich_bookmark", no_enrichment)
    monkeypatch.setattr(enrich, "enrich_many", no_batch)
    monkeypatch.setattr(enrich, "check_many", no_batch)

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        # Every route but the public shell now requires the shared key —
        # tests act as an already-authenticated caller by default.
        test_client.headers["Authorization"] = f"Bearer {config.API_KEY}"

        yield test_client
