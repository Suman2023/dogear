#!/usr/bin/env python3
"""Fill a running Dogear server with sample bookmarks so you have something
to look at while testing the UI.

    python3 scripts/seed.py                     against http://127.0.0.1:8000
    python3 scripts/seed.py --url http://host:8000
    python3 scripts/seed.py --fetch             pull real previews (needs net)

Only stdlib, so it runs without activating the venv.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

SAMPLES = [
    ("https://developer.mozilla.org/en-US/docs/Web/CSS/container-queries",
     "CSS container queries", ["css", "reference"],
     "Style an element by the size of its container rather than the viewport."),
    ("https://www.sqlite.org/fts5.html", "SQLite FTS5", ["sqlite", "search"],
     "The full text search extension used by Dogear's own search box."),
    ("https://fastapi.tiangolo.com/", "FastAPI", ["python", "web"],
     "The framework this server is built on."),
    ("https://extensionworkshop.com/documentation/develop/", "Extension Workshop",
     ["firefox", "reference"],
     "Mozilla's documentation for building and shipping browser extensions."),
    ("https://every-layout.dev/", "Every Layout", ["css", "design"],
     "Layout primitives that hold up without media queries."),
    ("https://www.nngroup.com/articles/ten-usability-heuristics/",
     "10 usability heuristics", ["design", "reading"],
     "Nielsen's heuristics, still the fastest interface review checklist."),
    ("https://danluu.com/", "Dan Luu", ["blog", "reading"],
     "Long, careful writing about performance and engineering culture."),
    ("https://simonwillison.net/", "Simon Willison's weblog", ["blog", "python"],
     "Daily notes on tooling, SQLite and language models."),
    ("https://jvns.ca/", "Julia Evans", ["blog", "systems"],
     "Approachable explanations of the parts of computing nobody documents."),
    ("https://caniuse.com/", "Can I use", ["reference", "css"],
     "Browser support tables for anything on the web platform."),
    ("https://news.ycombinator.com/", "Hacker News", ["news"], None),
    ("https://github.com/pallets/flask", "Flask", ["python", "github"],
     "A small web framework worth reading the source of."),
    ("https://docs.python.org/3/library/sqlite3.html", "python sqlite3",
     ["python", "reference"], "The standard library binding Dogear uses."),
    ("https://web.dev/articles/pwa-checklist", "PWA checklist", ["web", "reference"],
     "What an installable web app needs to get right."),
    ("https://systemd.io/", "systemd", ["linux", "reference"],
     "Because the install script writes a unit file."),
    ("https://httpie.io/docs/cli", "HTTPie", ["cli", "tools"],
     "A friendlier curl for poking at APIs."),
    ("https://www.postgresql.org/docs/current/index.html", "PostgreSQL docs",
     ["database", "reference"], "For when SQLite stops being enough."),
    ("https://tailwindcss.com/docs", "Tailwind", ["css"], None),
    ("https://ffmpeg.org/documentation.html", "FFmpeg", ["tools", "video"],
     "The manual you end up reading at midnight."),
    ("https://www.mozilla.org/firefox/browsers/mobile/android/",
     "Firefox for Android", ["firefox", "mobile"],
     "The other half of what Dogear is built for."),
]


def post(base, path, payload):
    request = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="ask the server to fetch each page for real previews",
    )
    args = parser.parse_args()

    base = args.url.rstrip("/")

    try:
        with urllib.request.urlopen(f"{base}/health", timeout=5) as response:
            health = json.loads(response.read().decode())
    except (urllib.error.URLError, OSError) as error:
        print(f"Cannot reach {base}: {error}", file=sys.stderr)
        print("Start the server first: ./scripts/dev.sh", file=sys.stderr)
        return 1

    print(f"Seeding Dogear {health['version']} at {base}")

    now = datetime.now(timezone.utc)
    items = []

    for index, (url, title, tags, description) in enumerate(SAMPLES):
        # Spread the samples over the past fortnight so date grouping, the
        # sparkline and the "3 days ago" labels all have something to show.
        stamp = now - timedelta(days=index // 2, hours=index * 3)

        items.append(
            {
                "url": url,
                "title": title,
                "description": description,
                "tags": tags,
                "favorite": index % 5 == 0,
                "created_at": stamp.isoformat(timespec="seconds"),
            }
        )

    # The import endpoint is the only one that honours created_at, which is
    # what makes the sample data span more than a single day.
    try:
        result = post(
            base,
            "/api/import",
            {"content": json.dumps(items), "fetch": args.fetch},
        )
    except (urllib.error.HTTPError, urllib.error.URLError) as error:
        print(f"Import failed: {error}", file=sys.stderr)
        return 1

    for item in items:
        print(f"  + {item['title']}")

    print(
        f"\nDone — {result['imported']} added, "
        f"{result['skipped']} already there. Open {base}"
    )

    if not args.fetch:
        print("Previews are blank until the server fetches each page.")
        print("Use Import & export → Rebuild previews, or re-run with --fetch.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
