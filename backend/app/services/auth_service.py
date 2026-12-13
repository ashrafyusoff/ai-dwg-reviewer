"""Authentication & Session Management (Local Profile + Google Identity Services ID-token)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time

import httpx
from fastapi import Request
from sqlalchemy.orm import Session

from .. import config, models
from . import credentials

SESSION_COOKIE = "mdr_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600

# Injectable transport for unit/integration tests
OAUTH_TRANSPORT: httpx.BaseTransport | None = None


def _session_secret() -> bytes:
    env = os.getenv("MDR_SESSION_SECRET")
    if env:
        return env.encode("utf-8")
    boot = config.bootstrap_values()
    sec = boot.get("session_secret")
    if not sec:
        sec = secrets.token_hex(32)
        config.write_bootstrap({"session_secret": sec})
    return sec.encode("utf-8")


def _b64_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64_decode(txt: str) -> bytes:
    pad = "=" * (-len(txt) % 4)
    return base64.urlsafe_b64decode(txt + pad)


def create_session_token(user_id: int, email: str, ttl: int = SESSION_TTL_SECONDS) -> str:
    payload = json.dumps({"uid": user_id, "email": email, "exp": int(time.time()) + ttl}, separators=(",", ":")).encode("utf-8")
    body = _b64_encode(payload)
    sig = hmac.new(_session_secret(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64_encode(sig)}"


def verify_session_token(token: str | None) -> dict | None:
    if not token or "." not in token:
        return None
    try:
        body, sig_b64 = token.split(".", 1)
        expected = hmac.new(_session_secret(), body.encode("ascii"), hashlib.sha256).digest()
        actual = _b64_decode(sig_b64)
        if not hmac.compare_digest(expected, actual):
            return None
        data = json.loads(_b64_decode(body).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return data
    except Exception:
        return None


def get_current_user(request: Request, db: Session) -> models.User | None:
    token = request.cookies.get(SESSION_COOKIE)
    data = verify_session_token(token)
    if not data:
        return None
    uid = data.get("uid")
    if not uid:
        return None
    return db.get(models.User, int(uid))


def get_current_owner_id(request: Request, db: Session) -> str:
    user = get_current_user(request, db)
    return user.email if user else "local-user"


def google_client_id() -> str:
    cid, _src = credentials.get_secret("google_oauth_client_id", ["GOOGLE_OAUTH_CLIENT_ID"])
    return cid.strip()


def verify_google_id_token(id_token: str) -> dict:
    """Verify a Google Identity Services JWT credential via Google tokeninfo."""
    cid = google_client_id()
    if not cid:
        raise ValueError("Google Client ID is not configured.")
    if not id_token or not id_token.strip():
        raise ValueError("Missing Google credential token.")

    with httpx.Client(timeout=15.0, transport=OAUTH_TRANSPORT) as client:
        resp = client.get(
            "https://oauth2.googleapis.com/tokeninfo",
            params={"id_token": id_token.strip()},
        )
        if resp.status_code >= 400:
            raise ValueError(f"Google token verification failed ({resp.status_code}).")
        info = resp.json()

    aud = str(info.get("aud") or "")
    if aud != cid:
        raise ValueError("Google token audience does not match configured Client ID.")
    email = str(info.get("email") or "").strip().lower()
    if not email:
        raise ValueError("Google account did not include an email address.")
    return {
        "sub": str(info.get("sub") or ""),
        "email": email,
        "name": str(info.get("name") or email.split("@")[0]),
        "picture": str(info.get("picture") or ""),
    }
