# The Dogear extension's server contract

The Firefox extension is a plain HTTP client. It does not care what
language your server is written in, how it stores data, or whether it's
the reference server in `server/` at all — it only needs the endpoints
below, at the address you enter in the extension's settings.

## Auth

If you set an **access key** in the extension's settings, every request
carries it as a bearer token:

```
Authorization: Bearer <your-key>
```

Leave the key empty in settings and the extension sends no such header —
your server is then free to require nothing, require it unconditionally,
or accept anything else you invent (a cookie, a different header). The
extension itself only ever speaks the bearer-token form above.

## Endpoints the extension calls

Every body is JSON; every response the extension reads is JSON too,
except where noted. Fields not listed are ignored if present — a minimal
server only needs to return what's listed.

### `GET /health`

No auth required. Used once, when you press "Test connection" or "Save
and connect" in settings, to confirm the address is reachable.

```json
{ "version": "3.0.0", "bookmarks": 42 }
```

### `GET /api/tags`

Returns the tags to suggest while saving.

```json
[{ "name": "reading", "count": 12 }]
```

### `GET /api/bookmarks/lookup?url=<encoded url>`

Is this URL already saved? Returns a bookmark object (below) if so, or
`null` / an empty body if not — used to show the "already saved" state
in the popup and the toolbar checkmark.

### `POST /api/bookmarks`

Saves a new page. Request body:

```json
{
  "url": "https://example.com/article",
  "title": "Article title",
  "description": "Optional",
  "site_name": "Optional",
  "preview_image_url": "https://example.com/og-image.jpg",
  "favicon_url": "https://example.com/favicon.ico",
  "notes": "Optional private note",
  "tags": ["reading"],
  "favorite": false,
  "source_browser": "Firefox",
  "source_platform": "Linux"
}
```

Everything but `url` is optional. Responds with a bookmark object.

### `PATCH /api/bookmarks/{id}`

Updates an existing bookmark. The popup only ever sends a subset of:

```json
{ "title": "...", "notes": "...", "tags": ["..."], "favorite": true }
```

Responds with the updated bookmark object.

### `DELETE /api/bookmarks/{id}`

Removes a bookmark. The extension only checks the response status —
any 2xx is treated as success.

### `POST /api/import`

Used by "Push all bookmarks" in settings, to send a batch of Firefox
bookmarks at once. Request body:

```json
{
  "content": "<a JSON-encoded array of {url, title, tags, created_at}>",
  "fetch": true
}
```

Response:

```json
{ "imported": 10, "skipped": 2, "failed": 0, "total": 12 }
```

## The bookmark object

Returned by `POST /api/bookmarks`, `PATCH /api/bookmarks/{id}`, and
`GET /api/bookmarks/lookup`. The extension reads:

```json
{
  "id": 1,
  "url": "https://example.com/article",
  "title": "Article title",
  "notes": "Optional",
  "tags": ["reading"],
  "favorite": false,
  "created_at": "2026-08-20T12:00:00Z",
  "preview_url": "/media/abc123.jpg"
}
```

`preview_url` may be a path on your own server (starting with `/`, in
which case the extension fetches it with the same bearer token) or a
full external URL (fetched as-is, no auth). Omit it entirely if you have
nothing to show.

## What the reference server adds on top

`server/` in this repository implements all of the above, plus the web
library, import/export, link-checking and everything else described in
the main [README](README.md) — none of which the extension depends on.
Building your own server only requires the contract on this page.
