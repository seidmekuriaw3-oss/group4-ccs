"""FastAPI application for analytics and the static dashboard."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from dashboard.backend.routers import (
    analytics,
    auth,
    deliveries,
    health,
    metrics,
    sales,
)
from dashboard.backend.services.auth_service import AuthError
from dashboard.backend.services.analytics_service import AnalyticsServiceError

logging.basicConfig(level=logging.INFO)

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
app = FastAPI(
    title="Group 4 CCS Analytics API",
    version="1.0.0",
    description="Read-only analytics and ETL health endpoints for the CCS warehouse.",
)

app.include_router(analytics.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(sales.router, prefix="/api")
app.include_router(deliveries.router, prefix="/api")
app.include_router(health.router, prefix="/api")
app.include_router(metrics.router, prefix="/api")


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(AnalyticsServiceError)
async def analytics_error_handler(
    request: Request, error: AnalyticsServiceError
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
    return JSONResponse(
        status_code=error.status_code,
        content={
            "contract": "C8",
            "version": "1.0.0",
            "error": {
                "code": error.code,
                "message": error.message,
                "retryable": error.status_code >= 500,
                "request_id": request_id,
            }
        },
    )


@app.exception_handler(AuthError)
async def auth_error_handler(request: Request, error: AuthError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or str(uuid.uuid4())
    return JSONResponse(
        status_code=error.status_code,
        content={
            "contract": "AUTH",
            "version": "1.0.0",
            "error": {
                "code": error.code,
                "message": error.message,
                "retryable": error.status_code >= 500,
                "request_id": request_id,
            },
        },
    )


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount(
    "/static",
    StaticFiles(directory=str(FRONTEND_DIR), check_dir=True),
    name="dashboard-static",
)