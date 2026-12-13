"""Database setup supporting Stage 1 (SQLite) and Stage 2/3 (PostgreSQL)."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from . import config


class Base(DeclarativeBase):
    pass


def _attach_sqlite_pragmas(eng: Engine) -> None:
    @event.listens_for(eng, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - driver hook
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


def build_engine(url: str) -> Engine:
    """Create a SQLAlchemy engine for SQLite (local) or PostgreSQL (shared)."""
    if url.startswith("sqlite"):
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
        _attach_sqlite_pragmas(eng)
        return eng
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=20)


config.ensure_dirs()
engine = build_engine(config.database_url())
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate_sqlite_columns() -> None:
    """Idempotently add new columns to an existing local SQLite database."""
    if engine.dialect.name != "sqlite":
        return
    with engine.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(reviews)")).fetchall()}
        if cols:
            if "owner_id" not in cols:
                conn.execute(text("ALTER TABLE reviews ADD COLUMN owner_id VARCHAR(100) DEFAULT 'local-user'"))
            if "revision_seq" not in cols:
                conn.execute(text("ALTER TABLE reviews ADD COLUMN revision_seq INTEGER DEFAULT 1"))


def init_db() -> None:
    from . import models  # noqa: F401  (register models)

    Base.metadata.create_all(bind=engine)
    _migrate_sqlite_columns()
