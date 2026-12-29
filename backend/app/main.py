"""
ANSME API application.

``app`` (the ASGI entry point) is the FastAPI application wrapped in CORS so
that every response — including 413s and unhandled 500s — carries the CORS
headers browsers need to read the error. ``app.app`` is the FastAPI instance.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.analytics import router as analytics_router
from app.api.analyze import router as analyze_router
from app.api.health import router as health_router
from app.api.history import router as history_router
from app.api.leaderboard import router as leaderboard_router
from app.api.requirements import router as requirements_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.middleware import (
    REQUEST_ID_HEADER,
    BodySizeLimitMiddleware,
    RequestContextMiddleware,
)
from app.db.database import Base, engine

# Import models so SQLAlchemy metadata (and Alembic autogenerate) see them.
from app.models.analysis import Analysis  # noqa: F401
from app.models.evidence import Evidence  # noqa: F401
from app.models.price_history import PriceHistory  # noqa: F401
from app.models.user_preference import UserPreference  # noqa: F401

settings = get_settings()
configure_logging(settings.log_level, json_output=settings.log_json)
logger = logging.getLogger("ansme")

@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.auto_create_tables:
        # Development convenience only; production uses `alembic upgrade head`.
        logger.warning("AUTO_CREATE_TABLES is enabled; creating missing tables.")
        Base.metadata.create_all(bind=engine)
    if not settings.supabase_jwt_secret:
        logger.info(
            "SUPABASE_JWT_SECRET is not set; access tokens are verified remotely "
            "with a short-lived cache."
        )
    yield


fastapi_app = FastAPI(
    lifespan=lifespan,
    title="ANSME Decision Engine",
    version="2.0.0-foundation",
    # Interactive docs are useful locally but are attack-surface discovery
    # aids in production.
    docs_url=None if settings.environment == "production" else "/docs",
    redoc_url=None,
    openapi_url=None if settings.environment == "production" else "/openapi.json",
)

fastapi_app.include_router(health_router)
fastapi_app.include_router(analyze_router)
fastapi_app.include_router(history_router)
fastapi_app.include_router(analytics_router)
fastapi_app.include_router(leaderboard_router)
fastapi_app.include_router(requirements_router)

# Added last = runs first: assign the request ID before size checks so 413s
# are logged and correlated too.
fastapi_app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_body_bytes)
fastapi_app.add_middleware(RequestContextMiddleware)


@fastapi_app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log the failure with its request ID; never leak internals to clients."""
    request_id = getattr(request.state, "request_id", None) or "-"
    logger.error(
        "Unhandled error on %s %s",
        request.method,
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": request_id},
        headers={REQUEST_ID_HEADER: request_id},
    )


@fastapi_app.get("/")
def root() -> dict[str, str]:
    return {"message": "ANSME Backend Running"}


app = CORSMiddleware(
    app=fastapi_app,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER],
    expose_headers=[REQUEST_ID_HEADER, "Retry-After"],
    max_age=600,
)
