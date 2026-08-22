"""Shared-secret auth.

Dogear is single-user, so there is no account system: knowing
BOOKMARKS_API_KEY is the only thing that distinguishes "you" from anyone
who found the address. The web UI trades that key for a signed cookie at
login; the browser extension just sends the key on every request.
"""

import hashlib
import hmac
import secrets
import time

from . import config

COOKIE_NAME = "dogear_session"


def _sign(message: str) -> str:
    return hmac.new(
        config.SESSION_SECRET.encode(), message.encode(), hashlib.sha256
    ).hexdigest()


def issue_session_token() -> str:
    expires_at = int(time.time()) + config.SESSION_MAX_AGE
    message = str(expires_at)

    return f"{message}.{_sign(message)}"


def verify_session_token(token: str | None) -> bool:
    if not token or "." not in token:
        return False

    message, _, signature = token.rpartition(".")

    if not hmac.compare_digest(_sign(message), signature):
        return False

    try:
        return int(message) >= int(time.time())
    except ValueError:
        return False


def verify_api_key(value: str | None) -> bool:
    return bool(value) and secrets.compare_digest(value, config.API_KEY)


def is_authenticated(request) -> bool:
    header = request.headers.get("authorization", "")

    if header.lower().startswith("bearer ") and verify_api_key(header[7:].strip()):
        return True

    if verify_api_key(request.headers.get("x-api-key")):
        return True

    # Lets a bookmarklet or a share-sheet shortcut save a page with a plain
    # URL, when there is no reasonable way for it to set a header instead.
    # It is weaker than the other two — the key ends up in browser history
    # and the server's access log — so it's a deliberate trade for
    # convenience, not the recommended way to authenticate.
    if verify_api_key(request.query_params.get("api_key")):
        return True

    return verify_session_token(request.cookies.get(COOKIE_NAME))
