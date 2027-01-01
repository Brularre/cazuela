import re
from app.db import client

_PHONE_RE = re.compile(r'^\+\d{7,15}$')


def get_or_create_user(raw_phone: str) -> tuple[dict, bool]:
    phone = raw_phone.replace("whatsapp:", "")
    if not _PHONE_RE.match(phone):
        raise ValueError(f"Invalid phone number: {phone}")
    result = client.table("users").select("*").eq("phone", phone).execute()
    if result.data:
        return result.data[0], False
    try:
        result = client.table("users").insert({"phone": phone}).execute()
        if not result.data:
            raise RuntimeError("Failed to create user")
        return result.data[0], True
    except Exception:
        result = client.table("users").select("*").eq("phone", phone).execute()
        if result.data:
            return result.data[0], False
        raise


def _find_user(column: str, value: str | int) -> dict | None:
    result = client.table("users").select("*").eq(column, value).execute()
    return result.data[0] if result.data else None


def get_or_create_telegram_user(telegram_id: int, phone: str | None = None) -> tuple[dict, bool]:
    """Find or create the user behind a Telegram id.

    phone comes from TELEGRAM_ALLOWED_USERS, never from the sender. When an
    account with that phone exists, it is linked instead of creating a new one.
    """
    user = _find_user("telegram_id", telegram_id)
    if user:
        return user, False
    if phone and (user := _find_user("phone", phone)):
        client.table("users").update({"telegram_id": telegram_id}).eq("id", user["id"]).execute()
        return {**user, "telegram_id": telegram_id}, False
    try:
        result = client.table("users").insert({"telegram_id": telegram_id, "phone": phone}).execute()
        if not result.data:
            raise RuntimeError("Failed to create user")
        return result.data[0], True
    except Exception:
        user = _find_user("telegram_id", telegram_id)
        if user:
            return user, False
        raise
