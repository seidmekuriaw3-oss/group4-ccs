from __future__ import annotations

import uuid

import psycopg

from etl.config import Settings
from etl.run_pipeline import run


def test_dms_delivery_batch_creates_delivery_fact(
    postgres_database_url: str, write_jsonl, tmp_path
) -> None:
    prefix = uuid.uuid4().hex
    customer_id = f"{prefix}-customer"
    product_id = f"{prefix}-product"
    warehouse_id = f"{prefix}-warehouse"
    order_id = f"{prefix}-order"
    write_jsonl(
        "wms.jsonl",
        [
            {
                "entity": "warehouses",
                "source_system": "wms",
                "source_record_id": f"{prefix}-wh-record",
                "warehouse_id": warehouse_id,
                "warehouse_name": "DMS Test Warehouse",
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
                "first_name": "DMS",
                "last_name": "Customer",
                "ingested_at": "2025-01-01T00:00:00Z",
            },
            {
                "entity": "products",
                "source_system": "dms",
                "source_record_id": f"{prefix}-product-record",
                "product_id": product_id,
                "sku": f"{prefix}-sku",
                "product_name": "DMS Product",
                "unit_price": "10.00",
                "ingested_at": "2025-01-01T00:00:00Z",
            },
            {
                "entity": "deliveries",
                "source_system": "dms",
                "source_record_id": f"{prefix}-delivery-record",
                "delivery_id": f"{prefix}-delivery",
                "order_id": order_id,
                "order_line_id": "1",
                "attempt_no": 1,
                "carrier": "Integration Carrier",
                "delivery_status": "delivered",
                "shipped_at": "2025-01-03T10:00:00Z",
                "delivered_at": "2025-01-03T11:30:00Z",
                "delivery_fee": "5.00",
                "currency_code": "USD",
                "ingested_at": "2025-01-03T11:30:00Z",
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
                "order_id": order_id,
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
        ],
    )
    settings = Settings(
        database_url=postgres_database_url,
        mock_data_dir=tmp_path,
        pipeline_name=f"test_dms_{prefix}",
        batch_size=100,
        log_level="ERROR",
    )

    run("wms", settings)
    run("dms", settings, {"customers", "products"}, "dimensions")
    run("oms", settings)
    run("dms", settings, {"deliveries"}, "deliveries")

    with psycopg.connect(postgres_database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT delivery_status, delivery_fee FROM warehouse.fact_deliveries "
                "WHERE delivery_id=%s",
                (f"{prefix}-delivery",),
            )
            assert cursor.fetchone() == ("delivered", 5.00)