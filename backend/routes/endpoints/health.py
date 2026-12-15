"""
Health Check Endpoints
======================
GET /api/health        – liveness: the API process answers (no database access).
GET /api/health/ready  – readiness: the database answers within the timeout and the
                         schema has every table and column this build needs.
                         200 when ready, 503 otherwise. Point uptime monitors here.
"""

import time
from datetime import datetime, timezone

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from core.config import settings
from database.session import EXPECTED_MIGRATION, check_database
from schemas.health import HealthResponse

router = APIRouter()

# Record the time the process started
_START_TIME = time.time()


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service Health Check",
    description=(
        "Returns the current health status of the API service. "
        "Use this endpoint to verify the backend is running correctly."
    ),
)
async def health_check() -> HealthResponse:
    """
    Health check endpoint.

    Returns:
        HealthResponse: Service status, name, version, uptime, and timestamp.
    """
    uptime_seconds = round(time.time() - _START_TIME, 2)

    return HealthResponse(
        status="ok",
        service="AI Startup Valuation Platform",
        uptime_seconds=uptime_seconds,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get(
    "/health/ready",
    summary="Readiness check (database and schema)",
    responses={503: {"description": "The database is unreachable, slow, or missing tables/columns."}},
)
async def readiness_check() -> JSONResponse:
    report = await check_database(settings.HEALTH_DB_TIMEOUT_SECONDS)
    ready = report["database"] == "ok" and not report.get("missing")
    body = {
        "status": "ok" if ready else "unavailable",
        "database": report["database"],
        "schema": ("ok" if not report.get("missing") else "incomplete") if report["database"] == "ok" else "unknown",
        "latency_ms": report.get("latency_ms"),
        "migration": report.get("migration"),
        "expected_migration": EXPECTED_MIGRATION,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if report.get("missing"):
        body["missing_count"] = len(report["missing"])   # names stay in the server log only
    return JSONResponse(status_code=200 if ready else 503, content=body, headers={"Cache-Control": "no-store"})

