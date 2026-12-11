"""Validation and normalization for staging records."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from etl.extract import parse_utc

_REQUIRED = {
    "customers": ("customer_id",),
    "products": ("product_id", "sku", "product_name", "unit_price"),
    "warehouses": ("warehouse_id", "warehouse_name"),
    "sales": (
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
    "deliveries": (
        "delivery_id",
        "order_id",
        "order_line_id",
        "attempt_no",
        "delivery_status",
        "delivery_fee",
        "currency_code",
    ),
}
_NATURAL_KEYS = {
    "customers": ("customer_id",),
    "products": ("product_id",),
    "warehouses": ("warehouse_id",),
    "sales": ("order_id", "order_line_id"),
    "deliveries": ("delivery_id", "attempt_no"),
}
_TEXT_KEY_FIELDS = {
    "customers": ("customer_id",),
    "products": ("product_id",),
    "warehouses": ("warehouse_id",),
    "sales": ("order_id", "order_line_id"),
    "deliveries": ("delivery_id",),
}
_MONEY_FIELDS = {
    "products": ("unit_price",),
    "sales": ("unit_price", "discount_amount"),
    "deliveries": ("delivery_fee",),
}
_TIMESTAMP_FIELDS = {
    "customers": ("source_updated_at",),
    "products": ("source_updated_at",),
    "warehouses": ("source_updated_at",),
    "sales": ("order_ts", "source_updated_at"),
    "deliveries": ("shipped_at", "delivered_at", "source_updated_at"),
}
_TABLE_SOURCE = {
    "customers": "dms",
    "products": "dms",
    "warehouses": "wms",
    "sales": "oms",
    "deliveries": "dms",
}
_DIMENSION_TRACKED_FIELDS = {
    "customers": (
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
    "products": ("sku", "product_name", "category"),
    "warehouses": (
        "warehouse_name",
        "street_address",
        "city",
        "region",
        "postal_code",
        "country",
    ),
}


@dataclass
class TransformResult:
    accepted: list[dict[str, Any]]
    rejected: list[dict[str, Any]]


def _money(value: Any) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as error:
        raise ValueError("invalid monetary amount") from error
    if not amount.is_finite() or amount < 0 or amount >= Decimal("10000000000"):
        raise ValueError("monetary amount outside DECIMAL(12,2) range")
    return amount


def _integer(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(field + " must be an integer")
    try:
        numeric = Decimal(str(value))
        integer = int(numeric)
    except (InvalidOperation, ValueError, OverflowError) as error:
        raise ValueError(field + " must be an integer") from error
    if not numeric.is_finite() or numeric != integer:
        raise ValueError(field + " must be an integer")
    return integer


def _normalize(row: dict[str, Any]) -> dict[str, Any]:
    entity = row.get("entity")
    if entity not in _REQUIRED:
        raise ValueError("unknown entity")
    if row.get("source_system") != _TABLE_SOURCE[entity]:
        raise ValueError("entity does not belong to source_system")
    for field in _REQUIRED[entity]:
        if row.get(field) is None or row.get(field) == "":
            raise ValueError("required field is missing: " + field)
    for field in _TEXT_KEY_FIELDS[entity]:
        if not isinstance(row[field], str) or not row[field].strip():
            raise ValueError(field + " must be a non-empty string")
    if not isinstance(row.get("source_record_id"), str) or not row["source_record_id"]:
        raise ValueError("source_record_id is required")
    if row.get("currency_code") is not None and (
        not isinstance(row["currency_code"], str)
        or re.fullmatch(r"[A-Z]{3}", row["currency_code"]) is None
    ):
        raise ValueError("currency_code must be three uppercase letters")
    result = dict(row)
    result["ingested_at"] = parse_utc(row.get("ingested_at"))
    for field in _MONEY_FIELDS.get(entity, ()):
        if field in result:
            result[field] = _money(result[field])
    for field in _TIMESTAMP_FIELDS[entity]:
        if result.get(field) is not None:
            result[field] = parse_utc(result[field])
    if entity == "sales":
        quantity = _integer(result["quantity"], "quantity")
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        result["quantity"] = quantity
        if result["discount_amount"] > result["unit_price"] * quantity:
            raise ValueError("discount_amount exceeds gross amount")
        if result["unit_price"] * quantity >= Decimal("10000000000"):
            raise ValueError("gross amount outside DECIMAL(12,2) range")
    if entity == "deliveries":
        attempt = _integer(result["attempt_no"], "attempt_no")
        if attempt <= 0:
            raise ValueError("attempt_no must be positive")
        result["attempt_no"] = attempt
        if result.get("shipped_at") and result.get("delivered_at"):
            if result["delivered_at"] < result["shipped_at"]:
                raise ValueError("delivered_at precedes shipped_at")
    result["source_payload"] = {
        key: value
        for key, value in row.items()
        if key not in {"source_payload", "entity"}
    }
    return result


def transform(rows: list[dict[str, Any]]) -> TransformResult:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: dict[tuple[str, tuple[Any, ...]], dict[str, Any]] = {}
    for original in rows:
        try:
            row = _normalize(original)
            entity = str(row["entity"])
            natural_key = tuple(row[field] for field in _NATURAL_KEYS[entity])
            duplicate_key = (entity, natural_key)
            if duplicate_key in seen:
                previous = seen[duplicate_key]
                tracked_fields = _DIMENSION_TRACKED_FIELDS.get(entity)
                previous_updated = previous.get("source_updated_at")
                current_updated = row.get("source_updated_at")
                if (
                    tracked_fields
                    and current_updated is not None
                    and previous_updated is not None
                    and current_updated > previous_updated
                    and any(
                        previous.get(field) != row.get(field)
                        for field in tracked_fields
                    )
                ):
                    seen[duplicate_key] = row
                else:
                    raise ValueError("duplicate natural key in extracted batch")
            else:
                seen[duplicate_key] = row
            accepted.append(row)
        except (TypeError, ValueError, OverflowError) as error:
            rejected.append(
                {
                    "row": original,
                    "entity": str(original.get("entity", "unknown")),
                    "reason": str(error),
                    "check_name": "source_validation",
                }
            )
    return TransformResult(accepted, rejected)


def staged_natural_key_count(rows: list[dict[str, Any]]) -> int:
    keys = {
        (
            row["entity"],
            row["source_system"],
            tuple(row[field] for field in _NATURAL_KEYS[row["entity"]]),
        )
        for row in rows
    }
    return len(keys)


def scd2_change(
    current: dict[str, Any] | None,
    incoming: dict[str, Any],
    tracked_fields: tuple[str, ...],
) -> str:
    """Classify a dimension event without mutating its current version."""
    if current is None:
        return "insert"
    if not any(current.get(name) != incoming.get(name) for name in tracked_fields):
        return "unchanged"
    incoming_at = incoming.get("source_updated_at")
    current_from = current.get("effective_from")
    if incoming_at is not None and current_from is not None:
        if parse_utc(incoming_at) <= parse_utc(current_from):
            return "stale"
    return "new_version"
