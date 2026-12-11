from __future__ import annotations

import uuid

import psycopg
import pytest

from etl.config import Settings
from etl.run_pipeline import QualityFailure, run


def _settings(database_url: str, mock_dir, pipeline_name: str) -> Settings:
    return Settings(
        database_url=database_url,
        mock_data_dir=mock_dir,
        pipeline_name=pipeline_name,
        batch_size=100,
        log_level="ERROR",
    )


def test_repeated_wms_run_is_idempotent(
    postgres_database_url: str, write_jsonl, tmp_path
) -> None:
    prefix = uuid.uuid4().hex
    write_jsonl(
        "wms.jsonl",
        [
            {
                "entity": "warehouses",
                "source_system": "wms",
                "source_record_id": f"{prefix}-record",
                "warehouse_id": f"{prefix}-warehouse",
                "warehouse_name": "Idempotent Warehouse",
                "ingested_at": "2025-01-01T00:00:00Z",
            }
        ],
    )
    settings = _settings(
        postgres_database_url, tmp_path, f"test_idempotency_{prefix}"
    )

    first_run = run("wms", settings)
    second_run = run("wms", settings)

    with psycopg.connect(postgres_database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT rows_loaded FROM ccs.etl_run_log WHERE run_id=%s",
                (first_run,),
            )
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT rows_loaded FROM ccs.etl_run_log WHERE run_id=%s",
                (second_run,),
            )
            assert cursor.fetchone()[0] == 0
            cursor.execute(
                "SELECT count(*) FROM warehouse.dim_warehouse "
                "WHERE source_warehouse_id=%s",
                (f"{prefix}-warehouse",),
            )
            assert cursor.fetchone()[0] == 1


def test_invalid_wms_row_is_quarantined_and_run_is_partial(
    postgres_database_url: str, write_jsonl, tmp_path
) -> None:
    prefix = uuid.uuid4().hex
    write_jsonl(
        "wms.jsonl",
        [
            {
                "entity": "warehouses",
                "source_system": "wms",
                "source_record_id": f"{prefix}-invalid",
                "warehouse_id": f"{prefix}-warehouse",
                "ingested_at": "2025-01-01T00:00:00Z",
            }
        ],
    )
    settings = _settings(postgres_database_url, tmp_path, f"test_dq_{prefix}")

    with pytest.raises(QualityFailure):
        run("wms", settings)

    with psycopg.connect(postgres_database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT status FROM ccs.etl_run_log "
                "WHERE pipeline_name=%s AND source_system='wms' "
                "ORDER BY started_at DESC LIMIT 1",
                (settings.pipeline_name,),
            )
            assert cursor.fetchone()[0] == "partial"
            cursor.execute(
                "SELECT count(*) FROM ccs.data_quality_rejected_row "
                "WHERE source_record_id=%s",
                (f"{prefix}-invalid",),
            )
            assert cursor.fetchone()[0] == 1