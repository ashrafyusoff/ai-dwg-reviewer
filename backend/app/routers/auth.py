"""Authentication & Google SSO router."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config, database, models
from ..services import auth_service, credentials, settings_service

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_dict(u: models.User | None) -> dict | None:
    if not u:
        return None
    return {
        "id": u.id,
        "email": u.email,
        "name": u.name,
        "picture": u.picture,
        "provider": u.provider,
        "role": u.role,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
    }


@router.get("/me")
def get_me(request: Request, db: Session = Depends(database.get_db)) -> dict:
    user = auth_service.get_current_user(request, db)
    cfg = auth_service.google_oauth_config()
    general = settings_service.get_setting(db, "general")
    return {
        "authenticated": user is not None,
        "user": _user_dict(user),
        "google_configured": cfg["configured"],
        "google_client_id_masked": credentials.mask(cfg["client_id"]),
        "has_client_secret": bool(cfg["client_secret"]),
        "redirect_uri": cfg["redirect_uri"],
        "require_login": bool(general.get("require_login", False)),
    }


class GoogleConfigUpdate(BaseModel):
    client_id: str | None = None
    client_secret: str | None = None
    redirect_uri: str | None = None
    require_login: bool | None = None
    clear_credentials: bool = False


@router.put("/google/config")
def update_google_config(
    payload: GoogleConfigUpdate,
    request: Request,
    db: Session = Depends(database.get_db),
) -> dict:
    if payload.clear_credentials:
        credentials.delete_secret("google_oauth_client_id")
        credentials.delete_secret("google_oauth_client_secret")
    else:
        if payload.client_id and payload.client_id.strip():
            credentials.set_secret("google_oauth_client_id", payload.client_id.strip())
        if payload.client_secret and payload.client_secret.strip():
            credentials.set_secret("google_oauth_client_secret", payload.client_secret.strip())
    if payload.redirect_uri is not None:
        uri = payload.redirect_uri.strip()
        config.write_bootstrap({"google_redirect_uri": uri or auth_service.DEFAULT_REDIRECT_URI})
    if payload.require_login is not None:
        settings_service.update_setting(db, "general", {"require_login": bool(payload.require_login)})
    return get_me(request, db)


@router.get("/google/login")
def google_login() -> RedirectResponse:
    cfg = auth_service.google_oauth_config()
    if not cfg["configured"]:
        return RedirectResponse(url="/login?error=google_not_configured", status_code=302)
    state = secrets.token_urlsafe(24)
    url = auth_service.build_google_auth_url(state)
    resp = RedirectResponse(url=url, status_code=302)
    resp.set_cookie(
        key=auth_service.OAUTH_STATE_COOKIE,
        value=state,
        max_age=600,
        httponly=True,
        samesite="lax",
    )
    return resp


@router.get("/google/callback")
def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(database.get_db),
) -> RedirectResponse:
    if error:
        return RedirectResponse(url=f"/login?{urlencode({'error': error})}", status_code=302)
    expected_state = request.cookies.get(auth_service.OAUTH_STATE_COOKIE)
    if not state or not expected_state or not secrets.compare_digest(state, expected_state):
        return RedirectResponse(url="/login?error=invalid_oauth_state", status_code=302)
    if not code:
        return RedirectResponse(url="/login?error=missing_code", status_code=302)

    try:
        profile = auth_service.exchange_google_code(code)
    except Exception as exc:
        return RedirectResponse(url=f"/login?{urlencode({'error': str(exc)[:200]})}", status_code=302)

    now = datetime.now(timezone.utc)
    user = db.query(models.User).filter(models.User.email == profile["email"]).first()
    if user is None:
        user = models.User(
            email=profile["email"],
            name=profile["name"],
            picture=profile["picture"],
            provider="google",
            provider_sub=profile["sub"],
            role="engineer",
            created_at=now,
            last_login_at=now,
        )
        db.add(user)
    else:
        user.name = profile["name"] or user.name
        user.picture = profile["picture"] or user.picture
        user.provider_sub = profile["sub"] or user.provider_sub
        user.last_login_at = now
    db.flush()

    db.add(
        models.AuditLog(
            entity="user",
            entity_id=user.id,
            action="sso_login",
            detail={"provider": "google", "email": user.email},
        )
    )
    db.commit()
    db.refresh(user)

    token = auth_service.create_session_token(user.id, user.email)
    resp = RedirectResponse(url="/", status_code=302)
    resp.delete_cookie(auth_service.OAUTH_STATE_COOKIE)
    resp.set_cookie(
        key=auth_service.SESSION_COOKIE,
        value=token,
        max_age=auth_service.SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
    )
    return resp


@router.post("/logout")
def logout() -> JSONResponse:
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth_service.SESSION_COOKIE)
    return resp
