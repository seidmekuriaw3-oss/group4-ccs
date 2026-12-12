"""Read-only queries for the CCS analytics API."""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, LiteralString

import psycopg
from dotenv import load_dotenv

logger = logging.getLogger(__name__)
_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


class AnalyticsServiceError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _connect() -> psycopg.Connection[Any]:
    load_dotenv(_REPOSITORY_ROOT / ".env", override=False)
    options = "-c timezone=UTC"
    database_url = os.getenv("CCS_DATABASE_URL")
    if database_url:
        return psycopg.connect(
            database_url,
            options=options,
        )

    user = os.getenv("DASHBOARD_DB_USER") or os.getenv("PGUSER")
    password = os.getenv("DASHBOARD_DB_PASSWORD") or os.getenv("PGPASSWORD")
    if not user or not password:
        raise AnalyticsServiceError(
            503, "C8-006", "Database connection is not configured"
        )
    try:
        port = int(os.getenv("PGPORT") or os.getenv("POSTGRES_PORT") or "5432")
    except ValueError as error:
        logger.error("Invalid analytics database port configuration")
        raise AnalyticsServiceError(
            503, "C8-006", "Database connection is not configured"
        ) from error
    return psycopg.connect(
        host=os.getenv("PGHOST", "127.0.0.1"),
        port=port,
        dbname=os.getenv("PGDATABASE") or os.getenv("POSTGRES_DB", "ccs"),
        user=user,
        password=password,
        options=options,
    )


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, (date,)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _fetch_all(
    sql: LiteralString, params: tuple[Any, ...] = ()
) -> list[dict[str, Any]]:
    try:
        with _connect() as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            connection.execute("SET LOCAL TIME ZONE 'UTC'")
            with connection.cursor() as cursor:
                cursor.execute(sql, params)
                if cursor.description is None:
                    return []
                column_names = [column.name for column in cursor.description]
                return [
                    {
                        key: _json_value(value)
                        for key, value in zip(column_names, row, strict=True)
                    }
                    for row in cursor.fetchall()
                ]
    except AnalyticsServiceError:
        raise
    except (
        psycopg.errors.InvalidPassword,
        psycopg.errors.InvalidAuthorizationSpecification,
    ) as error:
        logger.error("Analytics database authentication failed; sqlstate=%s", error.sqlstate)
        raise AnalyticsServiceError(
            503, "C8-002", "Database authentication failed"
        ) from error
    except psycopg.errors.InsufficientPrivilege as error:
        logger.warning("Analytics database access denied; sqlstate=%s", error.sqlstate)
        raise AnalyticsServiceError(403, "C8-001", "Access denied") from error
    except psycopg.errors.QueryCanceled as error:
        logger.warning("Analytics query timed out; sqlstate=%s", error.sqlstate)
        raise AnalyticsServiceError(504, "C7-003", "Analytics query timed out") from error
    except psycopg.OperationalError as error:
        logger.error("Analytics database unavailable; sqlstate=%s", error.sqlstate)
        raise AnalyticsServiceError(
            503, "C8-006", "Database unavailable"
        ) from error
    except psycopg.Error as error:
        logger.error("Analytics query failed; sqlstate=%s", error.sqlstate)
        raise AnalyticsServiceError(
            500, "ANALYTICS-ERROR", "Analytics request failed"
        ) from error


def _date_window(
    start_date: date | None, end_date: date | None
) -> tuple[date, date]:
    end = end_date or datetime.now(timezone.utc).date()
    start = start_date or end - timedelta(days=29)
    if start > end:
        raise AnalyticsServiceError(
            422, "INVALID-DATE-RANGE", "start_date must be on or before end_date"
        )
    return start, end


def get_sales_summary(
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 100,
    currency_code: str | None = None,
) -> dict[str, Any]:
    start, end = _date_window(start_date, end_date)
    rows = _fetch_all(
        """
        SELECT sale_date, product_key, product_name, warehouse_key,
               warehouse_name, currency_code, order_line_count, units_sold,
               gross_sales, discounts, net_sales
        FROM warehouse.vw_sales_daily
        WHERE sale_date BETWEEN %s AND %s
          AND (%s::text IS NULL OR currency_code::text = %s)
        ORDER BY sale_date DESC, net_sales DESC, product_key
        LIMIT %s
        """,
        (start, end, currency_code, currency_code, limit),
    )
    return {"start_date": start.isoformat(), "end_date": end.isoformat(), "items": rows}


