"""End to end tests against the HTTP API."""


def create(client, url, **extra):
    response = client.post("/api/bookmarks", json={"url": url, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_health(client):
    body = client.get("/health").json()

    assert body["status"] == "ok"
    assert body["bookmarks"] == 0


def test_create_and_list(client):
    created = create(client, "https://example.com/a", title="Example A")

    assert created["url"] == "https://example.com/a"
    assert created["title"] == "Example A"
    assert created["domain"] == "example.com"

    page = client.get("/api/bookmarks").json()

    assert page["total"] == 1
    assert page["items"][0]["id"] == created["id"]
    assert page["has_more"] is False


def test_rejects_bad_url(client):
    response = client.post("/api/bookmarks", json={"url": "ftp://example.com"})

    assert response.status_code == 400


def test_saving_twice_updates_rather_than_duplicates(client):
    first = create(client, "https://example.com/post", title="First")
    second = create(
        client,
        "https://www.example.com/post/?utm_source=x",
        description="Filled in later",
    )

    assert first["id"] == second["id"]
    assert second["title"] == "First"
    assert second["description"] == "Filled in later"
    assert client.get("/api/bookmarks").json()["total"] == 1


def test_tags_round_trip(client):
    created = create(client, "https://example.com/a", tags=["Python", "reading "])

    assert sorted(created["tags"]) == ["python", "reading"]

    tags = client.get("/api/tags").json()
    assert {tag["name"] for tag in tags} == {"python", "reading"}

    filtered = client.get("/api/bookmarks", params={"tag": "python"}).json()
    assert filtered["total"] == 1

    missing = client.get("/api/bookmarks", params={"tag": "rust"}).json()
    assert missing["total"] == 0


def test_update_replaces_tags(client):
    created = create(client, "https://example.com/a", tags=["one", "two"])

    updated = client.patch(
        f"/api/bookmarks/{created['id']}",
        json={"title": "Renamed", "tags": ["three"], "favorite": True},
    ).json()

    assert updated["title"] == "Renamed"
    assert updated["tags"] == ["three"]
    assert updated["favorite"] is True

    # Tags nobody references any more are cleaned up.
    assert {tag["name"] for tag in client.get("/api/tags").json()} == {"three"}


def test_search_matches_title_and_description(client):
    create(client, "https://example.com/a", title="Postgres tuning guide")
    create(client, "https://example.com/b", title="Cake recipes",
           description="A postgres-free zone")
    create(client, "https://example.com/c", title="Unrelated")

    found = client.get("/api/bookmarks", params={"q": "postgres"}).json()

    assert found["total"] == 2


def test_search_matches_prefixes(client):
    create(client, "https://example.com/a", title="Bookmarking tools")

    found = client.get("/api/bookmarks", params={"q": "bookm"}).json()

    assert found["total"] == 1


def test_archive_is_hidden_from_the_default_view(client):
    created = create(client, "https://example.com/a")

    client.patch(f"/api/bookmarks/{created['id']}", json={"archived": True})

    assert client.get("/api/bookmarks").json()["total"] == 0
    assert client.get("/api/bookmarks", params={"view": "archived"}).json()["total"] == 1
    assert client.get("/api/bookmarks", params={"view": "all"}).json()["total"] == 1


def test_views_filter_correctly(client):
    plain = create(client, "https://example.com/a")
    create(client, "https://example.com/b", tags=["x"], favorite=True)

    assert client.get("/api/bookmarks", params={"view": "favorites"}).json()["total"] == 1
    assert client.get("/api/bookmarks", params={"view": "untagged"}).json()["total"] == 1

    client.post(f"/api/bookmarks/{plain['id']}/visit")

    assert client.get("/api/bookmarks", params={"view": "unread"}).json()["total"] == 1


def test_visit_counter(client):
    created = create(client, "https://example.com/a")

    client.post(f"/api/bookmarks/{created['id']}/visit")
    body = client.post(f"/api/bookmarks/{created['id']}/visit").json()

    assert body["visit_count"] == 2
    assert body["last_visited_at"]


def test_lookup_finds_saved_pages(client):
    created = create(client, "https://example.com/post")

    found = client.get(
        "/api/bookmarks/lookup", params={"url": "https://www.example.com/post/"}
    ).json()

    assert found["id"] == created["id"]

    missing = client.get(
        "/api/bookmarks/lookup", params={"url": "https://nowhere.example/x"}
    ).json()

    assert missing is None


def test_delete(client):
    created = create(client, "https://example.com/a")

    assert client.delete(f"/api/bookmarks/{created['id']}").json()["deleted"] is True
    assert client.delete(f"/api/bookmarks/{created['id']}").status_code == 404
    assert client.get("/api/bookmarks").json()["total"] == 0


def test_bulk_actions(client):
    ids = [create(client, f"https://example.com/{index}")["id"] for index in range(3)]

    client.post("/api/bookmarks/bulk",
                json={"ids": ids, "action": "add_tags", "tags": ["batch"]})

    assert client.get("/api/bookmarks", params={"tag": "batch"}).json()["total"] == 3

    client.post("/api/bookmarks/bulk", json={"ids": ids[:2], "action": "archive"})
    assert client.get("/api/bookmarks").json()["total"] == 1

    client.post("/api/bookmarks/bulk", json={"ids": ids, "action": "delete"})
    assert client.get("/api/bookmarks", params={"view": "all"}).json()["total"] == 0


def test_pagination(client):
    for index in range(5):
        create(client, f"https://example.com/{index}")

    first = client.get("/api/bookmarks", params={"limit": 2}).json()

    assert len(first["items"]) == 2
    assert first["has_more"] is True
    assert first["total"] == 5

    second = client.get(
        "/api/bookmarks", params={"limit": 2, "offset": first["next_offset"]}
    ).json()

    assert len(second["items"]) == 2

    ids = {item["id"] for item in first["items"] + second["items"]}
    assert len(ids) == 4


def test_sorting(client):
    create(client, "https://b.example.com/x", title="Beta")
    create(client, "https://a.example.com/y", title="Alpha")

    titles = [
        item["title"]
        for item in client.get("/api/bookmarks", params={"sort": "title"}).json()["items"]
    ]

    assert titles == ["Alpha", "Beta"]


def test_stats(client):
    create(client, "https://example.com/a", favorite=True, tags=["x"])
    create(client, "https://other.example/b")

    stats = client.get("/api/stats").json()

    assert stats["total"] == 2
    assert stats["favorites"] == 1
    assert stats["domains"] == 2
    assert stats["tags"] == 1
    assert len(stats["per_day"]) >= 1


def test_tag_rename_and_merge(client):
    first = create(client, "https://example.com/a", tags=["draft"])
    create(client, "https://example.com/b", tags=["final"])

    tags = {tag["name"]: tag["id"] for tag in client.get("/api/tags").json()}

    renamed = client.patch(
        f"/api/tags/{tags['draft']}", json={"name": "published"}
    ).json()

    assert renamed["name"] == "published"

    # Renaming onto an existing tag merges the two.
    merged = client.patch(
        f"/api/tags/{renamed['id']}", json={"name": "final"}
    ).json()

    assert merged["count"] == 2
    assert {tag["name"] for tag in client.get("/api/tags").json()} == {"final"}

    body = client.get(f"/api/bookmarks/{first['id']}").json()
    assert body["tags"] == ["final"]


def test_tag_delete_keeps_bookmarks(client):
    created = create(client, "https://example.com/a", tags=["temp"])
    tag_id = client.get("/api/tags").json()[0]["id"]

    client.delete(f"/api/tags/{tag_id}")

    assert client.get(f"/api/bookmarks/{created['id']}").json()["tags"] == []
    assert client.get("/api/bookmarks").json()["total"] == 1


def test_export_json_and_html(client):
    create(client, "https://example.com/a", title="Kept", tags=["x"])

    payload = client.get("/api/export", params={"format": "json"}).json()

    assert payload["application"] == "Dogear"
    assert payload["bookmarks"][0]["url"] == "https://example.com/a"
    assert payload["bookmarks"][0]["tags"] == ["x"]

    html = client.get("/api/export", params={"format": "html"}).text

    assert "NETSCAPE-Bookmark-file-1" in html
    assert 'HREF="https://example.com/a"' in html


def test_import_netscape_uses_folders_as_tags(client):
    content = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
    <DL><p>
      <DT><H3>Bookmarks Toolbar</H3>
      <DL><p>
        <DT><H3>Recipes</H3>
        <DL><p>
          <DT><A HREF="https://example.com/cake" ADD_DATE="1700000000">Cake</A>
          <DD>How to bake it
        </DL><p>
      </DL><p>
    </DL><p>"""

    result = client.post("/api/import", json={"content": content}).json()

    assert result["imported"] == 1

    item = client.get("/api/bookmarks").json()["items"][0]

    assert item["title"] == "Cake"
    assert item["description"] == "How to bake it"
    assert "recipes" in item["tags"]
    # "Bookmarks Toolbar" is a browser default, not a meaningful tag.
    assert "bookmarks toolbar" not in item["tags"]
    assert item["created_at"].startswith("2023-11-14")


def test_import_json_and_skips_duplicates(client):
    create(client, "https://example.com/a")

    content = (
        '[{"url": "https://example.com/a", "title": "Dupe"},'
        ' {"url": "https://example.com/b", "title": "New", "tags": ["t"]},'
        ' {"url": "not-a-url", "title": "Broken"}]'
    )

    result = client.post("/api/import", json={"content": content}).json()

    assert result["imported"] == 1
    assert result["skipped"] == 1
    assert result["failed"] == 1


def test_import_plain_url_list(client):
    content = "https://example.com/a\nhttps://example.com/b\n\ngarbage\n"

    result = client.post("/api/import", json={"content": content}).json()

    assert result["imported"] == 2


def test_export_reimports_cleanly(client):
    create(client, "https://example.com/a", title="Round trip", tags=["x"])

    exported = client.get("/api/export", params={"format": "html"}).text

    client.delete(f"/api/bookmarks/{client.get('/api/bookmarks').json()['items'][0]['id']}")
    assert client.get("/api/bookmarks").json()["total"] == 0

    result = client.post("/api/import", json={"content": exported}).json()

    assert result["imported"] == 1
    assert client.get("/api/bookmarks").json()["items"][0]["title"] == "Round trip"


def test_random(client):
    assert client.get("/api/bookmarks/random").json() is None

    create(client, "https://example.com/a")

    assert client.get("/api/bookmarks/random").json()["url"] == "https://example.com/a"


def test_spa_fallback_serves_the_app(client):
    response = client.get("/some/client/route")

    assert response.status_code == 200
    assert "<title>Dogear</title>" in response.text

    assert client.get("/api/nope").status_code == 404


def test_settings_round_trip(client):
    assert client.get("/api/settings").json() == {
        "theme": None, "scheme": None, "layout": None
    }

    saved = client.put(
        "/api/settings", json={"theme": "dark", "scheme": "cyan"}
    ).json()

    assert saved["theme"] == "dark"
    assert saved["scheme"] == "cyan"

    # A partial update leaves the other keys alone.
    client.put("/api/settings", json={"layout": "grid"})

    assert client.get("/api/settings").json() == {
        "theme": "dark", "scheme": "cyan", "layout": "grid"
    }


def test_settings_reject_nonsense(client):
    assert client.put("/api/settings", json={"theme": "neon"}).status_code == 422
    assert client.put("/api/settings", json={"layout": "spiral"}).status_code == 422


def test_source_is_recorded_and_not_overwritten(client):
    created = create(
        client,
        "https://example.com/a",
        source_browser="Zen",
        source_platform="Linux",
    )

    assert created["source_browser"] == "Zen"
    assert created["source_platform"] == "Linux"

    # Re-saving from another device keeps the original provenance.
    again = create(
        client,
        "https://example.com/a",
        source_browser="Firefox",
        source_platform="Android",
    )

    assert again["source_browser"] == "Zen"


def test_source_is_optional(client):
    created = create(client, "https://example.com/b")

    assert created["source_browser"] is None
    assert created["source_platform"] is None
