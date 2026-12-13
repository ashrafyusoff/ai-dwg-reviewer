"""Application Settings, storage overview, and fictional sample dataset installer."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config, database, models
from ..services import seed, settings_service

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _folder_stats(path: Path) -> dict:
    if not path.exists():
        return {"path": str(path), "exists": False, "file_count": 0, "size_bytes": 0}
    files = [f for f in path.rglob("*") if f.is_file()]
    return {
        "path": str(path),
        "exists": True,
        "file_count": len(files),
        "size_bytes": sum(f.stat().st_size for f in files),
    }


@router.get("")
def get_settings(db: Session = Depends(database.get_db)) -> dict:
    boot = config.bootstrap_values()
    return {
        "app_name": config.APP_NAME,
        "app_version": config.APP_VERSION,
        "settings": settings_service.all_settings(db),
        "storage": {
            "data_dir": str(config.DATA_DIR),
            "configured_data_dir": boot.get("data_dir", str(config.DATA_DIR)),
            "report_output_dir": boot.get("report_output_dir", ""),
            "database_file": str(config.DATA_DIR / "reviewer.db"),
            "folders": {sub: _folder_stats(config.DATA_DIR / sub) for sub in config.SUBDIRS},
        },
    }


class SettingsPatch(BaseModel):
    section: str
    values: dict[str, Any]


@router.patch("")
def patch_settings(payload: SettingsPatch, db: Session = Depends(database.get_db)) -> dict:
    if payload.section == "storage":
        updates = {}
        if "data_dir" in payload.values and payload.values["data_dir"]:
            updates["data_dir"] = str(Path(payload.values["data_dir"]).expanduser())
        if "report_output_dir" in payload.values:
            val = str(payload.values["report_output_dir"] or "").strip()
            updates["report_output_dir"] = str(Path(val).expanduser()) if val else ""
        config.write_bootstrap(updates)
        return get_settings(db)
    try:
        settings_service.update_setting(db, payload.section, payload.values)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"Unknown settings section '{payload.section}'.") from exc
    return get_settings(db)


@router.post("/install-sample-dataset")
def install_sample_dataset(db: Session = Depends(database.get_db)) -> dict:
    """Install fictional sample standard, reference drawing, lesson learned, and sample supplier PDF."""
    return seed.install_fictional_sample_dataset(db)


@router.get("/audit-logs")
def list_audit_logs(limit: int = 50, db: Session = Depends(database.get_db)) -> list[dict]:
    rows = db.query(models.AuditLog).order_by(models.AuditLog.created_at.desc()).limit(min(limit, 200)).all()
    return [
        {
            "id": r.id,
            "entity": r.entity,
            "entity_id": r.entity_id,
            "action": r.action,
            "detail": r.detail or {},
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
