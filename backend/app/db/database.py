"""
Database configuration.

Provides the SQLAlchemy 2.0 engine, session factory, declarative base and the
FastAPI ``get_db`` dependency. The connection string is read from the
``DATABASE_URL`` environment variable, for example::

    DATABASE_URL=postgresql://user:password@localhost:5432/ansme

Concurrency model: the ORM is synchronous (psycopg2). Every route that uses
a session is a plain ``def`` route, or offloads database work with
``run_in_threadpool``, so blocking I/O never runs on the event loop. One
session is used by one thread at a time.

Schema changes are managed by Alembic (see ``backend/MIGRATIONS.md``).
"""

from __future__ import annotations

import os
from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from dotenv import load_dotenv

from app.core.config import get_settings

load_dotenv()

__all__ = ["Base", "SessionLocal", "check_database", "engine", "get_db"]

DATABASE_URL_ENV_VAR = "DATABASE_URL"


class Base(DeclarativeBase):
    """Declarative base class that all ORM models inherit from."""


def _get_database_url() -> str:
    """
    Read and normalize the database URL from the environment.

    Raises:
        RuntimeError: If ``DATABASE_URL`` is missing or empty.
    """
    url = os.getenv(DATABASE_URL_ENV_VAR, "").strip()
    if not url:
        raise RuntimeError(
            f"The {DATABASE_URL_ENV_VAR} environment variable is not set."
        )

    # PostgreSQL URLs must explicitly use the installed psycopg2 dialect.
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg2://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


def _create_engine(database_url: str) -> Engine:
    """Create the SQLAlchemy engine with settings suited to the backend."""
    connect_args: dict[str, Any] = {}
    options: dict[str, Any] = {}
    if make_url(database_url).get_backend_name() == "sqlite":
        # FastAPI may use a session from a different thread than the one
        # that created the connection.
        connect_args["check_same_thread"] = False
    else:
        settings = get_settings()
        options.update(
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_recycle=settings.db_pool_recycle_seconds,
            pool_timeout=10,
        )
        connect_args["connect_timeout"] = 10

    return create_engine(
        database_url,
        pool_pre_ping=True,  # drop stale connections instead of failing requests
        connect_args=connect_args,
        **options,
    )


DATABASE_URL: str = _get_database_url()

engine: Engine = _create_engine(DATABASE_URL)

SessionLocal: sessionmaker[Session] = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that yields a database session per request.

    The session is always closed when the request finishes, even if the
    request handler raises. Usage::

        @router.get("/items")
        def list_items(db: Session = Depends(get_db)): ...
    """
    db = SessionLocal()
    try:
        yield db
    except Exception:
        # Never leave a half-finished transaction on a pooled connection.
        db.rollback()
        raise
    finally:
        db.close()


def check_database() -> bool:
    """Return whether the database answers a trivial query (readiness)."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - readiness must not raise
        return False

   