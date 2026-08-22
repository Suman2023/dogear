"""Dogear — a personal bookmark server."""

import asyncio
import json
import logging
import os
import random
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, config, enrich, transfer
from .db import (
    FTS_AVAILABLE,
    add_tags,
    clean_tag,
    db,
    fts_query,
    index_bookmark,
    init_db,
    now,
    prune_orphan_tags,
    read_settings,
    remove_tags,
    set_tags,
    tags_for,
    unindex_bookmark,
    write_settings,
)
from .models import (
    Bookmark,
    BookmarkCreate,
    BookmarkPage,
    BookmarkUpdate,
    BulkAction,
    DomainInfo,
    ImportRequest,
    ImportResult,
    Settings,
    TagInfo,
    TagRename,
)
from .urls import domain_of, is_http_url, normalise, valid_image_ref

VERSION = "3.0.0"

log = logging.getLogger("dogear")


@asynccontextmanager
async def lifespan(_):
    init_db()
    config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)

    if not os.environ.get("BOOKMARKS_API_KEY"):
        log.warning(
            "No BOOKMARKS_API_KEY set — using the key stored in %s. "
            "Read it with: cat %s",
            config.DATA_DIR / ".api_key",
            config.DATA_DIR / ".api_key",
        )

    yield

    await enrich.close_client()


app = FastAPI(
    title="Dogear",
    description="A personal bookmark server for Firefox on desktop and Android.",
    version=VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
app.mount("/media", StaticFiles(directory=config.MEDIA_DIR), name="media")


# --------------------------------------------------------------------------
# Auth
# --------------------------------------------------------------------------
#
# The app shell (/, /static/*) is public — it is inert without data — but
# every bookmark, image and API response requires the shared key, whether
# presented directly (the extension) or as the session cookie the web UI
# gets from /api/auth/login.

PUBLIC_PATHS = {"/", "/health", "/manifest.webmanifest", "/sw.js"}


@app.middleware("http")
async def require_auth(request: Request, call_next):
    path = request.url.path
    public = (
        path in PUBLIC_PATHS
        or path.startswith("/static/")
        or path in {"/api/auth/login", "/api/auth/logout", "/api/auth/status"}
    )

    if not public and (path.startswith("/api/") or path.startswith("/media/")):
        if not auth.is_authenticated(request):
            return JSONResponse({"detail": "Unauthorized."}, status_code=401)

    return await call_next(request)


class LoginRequest(BaseModel):
    api_key: str


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request, response: Response):
    if not auth.verify_api_key(payload.api_key):
        raise HTTPException(status_code=401, detail="That key isn't right.")

    # Cloudflare Tunnel terminates TLS at the edge, so the request Starlette
    # sees is always plain http — these headers are the only way to tell a
    # tunnelled HTTPS visitor from a real LAN one.
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto") == "https"
        or '"scheme":"https"' in request.headers.get("cf-visitor", "")
    )

    response.set_cookie(
        auth.COOKIE_NAME,
        auth.issue_session_token(),
        max_age=config.SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=is_https,
    )

    return {"ok": True}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE_NAME)

    return {"ok": True}


@app.get("/api/auth/status")
def auth_status(request: Request):
    return {"authenticated": auth.is_authenticated(request)}


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

SORTS = {
    "newest": "b.created_at DESC, b.id DESC",
    "oldest": "b.created_at ASC, b.id ASC",
    "title": "b.title COLLATE NOCASE ASC, b.id DESC",
    "domain": "b.domain COLLATE NOCASE ASC, b.created_at DESC",
    "visits": "b.visit_count DESC, b.created_at DESC",
    "updated": "COALESCE(b.updated_at, b.created_at) DESC, b.id DESC",
}


def clean(value, limit):
    if value is None:
        return None

    value = " ".join(str(value).split()).strip()

    return value[:limit] if value else None


def media_url(path, fallback=None):
    if path:
        return f"/media/{path}"

    return fallback


