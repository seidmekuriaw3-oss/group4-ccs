"""Overview and masked-customer endpoints."""

from datetime import date

from fastapi import APIRouter, HTTPException, Path, Query

from dashboard.backend.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _check_range(start_date: date | None, end_date: date | None) -> None:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=422, detail="start_date must be on or before end_date"
        )


@router.get("/overview")
def overview(
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    _check_range(start_date, end_date)
    return analytics_service.get_overview(start_date, end_date)


@router.get("/customers")
def masked_customers(
    limit: int = Query(default=10, ge=1, le=100),
) -> dict:
    return {"items": analytics_service.get_masked_customers(limit)}


@router.get("/customers/{customer_key}/history")
def customer_history(
    customer_key: int = Path(..., ge=1),
) -> dict:
    return {"items": analytics_service.get_customer_history(customer_key)}