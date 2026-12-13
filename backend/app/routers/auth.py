"""Authentication router: Local Profile Sign-In & Google Sign-In (GIS ID-token)."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import database, models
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


def _upsert_and_issue_cookie(
    db: Session,
    *,
    email: str,
    name: str,
    picture: str,
    provider: str,
    provider_sub: str,
    action: str,
    google_cid: str,
    require_login: bool,
) -> JSONResponse:
    now = datetime.now(timezone.utc)
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        user = models.User(
            email=email,
            name=name,
            picture=picture,
            provider=provider,
            provider_sub=provider_sub,
            role="engineer",
            created_at=now,
            last_login_at=now,
        )
        db.add(user)
    else:
        user.name = name or user.name
        if picture:
            user.picture = picture
        user.provider = provider
        if provider_sub:
            user.provider_sub = provider_sub
        user.last_login_at = now
    db.flush()

    db.add(
        models.AuditLog(
            entity="user",
            entity_id=user.id,
            action=action,
            detail={"provider": provider, "email": user.email},
        )
    )
    db.commit()
    db.refresh(user)

    token = auth_service.create_session_token(user.id, user.email)
    resp = JSONResponse(
        {
            "authenticated": True,
            "user": _user_dict(user),
            "google_client_id": google_cid,
            "google_configured": bool(google_cid),
            "require_login": require_login,
        }
    )
    resp.set_cookie(
        key=auth_service.SESSION_COOKIE,
        value=token,
        max_age=auth_service.SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
    )
    return resp


@router.get("/me")
def get_me(request: Request, db: Session = Depends(database.get_db)) -> dict:
    user = auth_service.get_current_user(request, db)
    cid = auth_service.google_client_id()
    general = settings_service.get_setting(db, "general")
    return {
        "authenticated": user is not None,
        "user": _user_dict(user),
        "google_client_id": cid,
        "google_configured": bool(cid),
        "require_login": bool(general.get("require_login", False)),
    }


class LocalLoginPayload(BaseModel):
    name: str
    email: str


@router.post("/local-login")
def local_login(payload: LocalLoginPayload, db: Session = Depends(database.get_db)) -> JSONResponse:
    email = payload.email.strip().lower()
    name = payload.name.strip() or email.split("@")[0]
    if not email or "@" not in email:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    cid = auth_service.google_client_id()
    general = settings_service.get_setting(db, "general")
    return _upsert_and_issue_cookie(
        db,
        email=email,
        name=name,
        picture="",
        provider="local",
        provider_sub="",
        action="local_login",
        google_cid=cid,
        require_login=bool(general.get("require_login", False)),
    )


class GoogleTokenPayload(BaseModel):
    credential: str


@router.post("/google/token")
def google_token_login(payload: GoogleTokenPayload, db: Session = Depends(database.get_db)) -> JSONResponse:
    try:
        profile = auth_service.verify_google_id_token(payload.credential)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    cid = auth_service.google_client_id()
    general = settings_service.get_setting(db, "general")
    return _upsert_and_issue_cookie(
        db,
        email=profile["email"],
        name=profile["name"],
        picture=profile["picture"],
        provider="google",
        provider_sub=profile["sub"],
        action="google_login",
        google_cid=cid,
        require_login=bool(general.get("require_login", False)),
    )


class ProfileUpdatePayload(BaseModel):
    name: str | None = None


@router.put("/profile")
def update_profile(payload: ProfileUpdatePayload, request: Request, db: Session = Depends(database.get_db)) -> dict:
    user = auth_service.get_current_user(request, db)
    if not user:
        raise HTTPException(status_code=401, detail="Not signed in.")
    if payload.name is not None and payload.name.strip():
        user.name = payload.name.strip()
        db.commit()
    return get_me(request, db)


class GoogleConfigUpdate(BaseModel):
    client_id: str | None = None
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
    elif payload.client_id is not None:
        cid = payload.client_id.strip()
        if cid:
            credentials.set_secret("google_oauth_client_id", cid)
        else:
            credentials.delete_secret("google_oauth_client_id")
    if payload.require_login is not None:
        settings_service.update_setting(db, "general", {"require_login": bool(payload.require_login)})
    return get_me(request, db)


@router.post("/logout")
def logout() -> JSONResponse:
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth_service.SESSION_COOKIE)
    return resp
