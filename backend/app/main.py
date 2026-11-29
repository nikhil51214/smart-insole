"""FastAPI application entry point."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, OperationalError

from app.api import analysis, datasets, experiments, insights, reports, synthetic_gait, system
from app.core.config import get_settings
from app.core.errors import public_error
from app.core.logging import setup_logging
from app.core.middleware import BodySizeLimitMiddleware, SecurityHeadersMiddleware
from app.services.jobs import mark_interrupted_jobs

log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    if settings.environment == "production" and "change_me" in settings.database_url:
        raise RuntimeError("DATABASE_URL still uses the example password 'change_me'. Set POSTGRES_PASSWORD (Docker) or "
                           "DATABASE_URL to a real secret before running in production.")
    try:
        mark_interrupted_jobs()
    except Exception:  # noqa: BLE001
        log.exception("Could not reconcile jobs at startup (is the database migrated?)")
    yield


settings = get_settings()
app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan,
              description="Sensor characterisation, signal processing, anomaly detection and drift compensation for "
                          "BaTiO3 piezoelectric smart-insole sensors.")
# Middleware added last runs first. CORS is outermost so that 413 responses from the size limit carry CORS headers
# and the browser can show their message. The API uses no cookies or HTTP authentication, so credentials are off.
app.add_middleware(BodySizeLimitMiddleware, upload_limit_bytes=settings.max_upload_mb * 1024 * 1024)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type"])


@app.exception_handler(DataError)
async def data_error(request: Request, exc: DataError):
    log.warning("Database rejected a value on %s %s: %s", request.method, request.url.path, exc.orig)
    return JSONResponse(status_code=422, content={"detail": "A value is too long or has the wrong type for its field."})


@app.exception_handler(OperationalError)
async def database_unavailable(request: Request, exc: OperationalError):
    log.error("Database unavailable on %s %s: %s", request.method, request.url.path, exc.orig)
    return JSONResponse(status_code=503, content={"detail": "The database is unavailable. Try again shortly."})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    if isinstance(exc, ValueError):  # a domain error that escaped its endpoint's handling is still a server bug
        exc = RuntimeError(str(exc))
    return JSONResponse(status_code=500, content={"detail": public_error(exc, f"{request.method} {request.url.path}")})


for r in (system.router, experiments.router, datasets.router, analysis.router, insights.router, synthetic_gait.router,
          reports.router):
    app.include_router(r, prefix="/api")


@app.get("/health")
def root_health():
    return {"status": "ok"}
