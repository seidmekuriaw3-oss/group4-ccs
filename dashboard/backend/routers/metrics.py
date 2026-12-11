"""Dashboard KPI endpoint."""

from datetime import date

from fastapi import APIRouter, HTTPException

from dashboard.backend.services import analytics_service

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("")
def metrics(
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=422, detail="start_date must be on or before end_date"
        )
    return analytics_service.get_metrics(start_date, end_date)