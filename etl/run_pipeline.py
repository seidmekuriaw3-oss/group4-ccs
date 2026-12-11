"""Run one source-system batch against the CCS PostgreSQL database."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import uuid
from datetime import datetime, timezone
from typing import Any

from etl.config import Settings, load_settings
from etl.extract import watermark_for
from etl.load import load_staging, load_warehouse
from etl.quality import record_rejections, run_quality_checks
from etl.sources.dms_source import extract_dms
from etl.sources.oms_source import extract_oms
from etl.sources.wms_source import extract_wms
from etl.transform import staged_natural_key_count, transform

_EXTRACTORS = {"dms": extract_dms, "oms": extract_oms, "wms": extract_wms}


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(
                record.created, timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for field in (
            "run_id",
            "source_system",
            "order_id",
            "saga_id",
            "source_record_id",
            "error_code",
        ):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = str(value)
        return json.dumps(payload, separators=(",", ":"))


class QualityFailure(RuntimeError):
    """Raised after a partial run and its rejected rows have been committed."""


def _configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)


def _watermark(value: Any) -> dict[str, Any] | None:
    if value is None or value == {}:
        return None
    return json.loads(value) if isinstance(value, str) else value


def _failure_code(error: Exception) -> str:
    sqlstate = getattr(error, "sqlstate", None)
    if sqlstate == "42501":
        return "C7-001"
    if sqlstate == "42P01":
        return "C7-002"
    if sqlstate == "57014":
        return "C7-003"
    if sqlstate and sqlstate.startswith("08"):
        return "C7-004"
    if sqlstate and sqlstate.startswith("22"):
        return "C7-005"
    if sqlstate in {"40001", "23505"}:
        return "C7-006"
    return "ETL-ERROR"


def run(
    source_system: str,
    settings: Settings,
    entities: set[str] | None = None,
    pipeline_suffix: str | None = None,
) -> str:
    if source_system not in _EXTRACTORS:
        raise ValueError("source must be dms, oms, or wms")
    if not settings.database_url:
        raise ValueError("CCS_DATABASE_URL or PGHOST/PGUSER/PGPASSWORD is required")
    try:
        import psycopg
    except ImportError as error:
        raise RuntimeError("Install requirements.txt before running the ETL") from error

    pipeline_name = settings.pipeline_name
    if pipeline_suffix:
        pipeline_name += ":" + pipeline_suffix
    run_id = uuid.uuid4()
    trace_id = str(uuid.uuid4())
    started = False
    failure_recorded = False
    rows_extracted = 0
    rows_loaded = 0
    quality_failed = False
    logger = logging.getLogger(__name__)
    try:
        with psycopg.connect(settings.database_url) as run_connection:
            with run_connection.cursor() as cursor:
                cursor.execute(
                    "SELECT watermark_value FROM ccs.etl_watermark "
                    "WHERE pipeline_name=%s AND source_system=%s",
                    (pipeline_name, source_system),
                )
                stored = cursor.fetchone()
                old_watermark = _watermark(stored[0]) if stored else None
                cursor.execute(
                    "CALL ccs.begin_etl_run(%s,%s,%s,%s)",
                    (pipeline_name, source_system, run_id, trace_id),
                )
                returned = cursor.fetchone()
                if returned and returned[0]:
                    run_id = returned[0]
        started = True

        with psycopg.connect(settings.database_url) as connection:
            with connection.cursor() as cursor:
                raw_rows = _EXTRACTORS[source_system](
                    settings.source_file(source_system), old_watermark
                )
                if entities:
                    raw_rows = [
                        row for row in raw_rows if row.get("entity") in entities
                    ]
                rows_extracted = len(raw_rows)
                result = transform(raw_rows)
                for item in result.rejected:
                    row = item["row"]
                    logger.warning(
                        "source record rejected",
                        extra={
                            "run_id": run_id,
                            "source_system": source_system,
                            "order_id": row.get("order_id"),
                            "saga_id": row.get("saga_id"),
                            "source_record_id": row.get("source_record_id"),
                        },
                    )
                for row in result.accepted:
                    if row.get("order_id") or row.get("saga_id"):
                        logger.debug(
                            "source record transformed",
                            extra={
                                "run_id": run_id,
                                "source_system": source_system,
                                "order_id": row.get("order_id"),
                                "saga_id": row.get("saga_id"),
                                "source_record_id": row.get("source_record_id"),
                            },
                        )
                record_rejections(cursor, run_id, result.rejected)
                for offset in range(0, len(result.accepted), settings.batch_size):
                    rows_loaded += load_staging(
                        cursor,
                        run_id,
                        result.accepted[offset : offset + settings.batch_size],
                    )
                staged_rows = staged_natural_key_count(result.accepted)
                has_errors = run_quality_checks(cursor, run_id, staged_rows)
                if has_errors:
                    cursor.execute(
                        "CALL ccs.fail_etl_run(%s,%s,%s,%s,%s,%s)",
                        (
                            run_id,
                            "C7-005",
                            "Data-quality checks found rejected or invalid rows",
                            rows_extracted,
                            rows_loaded,
                            "partial",
                        ),
                    )
                    quality_failed = True
                else:
                    load_warehouse(cursor, result.accepted)
                    candidate = watermark_for(raw_rows)
                    cursor.execute(
                        "CALL ccs.complete_etl_run(%s,%s,%s,%s::jsonb)",
                        (
                            run_id,
                            rows_extracted,
                            rows_loaded,
                            json.dumps(candidate) if candidate else None,
                        ),
                    )
        if quality_failed:
            failure_recorded = True
            raise QualityFailure("data-quality checks rejected the batch")
        logger.info(
            "ETL batch succeeded",
            extra={"run_id": run_id, "source_system": source_system},
        )
        return str(run_id)
    except Exception as error:
        code = _failure_code(error)
        if started and not failure_recorded:
            try:
                with psycopg.connect(settings.database_url) as failure_connection:
                    with failure_connection.cursor() as cursor:
                        cursor.execute(
                            "CALL ccs.fail_etl_run(%s,%s,%s,%s,%s,%s)",
                            (
                                run_id,
                                code,
                                type(error).__name__,
                                rows_extracted,
                                rows_loaded,
                                "partial"
                                if isinstance(error, ValueError)
                                else "failed",
                            ),
                        )
            except psycopg.Error:
                logger.exception(
                    "Could not persist ETL failure status",
                    extra={
                        "run_id": run_id,
                        "source_system": source_system,
                        "error_code": code,
                    },
                )
        logger.error(
            "ETL batch failed",
            extra={
                "run_id": run_id,
                "source_system": source_system,
                "error_code": code,
            },
        )
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, choices=sorted(_EXTRACTORS))
    parser.add_argument(
        "--entity",
        help=(
            "comma-separated entity filter "
            "(customers,products,warehouses,sales,deliveries)"
        ),
    )
    parser.add_argument("--pipeline-suffix")
    args = parser.parse_args(argv)
    settings = load_settings()
    _configure_logging(settings.log_level)
    selected = set(args.entity.split(",")) if args.entity else None
    if selected and not selected.issubset(
        {"customers", "products", "warehouses", "sales", "deliveries"}
    ):
        parser.error("unknown --entity value")
    try:
        run(args.source, settings, selected, args.pipeline_suffix)
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
