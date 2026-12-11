"""Delivery summary endpoint."""

import re
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from dashboard.backend.services import analytics_service

router = APIRouter(prefix="/deliveries", tags=["deliveries"])


@router.get("/summary")
def delivery_summary(
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    currency_code: str | None = Query(default=None, min_length=3, max_length=3),
) -> dict:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=422, detail="start_date must be on or before end_date"
        )
    if currency_code is not None and re.fullmatch(r"[A-Z]{3}", currency_code) is None:
        raise HTTPException(
            status_code=422, detail="currency_code must be three uppercase letters"
        )
    return analytics_service.get_delivery_summary(
        start_date, end_date, limit, currency_code
    )