def get_delivery_summary(
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 100,
    currency_code: str | None = None,
) -> dict[str, Any]:
    start, end = _date_window(start_date, end_date)
    rows = _fetch_all(
        """
        SELECT delivery_date, warehouse_key, warehouse_name, delivery_status,
               currency_code, delivery_attempts, delivered_attempts,
               total_delivery_fees, avg_fulfillment_minutes
        FROM warehouse.vw_delivery_summary
        WHERE delivery_date BETWEEN %s AND %s
          AND (%s::text IS NULL OR currency_code::text = %s)
        ORDER BY delivery_date DESC, delivery_attempts DESC, warehouse_key
        LIMIT %s
        """,
        (start, end, currency_code, currency_code, limit),
    )
    return {"start_date": start.isoformat(), "end_date": end.isoformat(), "items": rows}


def get_masked_customers(limit: int = 10) -> list[dict[str, Any]]:
    return _fetch_all(
        """
        SELECT customer_key, customer_label, email_masked, phone_masked,
               city, region, country
        FROM warehouse.vw_customers_masked
        ORDER BY customer_key
        LIMIT %s
        """,
        (limit,),
    )


def get_customer_history(customer_key: int) -> list[dict[str, Any]]:
    rows = _fetch_all(
        """
        SELECT customer_key, effective_from,
               effective_to::text AS effective_to, is_current
        FROM ccs.get_customer_history(%s)
        """,
        (customer_key,),
    )
    for row in rows:
        effective_to = row.get("effective_to")
        if isinstance(effective_to, str) and effective_to.startswith("9999-12-31"):
            row["effective_to"] = "infinity"
    return rows


def _metric_rows(start: date, end: date) -> dict[str, list[dict[str, Any]]]:
    sales = _fetch_all(
        """
        SELECT currency_code,
               coalesce(sum(order_line_count), 0)::bigint AS order_line_count,
               coalesce(sum(units_sold), 0)::bigint AS units_sold,
               coalesce(sum(gross_sales), 0)::numeric(14,2) AS gross_sales,
               coalesce(sum(discounts), 0)::numeric(14,2) AS discounts,
               coalesce(sum(net_sales), 0)::numeric(14,2) AS net_sales
        FROM warehouse.vw_sales_daily
        WHERE sale_date BETWEEN %s AND %s
        GROUP BY currency_code
        ORDER BY currency_code
        """,
        (start, end),
    )
    deliveries = _fetch_all(
        """
        SELECT currency_code,
               coalesce(sum(delivery_attempts), 0)::bigint AS delivery_attempts,
               coalesce(sum(delivered_attempts), 0)::bigint AS delivered_attempts,
               coalesce(sum(total_delivery_fees), 0)::numeric(14,2)
                   AS total_delivery_fees,
               sum(avg_fulfillment_minutes * delivered_attempts)
                   / nullif(sum(delivered_attempts), 0)
                   AS avg_fulfillment_minutes
        FROM warehouse.vw_delivery_summary
        WHERE delivery_date BETWEEN %s AND %s
        GROUP BY currency_code
        ORDER BY currency_code
        """,
        (start, end),
    )
    return {"sales": sales, "deliveries": deliveries}


def get_metrics(
    start_date: date | None = None, end_date: date | None = None
) -> dict[str, Any]:
    start, end = _date_window(start_date, end_date)
    current = _metric_rows(start, end)
    previous_end = start - timedelta(days=1)
    previous_start = previous_end - (end - start)
    previous = _metric_rows(previous_start, previous_end)
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        **current,
        "previous": {
            "start_date": previous_start.isoformat(),
            "end_date": previous_end.isoformat(),
            **previous,
        },
    }


def get_pipeline_health(stale_after_minutes: int = 15) -> list[dict[str, Any]]:
    return _fetch_all(
        "SELECT * FROM ccs.get_pipeline_health(%s)",
        (timedelta(minutes=stale_after_minutes),),
    )


def get_pipeline_runs(limit: int = 20) -> list[dict[str, Any]]:
    return _fetch_all(
        "SELECT * FROM ccs.get_pipeline_runs(%s)",
        (limit,),
    )


def get_health() -> dict[str, Any]:
    database = _fetch_all(
        """
        SELECT current_timestamp AS database_time_utc,
               current_setting('TimeZone') AS session_timezone
        """
    )
    return {
        "status": "ok",
        "database": database[0],
        "pipelines": get_pipeline_health(),
    }


def get_overview(
    start_date: date | None = None, end_date: date | None = None
) -> dict[str, Any]:
    return {
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "metrics": get_metrics(start_date, end_date),
        "pipelines": get_pipeline_health(),
    }