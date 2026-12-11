"""Transactional staging, SCD2 dimension, and fact loading."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from etl.transform import scd2_change

_STAGING = {
    "customers": (
        "stg_customers",
        (
            "customer_id",
            "first_name",
            "last_name",
            "email",
            "phone",
            "street_address",
            "city",
            "region",
            "postal_code",
            "country",
        ),
        ("source_system", "customer_id"),
    ),
    "products": (
        "stg_products",
        ("product_id", "sku", "product_name", "category", "unit_price"),
        ("source_system", "product_id"),
    ),
    "warehouses": (
        "stg_warehouses",
        (
            "warehouse_id",
            "warehouse_name",
            "street_address",
            "city",
            "region",
            "postal_code",
            "country",
        ),
        ("source_system", "warehouse_id"),
    ),
    "sales": (
        "stg_sales",
        (
            "order_id",
            "order_line_id",
            "customer_id",
            "product_id",
            "warehouse_id",
            "order_ts",
            "quantity",
            "unit_price",
            "discount_amount",
            "currency_code",
        ),
        ("source_system", "order_id", "order_line_id"),
    ),
    "deliveries": (
        "stg_deliveries",
        (
            "delivery_id",
            "order_id",
            "order_line_id",
            "attempt_no",
            "carrier",
            "delivery_status",
            "shipped_at",
            "delivered_at",
            "delivery_fee",
            "currency_code",
        ),
        ("source_system", "delivery_id", "attempt_no"),
    ),
}
_DIMENSIONS = {
    "customers": (
        "dim_customer",
        "customer_id",
        "source_customer_id",
        (
            "first_name",
            "last_name",
            "email",
            "phone",
            "street_address",
            "city",
            "region",
            "postal_code",
            "country",
        ),
    ),
    "products": (
        "dim_product",
        "product_id",
        "source_product_id",
        ("sku", "product_name", "category"),
    ),
    "warehouses": (
        "dim_warehouse",
        "warehouse_id",
        "source_warehouse_id",
        (
            "warehouse_name",
            "street_address",
            "city",
            "region",
            "postal_code",
            "country",
        ),
    ),
}


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError("cannot serialize " + type(value).__name__)


def load_staging(cursor: Any, run_id: uuid.UUID, rows: list[dict[str, Any]]) -> int:
    loaded = 0
    for row in rows:
        entity = str(row["entity"])
        table, fields, key_fields = _STAGING[entity]
        columns = (
            "source_system",
            "source_record_id",
            *fields,
            "source_updated_at",
            "etl_run_id",
            "source_payload",
        )
        values = [row.get(column) for column in columns]
        values[columns.index("etl_run_id")] = run_id
        values[columns.index("source_payload")] = json.dumps(
            row["source_payload"], default=_jsonable
        )
        placeholders = ["%s"] * (len(columns) - 1) + ["%s::jsonb"]
        update_fields = [
            field
            for field in columns
            if field not in set(key_fields) | {"source_payload"}
        ]
        updates = ", ".join("{0}=EXCLUDED.{0}".format(field) for field in update_fields)
        sql = (
            "INSERT INTO staging.{table} ({columns}) VALUES ({values}) "
            "ON CONFLICT ({keys}) DO UPDATE SET {updates}, "
            "source_payload=EXCLUDED.source_payload"
        ).format(
            table=table,
            columns=", ".join(columns),
            values=", ".join(placeholders),
            keys=", ".join(key_fields),
            updates=updates,
        )
        cursor.execute(sql, values)
        loaded += max(cursor.rowcount, 0)
    return loaded


def _dimension_key(
    cursor: Any, entity: str, source_system: str, source_id: str, event_at: datetime
) -> int:
    table, _, source_name, _ = _DIMENSIONS[entity]
    key_name = table.replace("dim_", "") + "_key"
    cursor.execute(
        "SELECT {0} FROM warehouse.{1} WHERE source_system=%s "
        "AND {2}=%s AND effective_from<=%s AND effective_to>%s "
        "ORDER BY effective_from DESC LIMIT 1".format(key_name, table, source_name),
        (source_system, source_id, event_at, event_at),
    )
    result = cursor.fetchone()
    return int(result[0]) if result else 0


def _dim_key(
    cursor: Any, entity: str, row: dict[str, Any], effective_at: datetime
) -> int:
    table, natural_name, source_name, attributes = _DIMENSIONS[entity]
    key_name = table.replace("dim_", "") + "_key"
    source_id = row[natural_name]
    current_columns = [key_name, *attributes, "effective_from"]
    cursor.execute(
        "SELECT {0} FROM warehouse.{1} WHERE source_system=%s AND {2}=%s "
        "AND is_current FOR UPDATE".format(
            ", ".join(current_columns), table, source_name
        ),
        (row["source_system"], source_id),
    )
    current = cursor.fetchone()
    description = [column.name for column in cursor.description]
    if current is not None:
        current_row = dict(zip(description, current))
        change = scd2_change(current_row, row, attributes)
        if change in {"unchanged", "stale"}:
            return int(current_row[key_name])
        cursor.execute(
            "UPDATE warehouse.{0} SET effective_to=%s, is_current=false "
            "WHERE {1}=%s".format(table, key_name),
            (effective_at, current_row[key_name]),
        )
    columns = ["source_system", source_name, *attributes, "effective_from"]
    values = [
        row["source_system"],
        source_id,
        *(row.get(name) for name in attributes),
        effective_at,
    ]
    cursor.execute(
        "INSERT INTO warehouse.{0} ({1}) VALUES ({2}) RETURNING {3}".format(
            table,
            ", ".join(columns),
            ", ".join(["%s"] * len(columns)),
            key_name,
        ),
        values,
    )
    return int(cursor.fetchone()[0])


def _time_key(cursor: Any, event_at: datetime) -> tuple[date, int]:
    event_date = event_at.date()
    cursor.execute(
        "SELECT time_key FROM warehouse.dim_time WHERE full_date=%s", (event_date,)
    )
    result = cursor.fetchone()
    if result is None:
        raise ValueError(
            "dim_time must be extended before loading " + event_date.isoformat()
        )
    return event_date, int(result[0])


def load_warehouse(cursor: Any, rows: list[dict[str, Any]]) -> int:
    count = 0
    for row in rows:
        entity = row["entity"]
        if entity in _DIMENSIONS:
            _dim_key(
                cursor, entity, row, row.get("source_updated_at") or row["ingested_at"]
            )
    for row in rows:
        entity = row["entity"]
        if entity not in {"sales", "deliveries"}:
            continue
        if entity == "sales":
            event_at = row["order_ts"]
            event_date, time_key = _time_key(cursor, event_at)
            customer_key = _dimension_key(
                cursor, "customers", "dms", row["customer_id"], event_at
            )
            product_key = _dimension_key(
                cursor, "products", "dms", row["product_id"], event_at
            )
            warehouse_key = _dimension_key(
                cursor, "warehouses", "wms", row["warehouse_id"], event_at
            )
            gross = row["unit_price"] * row["quantity"]
            net = gross - row["discount_amount"]
            cursor.execute(
                "INSERT INTO warehouse.fact_sales "
                "(sale_date,time_key,order_id,order_line_id,customer_key,"
                "product_key,warehouse_key,"
                "quantity,unit_price,discount_amount,gross_amount,"
                "net_amount,currency_code) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (sale_date,order_id,order_line_id) DO UPDATE SET "
                "time_key=EXCLUDED.time_key,customer_key=EXCLUDED.customer_key,"
                "product_key=EXCLUDED.product_key,warehouse_key=EXCLUDED.warehouse_key,"
                "quantity=EXCLUDED.quantity,unit_price=EXCLUDED.unit_price,"
                "discount_amount=EXCLUDED.discount_amount,gross_amount=EXCLUDED.gross_amount,"
                "net_amount=EXCLUDED.net_amount,currency_code=EXCLUDED.currency_code",
                (
                    event_date,
                    time_key,
                    row["order_id"],
                    row["order_line_id"],
                    customer_key,
                    product_key,
                    warehouse_key,
                    row["quantity"],
                    row["unit_price"],
                    row["discount_amount"],
                    gross,
                    net,
                    row["currency_code"],
                ),
            )
        else:
            event_at = (
                row.get("delivered_at")
                or row.get("shipped_at")
                or row.get("source_updated_at")
                or row["ingested_at"]
            )
            event_date, time_key = _time_key(cursor, event_at)
            cursor.execute(
                "SELECT customer_key,product_key,warehouse_key "
                "FROM warehouse.fact_sales "
                "WHERE order_id=%s AND "
                "order_line_id=%s ORDER BY sale_date DESC LIMIT 1",
                (row["order_id"], row["order_line_id"]),
            )
            fact_keys = cursor.fetchone() or (0, 0, 0)
            cursor.execute(
                "INSERT INTO warehouse.fact_deliveries "
                "(delivery_date,time_key,delivery_id,attempt_no,order_id,"
                "order_line_id,"
                "customer_key,product_key,warehouse_key,carrier,"
                "delivery_status,shipped_at,"
                "delivered_at,delivery_fee,currency_code) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (delivery_date,delivery_id,attempt_no) DO UPDATE SET "
                "time_key=EXCLUDED.time_key,order_id=EXCLUDED.order_id,"
                "order_line_id=EXCLUDED.order_line_id,customer_key=EXCLUDED.customer_key,"
                "product_key=EXCLUDED.product_key,warehouse_key=EXCLUDED.warehouse_key,"
                "carrier=EXCLUDED.carrier,delivery_status=EXCLUDED.delivery_status,"
                "shipped_at=EXCLUDED.shipped_at,delivered_at=EXCLUDED.delivered_at,"
                "delivery_fee=EXCLUDED.delivery_fee,currency_code=EXCLUDED.currency_code",
                (
                    event_date,
                    time_key,
                    row["delivery_id"],
                    row["attempt_no"],
                    row["order_id"],
                    row["order_line_id"],
                    *fact_keys,
                    row.get("carrier"),
                    row["delivery_status"],
                    row.get("shipped_at"),
                    row.get("delivered_at"),
                    row["delivery_fee"],
                    row["currency_code"],
                ),
            )
        count += 1
    return count
