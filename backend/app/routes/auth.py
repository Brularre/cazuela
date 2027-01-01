import re
import secrets
import jwt
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from app.config import settings
from app.db import client
from app.login_links import consume_login_token
from app.notify import recipient_for, send_text

_PHONE_RE = re.compile(r'^\+\d{7,15}$')
_MAX_CODES_PER_HOUR = 5


router = APIRouter(prefix="/auth")


class OTPRequest(BaseModel):
    phone: str


class OTPVerify(BaseModel):
    phone: str
    code: str


class LoginLink(BaseModel):
    token: str


def _session_response(user_id: str) -> JSONResponse:
    payload = {
        "user_id": user_id,
        "exp": datetime.now(timezone.utc) + timedelta(days=30),
    }
    response = JSONResponse({"ok": True})
    response.set_cookie(
        key="session",
        value=jwt.encode(payload, settings.session_secret, algorithm="HS256"),
        httponly=True,
        samesite="strict",
        secure=settings.cookie_secure,
        max_age=60 * 60 * 24 * 30,
    )
    return response


@router.post("/request-otp")
def request_otp(body: OTPRequest):
    phone = body.phone

    if not _PHONE_RE.match(phone):
        return {"ok": True}

    result = client.table("users").select("*").eq("phone", phone).execute()
    if not result.data:
        return {"ok": True}

    now = datetime.now(timezone.utc)
    sixty_ago = (now - timedelta(seconds=60)).isoformat()
    recent = (
        client.table("otp_codes")
        .select("id")
        .eq("phone", phone)
        .eq("used", False)
        .gt("created_at", sixty_ago)
        .execute()
    )
    if recent.data:
        return {"ok": True}

    last_hour = (
        client.table("otp_codes")
        .select("id")
        .eq("phone", phone)
        .gt("created_at", (now - timedelta(hours=1)).isoformat())
        .execute()
    )
    if len(last_hour.data or []) >= _MAX_CODES_PER_HOUR:
        return {"ok": True}

    code = str(secrets.randbelow(900000) + 100000)
    expires_at = (now + timedelta(minutes=10)).isoformat()

    try:
        client.table("otp_codes").update({"used": True}).eq("phone", phone).eq("used", False).execute()
        client.table("otp_codes").insert({
            "phone": phone,
            "code": code,
            "expires_at": expires_at,
        }).execute()
    except Exception:
        return {"ok": True}

    send_text(recipient_for(result.data[0]), f"Tu código de acceso a Cazuela: {code}")

    return {"ok": True}


@router.post("/verify-otp")
def verify_otp(body: OTPVerify):
    phone = body.phone
    code = body.code

    if not _PHONE_RE.match(phone):
        raise HTTPException(status_code=401)

    result = (
        client.table("otp_codes")
        .select("id, code, attempts")
        .eq("phone", phone)
        .eq("used", False)
        .gt("expires_at", datetime.now(timezone.utc).isoformat())
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )

    if not result.data:
        raise HTTPException(status_code=401)

    row = result.data[0]

    if row["attempts"] >= 5:
        raise HTTPException(status_code=429, detail="Demasiados intentos fallidos. Solicita un nuevo código.")

    if row["code"] != code:
        client.table("otp_codes").update({"attempts": row["attempts"] + 1}).eq("id", row["id"]).execute()
        raise HTTPException(status_code=401)

    client.table("otp_codes").update({"used": True}).eq("id", row["id"]).execute()

    user_result = client.table("users").select("id").eq("phone", phone).execute()
    if not user_result.data:
        raise HTTPException(status_code=401)
    return _session_response(user_result.data[0]["id"])


@router.post("/login-link")
def login_link(body: LoginLink):
    user_id = consume_login_token(body.token)
    if not user_id:
        raise HTTPException(status_code=401)
    return _session_response(user_id)
