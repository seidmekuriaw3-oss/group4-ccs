from __future__ import annotations

import uuid

import psycopg

from etl.config import Settings
from etl.run_pipeline import run


def test_wms_batch_creates_staging_and_warehouse_rows(
    postgres_database_url: str, write_jsonl, tmp_path
) -> None:
    prefix = uuid.uuid4().hex
    write_jsonl(
        "wms.jsonl",
        [
            {
                "entity": "warehouses",
                "source_system": "wms",
                "source_record_id": f"{prefix}-wh-record",
                "warehouse_id": f"{prefix}-wh",
                "warehouse_name": "Integration Warehouse",
                "city": "Toronto",
                "region": "ON",
                "country": "CA",
                "ingested_at": "2025-01-01T00:00:00Z",
                "source_updated_at": "2025-01-01T00:00:00Z",
            }
        ],
    )
    settings = Settings(
        database_url=postgres_database_url,
        mock_data_dir=tmp_path,
        pipeline_name=f"test_wms_{prefix}",
        batch_size=100,
        log_level="ERROR",
    )

    run_id = run("wms", settings)

    with psycopg.connect(postgres_database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT status FROM ccs.etl_run_log WHERE run_id=%s", (run_id,)
            )
            assert cursor.fetchone()[0] == "succeeded"
            cursor.execute(
                "SELECT count(*) FROM staging.stg_warehouses "
                "WHERE source_record_id=%s",
                (f"{prefix}-wh-record",),
            )
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT count(*) FROM warehouse.dim_warehouse "
                "WHERE source_warehouse_id=%s AND is_current",
                (f"{prefix}-wh",),
            )
            assert cursor.fetchone()[0] == 1