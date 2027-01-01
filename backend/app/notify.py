"""Outbound sender. Single place that talks to Meta; Telegram goes through
app/telegram.py.

Public API:
- recipient_for(user) -> str | None
    Address for the functions below: "telegram:<id>" when the user has
    linked Telegram, otherwise their phone. None if they have neither.

- is_telegram(recipient) -> bool

- send_text(recipient, body) -> bool
    Plain-text message. Delivers inside the 24-hour customer-service window.

- send_interactive(recipient, body, buttons) -> bool
    Free-form interactive button message (max 3 buttons, each title ≤ 20
    chars). buttons is list[str | dict]. A plain str uses an auto-generated
    id (btn_0, btn_1, …). A dict must have keys "id" and "title" and uses
    the provided id verbatim. Only delivers inside an already-open window.

The 24-hour window only applies to WhatsApp recipients.

Known limitation: on WhatsApp, both functions fail silently (warn + return False) when
the 24-hour window is closed. The daily digest accepts this — the user
resumes the chain by messaging Cazuela.
"""
import warnings

import requests

from app import telegram
from app.config import settings

_META_URL = "https://graph.facebook.com/v19.0/{phone_number_id}/messages"
_TELEGRAM_PREFIX = "telegram:"


def recipient_for(user: dict) -> str | None:
    if user.get("telegram_id"):
        return f"{_TELEGRAM_PREFIX}{user['telegram_id']}"
    return user.get("phone")


def is_telegram(recipient: str) -> bool:
    return recipient.startswith(_TELEGRAM_PREFIX)


def _button(i: int, btn: str | dict) -> dict:
    return btn if isinstance(btn, dict) else {"id": f"btn_{i}", "title": btn}


def _meta_headers() -> dict:
    return {"Authorization": f"Bearer {settings.meta_access_token}"}


def send_text(recipient: str, body: str) -> bool:
    if is_telegram(recipient):
        return telegram.send_text(recipient.removeprefix(_TELEGRAM_PREFIX), body)
    if not (settings.meta_access_token and settings.meta_phone_number_id):
        warnings.warn("Meta credentials not set — message not sent")
        return False
    res = requests.post(
        _META_URL.format(phone_number_id=settings.meta_phone_number_id),
        headers=_meta_headers(),
        json={
            "messaging_product": "whatsapp",
            "to": recipient.lstrip("+"),
            "type": "text",
            "text": {"body": body},
        },
        timeout=10,
    )
    if not res.ok:
        warnings.warn(f"WhatsApp send failed {res.status_code}: {res.text[:200]}")
    return res.ok


def send_interactive(recipient: str, body: str, buttons: list[str | dict]) -> bool:
    entries = [_button(i, btn) for i, btn in enumerate(buttons)]
    if is_telegram(recipient):
        return telegram.send_buttons(recipient.removeprefix(_TELEGRAM_PREFIX), body, entries)
    if not (settings.meta_access_token and settings.meta_phone_number_id):
        warnings.warn("Meta credentials not set — message not sent")
        return False

    res = requests.post(
        _META_URL.format(phone_number_id=settings.meta_phone_number_id),
        headers=_meta_headers(),
        json={
            "messaging_product": "whatsapp",
            "to": recipient.lstrip("+"),
            "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": body},
                "action": {
                    "buttons": [
                        {"type": "reply", "reply": {"id": b["id"], "title": b["title"]}}
                        for b in entries
                    ]
                },
            },
        },
        timeout=10,
    )
    if not res.ok:
        warnings.warn(
            f"WhatsApp interactive send failed {res.status_code}: {res.text[:200]}"
        )
    return res.ok
