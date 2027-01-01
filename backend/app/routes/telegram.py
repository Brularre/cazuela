"""Telegram inbound webhook.

Public API:
- POST /telegram/webhook — receives messages and button taps.

Constraints:
- Rejects requests without the secret header set by register_webhook().
- Only private chats; group messages are ignored.
- Only ids in TELEGRAM_ALLOWED_USERS reach the database or the router.
  Anyone else gets their own id back, to pass on to whoever runs the bot.
- Always answers 200 once authenticated: Telegram redelivers on errors,
  which would save the same expense twice. Redeliveries after a timeout
  are dropped by update_id.
"""
import hmac
import warnings
from collections import deque

from fastapi import APIRouter, Body, Header, HTTPException

from app.config import settings
from app.db.users import get_or_create_telegram_user
from app.handlers.onboarding import is_onboarding, start_onboarding
from app.handlers.reminders import handle_snooze_reply
from app.login_links import create_login_link
from app.patterns import TABLERO_PATTERN
from app.router import route
from app.telegram import allowed_users, answer_callback, send_text, webhook_secret

router = APIRouter()

_seen_updates: deque[int] = deque(maxlen=500)

_PRIVATE_BOT = (
    "Este bot es privado. Para pedir acceso, envía este número a quien "
    "lo administra: {telegram_id}"
)
_ONLY_TEXT = "Por ahora solo leo mensajes de texto."
_WELCOME_BACK = "¡Hola de nuevo! Escribe *ayuda* para ver lo que puedo hacer."
_ERROR = "Tuve un problema. Por favor intenta nuevamente."
_COMMAND_ALIASES = {"start": "", "help": "ayuda"}


def _strip_command(text: str) -> str:
    if not text.startswith("/"):
        return text
    command, _, rest = text[1:].partition(" ")
    command = command.split("@")[0]
    if command in _COMMAND_ALIASES:
        return _COMMAND_ALIASES[command]
    return f"{command} {rest}".strip()


def _reply_to_text(raw: str, user: dict, is_new: bool) -> str:
    text = _strip_command(raw.strip())
    if is_new or (not text and is_onboarding(user) and user.get("name") is None):
        return start_onboarding(user)
    if not text and not is_onboarding(user):
        return _WELCOME_BACK
    if TABLERO_PATTERN.match(text) and not is_onboarding(user):
        link = create_login_link(user["id"])
        if link:
            return f"🔗 Entra a tu tablero:\n{link}\n\nSirve una vez y vence en 10 minutos."
    return route(text, user)


def _handle_message(message: dict, telegram_id: int, phone: str | None) -> str:
    if "text" not in message:
        return _ONLY_TEXT
    user, is_new = get_or_create_telegram_user(telegram_id, phone)
    return _reply_to_text(message["text"], user, is_new)


def _handle_button(callback: dict, telegram_id: int, phone: str | None) -> str | None:
    answer_callback(callback["id"])
    user, _ = get_or_create_telegram_user(telegram_id, phone)
    return handle_snooze_reply(callback.get("data", ""), user)


@router.post("/telegram/webhook")
def telegram_webhook(
    update: dict = Body(...),
    x_telegram_bot_api_secret_token: str = Header(default=""),
):
    if not settings.telegram_bot_token or not hmac.compare_digest(
        x_telegram_bot_api_secret_token.encode(), webhook_secret().encode()
    ):
        raise HTTPException(status_code=403)

    update_id = update.get("update_id")
    if update_id in _seen_updates:
        return {"ok": True}
    _seen_updates.append(update_id)

    callback = update.get("callback_query")
    message = update.get("message")
    event = callback or message
    if not event or "from" not in event:
        return {"ok": True}
    if message and message.get("chat", {}).get("type") != "private":
        return {"ok": True}

    telegram_id = event["from"]["id"]
    allowed = allowed_users()
    if telegram_id not in allowed:
        if message:
            send_text(telegram_id, _PRIVATE_BOT.format(telegram_id=telegram_id))
        return {"ok": True}

    try:
        handler = _handle_button if callback else _handle_message
        text = handler(event, telegram_id, allowed[telegram_id])
    except Exception as exc:
        warnings.warn(f"Telegram webhook error: {type(exc).__name__}")
        text = _ERROR
    if text:
        send_text(telegram_id, text)
    return {"ok": True}
