"""API liveness and database/ETL readiness endpoints."""

from fastapi import APIRouter, Query

from dashboard.backend.services import analytics_service

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@router.get("")
def readiness() -> dict:
    return analytics_service.get_health()


@router.get("/pipelines")
def pipeline_health(
    stale_after_minutes: int = Query(default=15, ge=1, le=1440),
) -> dict:
    return {
        "items": analytics_service.get_pipeline_health(stale_after_minutes)
    }


@router.get("/runs")
def pipeline_runs(
    limit: int = Query(default=20, ge=1, le=100),
) -> dict:
    return {"items": analytics_service.get_pipeline_runs(limit)}