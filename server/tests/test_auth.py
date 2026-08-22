from app import config


def test_unauthenticated_requests_are_rejected(client):
    client.headers.pop("Authorization", None)

    assert client.get("/api/bookmarks").status_code == 401
    assert client.get("/media/nope.png").status_code == 401


def test_public_paths_need_no_key(client):
    client.headers.pop("Authorization", None)

    assert client.get("/").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/api/auth/status").json() == {"authenticated": False}


def test_wrong_api_key_is_rejected(client):
    client.headers["Authorization"] = "Bearer not-the-key"

    assert client.get("/api/bookmarks").status_code == 401


def test_x_api_key_header_also_works(client):
    client.headers.pop("Authorization", None)
    client.headers["X-API-Key"] = config.API_KEY

    assert client.get("/api/bookmarks").status_code == 200


def test_api_key_query_param_also_works(client):
    client.headers.pop("Authorization", None)

    assert client.get(f"/api/bookmarks?api_key={config.API_KEY}").status_code == 200
    assert client.get("/api/bookmarks?api_key=wrong").status_code == 401


def test_login_sets_a_working_session_cookie(client):
    client.headers.pop("Authorization", None)

    bad = client.post("/api/auth/login", json={"api_key": "wrong"})
    assert bad.status_code == 401

    good = client.post("/api/auth/login", json={"api_key": config.API_KEY})
    assert good.status_code == 200
    assert "dogear_session" in good.cookies

    assert client.get("/api/auth/status").json() == {"authenticated": True}
    assert client.get("/api/bookmarks").status_code == 200

    client.post("/api/auth/logout")
    assert client.get("/api/auth/status").json() == {"authenticated": False}
