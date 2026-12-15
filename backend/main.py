"""
AI Startup Valuation Platform — Backend Entry Point
====================================================
Run with:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

import logging
import time
import uuid
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from routes.router import api_router
from core.config import settings
from database.session import ensure_schema

from core.observability import init_sentry, report_exception, request_id_var, safe_request_id, setup_logging

setup_logging()
logger = logging.getLogger("startup_valuation")
init_sentry()


# ─── Lifespan ───────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown logic for the FastAPI application."""
    # Startup
    logger.info("Starting %s v%s (%s)", settings.APP_NAME, settings.APP_VERSION, settings.ENVIRONMENT)
    try:
        await ensure_schema()
        logger.info("Database initialised")
    except Exception as exc:  # pragma: no cover - depends on remote DB
        # Serverless cold starts should still serve /api/health so operators
        # can see the deployment is reachable, while requests that need the
        # database retry initialisation on demand.
        logger.warning("Database initialisation deferred: %s", type(exc).__name__)
    yield
    logger.info("Shutting down")


# ─── Application Factory ────────────────────────────────────────────────────

SLOW_REQUEST_MS = 3000
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
DOCS_PATHS = {"/api/docs", "/api/redoc", "/api/docs/oauth2-redirect"}

def create_application() -> FastAPI:
    docs_enabled = not settings.is_production
    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description=(
            "A startup valuation platform with a deterministic, model-based "
            "calculation engine. Estimates use submitted inputs and disclosed "
            "assumptions; they are not certified appraisals or investment advice."
        ),
        # Interactive docs and the OpenAPI schema are for development only. In production
        # all three are switched off, so /api/docs, /api/redoc and /api/openapi.json answer 404.
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url="/api/redoc" if docs_enabled else None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )

    # Middleware order matters: the last one added runs first (outermost).
    # ``catch_unhandled_errors`` is added before CORS so that CORS wraps it and
    # unexpected 500 responses still carry Access-Control-Allow-Origin. Without
    # this, a server crash reaches the browser as an opaque "Network Error".
    @application.middleware("http")
    async def catch_unhandled_errors(request: Request, call_next):
        request_id = safe_request_id(request.headers.get("x-request-id"), uuid.uuid4().hex[:12])
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - last-resort handler
            logger.exception("Unhandled error on %s %s [request %s]", request.method, request.url.path, request_id)
            report_exception(exc, request_id, request.url.path, request.method)
            response = JSONResponse(
                status_code=500,
                content={
                    "detail": "An unexpected server error occurred. Please try again; if it persists, contact support with the request ID.",
                    "request_id": request_id,
                },
            )
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        if response.status_code >= 500 or elapsed_ms >= SLOW_REQUEST_MS:
            # Path only: query strings are never logged.
            logger.warning("%s %s -> %s in %s ms", request.method, request.url.path, response.status_code, elapsed_ms)
        response.headers["X-Request-ID"] = request_id
        request_id_var.reset(token)
        return response

    # ── CORS ────────────────────────────────────────────────
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
        expose_headers=["Content-Disposition", "X-Request-ID"],
    )

    # ── Routers ─────────────────────────────────────────────
    application.include_router(api_router, prefix="/api")

    @application.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        # API responses are data (JSON, PDF, CSV), never pages: forbid scripts, framing and
        # plugins outright. The interactive docs load Swagger UI from a CDN, so they get none.
        docs_page = docs_enabled and request.url.path in DOCS_PATHS
        if not docs_page and "content-security-policy" not in response.headers:
            response.headers["Content-Security-Policy"] = API_CSP
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    return application


app = create_application()


# ─── Dev Runner ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level="info",
    )
