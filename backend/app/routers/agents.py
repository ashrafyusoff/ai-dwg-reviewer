"""AI Agent Settings router (Gemini, DeepSeek, Azure AI).

API keys are never sent back to the browser — only masked hints and key sources.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import database, models
from ..services import credentials, settings_service
from ..services.ai import registry
from ..services.ai.base import ProviderError

router = APIRouter(prefix="/api/agents", tags=["agents"])


def _serialize_agent(db: Session, row: models.AgentConfig) -> dict:
    key, source = credentials.get_api_key(row.provider)
    info = registry.PROVIDER_INFO.get(row.provider, {})
    general = settings_service.get_setting(db, "general")
    try:
        provider = registry.build_provider(db, row.provider)
        caps = provider.info()["capabilities"]
    except Exception:
        caps = {}
    return {
        "provider": row.provider,
        "display_name": info.get("display_name", row.provider),
        "vendor": info.get("vendor", ""),
        "tier_badge": info.get("tier_badge", ""),
        "free_tier_status": info.get("free_tier_status", ""),
        "usage_remark": info.get("usage_remark", ""),
        "description": info.get("description", ""),
        "key_url": info.get("key_url", ""),
        "suggested_models": info.get("suggested_models", []),
        "fields": info.get("fields", []),
        "enabled": row.enabled,
        "is_default": general.get("default_provider") == row.provider,
        "model": row.model,
        "endpoint": row.endpoint,
        "api_version": row.api_version,
        "api_style": row.api_style,
        "supports_vision": row.supports_vision if row.provider != "gemini" else True,
        "has_api_key": bool(key),
        "api_key_masked": credentials.mask(key),
        "api_key_source": source,
        "capabilities": caps,
        "last_status": row.last_status,
        "last_error": row.last_error,
        "last_tested_at": row.last_tested_at.isoformat() if row.last_tested_at else None,
    }


@router.get("")
def list_agents(db: Session = Depends(database.get_db)) -> list[dict]:
    registry.ensure_agent_rows(db)
    order = ["gemini", "deepseek", "azure"]
    rows = {r.provider: r for r in db.query(models.AgentConfig).all()}
    return [_serialize_agent(db, rows[p]) for p in order if p in rows]


class AgentUpdate(BaseModel):
    enabled: bool | None = None
    model: str | None = None
    endpoint: str | None = None
    api_version: str | None = None
    api_style: str | None = None
    supports_vision: bool | None = None
    api_key: str | None = None  # only saved when non-empty string provided
    clear_api_key: bool = False


@router.put("/{provider_name}")
def update_agent(provider_name: str, payload: AgentUpdate, db: Session = Depends(database.get_db)) -> dict:
    if provider_name not in registry.PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unknown provider '{provider_name}'.")
    registry.ensure_agent_rows(db)
    row = db.get(models.AgentConfig, provider_name)
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.model is not None:
        row.model = payload.model.strip()
    if payload.endpoint is not None:
        row.endpoint = payload.endpoint.strip()
    if payload.api_version is not None:
        row.api_version = payload.api_version.strip()
    if payload.api_style is not None:
        row.api_style = payload.api_style.strip()
    if payload.supports_vision is not None and provider_name != "gemini":
        row.supports_vision = payload.supports_vision

    if payload.clear_api_key:
        credentials.delete_api_key(provider_name)
        row.last_status = "untested"
        row.last_error = ""
    elif payload.api_key and payload.api_key.strip():
        credentials.set_api_key(provider_name, payload.api_key.strip())
        row.last_status = "untested"
        row.last_error = ""

    db.commit()
    db.refresh(row)
    return _serialize_agent(db, row)


@router.post("/{provider_name}/default")
def set_default_agent(provider_name: str, db: Session = Depends(database.get_db)) -> dict:
    if provider_name not in registry.PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unknown provider '{provider_name}'.")
    settings_service.update_setting(db, "general", {"default_provider": provider_name})
    return {"default_provider": provider_name}


@router.post("/{provider_name}/test")
def test_agent_connection(provider_name: str, db: Session = Depends(database.get_db)) -> dict:
    if provider_name not in registry.PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unknown provider '{provider_name}'.")
    registry.ensure_agent_rows(db)
    row = db.get(models.AgentConfig, provider_name)
    now = datetime.now(timezone.utc)
    try:
        adapter = registry.build_provider(db, provider_name)
        res = adapter.test_connection()
        row.last_status = "connected" if res.get("ok") else "error"
        row.last_error = "" if res.get("ok") else str(res.get("message") or "")
        row.last_tested_at = now
        db.commit()
        return {**res, "agent": _serialize_agent(db, row)}
    except ProviderError as exc:
        row.last_status = "error"
        row.last_error = exc.message
        row.last_tested_at = now
        db.commit()
        return {"ok": False, "kind": exc.kind, "message": exc.message, "models": [], "agent": _serialize_agent(db, row)}


@router.get("/{provider_name}/models")
def list_agent_models(provider_name: str, db: Session = Depends(database.get_db)) -> dict:
    if provider_name not in registry.PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unknown provider '{provider_name}'.")
    try:
        adapter = registry.build_provider(db, provider_name)
        return {"models": adapter.list_models()}
    except ProviderError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc
