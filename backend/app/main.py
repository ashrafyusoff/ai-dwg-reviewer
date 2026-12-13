"""FastAPI application entry point for Local AI Mechanical Drawing Reviewer."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config, database
from .routers import agents, auth, dashboard, documents, drawings, reviews, rules, settings
from .services import seed


def _setup_logging() -> None:
    config.ensure_dirs()
    log_file = config.data_path("logs", "backend.log")
    root = logging.getLogger()
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        handler = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
        root.addHandler(handler)
        root.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _setup_logging()
    config.ensure_dirs()
    database.init_db()
    db = database.SessionLocal()
    try:
        seed.seed_defaults(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=config.APP_NAME,
    version=config.APP_VERSION,
    description="Local AI-assisted Mechanical Drawing Review System for Semiconductor Equipment Engineering.",
    lifespan=lifespan,
)

# Restrict CORS to local loopback origins only (local desktop/web usage)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(drawings.router)
app.include_router(documents.router)
app.include_router(rules.router)
app.include_router(agents.router)
app.include_router(reviews.router)
app.include_router(settings.router)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "app": config.APP_NAME,
        "version": config.APP_VERSION,
        "data_dir": str(config.DATA_DIR),
    }
