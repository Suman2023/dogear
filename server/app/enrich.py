"""Server side page fetching, metadata extraction, and image caching.

This is what makes previews reliable. The extension reads whatever the page
exposes to it, but plenty of pages give the extension nothing useful, and
plenty of preview URLs stop resolving later (hotlink protection, expiring
CDN signatures, deleted files). So the server independently:

1. fetches the page and parses Open Graph / Twitter / oEmbed style metadata,
2. downloads the preview image and favicon into ``data/media``,
3. stores the local path, so the UI never depends on a third party again.
"""

import asyncio
import base64
import binascii
import hashlib
import mimetypes
import re
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from . import config
from .db import db, index_bookmark, now
from .urls import absolutise, is_http_url, title_from_url

_client = None
_client_lock = asyncio.Lock()

IMAGE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/avif": ".avif",
    "image/svg+xml": ".svg",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
    "image/bmp": ".bmp",
}

MAGIC_BYTES = (
    (b"\xff\xd8\xff", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
    (b"\x00\x00\x01\x00", ".ico"),
    (b"BM", ".bmp"),
)

DATA_URL_RE = re.compile(
    r"^data:(?P<mime>[\w.+-]+/[\w.+-]+)?(?P<base64>;base64)?,(?P<data>.*)$",
    re.DOTALL,
)

# Elements that never contain article prose, removed before counting words.
NOISE_TAGS = ("script", "style", "noscript", "template", "svg", "nav", "footer")

# Statuses worth one retry under a self-identifying user agent.
RETRY_STATUSES = {401, 403, 406, 418, 429}


async def get_client():
    global _client

    if _client is None:
        async with _client_lock:
            if _client is None:
                _client = httpx.AsyncClient(
                    follow_redirects=True,
                    timeout=httpx.Timeout(config.FETCH_TIMEOUT),
                    headers={
                        "User-Agent": config.USER_AGENT,
                        "Accept": (
                            "text/html,application/xhtml+xml,"
                            "application/xml;q=0.9,*/*;q=0.8"
                        ),
                        "Accept-Language": "en-US,en;q=0.9",
                    },
                    limits=httpx.Limits(max_connections=16),
                )

    return _client


async def close_client():
    global _client

    if _client is not None:
        await _client.aclose()
        _client = None


def _text(value, limit):
    if not value:
        return None

    value = " ".join(str(value).split()).strip()

    return value[:limit] if value else None


def _meta_index(soup):
    """Map every ``<meta>`` key to its content, however it was declared.

    The Open Graph spec says ``property="og:image"``, but a lot of real
    pages — MDN among them — write ``name="og:image"`` instead, and some
    use ``itemprop``. Indexing all three is the difference between a
    preview and a blank card on a large slice of the web.
    """

    index = {}

    for element in soup.find_all("meta"):
        content = _text(element.get("content"), 5000)

        if not content:
            continue

        for attribute in ("property", "name", "itemprop"):
            key = element.get(attribute)

            if key:
                index.setdefault(key.strip().lower(), content)

    return index


def _meta(index, keys):
    """First non-empty value among ``keys``, in priority order."""

    for key in keys:
        value = index.get(key)

        if value:
            return value

    return None


def _link(soup, rels):
    for rel in rels:
        for element in soup.find_all("link"):
            values = element.get("rel") or []

            if isinstance(values, str):
                values = [values]

            if rel in {value.lower() for value in values} and element.get("href"):
                return element["href"]

    return None


# Image URLs that are furniture rather than content.
JUNK_IMAGE_RE = re.compile(
    r"(sprite|icon|logo|avatar|badge|button|pixel|spacer|blank|"
    r"1x1|transparent|placeholder|loading|emoji)",
    re.IGNORECASE,
)


def _dimension(value):
    try:
        return int(str(value).strip().rstrip("px") or 0)
    except (TypeError, ValueError):
        return 0


def _fallback_image(soup):
    """Pick a usable image from the page body when no card metadata exists.

    Without a rendering engine there are no natural dimensions to measure,
    so this leans on declared width/height and on where the image sits.
    """

    best = None
    best_score = 0

    regions = soup.find_all(["article", "main"]) or [soup]

    for depth, region in enumerate(regions):
        for element in region.find_all("img"):
            source = (
                element.get("src")
                or element.get("data-src")
                or element.get("data-lazy-src")
                or element.get("data-original")
            )

            if not source or source.startswith("data:"):
                continue

            if JUNK_IMAGE_RE.search(source):
                continue

            width = _dimension(element.get("width"))
            height = _dimension(element.get("height"))

            # Anything that declares a small size is decoration.
            if (width and width < 200) or (height and height < 120):
                continue

            score = (width * height) or 1

            # Earlier regions, and earlier images within them, win ties.
            score += (len(regions) - depth) * 10

            if score > best_score:
                best = source
                best_score = score

        if best:
            break

    return best


def parse_html(html, url):
    """Extract everything we care about from a page."""

    soup = BeautifulSoup(html, "html.parser")
    index = _meta_index(soup)

    title = (
        _meta(index, ["og:title", "twitter:title"])
        or _text(soup.title.string if soup.title else None, 1000)
        or _meta(index, ["title"])
    )

    description = _meta(
        index,
        ["og:description", "description", "twitter:description"],
    )

    site_name = _meta(index, ["og:site_name", "application-name"])

    image = _meta(
        index,
        [
            "og:image:secure_url",
            "og:image:url",
            "og:image",
            "twitter:image",
            "twitter:image:src",
            "image",
            "thumbnail",
        ],
    ) or _link(soup, ["image_src"])

    icon = _link(
        soup,
        [
            "apple-touch-icon",
            "apple-touch-icon-precomposed",
            "icon",
            "shortcut icon",
            "fluid-icon",
        ],
    )

    canonical = _link(soup, ["canonical"])

    if not image:
        image = _fallback_image(soup)

    for tag in soup(list(NOISE_TAGS)):
        tag.decompose()

    words = len(soup.get_text(" ", strip=True).split())
    reading_time = max(1, round(words / config.WORDS_PER_MINUTE)) if words > 120 else None

    return {
        "title": _text(title, 1000),
        "description": _text(description, 3000),
        "site_name": _text(site_name, 500),
        "preview_image_url": absolutise(image, url),
        "favicon_url": absolutise(icon, url) or absolutise("/favicon.ico", url),
        "canonical_url": absolutise(canonical, url),
        "reading_time": reading_time,
    }


async def fetch_metadata(url, user_agent=None):
    """Fetch and parse ``url``. Returns ``{}`` when the page is unusable."""

    if not is_http_url(url):
        return {}

    client = await get_client()
    headers = {"User-Agent": user_agent} if user_agent else {}

    try:
        async with client.stream("GET", url, headers=headers) as response:
            if response.status_code in RETRY_STATUSES and user_agent is None:
                # Wikipedia and friends turn away anonymous browser-shaped
                # traffic but allow clients that say who they are.
                return await fetch_metadata(url, user_agent=config.POLITE_USER_AGENT)

            if response.status_code >= 400:
                return {"http_status": response.status_code}

            content_type = response.headers.get("content-type", "").lower()

            if "html" not in content_type and "xml" not in content_type:
                # Not a page we can parse, but the URL itself resolves and
                # an image URL can still be its own preview.
                result = {"http_status": response.status_code}

                if content_type.split(";")[0].strip() in IMAGE_EXTENSIONS:
                    result["preview_image_url"] = str(response.url)

                return result

            chunks = []
            total = 0

            async for chunk in response.aiter_bytes():
                chunks.append(chunk)
                total += len(chunk)

                if total >= config.MAX_HTML_BYTES:
                    break

            body = b"".join(chunks)
            encoding = response.encoding or "utf-8"
            status = response.status_code
            final_url = str(response.url)

    except (httpx.HTTPError, OSError) as error:
        return {"error": str(error)}

    html = body.decode(encoding, errors="replace")

    data = parse_html(html, final_url)
    data["http_status"] = status
    data["final_url"] = final_url

    return data


def _extension_for(content_type, payload):
    """Work out the real image type.

    The bytes are trusted ahead of the Content-Type header, because servers
    routinely mislabel images — plenty of ``favicon.ico`` files are actually
    PNGs served as ``image/x-icon``.
    """

    for magic, candidate in MAGIC_BYTES:
        if payload.startswith(magic):
            return candidate

    if payload[8:12] == b"WEBP":
        return ".webp"

    head = payload[:300].lstrip().lower()

    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
        return ".svg"

    return IMAGE_EXTENSIONS.get((content_type or "").split(";")[0].strip())


def _store(payload, extension):
    config.MEDIA_DIR.mkdir(parents=True, exist_ok=True)

    digest = hashlib.sha256(payload).hexdigest()[:32]
    filename = f"{digest}{extension}"
    path = config.MEDIA_DIR / filename

    if not path.exists():
        path.write_bytes(payload)

    return filename


def _decode_data_url(url):
    match = DATA_URL_RE.match(url)

    if not match:
        return None

    raw = match.group("data")

    try:
        if match.group("base64"):
            payload = base64.b64decode(raw, validate=False)
        else:
            from urllib.parse import unquote_to_bytes

            payload = unquote_to_bytes(raw)
    except (binascii.Error, ValueError):
        return None

    if not payload or len(payload) > config.MAX_IMAGE_BYTES:
        return None

    extension = (
        IMAGE_EXTENSIONS.get(match.group("mime") or "")
        or _extension_for(match.group("mime"), payload)
        or mimetypes.guess_extension(match.group("mime") or "")
        or ".img"
    )

    return _store(payload, extension)


async def cache_image(url, referer=None, user_agent=None):
    """Download an image into the media directory, return its filename."""

    if not url:
        return None

    if url.startswith("data:"):
        return _decode_data_url(url)

    if not is_http_url(url):
        return None

    client = await get_client()

    headers = {"Accept": "image/*,*/*;q=0.8"}

    if user_agent:
        headers["User-Agent"] = user_agent

    if referer:
        # Some CDNs only serve images to their own pages.
        headers["Referer"] = referer
        parts = urlsplit(referer)
        headers["Origin"] = f"{parts.scheme}://{parts.netloc}"

    try:
        async with client.stream("GET", url, headers=headers) as response:
            if response.status_code in RETRY_STATUSES and user_agent is None:
                return await cache_image(
                    url, referer=referer, user_agent=config.POLITE_USER_AGENT
                )

            if response.status_code >= 400:
                return None

            declared = response.headers.get("content-length")

            if declared and int(declared) > config.MAX_IMAGE_BYTES:
                return None

            chunks = []
            total = 0

            async for chunk in response.aiter_bytes():
                chunks.append(chunk)
                total += len(chunk)

                if total > config.MAX_IMAGE_BYTES:
                    return None

            payload = b"".join(chunks)
            content_type = response.headers.get("content-type", "")

    except (httpx.HTTPError, OSError, ValueError):
        return None

    if len(payload) < 64:
        return None

    extension = _extension_for(content_type, payload)

    if extension is None:
        return None

    return _store(payload, extension)


def _needs_enrichment(row):
    return not all(
        (
            row["description"],
            row["site_name"],
            row["preview_path"],
            row["favicon_path"],
        )
    )


async def enrich_bookmark(bookmark_id, force=False):
    """Fill in whatever metadata is missing for one bookmark."""

    with db() as conn:
        row = conn.execute(
            "SELECT * FROM bookmarks WHERE id = ?", (bookmark_id,)
        ).fetchone()

    if row is None:
        return None

    if not force and row["enriched_at"] and not _needs_enrichment(row):
        return row["id"]

    url = row["url"]
    remote = {}

    # Only re-fetch the page when we still need text metadata; if all that is
    # missing is a cached copy of an image we already know about, skip it.
    text_missing = force or not (row["description"] and row["site_name"])

    if text_missing:
        remote = await fetch_metadata(url)

    if force:
        # A forced refresh is what someone reaches for when the preview is
        # wrong, so it must be able to clear one. Take whatever the page
        # declares now, even if that is nothing at all.
        preview_source = remote.get("preview_image_url")
        favicon_source = remote.get("favicon_url") or row["favicon_url"]
        preview_path = None
        favicon_path = None
    else:
        preview_source = row["preview_image_url"] or remote.get("preview_image_url")
        favicon_source = row["favicon_url"] or remote.get("favicon_url")
        preview_path = row["preview_path"]
        favicon_path = row["favicon_path"]

    if preview_source and not preview_path:
        preview_path = await cache_image(preview_source, referer=url)

    if favicon_source and not favicon_path:
        favicon_path = await cache_image(favicon_source, referer=url)

    # Google's favicon service is a dependable last resort for sites that
    # only ship an icon the browser resolves implicitly.
    if not favicon_path and row["domain"]:
        cached = await cache_image(
            "https://www.google.com/s2/favicons"
            f"?domain={row['domain']}&sz=64"
        )

        if cached:
            favicon_path = cached

    title = row["title"]

    # A title that is just the address is a placeholder, whatever the exact
    # spelling of it — the URL may have been tidied since it was stored.
    placeholder = (
        not title or title == url or title.startswith(("http://", "https://"))
    )

    if remote.get("title") and placeholder:
        title = remote["title"]
    elif placeholder:
        title = title_from_url(url)

    with db() as conn:
        conn.execute(
            """
            UPDATE bookmarks
            SET title = ?,
                description = COALESCE(?, description),
                site_name = COALESCE(?, site_name),
                -- On a forced refresh these are written as-is, so a bad
                -- preview can actually be removed.
                preview_image_url = CASE WHEN ? THEN ? ELSE
                    COALESCE(?, preview_image_url) END,
                favicon_url = COALESCE(?, favicon_url),
                preview_path = ?,
                favicon_path = ?,
                reading_time = COALESCE(?, reading_time),
                http_status = COALESCE(?, http_status),
                enriched_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                title,
                remote.get("description"),
                remote.get("site_name"),
                1 if force else 0,
                preview_source,
                preview_source,
                favicon_source,
                preview_path,
                favicon_path,
                remote.get("reading_time"),
                remote.get("http_status"),
                now(),
                now(),
                bookmark_id,
            ),
        )
        index_bookmark(conn, bookmark_id)

    return bookmark_id


async def enrich_many(bookmark_ids, force=False):
    semaphore = asyncio.Semaphore(config.ENRICH_CONCURRENCY)

    async def run(bookmark_id):
        async with semaphore:
            try:
                await enrich_bookmark(bookmark_id, force=force)
            except Exception as error:  # keep one bad page from killing a batch
                print(f"[enrich] {bookmark_id} failed: {error}")

    await asyncio.gather(*(run(item) for item in bookmark_ids))


async def check_link(bookmark_id):
    """Record whether a bookmark still resolves."""

    with db() as conn:
        row = conn.execute(
            "SELECT id, url FROM bookmarks WHERE id = ?", (bookmark_id,)
        ).fetchone()

    if row is None:
        return None

    client = await get_client()
    status = None

    for method in ("HEAD", "GET"):
        try:
            response = await client.request(
                method,
                row["url"],
                timeout=httpx.Timeout(config.CHECK_TIMEOUT),
            )
            status = response.status_code
        except httpx.HTTPError:
            status = 0
            continue

        # Some servers reject HEAD outright; retry those with GET.
        if status not in {403, 405, 501}:
            break

    with db() as conn:
        conn.execute(
            "UPDATE bookmarks SET http_status = ?, checked_at = ? WHERE id = ?",
            (status, now(), bookmark_id),
        )

    return status


async def check_many(bookmark_ids):
    semaphore = asyncio.Semaphore(config.CHECK_CONCURRENCY)

    async def run(bookmark_id):
        async with semaphore:
            try:
                await check_link(bookmark_id)
            except Exception as error:
                print(f"[check] {bookmark_id} failed: {error}")

    await asyncio.gather(*(run(item) for item in bookmark_ids))
