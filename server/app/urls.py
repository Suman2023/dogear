"""URL cleaning and normalisation.

Two values come out of :func:`normalise`:

``url``      the tidied URL we store and open — tracking junk removed, but
             otherwise faithful to what the user saved.
``url_key``  an aggressively normalised key used only for duplicate
             detection, so ``https://WWW.Example.com/post/`` and
             ``http://example.com/post?utm_source=x`` collapse together.
"""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.\-]*):")

# Hostnames we are willing to treat as real: letters, digits, dots, dashes.
HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9\-._]*[a-z0-9])?$")

# Parameters that only ever identify the referrer/campaign, never content.
TRACKING_PARAMS = {
    "_hsenc",
    "_hsmi",
    "_openstat",
    "dclid",
    "fbclid",
    "gbraid",
    "gclid",
    "hsctatracking",
    "icid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "mkt_tok",
    "msclkid",
    "oly_anon_id",
    "oly_enc_id",
    "ref_src",
    "ref_url",
    "s_kwcid",
    "scid",
    "si",
    "spm",
    "trk",
    "trkcampaign",
    "twclid",
    "vero_conv",
    "vero_id",
    "wbraid",
    "wickedid",
    "yclid",
}

TRACKING_PREFIXES = ("utm_", "pk_", "piwik_", "matomo_", "hsa_", "at_")

DEFAULT_PORTS = {"http": "80", "https": "443"}


def _is_tracking(name):
    lowered = name.lower()

    if lowered in TRACKING_PARAMS:
        return True

    return lowered.startswith(TRACKING_PREFIXES)


def _clean_query(query, sort=False):
    if not query:
        return ""

    pairs = [
        (name, value)
        for name, value in parse_qsl(query, keep_blank_values=True)
        if not _is_tracking(name)
    ]

    if sort:
        pairs.sort()

    return urlencode(pairs, doseq=True)


def is_http_url(value):
    """True when ``value`` is a syntactically usable http(s) URL."""

    if not value or not isinstance(value, str):
        return False

    try:
        parts = urlsplit(value.strip())
        return parts.scheme.lower() in {"http", "https"} and bool(parts.hostname)
    except ValueError:
        return False


def normalise(raw):
    """Return ``(url, url_key)`` or ``(None, None)`` when unusable."""

    if not raw or not isinstance(raw, str):
        return None, None

    candidate = raw.strip()

    if not candidate:
        return None, None

    scheme_match = SCHEME_RE.match(candidate)

    if scheme_match:
        # Anything already carrying a scheme has to be one we can open.
        if scheme_match.group(1).lower() not in {"http", "https"}:
            return None, None
    elif candidate.startswith("//"):
        candidate = f"https:{candidate}"
    else:
        # Be forgiving about pasted URLs that omit the scheme.
        candidate = f"https://{candidate}"

    try:
        parts = urlsplit(candidate)
        host = parts.hostname
        port = parts.port
    except ValueError:
        # Malformed authority, e.g. a port that is not a number.
        return None, None

    scheme = parts.scheme.lower()

    if scheme not in {"http", "https"} or not host:
        return None, None

    host = host.lower()
    ipv6 = ":" in host

    if not ipv6:
        # Reject free text that only looks like a URL once a scheme is
        # bolted on, such as "not a url at all".
        if not HOST_RE.match(host):
            return None, None

        if "." not in host and host != "localhost":
            return None, None

    netloc = f"[{host}]" if ipv6 else host

    if port and str(port) != DEFAULT_PORTS.get(scheme):
        netloc = f"{netloc}:{port}"

    path = parts.path or "/"

    # Fragments are dropped, except for hash-routed single page apps where
    # the fragment *is* the address.
    fragment = parts.fragment if parts.fragment.startswith(("!", "/")) else ""

    url = urlunsplit(
        (scheme, netloc, path, _clean_query(parts.query), fragment)
    )

    key_host = f"[{host}]" if ipv6 else host

    if key_host.startswith("www."):
        key_host = key_host[4:]

    key_path = path.rstrip("/") or "/"

    url_key = urlunsplit(
        (
            "http",
            key_host,
            key_path,
            _clean_query(parts.query, sort=True),
            fragment,
        )
    )

    return url, url_key.lower()


def domain_of(url):
    """Registrable-ish host for grouping, with ``www.`` stripped."""

    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""

    return host[4:] if host.startswith("www.") else host


def valid_image_ref(value):
    """True for an http(s) URL or a data: URL that actually holds an image.

    Pages commonly declare ``<link rel="icon" href="data:,">`` purely to
    stop the browser requesting a favicon; storing that is worse than
    storing nothing.
    """

    if not value or not isinstance(value, str):
        return False

    if value.startswith("data:"):
        head, separator, payload = value.partition(",")

        return bool(separator and payload.strip()) and head.startswith("data:image/")

    return is_http_url(value)


FILE_SUFFIX_RE = re.compile(r"\.(html?|php|aspx?|jsp|md|txt)$", re.IGNORECASE)


def title_from_url(url):
    """A readable stand-in for pages that ship no title at all.

    Minimal sites really do omit ``<title>``; showing the bare URL as a
    headline looks broken, while "Llms in 2024" or "danluu.com" does not.
    """

    try:
        parts = urlsplit(url)
    except ValueError:
        return url

    segments = [segment for segment in parts.path.split("/") if segment]

    if segments:
        from urllib.parse import unquote

        last = FILE_SUFFIX_RE.sub("", unquote(segments[-1]))
        last = re.sub(r"[-_+]+", " ", last).strip()

        if len(last) > 2 and not last.isdigit():
            return last[:1].upper() + last[1:]

    return domain_of(url) or url


def absolutise(value, base):
    """Resolve a possibly relative URL against ``base``."""

    if not value:
        return None

    value = value.strip()

    if not value or value.startswith(("javascript:", "about:")):
        return None

    if value.startswith("data:"):
        return value if valid_image_ref(value) else None

    try:
        from urllib.parse import urljoin

        resolved = urljoin(base, value)
    except ValueError:
        return None

    return resolved if is_http_url(resolved) else None
