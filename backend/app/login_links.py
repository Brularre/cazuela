"""One-time dashboard login links, sent over Telegram.

Public API:
- create_login_link(user_id) -> str | None
    Returns a URL valid for 10 minutes, or None if DASHBOARD_URL is not
    set. Replaces any earlier link of the same user.

- consume_login_token(token) -> str | None
    Returns the user_id and burns the token, or None if it is unknown,
    used or expired.

Constraints:
- Only the sha256 of the token is stored.
- The token travels in the URL fragment, so it never reaches server logs.
- Consuming deletes the row in one statement, so two concurrent requests
  cannot both succeed.

Tables touched: login_links.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.db import client

_TTL = timedelta(minutes=10)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_login_link(user_id: str) -> str | None:
    if not settings.dashboard_url:
        return None
    token = secrets.token_hex(32)
    client.table("login_links").delete().eq("user_id", user_id).execute()
    client.table("login_links").insert({
        "user_id": user_id,
        "token_hash": _hash(token),
        "expires_at": (datetime.now(timezone.utc) + _TTL).isoformat(),
    }).execute()
    return f"{settings.dashboard_url.rstrip('/')}/login#acceso={token}"


def consume_login_token(token: str) -> str | None:
    result = (
        client.table("login_links")
        .delete()
        .eq("token_hash", _hash(token))
        .gt("expires_at", datetime.now(timezone.utc).isoformat())
        .execute()
    )
    return result.data[0]["user_id"] if result.data else None
