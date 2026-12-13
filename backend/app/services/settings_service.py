"""Application settings stored in SQLite (with safe defaults)."""
from __future__ import annotations

import copy

from sqlalchemy.orm import Session

from .. import models

DEFAULT_SETTINGS: dict = {
    "general": {
        "default_provider": "gemini",
        "theme": "light",
        "company_name": "",
        "default_reviewer": "",
        "max_reviews_per_user": 5,
        "require_login": False,
    },
    "pdf": {
        "viewer_dpi": 150,
        "viewer_hires_dpi": 300,
        "ocr_mode": "auto",  # auto | always | never
        "ocr_dpi": 300,
    },
    "ai_processing": {
        "render_dpi": 200,
        "max_pages": 4,
        "tile_large_sheets": True,
        "tile_max_px": 1800,
        "send_native_pdf": False,
        "temperature": 0.1,
        "max_output_tokens": 8192,
        "timeout_s": 240,
        "max_reference_chunks": 12,
        "max_extracted_features": 400,
    },
    "retrieval": {
        "min_score": 0.08,
        "keyword_weight": 0.5,
        "semantic_weight": 0.5,
    },
}


def get_setting(db: Session, key: str) -> dict:
    row = db.get(models.Setting, key)
    base = copy.deepcopy(DEFAULT_SETTINGS.get(key, {}))
    if row and isinstance(row.value, dict):
        base.update(row.value)
    return base


def all_settings(db: Session) -> dict:
    return {k: get_setting(db, k) for k in DEFAULT_SETTINGS}


def update_setting(db: Session, key: str, value: dict) -> dict:
    if key not in DEFAULT_SETTINGS:
        raise KeyError(key)
    allowed = set(DEFAULT_SETTINGS[key].keys())
    clean = {k: v for k, v in value.items() if k in allowed}
    current = get_setting(db, key)
    current.update(clean)
    row = db.get(models.Setting, key)
    if row is None:
        db.add(models.Setting(key=key, value=current))
    else:
        row.value = current
    db.commit()
    return current
