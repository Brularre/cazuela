"""Telegram Bot API client and access list. Single place that talks to Telegram.

Public API:
- send_text(chat_id, body) -> bool
    Plain-text message. Bodies over Telegram's limit are split by line.

- send_buttons(chat_id, body, buttons) -> bool
    Message with inline buttons. buttons is list[dict] with "id" and
    "title"; the id comes back verbatim as callback_query.data and must
    fit in 64 bytes.

- answer_callback(callback_id) -> bool
    Stops the loading spinner on a tapped button.

- allowed_users() -> dict[int, str | None]
    Parses TELEGRAM_ALLOWED_USERS ("111:+56912345678,222"). Maps each
    Telegram id to the phone of the account it links to, or None. An id
    that is missing here has no access; an empty list lets nobody in.

- webhook_secret() -> str
    Derived from the bot token, so there is no extra variable to set.

- register_webhook() -> bool
    Points the bot at BACKEND_URL. Called on startup; skipped unless the
    token is set and BACKEND_URL is https.

Constraints:
- Handlers write WhatsApp markup (*bold*, _italic_). It is converted to
  HTML here, and resent as plain text if Telegram rejects the markup.
- The bot token is part of every request URL, so exceptions are logged by
  type only, never by message.
"""
import hashlib
import hmac
import html
import re
import warnings

import requests

from app.config import settings

_API_URL = "https://api.telegram.org/bot{token}/{method}"
_MAX_CHARS = 4000
_BOLD_RE = re.compile(r'(?<![\w*])\*(?=\S)([^*\n]+)(?<=\S)\*(?![\w*])')
_ITALIC_RE = re.compile(r'(?<![\w_])_(?=\S)([^_\n]+)(?<=\S)_(?![\w_])')
_ALLOWED_ENTRY_RE = re.compile(r'^(\d+)(?::(\+\d{7,15}))?$')


def allowed_users() -> dict[int, str | None]:
    allowed = {}
    for entry in settings.telegram_allowed_users.split(","):
        entry = re.sub(r'\s', '', entry)
        if not entry:
            continue
        match = _ALLOWED_ENTRY_RE.match(entry)
        if not match:
            warnings.warn("Ignoring malformed entry in TELEGRAM_ALLOWED_USERS")
            continue
        allowed[int(match.group(1))] = match.group(2)
    return allowed


def webhook_secret() -> str:
    return hmac.new(
        settings.telegram_bot_token.encode(), b"cazuela-webhook", hashlib.sha256
    ).hexdigest()


def _call(method: str, payload: dict) -> int | None:
    if not settings.telegram_bot_token:
        warnings.warn("TELEGRAM_BOT_TOKEN not set — Telegram call skipped")
        return None
    try:
        res = requests.post(
            _API_URL.format(token=settings.telegram_bot_token, method=method),
            json=payload,
            timeout=10,
        )
    except requests.RequestException as exc:
        warnings.warn(f"Telegram {method} failed: {type(exc).__name__}")
        return None
    if not res.ok:
        warnings.warn(f"Telegram {method} failed {res.status_code}: {res.text[:200]}")
    return res.status_code


def _to_html(body: str) -> str:
    escaped = html.escape(body, quote=False)
    return _ITALIC_RE.sub(r'<i>\1</i>', _BOLD_RE.sub(r'<b>\1</b>', escaped))


def _split(body: str) -> list[str]:
    chunks = []
    current = ""
    for line in body.split("\n"):
        while len(line) > _MAX_CHARS:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:_MAX_CHARS])
            line = line[_MAX_CHARS:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > _MAX_CHARS:
            chunks.append(current)
            candidate = line
        current = candidate
    if current:
        chunks.append(current)
    return chunks


def _send(chat_id: int | str, body: str, extra: dict) -> bool:
    payload = {
        "chat_id": chat_id,
        "link_preview_options": {"is_disabled": True},
        **extra,
    }
    status = _call("sendMessage", {**payload, "text": _to_html(body), "parse_mode": "HTML"})
    if status == 400:
        status = _call("sendMessage", {**payload, "text": body})
    return status == 200


def send_text(chat_id: int | str, body: str) -> bool:
    return all([_send(chat_id, chunk, {}) for chunk in _split(body)])


def send_buttons(chat_id: int | str, body: str, buttons: list[dict]) -> bool:
    keyboard = [[{"text": b["title"], "callback_data": b["id"]} for b in buttons]]
    return _send(chat_id, body[:_MAX_CHARS], {"reply_markup": {"inline_keyboard": keyboard}})


def answer_callback(callback_id: str) -> bool:
    return _call("answerCallbackQuery", {"callback_query_id": callback_id}) == 200


def register_webhook() -> bool:
    if not settings.telegram_bot_token:
        return False
    if not settings.backend_url.startswith("https://"):
        warnings.warn("BACKEND_URL is not https — Telegram webhook not registered")
        return False
    return _call("setWebhook", {
        "url": f"{settings.backend_url.rstrip('/')}/telegram/webhook",
        "secret_token": webhook_secret(),
        "allowed_updates": ["message", "callback_query"],
        "max_connections": 1,
    }) == 200
