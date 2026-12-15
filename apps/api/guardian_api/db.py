"""SQLite persistence bootstrap for Guardian."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase

from guardian_api.settings import Settings


class Base(DeclarativeBase):
    pass


def database_url(path: Path) -> str:
    """Build a SQLAlchemy URL for a file-backed or in-memory SQLite database."""
    if str(path) == ":memory:":
        return "sqlite+pysqlite:///:memory:"
    resolved = path.expanduser().resolve()
    return f"sqlite+pysqlite:///{resolved}"


def create_engine_for(settings: Settings) -> Engine:
    """Create the API engine, creating the database directory when needed."""
    if str(settings.db_path) != ":memory:":
        settings.db_path.expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    return create_engine(database_url(settings.db_path), future=True)


def init_db(engine: Engine) -> None:
    """Create all registered tables. Safe to call on every startup."""
    Base.metadata.create_all(engine)
