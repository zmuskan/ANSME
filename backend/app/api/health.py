"""Health endpoints: liveness (process up) and readiness (database reachable)."""

from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app.db.database import check_database

router = APIRouter(tags=["Health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness: the process is serving requests. No dependencies checked."""
    return {"status": "healthy"}


@router.get("/health/ready")
async def readiness() -> JSONResponse:
    """Readiness: the database answers. Error details are never exposed."""
    database_ok = await run_in_threadpool(check_database)
    return JSONResponse(
        status_code=200 if database_ok else 503,
        content={
            "status": "ready" if database_ok else "unavailable",
            "checks": {"database": "ok" if database_ok else "unavailable"},
        },
    )
