"""URL normalisation is what stops the same page being saved twice."""

import pytest

from app.urls import domain_of, is_http_url, normalise


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("https://example.com/post", "https://example.com/post"),
        ("https://example.com/post?utm_source=news", "https://example.com/post"),
        ("https://example.com/post?a=1&utm_medium=x", "https://example.com/post?a=1"),
        ("https://example.com:443/post", "https://example.com/post"),
        ("http://example.com:80/post", "http://example.com/post"),
        ("example.com/post", "https://example.com/post"),
        ("https://example.com/post#section", "https://example.com/post"),
        ("https://example.com/app#/route", "https://example.com/app#/route"),
    ],
)
def test_cleans_urls(raw, expected):
    url, _ = normalise(raw)
    assert url == expected


@pytest.mark.parametrize(
    "left, right",
    [
        ("https://example.com/post", "https://www.example.com/post/"),
        ("https://example.com/post", "http://example.com/post?utm_source=x"),
        ("https://Example.COM/post", "https://example.com/post"),
        ("https://example.com/p?b=2&a=1", "https://example.com/p?a=1&b=2"),
    ],
)
def test_duplicates_collapse_to_one_key(left, right):
    assert normalise(left)[1] == normalise(right)[1]


def test_different_pages_keep_different_keys():
    assert normalise("https://example.com/a")[1] != normalise("https://example.com/b")[1]


@pytest.mark.parametrize(
    "raw", ["", None, "javascript:alert(1)", "ftp://example.com", "not a url at all"]
)
def test_rejects_unusable_urls(raw):
    assert normalise(raw) == (None, None)


def test_domain_strips_www():
    assert domain_of("https://www.example.com/x") == "example.com"


def test_is_http_url():
    assert is_http_url("https://example.com")
    assert not is_http_url("file:///etc/passwd")
