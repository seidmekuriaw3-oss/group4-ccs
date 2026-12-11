from __future__ import annotations

import uuid
from decimal import Decimal

import psycopg

from etl.config import Settings
from etl.run_pipeline import run


def test_oms_batch_creates_sales_fact(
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
                "warehouse_name": "OMS Test Warehouse",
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
                "first_name": "OMS",
                "last_name": "Customer",
                "email": "oms@example.test",
                "ingested_at": "2025-01-01T00:00:00Z",
            },
            {
                "entity": "products",
                "source_system": "dms",
                "source_record_id": f"{prefix}-product-record",
                "product_id": product_id,
                "sku": f"{prefix}-sku",
                "product_name": "OMS Product",
                "unit_price": "12.34",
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
                "source_record_id": f"{prefix}-sale-record",
                "order_id": f"{prefix}-order",
                "order_line_id": "1",
                "customer_id": customer_id,
                "product_id": product_id,
                "warehouse_id": warehouse_id,
                "order_ts": "2025-01-02T12:00:00Z",
                "quantity": 2,
                "unit_price": "12.34",
                "discount_amount": "1.00",
                "currency_code": "USD",
                "ingested_at": "2025-01-02T12:00:00Z",
            }
        ],
    )
    settings = Settings(
        database_url=postgres_database_url,
        mock_data_dir=tmp_path,
        pipeline_name=f"test_oms_{prefix}",
        batch_size=100,
        log_level="ERROR",
    )

    run("wms", settings)
    run("dms", settings, {"customers", "products"}, "dimensions")
    run("oms", settings)

    with psycopg.connect(postgres_database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM warehouse.fact_sales "
                "WHERE order_id=%s",
                (f"{prefix}-order",),
            )
            assert cursor.fetchone()[0] == 1
            cursor.execute(
                "SELECT net_amount FROM warehouse.fact_sales "
                "WHERE order_id=%s",
                (f"{prefix}-order",),
            )
            assert cursor.fetchone()[0] == Decimal("23.68")