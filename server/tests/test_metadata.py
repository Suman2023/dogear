"""Metadata extraction — the part that decides whether a card gets a preview.

Everything here runs offline against fixed HTML.
"""

import pytest

from app.enrich import _extension_for, parse_html
from app.urls import title_from_url, valid_image_ref

PAGE = "https://example.com/articles/how-it-works"


def test_reads_standard_open_graph():
    html = """
    <html><head>
      <title>Fallback title</title>
      <meta property="og:title" content="Proper title">
      <meta property="og:description" content="A summary.">
      <meta property="og:site_name" content="Example Weekly">
      <meta property="og:image" content="/img/cover.png">
      <link rel="canonical" href="https://example.com/canonical">
    </head><body></body></html>
    """

    data = parse_html(html, PAGE)

    assert data["title"] == "Proper title"
    assert data["description"] == "A summary."
    assert data["site_name"] == "Example Weekly"
    assert data["preview_image_url"] == "https://example.com/img/cover.png"
    assert data["canonical_url"] == "https://example.com/canonical"


def test_reads_open_graph_declared_with_name():
    """MDN and many others write name= where the spec says property=."""

    html = """
    <html><head>
      <meta name="og:title" content="Named not propertied">
      <meta name="og:image" content="https://cdn.example.com/social.png">
    </head><body></body></html>
    """

    data = parse_html(html, PAGE)

    assert data["title"] == "Named not propertied"
    assert data["preview_image_url"] == "https://cdn.example.com/social.png"


def test_falls_back_to_twitter_card():
    html = """
    <html><head>
      <meta name="twitter:image" content="https://cdn.example.com/tw.jpg">
      <meta name="twitter:description" content="From the Twitter card.">
    </head></html>
    """

    data = parse_html(html, PAGE)

    assert data["preview_image_url"] == "https://cdn.example.com/tw.jpg"
    assert data["description"] == "From the Twitter card."


def test_falls_back_to_a_body_image_when_no_card_exists():
    html = """
    <html><head><title>No card here</title></head>
    <body>
      <img src="/spacer.gif" width="1" height="1">
      <img src="/logo.png" width="400" height="200">
      <article>
        <img src="/photos/hero.jpg" width="900" height="600">
      </article>
    </body></html>
    """

    data = parse_html(html, PAGE)

    # The logo is skipped by name and the spacer by size; the article wins.
    assert data["preview_image_url"] == "https://example.com/photos/hero.jpg"


def test_ignores_tiny_and_decorative_images():
    html = """
    <html><body>
      <img src="/icons/sprite.png" width="800" height="600">
      <img src="/thumb.png" width="80" height="60">
    </body></html>
    """

    assert parse_html(html, PAGE)["preview_image_url"] is None


def test_rejects_placeholder_favicon():
    """<link rel="icon" href="data:,"> means "do not ask", not "here it is"."""

    html = '<html><head><link rel="icon" href="data:,"></head></html>'

    assert parse_html(html, PAGE)["favicon_url"] == "https://example.com/favicon.ico"


def test_prefers_apple_touch_icon():
    html = """
    <html><head>
      <link rel="icon" href="/tiny.ico">
      <link rel="apple-touch-icon" href="/big.png">
    </head></html>
    """

    assert parse_html(html, PAGE)["favicon_url"] == "https://example.com/big.png"


def test_reading_time_from_body_text():
    html = f"<html><body><p>{'word ' * 900}</p></body></html>"

    assert parse_html(html, PAGE)["reading_time"] == pytest.approx(4, abs=1)


def test_scripts_do_not_count_towards_reading_time():
    html = f"<html><body><script>{'x = 1; ' * 2000}</script><p>short</p></body></html>"

    assert parse_html(html, PAGE)["reading_time"] is None


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://danluu.com/", "danluu.com"),
        ("https://simonwillison.net/2024/Dec/31/llms-in-2024/", "Llms in 2024"),
        ("https://example.com/posts/my-great-post.html", "My great post"),
        ("https://example.com/a/b/2024", "example.com"),
    ],
)
def test_title_from_url(url, expected):
    assert title_from_url(url) == expected


@pytest.mark.parametrize(
    "value, ok",
    [
        ("https://example.com/a.png", True),
        ("data:image/png;base64,iVBORw0KGgo=", True),
        ("data:,", False),
        ("data:text/plain,hello", False),
        ("javascript:alert(1)", False),
        ("", False),
        (None, False),
    ],
)
def test_valid_image_ref(value, ok):
    assert valid_image_ref(value) is ok


def test_image_type_comes_from_bytes_not_the_header():
    """Plenty of favicon.ico files are really PNGs served as image/x-icon."""

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

    assert _extension_for("image/x-icon", png) == ".png"
    assert _extension_for("text/html", png) == ".png"
    assert _extension_for("image/gif", b"GIF89a" + b"\x00" * 32) == ".gif"
    assert _extension_for("application/octet-stream", b"nonsense") is None
