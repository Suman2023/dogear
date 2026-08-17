"""Import and export in Netscape bookmark format and JSON.

The Netscape format is the one every browser speaks, so a Dogear export
imports straight back into Firefox, Chrome, or Safari, and anything those
browsers export can be pulled in here.
"""

import html
import json
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from .urls import is_http_url

NETSCAPE_HEADER = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<!-- This is an automatically generated file. It will be read and overwritten.
     DO NOT EDIT! -->
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE>
<H1>Bookmarks</H1>
<DL><p>
"""


def _timestamp(value):
    """ISO string to unix seconds, as the Netscape format expects."""

    if not value:
        return ""

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return str(int(parsed.timestamp()))


def _from_timestamp(value):
    try:
        seconds = int(str(value).strip())
    except (TypeError, ValueError):
        return None

    if seconds <= 0:
        return None

    # Some exports use microseconds since epoch.
    if seconds > 10_000_000_000:
        seconds //= 1_000_000

    try:
        return datetime.fromtimestamp(seconds, timezone.utc).isoformat(
            timespec="seconds"
        )
    except (OverflowError, OSError, ValueError):
        return None


def to_netscape(rows):
    """Render bookmark rows as a browser-importable HTML file."""

    lines = [NETSCAPE_HEADER]

    for row in rows:
        attributes = [f'HREF="{html.escape(row["url"], quote=True)}"']

        added = _timestamp(row["created_at"])

        if added:
            attributes.append(f'ADD_DATE="{added}"')

        if row["favicon_url"]:
            attributes.append(
                f'ICON_URI="{html.escape(row["favicon_url"], quote=True)}"'
            )

        tags = row.get("tags") if isinstance(row, dict) else None

        if tags:
            attributes.append(f'TAGS="{html.escape(",".join(tags), quote=True)}"')

        title = html.escape(row["title"] or row["url"])

        lines.append(f'    <DT><A {" ".join(attributes)}>{title}</A>')

        if row["description"]:
            lines.append(f'    <DD>{html.escape(row["description"])}')

    lines.append("</DL><p>")

    return "\n".join(lines) + "\n"


def parse_netscape(content):
    """Pull bookmarks out of a browser export.

    Enclosing folders become tags, which is usually what people want when
    moving a nested browser hierarchy into a flat tagged system.
    """

    soup = BeautifulSoup(content, "html.parser")
    items = []

    # Top level browser folders carry no meaning worth keeping as a tag.
    generic_folders = {
        "bookmarks",
        "bookmarks menu",
        "bookmarks toolbar",
        "bookmarks bar",
        "other bookmarks",
        "mobile bookmarks",
        "favorites",
        "favorites bar",
        "imported",
    }

    for anchor in soup.find_all("a"):
        url = (anchor.get("href") or "").strip()

        if not is_http_url(url):
            continue

        folders = []

        # Walk up the DL/DT nesting collecting the H3 folder headings.
        node = anchor.parent

        while node is not None:
            if getattr(node, "name", None) == "dl":
                heading = node.find_previous_sibling("h3")

                if heading:
                    label = heading.get_text(strip=True)

                    if label and label.lower() not in generic_folders:
                        folders.append(label)

            node = getattr(node, "parent", None)

        tags = [tag.strip() for tag in (anchor.get("tags") or "").split(",")]
        tags = [tag for tag in tags if tag]
        tags.extend(reversed(folders))

        # The format never closes its <DT> tags, so a description ends up
        # parsed as a child of the <DT> rather than as its next sibling.
        # Only direct children count, or a nested folder's first entry
        # would steal the description.
        description = None
        item = anchor.find_parent("dt")

        if item:
            note = item.find("dd", recursive=False) or item.find_next_sibling("dd")

            if note:
                description = note.get_text(" ", strip=True) or None

        items.append(
            {
                "url": url,
                "title": anchor.get_text(strip=True) or url,
                "description": description,
                "favicon_url": anchor.get("icon_uri") or None,
                "created_at": _from_timestamp(anchor.get("add_date")),
                "tags": tags,
            }
        )

    return items


def parse_json(content):
    """Accept a Dogear export, or any list of objects with a ``url``."""

    data = json.loads(content)

    if isinstance(data, dict):
        data = data.get("bookmarks") or data.get("items") or []

    if not isinstance(data, list):
        return []

    items = []

    for entry in data:
        if not isinstance(entry, dict):
            continue

        url = str(entry.get("url") or "").strip()

        # Unlike a browser export — which is full of place: and javascript:
        # entries we quietly skip — every row in a JSON file was put there
        # deliberately, so a bad URL is reported rather than hidden.
        if not url:
            continue

        tags = entry.get("tags") or []

        if isinstance(tags, str):
            tags = [part.strip() for part in tags.split(",")]

        items.append(
            {
                "url": url,
                "title": entry.get("title") or url,
                "description": entry.get("description"),
                "site_name": entry.get("site_name"),
                "preview_image_url": entry.get("preview_image_url")
                or entry.get("preview_url"),
                "favicon_url": entry.get("favicon_url"),
                "notes": entry.get("notes"),
                "created_at": entry.get("created_at"),
                "favorite": bool(entry.get("favorite")),
                "archived": bool(entry.get("archived")),
                "tags": [str(tag) for tag in tags if tag],
            }
        )

    return items


def parse_any(content):
    """Detect the format and parse accordingly."""

    stripped = content.lstrip()

    if stripped.startswith(("[", "{")):
        try:
            return parse_json(content)
        except json.JSONDecodeError:
            pass

    if "<" in stripped:
        return parse_netscape(content)

    # Plain list of URLs, one per line.
    items = []

    for line in content.splitlines():
        url = line.strip()

        if is_http_url(url):
            items.append({"url": url, "title": url, "tags": []})

    return items
