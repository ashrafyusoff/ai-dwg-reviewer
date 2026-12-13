"""SSO Authentication & Session Management (Google OAuth 2.0 / OIDC)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import Request
from sqlalchemy.orm import Session

from .. import config, models
from . import credentials

SESSION_COOKIE = "mdr_session"
OAUTH_STATE_COOKIE = "mdr_oauth_state"
SESSION_TTL_SECONDS = 7 * 24 * 3600
DEFAULT_REDIRECT_URI = "http://127.0.0.1:5173/api/auth/google/callback"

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


def google_oauth_config() -> dict:
    cid, cid_src = credentials.get_secret("google_oauth_client_id", ["GOOGLE_OAUTH_CLIENT_ID"])
    csec, csec_src = credentials.get_secret("google_oauth_client_secret", ["GOOGLE_OAUTH_CLIENT_SECRET"])
    boot = config.bootstrap_values()
    redirect_uri = os.getenv("GOOGLE_OAUTH_REDIRECT_URI") or boot.get("google_redirect_uri") or DEFAULT_REDIRECT_URI
    return {
        "client_id": cid,
        "client_secret": csec,
        "client_id_source": cid_src,
        "client_secret_source": csec_src,
        "redirect_uri": redirect_uri,
        "configured": bool(cid and csec),
    }


def build_google_auth_url(state: str) -> str:
    cfg = google_oauth_config()
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
        "access_type": "online",
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"


def exchange_google_code(code: str) -> dict:
    """Exchange authorization code for user profile via Google OAuth2 / OIDC."""
    cfg = google_oauth_config()
    if not cfg["configured"]:
        raise ValueError("Google OAuth Client ID and Secret are not configured.")

    with httpx.Client(timeout=20.0, transport=OAUTH_TRANSPORT) as client:
        tok_resp = client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "redirect_uri": cfg["redirect_uri"],
                "grant_type": "authorization_code",
            },
        )
        if tok_resp.status_code >= 400:
            raise ValueError(f"Google token exchange failed ({tok_resp.status_code}): {tok_resp.text[:300]}")
        tokens = tok_resp.json()
        access_token = tokens.get("access_token")
        if not access_token:
            raise ValueError("Google token response did not include access_token.")

        info_resp = client.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if info_resp.status_code >= 400:
            raise ValueError(f"Google userinfo request failed ({info_resp.status_code}).")
        info = info_resp.json()
        email = str(info.get("email") or "").strip().lower()
        if not email:
            raise ValueError("Google account did not provide an email address.")
        return {
            "sub": str(info.get("sub") or ""),
            "email": email,
            "name": str(info.get("name") or email.split("@")[0]),
            "picture": str(info.get("picture") or ""),
        }