def to_model(row, tags=()):
    return Bookmark(
        id=row["id"],
        url=row["url"],
        title=row["title"] or row["url"],
        description=row["description"],
        site_name=row["site_name"] or row["domain"],
        domain=row["domain"],
        preview_url=media_url(row["preview_path"], row["preview_image_url"]),
        favicon_url=media_url(row["favicon_path"], row["favicon_url"]),
        notes=row["notes"],
        tags=list(tags),
        favorite=bool(row["favorite"]),
        archived=bool(row["archived"]),
        reading_time=row["reading_time"],
        visit_count=row["visit_count"] or 0,
        last_visited_at=row["last_visited_at"],
        http_status=row["http_status"],
        checked_at=row["checked_at"],
        enriched=bool(row["enriched_at"]),
        source_browser=row["source_browser"],
        source_platform=row["source_platform"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def load_one(conn, bookmark_id):
    row = conn.execute(
        "SELECT * FROM bookmarks WHERE id = ?", (bookmark_id,)
    ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Bookmark not found.")

    tags = tags_for(conn, [bookmark_id]).get(bookmark_id, [])

    return to_model(row, tags)


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/manifest.webmanifest", include_in_schema=False)
def webmanifest():
    return FileResponse(
        config.STATIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
    )


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return FileResponse(
        config.STATIC_DIR / "sw.js",
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/health")
def health():
    with db() as conn:
        total = conn.execute("SELECT COUNT(*) AS n FROM bookmarks").fetchone()

    return {
        "status": "ok",
        "version": VERSION,
        "bookmarks": total["n"],
        "full_text_search": FTS_AVAILABLE,
    }


# --------------------------------------------------------------------------
# Bookmarks
# --------------------------------------------------------------------------


@app.get("/api/bookmarks", response_model=BookmarkPage)
def list_bookmarks(
    limit: int = Query(default=config.PAGE_SIZE_DEFAULT, ge=1, le=config.PAGE_SIZE_MAX),
    offset: int = Query(default=0, ge=0),
    q: str = Query(default="", max_length=300),
    tag: str = Query(default="", max_length=40),
    domain: str = Query(default="", max_length=255),
    view: str = Query(default="active", pattern="^(active|all|favorites|archived|untagged|broken|unread)$"),
    sort: str = Query(default="newest"),
):
    search = q.strip()
    order = SORTS.get(sort, SORTS["newest"])

    joins = []
    where = []
    params = []

    if search and FTS_AVAILABLE:
        match = fts_query(search)

        if match:
            joins.append("JOIN bookmarks_fts f ON f.rowid = b.id")
            where.append("bookmarks_fts MATCH ?")
            params.append(match)

            if sort == "newest":
                order = "rank"
    elif search:
        pattern = f"%{search}%"
        where.append(
            "(b.title LIKE ? OR b.description LIKE ? OR b.site_name LIKE ? "
            "OR b.url LIKE ? OR b.notes LIKE ?)"
        )
        params.extend([pattern] * 5)

    if tag:
        where.append(
            """
            EXISTS (
                SELECT 1 FROM bookmark_tags bt
                JOIN tags t ON t.id = bt.tag_id
                WHERE bt.bookmark_id = b.id AND t.name = ?
            )
            """
        )
        params.append(clean_tag(tag) or tag)

    if domain:
        where.append("b.domain = ?")
        params.append(domain.lower())

    if view == "active":
        where.append("b.archived = 0")
    elif view == "favorites":
        where.append("b.favorite = 1")
    elif view == "archived":
        where.append("b.archived = 1")
    elif view == "unread":
        where.append("b.archived = 0 AND b.visit_count = 0")
    elif view == "untagged":
        where.append(
            "b.archived = 0 AND NOT EXISTS "
            "(SELECT 1 FROM bookmark_tags bt WHERE bt.bookmark_id = b.id)"
        )
    elif view == "broken":
        where.append("b.http_status IS NOT NULL AND "
                     "(b.http_status >= 400 OR b.http_status = 0)")

    clause = f"WHERE {' AND '.join(where)}" if where else ""
    join_clause = " ".join(joins)

    with db() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) AS n FROM bookmarks b {join_clause} {clause}",
            tuple(params),
        ).fetchone()["n"]

        rows = conn.execute(
            f"""
            SELECT b.* FROM bookmarks b
            {join_clause}
            {clause}
            ORDER BY {order}
            LIMIT ? OFFSET ?
            """,
            (*params, limit + 1, offset),
        ).fetchall()

        has_more = len(rows) > limit
        rows = rows[:limit]

        tag_map = tags_for(conn, [row["id"] for row in rows])

    return BookmarkPage(
        items=[to_model(row, tag_map.get(row["id"], [])) for row in rows],
        total=total,
        has_more=has_more,
        next_offset=offset + len(rows),
    )


@app.post("/api/bookmarks", response_model=Bookmark)
async def create_bookmark(payload: BookmarkCreate, tasks: BackgroundTasks):
    url, url_key = normalise(payload.url)

    if not url:
        raise HTTPException(
            status_code=400, detail="Only valid HTTP(S) URLs are supported."
        )

    title = clean(payload.title, 1000) or url
    description = clean(payload.description, 3000)
    site_name = clean(payload.site_name, 500)
    notes = clean(payload.notes, 10000)

    preview = payload.preview_image_url if is_http_url(payload.preview_image_url) else None
    favicon = payload.favicon_url if valid_image_ref(payload.favicon_url) else None

    timestamp = now()

    with db() as conn:
        existing = conn.execute(
            "SELECT * FROM bookmarks WHERE url_key = ?", (url_key,)
        ).fetchone()

        if existing:
            # Re-saving fills gaps without clobbering anything already there.
            conn.execute(
                """
                UPDATE bookmarks
                SET title = CASE
                        WHEN title IS NULL OR title = '' OR title = url
                            THEN ? ELSE title
                    END,
                    description = COALESCE(description, ?),
                    site_name = COALESCE(site_name, ?),
                    preview_image_url = COALESCE(preview_image_url, ?),
                    favicon_url = COALESCE(favicon_url, ?),
                    notes = COALESCE(?, notes),
                    favorite = CASE WHEN ? THEN 1 ELSE favorite END,
                    archived = 0,
                    source_browser = COALESCE(source_browser, ?),
                    source_platform = COALESCE(source_platform, ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    title,
                    description,
                    site_name,
                    preview,
                    favicon,
                    notes,
                    1 if payload.favorite else 0,
                    clean(payload.source_browser, 60),
                    clean(payload.source_platform, 40),
                    timestamp,
                    existing["id"],
                ),
            )

            add_tags(conn, existing["id"], payload.tags)
            index_bookmark(conn, existing["id"])

            bookmark_id = existing["id"]
        else:
            cursor = conn.execute(
                """
                INSERT INTO bookmarks (
                    url, url_key, domain, title, description, site_name,
                    preview_image_url, favicon_url, notes, favorite,
                    source_browser, source_platform, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    url,
                    url_key,
                    domain_of(url),
                    title,
                    description,
                    site_name,
                    preview,
                    favicon,
                    notes,
                    1 if payload.favorite else 0,
                    clean(payload.source_browser, 60),
                    clean(payload.source_platform, 40),
                    timestamp,
                    timestamp,
                ),
            )

            bookmark_id = cursor.lastrowid

            add_tags(conn, bookmark_id, payload.tags)
            index_bookmark(conn, bookmark_id)

    if payload.fetch:
        # Caller wants a complete card in the response, so pay the wait.
        try:
            await asyncio.wait_for(
                enrich.enrich_bookmark(bookmark_id),
                timeout=config.FETCH_TIMEOUT + 10,
            )
        except Exception:
            # Slow or hostile page — finish the job in the background.
            tasks.add_task(enrich.enrich_bookmark, bookmark_id)
    else:
        tasks.add_task(enrich.enrich_bookmark, bookmark_id)

    with db() as conn:
        return load_one(conn, bookmark_id)


@app.get("/api/bookmarks/lookup", response_model=Bookmark | None)
def lookup_bookmark(url: str = Query(max_length=10000)):
    """Is this URL already saved? Used by the extension to show state."""

    _, url_key = normalise(url)

    if not url_key:
        return None

    with db() as conn:
        row = conn.execute(
            "SELECT * FROM bookmarks WHERE url_key = ?", (url_key,)
        ).fetchone()

        if row is None:
            return None

        tags = tags_for(conn, [row["id"]]).get(row["id"], [])

    return to_model(row, tags)


@app.get("/api/bookmarks/random", response_model=Bookmark | None)
def random_bookmark():
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM bookmarks WHERE archived = 0"
        ).fetchall()

        if not rows:
            return None

        row = random.choice(rows)
        tags = tags_for(conn, [row["id"]]).get(row["id"], [])

    return to_model(row, tags)


@app.get("/api/bookmarks/{bookmark_id}", response_model=Bookmark)
def get_bookmark(bookmark_id: int):
    with db() as conn:
        return load_one(conn, bookmark_id)


@app.patch("/api/bookmarks/{bookmark_id}", response_model=Bookmark)
def update_bookmark(bookmark_id: int, payload: BookmarkUpdate):
    fields = []
    params = []

    if payload.title is not None:
        fields.append("title = ?")
        params.append(clean(payload.title, 1000) or "")

    if payload.description is not None:
        fields.append("description = ?")
        params.append(clean(payload.description, 3000))

    if payload.notes is not None:
        fields.append("notes = ?")
        params.append(clean(payload.notes, 10000))

    if payload.favorite is not None:
        fields.append("favorite = ?")
        params.append(1 if payload.favorite else 0)

    if payload.archived is not None:
        fields.append("archived = ?")
        params.append(1 if payload.archived else 0)

    if payload.url is not None:
        url, url_key = normalise(payload.url)

        if not url:
            raise HTTPException(status_code=400, detail="Invalid URL.")

        fields.extend(["url = ?", "url_key = ?", "domain = ?"])
        params.extend([url, url_key, domain_of(url)])

    with db() as conn:
        exists = conn.execute(
            "SELECT 1 FROM bookmarks WHERE id = ?", (bookmark_id,)
        ).fetchone()

        if exists is None:
            raise HTTPException(status_code=404, detail="Bookmark not found.")

        if fields:
            fields.append("updated_at = ?")
            params.append(now())
            params.append(bookmark_id)

            conn.execute(
                f"UPDATE bookmarks SET {', '.join(fields)} WHERE id = ?",
                tuple(params),
            )

        if payload.tags is not None:
            set_tags(conn, bookmark_id, payload.tags)
            prune_orphan_tags(conn)

        index_bookmark(conn, bookmark_id)

        return load_one(conn, bookmark_id)


@app.delete("/api/bookmarks/{bookmark_id}")
def delete_bookmark(bookmark_id: int):
    with db() as conn:
        cursor = conn.execute(
            "DELETE FROM bookmarks WHERE id = ?", (bookmark_id,)
        )

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Bookmark not found.")

        unindex_bookmark(conn, bookmark_id)
        prune_orphan_tags(conn)

    return {"deleted": True, "id": bookmark_id}


@app.post("/api/bookmarks/{bookmark_id}/visit", response_model=Bookmark)
def register_visit(bookmark_id: int):
    with db() as conn:
        cursor = conn.execute(
            """
            UPDATE bookmarks
            SET visit_count = COALESCE(visit_count, 0) + 1,
                last_visited_at = ?
            WHERE id = ?
            """,
            (now(), bookmark_id),
        )

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Bookmark not found.")

        return load_one(conn, bookmark_id)


@app.post("/api/bookmarks/{bookmark_id}/refresh", response_model=Bookmark)
async def refresh_bookmark(bookmark_id: int):
    """Re-fetch the page and rebuild the preview from scratch."""

    with db() as conn:
        load_one(conn, bookmark_id)

    await enrich.enrich_bookmark(bookmark_id, force=True)

    with db() as conn:
        return load_one(conn, bookmark_id)


@app.post("/api/bookmarks/bulk")
def bulk_action(payload: BulkAction, tasks: BackgroundTasks):
    ids = payload.ids
    placeholders = ",".join("?" * len(ids))
    timestamp = now()

    if payload.action in {"refresh", "check"}:
        if payload.action == "refresh":
            tasks.add_task(enrich.enrich_many, ids, True)
        else:
            tasks.add_task(enrich.check_many, ids)

        return {"queued": len(ids), "action": payload.action}

    with db() as conn:
        if payload.action == "delete":
            conn.execute(
                f"DELETE FROM bookmarks WHERE id IN ({placeholders})", tuple(ids)
            )

            for bookmark_id in ids:
                unindex_bookmark(conn, bookmark_id)

        elif payload.action in {"favorite", "unfavorite"}:
            conn.execute(
                f"UPDATE bookmarks SET favorite = ?, updated_at = ? "
                f"WHERE id IN ({placeholders})",
                (1 if payload.action == "favorite" else 0, timestamp, *ids),
            )

        elif payload.action in {"archive", "unarchive"}:
            conn.execute(
                f"UPDATE bookmarks SET archived = ?, updated_at = ? "
                f"WHERE id IN ({placeholders})",
                (1 if payload.action == "archive" else 0, timestamp, *ids),
            )

        elif payload.action == "add_tags":
            for bookmark_id in ids:
                add_tags(conn, bookmark_id, payload.tags)
                index_bookmark(conn, bookmark_id)

        elif payload.action == "remove_tags":
            for bookmark_id in ids:
                remove_tags(conn, bookmark_id, payload.tags)
                index_bookmark(conn, bookmark_id)

        prune_orphan_tags(conn)

    return {"updated": len(ids), "action": payload.action}


# --------------------------------------------------------------------------
# Tags and domains
# --------------------------------------------------------------------------


@app.get("/api/tags", response_model=list[TagInfo])
def list_tags():
    with db() as conn:
        rows = conn.execute(
            """
            SELECT t.id, t.name, COUNT(bt.bookmark_id) AS count
            FROM tags t
            LEFT JOIN bookmark_tags bt ON bt.tag_id = t.id
            LEFT JOIN bookmarks b ON b.id = bt.bookmark_id
            GROUP BY t.id, t.name
            ORDER BY count DESC, t.name ASC
            """
        ).fetchall()

    return [
        TagInfo(id=row["id"], name=row["name"], count=row["count"])
        for row in rows
    ]


@app.patch("/api/tags/{tag_id}", response_model=TagInfo)
def rename_tag(tag_id: int, payload: TagRename):
    name = clean_tag(payload.name)

    if not name:
        raise HTTPException(status_code=400, detail="Invalid tag name.")

    with db() as conn:
        row = conn.execute(
            "SELECT id FROM tags WHERE id = ?", (tag_id,)
        ).fetchone()

        if row is None:
            raise HTTPException(status_code=404, detail="Tag not found.")

        merge_target = conn.execute(
            "SELECT id FROM tags WHERE name = ? AND id != ?", (name, tag_id)
        ).fetchone()

        if merge_target:
            # Renaming onto an existing tag merges the two.
            conn.execute(
                "UPDATE OR IGNORE bookmark_tags SET tag_id = ? WHERE tag_id = ?",
                (merge_target["id"], tag_id),
            )
            conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
            tag_id = merge_target["id"]
        else:
            conn.execute(
                "UPDATE tags SET name = ? WHERE id = ?", (name, tag_id)
            )

        affected = conn.execute(
            "SELECT bookmark_id FROM bookmark_tags WHERE tag_id = ?", (tag_id,)
        ).fetchall()

        for item in affected:
            index_bookmark(conn, item["bookmark_id"])

        count = conn.execute(
            "SELECT COUNT(*) AS n FROM bookmark_tags WHERE tag_id = ?",
            (tag_id,),
        ).fetchone()["n"]

    return TagInfo(id=tag_id, name=name, count=count)


@app.delete("/api/tags/{tag_id}")
def delete_tag(tag_id: int):
    with db() as conn:
        affected = [
            row["bookmark_id"]
            for row in conn.execute(
                "SELECT bookmark_id FROM bookmark_tags WHERE tag_id = ?",
                (tag_id,),
            ).fetchall()
        ]

        cursor = conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Tag not found.")

        for bookmark_id in affected:
            index_bookmark(conn, bookmark_id)

    return {"deleted": True, "id": tag_id}


@app.get("/api/domains", response_model=list[DomainInfo])
def list_domains(limit: int = Query(default=40, ge=1, le=500)):
    with db() as conn:
        rows = conn.execute(
            """
            SELECT domain, COUNT(*) AS count
            FROM bookmarks
            WHERE domain IS NOT NULL AND domain != ''
            GROUP BY domain
            ORDER BY count DESC, domain ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [
        DomainInfo(domain=row["domain"], count=row["count"]) for row in rows
    ]


@app.get("/api/settings", response_model=Settings)
def get_settings():
    """Appearance preferences, so every device renders the same."""

    with db() as conn:
        stored = read_settings(conn)

    return Settings(
        theme=stored.get("theme"),
        scheme=stored.get("scheme"),
        layout=stored.get("layout"),
    )


@app.put("/api/settings", response_model=Settings)
def put_settings(payload: Settings):
    values = {
        key: value
        for key, value in payload.model_dump().items()
        if value is not None
    }

    with db() as conn:
        if values:
            write_settings(conn, values)

        stored = read_settings(conn)

    return Settings(
        theme=stored.get("theme"),
        scheme=stored.get("scheme"),
        layout=stored.get("layout"),
    )


@app.get("/api/stats")
def stats():
    with db() as conn:
        totals = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(favorite), 0) AS favorites,
                COALESCE(SUM(archived), 0) AS archived,
                COALESCE(SUM(CASE WHEN visit_count = 0 THEN 1 ELSE 0 END), 0)
                    AS unread,
                COALESCE(SUM(
                    CASE WHEN http_status >= 400 OR http_status = 0
                    THEN 1 ELSE 0 END
                ), 0) AS broken,
                COALESCE(SUM(reading_time), 0) AS reading_minutes
            FROM bookmarks
            """
        ).fetchone()

        domains = conn.execute(
            "SELECT COUNT(DISTINCT domain) AS n FROM bookmarks "
            "WHERE domain IS NOT NULL AND domain != ''"
        ).fetchone()["n"]

        tag_count = conn.execute("SELECT COUNT(*) AS n FROM tags").fetchone()["n"]

        recent = conn.execute(
            """
            SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS count
            FROM bookmarks
            GROUP BY day
            ORDER BY day DESC
            LIMIT 30
            """
        ).fetchall()

        top_domains = conn.execute(
            """
            SELECT domain, COUNT(*) AS count
            FROM bookmarks
            WHERE domain IS NOT NULL AND domain != ''
            GROUP BY domain
            ORDER BY count DESC
            LIMIT 8
            """
        ).fetchall()

    return {
        "total": totals["total"],
        "favorites": totals["favorites"],
        "archived": totals["archived"],
        "unread": totals["unread"],
        "broken": totals["broken"],
        "reading_minutes": totals["reading_minutes"],
        "domains": domains,
        "tags": tag_count,
        "per_day": [
            {"day": row["day"], "count": row["count"]}
            for row in reversed(recent)
        ],
        "top_domains": [
            {"domain": row["domain"], "count": row["count"]}
            for row in top_domains
        ],
    }


# --------------------------------------------------------------------------
# Import and export
# --------------------------------------------------------------------------


@app.get("/api/export")
def export_bookmarks(format: str = Query(default="json", pattern="^(json|html)$")):
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM bookmarks ORDER BY created_at DESC"
        ).fetchall()

        tag_map = tags_for(conn, [row["id"] for row in rows])

    records = []

    for row in rows:
        record = dict(row)
        record["tags"] = tag_map.get(row["id"], [])
        records.append(record)

    stamp = now()[:10]

    if format == "html":
        return Response(
            content=transfer.to_netscape(records),
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition":
                    f'attachment; filename="dogear-{stamp}.html"'
            },
        )

    payload = {
        "application": "Dogear",
        "version": VERSION,
        "exported_at": now(),
        "bookmarks": [
            {
                key: record[key]
                for key in (
                    "url",
                    "title",
                    "description",
                    "site_name",
                    "preview_image_url",
                    "favicon_url",
                    "notes",
                    "favorite",
                    "archived",
                    "reading_time",
                    "visit_count",
                    "created_at",
                    "tags",
                )
            }
            for record in records
        ],
    }

    return Response(
        content=json.dumps(payload, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={
            "Content-Disposition":
                f'attachment; filename="dogear-{stamp}.json"'
        },
    )


@app.post("/api/import", response_model=ImportResult)
def import_bookmarks(payload: ImportRequest, tasks: BackgroundTasks):
    try:
        items = transfer.parse_any(payload.content)
    except Exception as error:
        raise HTTPException(
            status_code=400, detail=f"Could not read that file: {error}"
        )

    imported = 0
    skipped = 0
    failed = 0
    new_ids = []

    with db() as conn:
        for item in items:
            url, url_key = normalise(item.get("url"))

            if not url:
                failed += 1
                continue

            existing = conn.execute(
                "SELECT id FROM bookmarks WHERE url_key = ?", (url_key,)
            ).fetchone()

            if existing:
                add_tags(conn, existing["id"], item.get("tags", []))
                index_bookmark(conn, existing["id"])
                skipped += 1
                continue

            created = item.get("created_at") or now()

            cursor = conn.execute(
                """
                INSERT INTO bookmarks (
                    url, url_key, domain, title, description, site_name,
                    preview_image_url, favicon_url, notes, favorite, archived,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    url,
                    url_key,
                    domain_of(url),
                    clean(item.get("title"), 1000) or url,
                    clean(item.get("description"), 3000),
                    clean(item.get("site_name"), 500),
                    item.get("preview_image_url"),
                    item.get("favicon_url"),
                    clean(item.get("notes"), 10000),
                    1 if item.get("favorite") else 0,
                    1 if item.get("archived") else 0,
                    created,
                    now(),
                ),
            )

            bookmark_id = cursor.lastrowid
            new_ids.append(bookmark_id)

            tags = list(item.get("tags", [])) + list(payload.tags)
            add_tags(conn, bookmark_id, tags)
            index_bookmark(conn, bookmark_id)

            imported += 1

    if payload.fetch and new_ids:
        tasks.add_task(enrich.enrich_many, new_ids, False)

    return ImportResult(
        imported=imported,
        skipped=skipped,
        failed=failed,
        total=len(items),
    )


@app.post("/api/maintenance/check")
def queue_link_check(tasks: BackgroundTasks, limit: int = Query(default=200, ge=1, le=5000)):
    """Check whether saved links still resolve."""

    with db() as conn:
        rows = conn.execute(
            """
            SELECT id FROM bookmarks
            ORDER BY COALESCE(checked_at, '') ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    ids = [row["id"] for row in rows]
    tasks.add_task(enrich.check_many, ids)

    return {"queued": len(ids)}


@app.post("/api/maintenance/enrich")
def queue_enrichment(tasks: BackgroundTasks, limit: int = Query(default=200, ge=1, le=5000)):
    """Fill in metadata for anything still missing a preview."""

    with db() as conn:
        rows = conn.execute(
            """
            SELECT id FROM bookmarks
            WHERE preview_path IS NULL
               OR favicon_path IS NULL
               OR description IS NULL
               OR enriched_at IS NULL
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    ids = [row["id"] for row in rows]
    tasks.add_task(enrich.enrich_many, ids, False)

    return {"queued": len(ids)}


@app.exception_handler(404)
async def not_found(request, exc):
    """Serve the app shell for unknown non-API routes."""

    if request.url.path.startswith(("/api", "/media", "/static")):
        return JSONResponse({"detail": "Not found."}, status_code=404)

    return FileResponse(config.STATIC_DIR / "index.html", status_code=200)
