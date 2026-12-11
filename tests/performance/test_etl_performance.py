from __future__ import annotations

import time
import uuid

import psycopg

from etl.config import Settings
from etl.run_pipeline import run


def test_etl_batch_completes_within_ci_target(
    postgres_database_url: str, write_jsonl, tmp_path
) -> None:
    prefix = uuid.uuid4().hex
    customer_id = f"{prefix}-customer"
    product_id = f"{prefix}-product"
    warehouse_id = f"{prefix}-warehouse"
    write_jsonl(
        "wms.jsonl",
        [
            {
                "entity": "warehouses",
                "source_system": "wms",
                "source_record_id": f"{prefix}-wh-record",
                "warehouse_id": warehouse_id,
                "warehouse_name": "Performance Warehouse",
                "ingested_at": "2025-01-01T00:00:00Z",
            }
        ],
    )
    write_jsonl(
        "dms.jsonl",
        [
            {
                "entity": "customers",
                "source_system": "dms",
                "source_record_id": f"{prefix}-customer-record",
                "customer_id": customer_id,
                "first_name": "Performance",
                "last_name": "Customer",
                "ingested_at": "2025-01-01T00:00:00Z",
            },
            {
                "entity": "products",
                "source_system": "dms",
                "source_record_id": f"{prefix}-product-record",
                "product_id": product_id,
                "sku": f"{prefix}-sku",
                "product_name": "Performance Product",
                "unit_price": "10.00",
                "ingested_at": "2025-01-01T00:00:00Z",
            },
        ],
    )
    write_jsonl(
        "oms.jsonl",
        [
            {
                "entity": "sales",
                "source_system": "oms",
                "source_record_id": f"{prefix}-sale-{index}",
                "order_id": f"{prefix}-order-{index}",
                "order_line_id": "1",
                "customer_id": customer_id,
                "product_id": product_id,
                "warehouse_id": warehouse_id,
                "order_ts": "2025-01-02T12:00:00Z",
                "quantity": 1,
                "unit_price": "10.00",
                "discount_amount": "0.00",
                "currency_code": "USD",
                "ingested_at": "2025-01-02T12:00:00Z",
            }
            for index in range(500)
        ],
    )
    settings = Settings(
        database_url=postgres_database_url,
        mock_data_dir=tmp_path,
        pipeline_name=f"test_perf_{prefix}",
        batch_size=100,
        log_level="ERROR",
    )
    run("wms", settings)
    run("dms", settings, {"customers", "products"}, "dimensions")

    started = time.perf_counter()
    run_id = run("oms", settings)
    elapsed = time.perf_counter() - started

    assert elapsed < 30.0
    with psycopg.connect(postgres_database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT rows_loaded FROM ccs.etl_run_log WHERE run_id=%s",
                (run_id,),
            )
            assert cursor.fetchone()[0] == 500