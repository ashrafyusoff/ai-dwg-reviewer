"""Application configuration and local storage paths.

All application data is stored locally. The data directory can be changed in
Application Settings; the change is persisted in ``app_config.json`` and takes
effect after the backend restarts (files are not moved automatically).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")
load_dotenv(PROJECT_ROOT / ".env")

BOOTSTRAP_FILE = BACKEND_DIR / "app_config.json"

SUBDIRS = [
    "drawings",
    "standards",
    "reference_drawings",
    "review_reports",
    "extracted_data",
    "logs",
    "page_cache",
]

APP_NAME = "AI Mechanical Drawing Reviewer"
APP_VERSION = "1.0.0"


def _read_bootstrap() -> dict:
    if BOOTSTRAP_FILE.exists():
        try:
            return json.loads(BOOTSTRAP_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def write_bootstrap(data: dict) -> None:
    current = _read_bootstrap()
    current.update(data)
    BOOTSTRAP_FILE.write_text(json.dumps(current, indent=2), encoding="utf-8")


def bootstrap_values() -> dict:
    return _read_bootstrap()


def _resolve_data_dir() -> Path:
    env = os.getenv("MDR_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    boot = _read_bootstrap().get("data_dir")
    if boot:
        return Path(boot).expanduser().resolve()
    return (PROJECT_ROOT / "application_data").resolve()


DATA_DIR: Path = _resolve_data_dir()


def ensure_dirs(base: Path | None = None) -> None:
    base = base or DATA_DIR
    base.mkdir(parents=True, exist_ok=True)
    for sub in SUBDIRS:
        (base / sub).mkdir(parents=True, exist_ok=True)


def data_path(*parts: str) -> Path:
    return DATA_DIR.joinpath(*parts)


def database_url() -> str:
    env = os.getenv("MDR_DATABASE_URL")
    if env:
        return env
    return f"sqlite:///{(DATA_DIR / 'reviewer.db').as_posix()}"


def report_output_dir() -> Path | None:
    """Optional additional directory where final reports are copied."""
    value = _read_bootstrap().get("report_output_dir")
    return Path(value) if value else None


def to_relative(path: Path) -> str:
    """Store file paths relative to DATA_DIR so the data folder can be moved."""
    try:
        return path.resolve().relative_to(DATA_DIR).as_posix()
    except ValueError:
        return str(path.resolve())


def from_relative(stored: str) -> Path:
    p = Path(stored)
    return p if p.is_absolute() else DATA_DIR / p
